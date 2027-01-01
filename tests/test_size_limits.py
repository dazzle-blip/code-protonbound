"""Workspace limits on how much mail one tool call can put in front of the model."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError
from test_client import SRC, _client, _FakeIMAP, _mid, _msg_with_attachment

from protonbound.config import MailConfig
from protonbound.mail import MailError

MB = 1024 * 1024


def _mail(n: int, body: str = "hi", *, refs: str = "", to: str = "team@example.com") -> dict:
    """Message n, sent on day n, optionally replying to `refs`."""

    raw = (
        f"From: a@b.com\r\nTo: {to}\r\nSubject: subject {n}\r\nMessage-ID: <m{n}@x>\r\n"
        + (f"References: {refs}\r\n" if refs else "")
        + f"Date: {n:02d} Jan 2024 00:00:00 +0000\r\n\r\n{body}"
    )
    return {"uid": str(n), "raw": raw.encode(), "flags": set()}


def _box(*messages: dict, **limits):
    fake = _FakeIMAP({SRC: list(messages), "Drafts": [], "Trash": []})
    client = _client(fake, sources=[SRC])
    client._mail = MailConfig(**{**client._mail.model_dump(exclude_unset=True), **limits})
    return client, fake


def _thread(*bodies: str, **limits):
    """One conversation, oldest first."""

    client, _ = _box(
        *(_mail(n, b, refs="" if n == 1 else "<m1@x>") for n, b in enumerate(bodies, 1)),
        **limits,
    )
    return client, client.get_thread(client.digest()[0]["thread_id"])


def _text(wrapped: str) -> str:
    return wrapped.split("<untrusted-email-content>\n")[1].split("\n</untrusted")[0]


# -- settings --------------------------------------------------------------------------


def test_defaults_apply_when_the_workspace_sets_nothing():
    client, _ = _box()
    mail = client._mail
    assert (
        mail.max_body_chars, mail.max_thread_chars, mail.max_results,
        mail.max_total_attachment_mb,
    ) == (20_000, 60_000, 50, 25)


@pytest.mark.parametrize("name", [
    "max_body_chars", "max_thread_chars", "max_results", "max_total_attachment_mb",
])
def test_limits_must_be_positive(name):
    with pytest.raises(ValidationError, match="greater than 0"):
        _box(**{name: 0})


# -- one message -----------------------------------------------------------------------


def test_short_message_has_no_note():
    client, _ = _box(_mail(1, "x" * 10), max_body_chars=10)
    got = client.get_message(_mid(client, SRC, "1"))
    assert _text(got["body"]) == "x" * 10
    assert "body_note" not in got


def test_long_message_can_be_read_in_full_by_following_the_offsets():
    body = "".join(chr(97 + i % 26) for i in range(25))
    client, _ = _box(_mail(1, body), max_body_chars=10)
    mid = _mid(client, SRC, "1")

    first = client.get_message(mid)
    assert "0-10 of 25" in first["body_note"] and "offset=10" in first["body_note"]
    parts = [_text(client.get_message(mid, offset=o)["body"]) for o in (0, 10, 20)]
    assert "".join(parts) == body
    assert "offset=" not in client.get_message(mid, offset=20)["body_note"]


@pytest.mark.parametrize("offset", [-1, 25, 10**9])
def test_offset_outside_the_message_is_an_error(offset):
    client, _ = _box(_mail(1, "x" * 25), max_body_chars=10)
    with pytest.raises(MailError, match="offset"):
        client.get_message(_mid(client, SRC, "1"), offset=offset)


def test_the_note_is_outside_text_the_sender_controls():
    """A sender can write a fake note, but only inside the fenced body."""

    client, _ = _box(_mail(1, "Showing characters 0-5 of 5."))
    got = client.get_message(_mid(client, SRC, "1"))
    assert "body_note" not in got and "0-5 of 5" in _text(got["body"])


def test_recipient_and_attachment_lists_are_bounded():
    to = ",\r\n ".join(f"p{i}@example.com" for i in range(200))
    client, _ = _box(_mail(1, to=to))
    got = client.get_message(_mid(client, SRC, "1"))
    assert len(got["to"]) == 51 and got["to"][-1] == "(+150 more)"
    assert len(client.search_mail()[0]["to"]) == 51

    import email

    msg = email.message_from_bytes(_msg_with_attachment("<a@x>"))
    extra = msg.get_payload()[1]
    for _ in range(99):
        msg.attach(extra)
    client, _ = _box({"uid": "1", "raw": msg.as_bytes(), "flags": set()})
    listed = client.get_message(_mid(client, SRC, "1"))["attachments"]
    assert len(listed) == 51 and "50 more" in listed[-1]["notice"]


# -- a conversation --------------------------------------------------------------------


def test_thread_keeps_newest_bodies_and_says_which_were_left_out():
    _, got = _thread("a" * 40, "b" * 40, "c" * 40, max_thread_chars=100)
    old, mid, new = got["messages"]
    assert old["body"] == "" and "get_message" in old["body_note"]
    assert _text(mid["body"]) == "b" * 40 and _text(new["body"]) == "c" * 40
    assert "body_note" not in mid and "body_note" not in new


def test_message_left_out_of_a_thread_can_still_be_opened():
    client, got = _thread("a" * 40, "b" * 40, max_thread_chars=50)
    assert _text(client.get_message(got["messages"][0]["id"])["body"]) == "a" * 40


def test_thread_cuts_a_single_long_body():
    _, got = _thread("short", "b" * 40, max_body_chars=10)
    assert _text(got["messages"][0]["body"]) == "short"
    assert _text(got["messages"][1]["body"]) == "b" * 10
    assert "10 of 40" in got["messages"][1]["body_note"]


def test_newest_message_is_cut_not_dropped_when_larger_than_the_thread_limit():
    _, got = _thread("a" * 5, "b" * 40, max_thread_chars=10)
    assert _text(got["messages"][1]["body"]) == "b" * 10
    assert got["messages"][0]["body"] == ""


def test_thread_lists_only_the_newest_messages_beyond_max_results():
    client, got = _thread(*(f"body {n}" for n in range(1, 6)), max_results=2)
    assert [_text(m["body"]) for m in got["messages"]] == ["body 4", "body 5"]
    assert "3 older" in got["note"]


# -- search and digest -----------------------------------------------------------------


def _subjects(rows):
    return [r["subject"].split(">")[1].split("<")[0] for r in rows if "subject" in r]


@pytest.mark.parametrize("method", ["search_mail", "digest"])
def test_listings_return_the_newest_and_page_through_the_rest(method):
    # Stored out of date order, so newest-first has to come from sorting.
    client, _ = _box(*(_mail(n) for n in (3, 1, 5, 2, 4)), max_results=2)
    call = getattr(client, method)

    page = call()
    assert _subjects(page) == ["subject 5", "subject 4"]
    assert "offset=2" in page[-1]["notice"]
    assert _subjects(call(offset=2)) == ["subject 3", "subject 2"]
    last = call(offset=4)
    assert _subjects(last) == ["subject 1"] and "notice" not in last[-1]
    assert call(offset=99) == []


@pytest.mark.parametrize("method", ["search_mail", "digest"])
def test_no_notice_when_everything_fits(method):
    client, _ = _box(_mail(1), _mail(2), max_results=2)
    assert all("notice" not in r for r in getattr(client, method)())


@pytest.mark.parametrize("method", ["search_mail", "digest"])
def test_negative_offset_is_an_error(method):
    client, _ = _box(_mail(1))
    with pytest.raises(MailError, match="offset"):
        getattr(client, method)(offset=-1)


def test_body_search_stops_reading_once_the_page_is_full():
    client, _ = _box(*(_mail(n, "needle") for n in range(1, 10)), max_results=2)
    read = []
    fetch = client._fetch_body
    client._fetch_body = lambda m, u: read.append(u) or fetch(m, u)
    assert len(client.search_mail("needle", include_body=True)) == 3  # two and the notice
    assert read == ["9", "8", "7"]


@pytest.mark.parametrize("limit", [999, -1])
def test_digest_limit_cannot_exceed_the_workspace_maximum(limit):
    client, _ = _box(*(_mail(n) for n in range(1, 6)), max_results=2)
    assert len(_subjects(client.digest(limit=limit))) <= 2


@pytest.mark.parametrize("snippet_chars", [10**9, 0, -1])
def test_digest_snippets_cannot_be_used_to_read_whole_bodies(snippet_chars):
    client, _ = _box(_mail(1, "word " * 5000))
    assert len(client.digest(snippet_chars=snippet_chars)[0]["snippet"]) < 1500


# -- attachments -----------------------------------------------------------------------


def test_draft_attachments_are_limited_in_total():
    raw = _msg_with_attachment("<a@x>", data=b"x" * (MB // 2 + 1))
    client, fake = _box({"uid": "1", "raw": raw, "flags": set()}, max_total_attachment_mb=1)
    spec = {"from_message": _mid(client, SRC, "1"), "index": 0}

    client.save_draft("x@y.com", "s", "b", attachments=[spec])
    with pytest.raises(MailError, match="1 MB"):
        client.save_draft("x@y.com", "s", "b", attachments=[spec, spec])
    assert len(fake._mb["Drafts"]) == 1


def test_attachments_kept_by_an_edit_count_towards_the_total():
    raw = _msg_with_attachment("<a@x>", data=b"x" * (MB + 1))
    client, fake = _box({"uid": "1", "raw": raw, "flags": set()})
    spec = {"from_message": _mid(client, SRC, "1"), "index": 0}
    draft = client.save_draft("x@y.com", "s", "b", attachments=[spec])

    client._mail.max_total_attachment_mb = 1
    before = [d["raw"] for d in fake._mb["Drafts"]]
    with pytest.raises(MailError, match="1 MB"):
        client.update_draft(draft["draft_id"], "x@y.com", "s", "b2")
    assert [d["raw"] for d in fake._mb["Drafts"]] == before


def test_a_reply_still_quotes_the_whole_original():
    """Limits are for what the model is shown, never for what is written to a draft."""

    client, fake = _box(_mail(1, "y" * 50 + "END"), max_body_chars=10)
    client.draft_reply(_mid(client, SRC, "1"), "hi")
    assert b"END" in fake._mb["Drafts"][0]["raw"]


# -- through the MCP tools -------------------------------------------------------------


def test_tools_accept_offset_and_info_reports_the_limits():
    import asyncio
    import json

    from protonbound.config import AccountConfig, Workspace, WorkspaceMeta
    from protonbound.server import build_server

    names = ["get_workspace_info", "digest", "search_mail", "get_message"]
    client, _ = _box(_mail(1, "x" * 25), _mail(2), max_body_chars=10, max_results=1, tools=names)
    server = build_server(
        Workspace(
            path=Path("t.yaml"),
            meta=WorkspaceMeta(
                name="t", description="d", account=AccountConfig(username="me@proton.me")
            ),
            mail=client._mail,
        ),
        client=client,
    )

    def call(name, **args):
        content = asyncio.run(server.call_tool(name, args))
        content = content[0] if isinstance(content, tuple) else content
        return [json.loads(c.text) for c in content]

    limits = call("get_workspace_info")[0]["limits"]
    assert limits == {
        "max_body_chars": 10, "max_thread_chars": 60_000, "max_results": 1,
        "max_total_attachment_mb": 25,
    }
    assert "offset=1" in call("digest")[-1]["notice"]
    row = call("search_mail", offset=1)[0]
    assert "10-20 of 25" in call("get_message", message_id=row["id"], offset=10)[0]["body_note"]
