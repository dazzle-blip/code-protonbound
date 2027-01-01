"""The optional ``send_to`` recipient allow-list for outbound sends."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from pydantic import ValidationError
from test_client import SRC, _FakeIMAP, _mid

from protonbound.config import (
    AccountConfig,
    MailConfig,
    Permission,
    ScopeConfig,
    Workspace,
    WorkspaceMeta,
    WriteTargets,
    load_workspace,
)
from protonbound.mail import ProtonMailClient
from protonbound.scope import ScopeError, assert_recipients_allowed
from protonbound.server import _workspace_instructions, build_server

_UNSET = object()


def _mail(send_to=_UNSET) -> MailConfig:
    extra = {} if send_to is _UNSET else {"send_to": send_to}
    return MailConfig(
        permission=Permission.read_write,
        scope=ScopeConfig(sources=[SRC]),
        write_targets=WriteTargets(drafts="Drafts", trash="Trash"),
        allow_smtp=True,
        tools=["get_workspace_info", "save_draft", "send_draft"],
        **extra,
    )


def _client(mail: MailConfig, drafts=()) -> tuple[ProtonMailClient, _FakeIMAP]:
    fake = _FakeIMAP({
        SRC: [],
        "Drafts": [
            {"uid": str(i), "raw": raw, "flags": set()} for i, raw in enumerate(drafts, 1)
        ],
    })
    client = ProtonMailClient(AccountConfig(username="me@proton.me"), mail, lambda: "pw")
    client._conn = fake
    return client, fake


# -- matching -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("entry", "recipient"),
    [
        ("promoter@example.com", "promoter@example.com"),
        ("Promoter@Example.com", "PROMOTER@example.COM"),
        ("@example.org", "anyone@example.org"),
        ("@Example.org", "anyone@EXAMPLE.org"),
        ("@*.example.net", "a@mail.example.net"),
        ("@*.example.net", "a@deep.mail.example.net"),
    ],
)
def test_allowed(entry, recipient):
    assert_recipients_allowed([recipient], _mail([entry]).send_to)


@pytest.mark.parametrize(
    ("entry", "recipient"),
    [
        ("promoter@example.com", "other@example.com"),
        ("promoter@example.com", "promoter+x@example.com"),
        ("@example.org", "a@mail.example.org"),  # exact domain only
        ("@example.org", "a@evilexample.org"),
        ("@example.org", "a@example.org.evil.test"),
        ("@*.example.net", "a@example.net"),  # subdomains only
        ("@*.example.net", "a@evilexample.net"),
        # Ambiguous spellings that another parser might deliver somewhere else
        ("@example.org", "evil@bad.test@example.org"),
        ("@example.org", '"evil@bad.test"@example.org'),
        ("@example.org", "evil@bad.test,x@example.org"),
        ("@example.org", "evil@bad.test <x@example.org"),
        ("@example.org", "x@example.org\n"),
        ("@example.org", "@example.org"),
    ],
)
def test_refused(entry, recipient):
    with pytest.raises(ScopeError, match="send_to"):
        assert_recipients_allowed([recipient], _mail([entry]).send_to)


def test_unset_allows_anyone_and_empty_allows_no_one():
    assert_recipients_allowed(["a@b.test"], _mail().send_to)
    with pytest.raises(ScopeError):
        assert_recipients_allowed(["a@b.test"], _mail([]).send_to)


# -- config ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "entry",
    ["", "example.org", "*", "@", "@*", "@*.", "*@example.org", "@*.*.org", "@exa*mple.org",
     "a@b@c.org", "a b@c.org", "@example..org", "Jo <jo@example.org>"],
)
def test_malformed_entries_fail_at_load(entry):
    with pytest.raises(ValidationError, match="send_to"):
        _mail([entry])


def test_blank_send_to_in_yaml_is_an_error_not_unrestricted(tmp_path: Path):
    """Commenting out every entry leaves ``send_to:`` (null), which must not open sending."""

    file = tmp_path / "ws.yaml"
    file.write_text(
        "name: t\ndescription: d\naccount: {username: me@proton.me}\n"
        "mail:\n  permission: read-write\n  scope: {sources: [A]}\n"
        "  write_targets: {drafts: Drafts}\n  allow_smtp: true\n  send_to:\n"
        "    # - '@example.org'\n",
        encoding="utf-8",
    )
    with pytest.raises(ValidationError, match="send_to"):
        load_workspace(file)


# -- the send path --------------------------------------------------------------------


@pytest.mark.parametrize("header", ["To", "Cc", "Bcc"])
def test_one_unlisted_recipient_in_any_field_blocks_the_send(header):
    headers = {"To": "ok@example.org", header: "ok@example.org, evil@bad.test"}
    raw = "From: me@proton.me\r\nSubject: s\r\n" + "".join(
        f"{k}: {v}\r\n" for k, v in headers.items()
    )
    client, fake = _client(_mail(["@example.org"]), [(raw + "\r\nbody").encode()])

    with pytest.raises(ScopeError, match=r"evil@bad\.test"):
        client.prepare_draft_send(_mid(client, "Drafts", "1"))
    assert len(fake._mb["Drafts"]) == 1  # left for the user to send from Proton


def test_listed_recipients_are_prepared_and_drafting_is_unrestricted():
    client, _ = _client(_mail(["@example.org"]))

    ok = client.save_draft("ok@example.org", "s", "b")["draft_id"]
    blocked = client.save_draft("evil@bad.test", "s", "b")["draft_id"]  # drafting is fine

    assert client.prepare_draft_send(ok)["recipients"] == ["ok@example.org"]
    with pytest.raises(ScopeError):
        client.prepare_draft_send(blocked)


def _server(mail, client=None):
    workspace = Workspace(
        meta=WorkspaceMeta(
            name="t", description="d", account=AccountConfig(username="me@proton.me")
        ),
        mail=mail,
        path=Path("."),
    )
    return workspace, build_server(workspace, client=client)


def test_send_draft_tool_never_reaches_smtp_when_blocked(monkeypatch):
    import protonbound.smtp as smtp

    calls = []
    monkeypatch.setattr(smtp, "send_prepared_via_bridge", lambda **kw: calls.append(kw))
    monkeypatch.setattr("protonbound.server._password_provider", lambda _a: lambda: "pw")
    mail = _mail(["@example.org"])
    client, _ = _client(mail)
    _, server = _server(mail, client)

    blocked = client.save_draft("evil@bad.test", "s", "b")["draft_id"]
    with pytest.raises(Exception, match="send_to"):
        asyncio.run(server.call_tool("send_draft", {"draft_id": blocked}))
    assert calls == []

    ok = client.save_draft("ok@example.org", "s", "b")["draft_id"]
    asyncio.run(server.call_tool("send_draft", {"draft_id": ok}))
    assert [c["recipients"] for c in calls] == [["ok@example.org"]]


def test_model_is_told_the_restriction_only_when_it_applies():
    restricted, _ = _server(_mail(["@example.org"]))
    empty, _ = _server(_mail([]))
    unrestricted, _ = _server(_mail())

    assert "@example.org" in _workspace_instructions(restricted, can_send=True)
    assert "no recipients" in _workspace_instructions(empty, can_send=True)
    assert "send_draft only delivers" not in _workspace_instructions(unrestricted, True)
    assert "send_draft only delivers" not in _workspace_instructions(restricted, False)
