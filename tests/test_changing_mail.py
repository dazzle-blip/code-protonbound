"""Changing mail: scope is checked live, `move_to` is never opened, and lists are bounded."""

from __future__ import annotations

import imaplib
import json

import pytest
from pydantic import ValidationError
from test_audit import _call
from test_client import LABEL, SRC, MailError, _client, _FakeIMAP, _mid, _msg
from test_tool_surface import _workspace

from protonbound import audit
from protonbound import mail as mailmod
from protonbound import server as server_module
from protonbound.config import MailConfig, Permission
from protonbound.mail import fence_field
from protonbound.scope import ScopeError

OTHER, FILED, FILED_LABEL = "Folders/Other", "Folders/Receipts", "Labels/Filed"


def _setup(count=1, *, starred=False, **settings):
    fake = _FakeIMAP({
        SRC: [{"uid": str(n), "raw": _msg(f"<m{n}@x>", subject=f"Mail {n}"),
               "flags": {"\\Flagged"} if starred else set()} for n in range(1, count + 1)],
        LABEL: [], OTHER: [], FILED: [], FILED_LABEL: [], "Drafts": [], "Trash": [],
    })
    client = _client(fake, sources=[SRC, LABEL], allow_delete=True)
    data = client._mail.model_dump(exclude_unset=True)
    data["scope"]["require_starred"] = starred
    client._mail = MailConfig(**{**data, **settings})
    client._scope = client._mail.scope
    ids = [row["id"] for row in client.search_mail() if "id" in row]
    return client, fake, sorted(ids, key=lambda i: int(client._ids.decode(i)[1]))


CHANGES = {
    "read": lambda c, i: c.set_seen(i, True),
    "star": lambda c, i: c.set_star(i, True),
    "move": lambda c, i: c.move_message(i, LABEL),
    "label": lambda c, i: c.apply_label(i, LABEL),
    "unlabel": lambda c, i: c.remove_label(i, LABEL),
    "delete": lambda c, i: c.delete_message(i),
}


# -- scope is checked against the live message -----------------------------------------


@pytest.mark.parametrize("change", CHANGES.values(), ids=CHANGES)
def test_an_email_the_user_unstarred_cannot_be_changed(change):
    client, fake, (mid,) = _setup(starred=True)
    fake._mb[SRC][0]["flags"].discard("\\Flagged")
    before = repr(fake._mb)
    with pytest.raises(ScopeError):
        change(client, mid)
    assert repr(fake._mb) == before


@pytest.mark.parametrize("change", CHANGES.values(), ids=CHANGES)
def test_an_email_the_user_moved_away_is_not_reported_as_changed(change):
    client, fake, (mid,) = _setup()
    fake._mb[OTHER].append(fake._mb[SRC].pop())
    with pytest.raises(MailError):
        change(client, mid)


# -- move_to ---------------------------------------------------------------------------


def _config(**settings):
    return MailConfig(**{
        "permission": "read-write", "scope": {"sources": ["INBOX", SRC]},
        "write_targets": {"drafts": "Drafts", "trash": "Trash"}, **settings})


def test_move_to_is_empty_unless_set():
    assert _config().move_to == []
    assert _config(move_to=[FILED, FILED_LABEL, "Archive"]).move_to[-1] == "Archive"


@pytest.mark.parametrize("name", [
    "Trash", "Spam", "Drafts", "Sent", "All Mail", "Starred", "trash", "", " ", "Folders/",
    "Folders", f" {FILED}", SRC, SRC.upper().replace("FOLDERS", "Folders"),
])
def test_move_to_refuses_system_folders_and_ones_already_readable(name):
    with pytest.raises(ValidationError, match="move_to"):
        _config(move_to=[name])


def test_move_to_cannot_be_blank_or_a_custom_write_target():
    with pytest.raises(ValidationError, match="blank"):
        _config(move_to=None)
    with pytest.raises(ValidationError, match="move_to"):
        _config(move_to=["Folders/Bin"], write_targets={"drafts": "Drafts", "trash": "Folders/Bin"})


@pytest.mark.parametrize("everything", ["All Mail", "Starred"])
def test_move_to_needs_sources_that_do_not_show_every_folder(everything):
    with pytest.raises(ValidationError, match=everything):
        _config(scope={"sources": [everything]}, move_to=[FILED])


def _watch_opened(fake, monkeypatch):
    opened, select = [], fake.select
    monkeypatch.setattr(
        fake, "select", lambda box, *a, **k: (opened.append(str(box)), select(box, *a, **k))[1])
    return opened


def test_filed_mail_is_put_in_without_ever_opening_the_folder(monkeypatch):
    client, fake, (one, two) = _setup(2, move_to=[FILED, FILED_LABEL])
    opened = _watch_opened(fake, monkeypatch)
    result = client.move_messages([one], FILED)
    client.label_messages([two], FILED_LABEL)
    assert [len(fake._mb[box]) for box in (FILED, FILED_LABEL)] == [1, 1]
    assert opened and not [box for box in opened if "Receipts" in box or "Filed" in box]
    # Said before the email goes out of reach, so the agent can tell the user what went where.
    assert result["to"] == FILED and "Tell the user" in result["note"]
    assert result["changed"] == [
        {"subject": fence_field("Mail 1"), "sender": "a@b.com",
         "date": "Mon, 01 Jan 2024 00:00:00 +0000"}]


def test_filed_mail_is_out_of_reach():
    client, fake, (mid,) = _setup(move_to=[FILED, FILED_LABEL])
    client.move_message(mid, FILED)
    with pytest.raises(MailError):
        client.get_message(mid)
    assert client.search_mail() == [] and FILED not in client.list_folders()
    with pytest.raises(ScopeError):
        client._select(FILED)
    with pytest.raises(ScopeError):
        client._select(FILED_LABEL, readonly=False)


def test_a_filing_label_can_be_added_but_not_removed():
    client, fake, (mid,) = _setup(move_to=[FILED_LABEL])
    client.apply_label(mid, FILED_LABEL)
    with pytest.raises(ScopeError, match="not removed"):
        client.remove_label(mid, FILED_LABEL)
    assert len(fake._mb[FILED_LABEL]) == 1


@pytest.mark.parametrize("folder", [FILED, OTHER, "INBOX"])
def test_a_folder_cannot_be_added_as_if_it_were_a_label(folder):
    """Proton keeps an email in one folder, so this would be a move, and one nobody is told of."""

    client, fake, (mid,) = _setup(
        move_to=[FILED], scope={"sources": [SRC, OTHER, "INBOX"]})
    with pytest.raises(ScopeError, match="move_message"):
        client.label_messages([mid], folder)
    assert fake._mb[FILED] == fake._mb[OTHER] == [] and len(fake._mb[SRC]) == 1


def test_other_destinations_are_still_refused():
    client, fake, (mid,) = _setup(move_to=[FILED])
    for change in (client.move_message, client.apply_label):
        with pytest.raises(ScopeError):
            change(mid, OTHER)
    assert fake._mb[OTHER] == []


# -- several at once -------------------------------------------------------------------


def test_each_tool_changes_every_email_listed():
    client, fake, ids = _setup(3)
    assert client.mark_messages(ids, True) == {"changed": ids}
    assert client.star_messages(ids, True) == {"changed": ids}
    assert all({"\\Seen", "\\Flagged"} <= m["flags"] for m in fake._mb[SRC])
    assert client.label_messages(ids, LABEL)["changed"] == ids and len(fake._mb[LABEL]) == 3
    client.label_messages(ids, LABEL, applied=False)
    assert fake._mb[LABEL] == []
    assert len(client.move_messages(ids, LABEL)["changed"]) == 3 and fake._mb[SRC] == []


def test_emails_that_cannot_be_changed_are_named_and_the_rest_still_are():
    client, fake, ids = _setup(3, starred=True)
    fake._mb[SRC][1]["flags"].discard("\\Flagged")
    result = client.mark_messages([*ids, ids[0], "made-up"], True)
    assert result["changed"] == [ids[0], ids[2]]
    assert [f["message_id"] for f in result["not_changed"]] == [ids[1], "made-up"]
    assert "\\Seen" not in fake._mb[SRC][1]["flags"]


def test_it_fails_if_nothing_was_changed():
    client, _, ids = _setup(2, starred=True)
    with pytest.raises(ScopeError):
        client.mark_messages(["a", "b"], True)
    with pytest.raises(MailError):
        client.mark_messages([], True)


def test_too_many_changes_nothing():
    client, fake, ids = _setup(26, move_to=[FILED, FILED_LABEL])
    before = repr(fake._mb)
    for call in (
        lambda: client.mark_messages(ids, True), lambda: client.star_messages(ids, True),
        lambda: client.move_messages(ids, LABEL), lambda: client.label_messages(ids, LABEL),
        lambda: client.move_messages(ids[:11], FILED),
        lambda: client.label_messages(ids[:11], FILED_LABEL),
    ):
        with pytest.raises(MailError, match="at most"):
            call()
    assert repr(fake._mb) == before
    assert len(client.mark_messages(ids[:25], True)["changed"]) == 25
    assert len(client.move_messages(ids[:10], FILED)["changed"]) == 10


def test_unstarring_is_one_at_a_time_where_it_removes_access():
    client, _, ids = _setup(2, starred=True)
    with pytest.raises(MailError, match="at most 1"):
        client.star_messages(ids, False)
    assert client.star_messages(ids[:1], False) == {"changed": ids[:1]}
    client, _, ids = _setup(2)
    assert client.star_messages(ids, False) == {"changed": ids}


def test_losing_bridge_part_way_keeps_what_is_known(monkeypatch):
    client, fake, ids = _setup(3)
    store = client._store_flag

    def flaky(mailbox, uid, *args, **kwargs):
        if uid == "2":
            raise imaplib.IMAP4.abort("gone: private detail")
        return store(mailbox, uid, *args, **kwargs)

    monkeypatch.setattr(client, "_store_flag", flaky)
    result = client.mark_messages(ids, True)
    assert result["changed"] == ids[:1]
    assert [f["message_id"] for f in result["unconfirmed"]] == [ids[1]]
    assert "did not confirm" in result["unconfirmed"][0]["reason"]
    assert result["not_changed"] == [{"message_id": ids[2], "reason": "Not attempted"}]
    assert "private" not in repr(result)


# -- the tools and the log -------------------------------------------------------------


def _server(count=3, **settings):
    client, fake, _ = _setup(count, **settings)
    ws = _workspace(Permission.read_write, allow_delete=True)
    client._mail.tools = ws.mail.tools
    ws.mail = client._mail
    server = server_module.build_server(ws, client=client)
    return server, fake, [json.loads(t)["id"] for t in _call(server, "search_mail")]


def test_tools_take_lists_and_deleting_does_not():
    server, fake, ids = _server(move_to=[FILED])
    for tool, options in {
        "set_read": {}, "set_star": {}, "set_label": {"label": LABEL},
        "move_message": {"destination": FILED},
    }.items():
        assert len(json.loads(_call(server, tool, message_ids=ids, **options)[0])["changed"]) == 3
    assert len(fake._mb[FILED]) == 3
    schema = server._tool_manager.get_tool("delete_message").parameters
    assert list(schema["properties"]) == ["message_id"]


def test_the_log_names_only_the_emails_changed(system_log):
    server, fake, ids = _server(starred=True, move_to=[FILED])
    lost = next(m for m in fake._mb[SRC] if m["uid"] == "2")
    lost["flags"].discard("\\Flagged")
    _call(server, "move_message", message_ids=ids, destination=FILED)
    entry = json.loads(system_log[-1])
    assert entry["outcome"] == "success" and entry["folder"] == FILED
    assert len(entry["emails"]) == 2 and entry["not_changed"] == 1


def test_the_agent_is_told_where_it_can_file():
    server, *_ = _server(move_to=[FILED])
    assert json.loads(_call(server, "get_workspace_info")[0])["move_to"] == [FILED]
    assert FILED in server.instructions and "cannot read" in server.instructions
    plain, *_ = _server()
    assert "cannot read" not in plain.instructions


def test_limits_are_the_documented_ones():
    assert (mailmod.MAX_CHANGES, mailmod.MAX_FILED) == (25, 10)


@pytest.mark.parametrize("name", [SRC, "INBOX", "labels/x"])
def test_only_a_label_can_be_removed(name):
    """A label is removed by deleting the copy under it. For a folder, that is the email itself."""

    fake = _FakeIMAP({name: [{"uid": "1", "raw": _msg("<m1@x>"), "flags": set()}]})
    client = _client(fake, sources=[name])
    with pytest.raises(ScopeError, match="not a label"):
        client.remove_label(_mid(client, name, "1"), name)
    assert len(fake._mb[name]) == 1


def test_an_email_that_may_have_moved_is_still_named_in_the_log(monkeypatch, system_log):
    server, fake, ids = _server(move_to=[FILED])
    uid, moves = fake.uid, []

    def flaky(command, *args):
        answer = uid(command, *args)
        if command == "MOVE":
            moves.append(args[0])
            if len(moves) == 2:
                raise imaplib.IMAP4.abort("the answer was lost")
        return answer

    monkeypatch.setattr(fake, "uid", flaky)
    result = json.loads(_call(server, "move_message", message_ids=ids, destination=FILED)[0])
    assert [len(result[k]) for k in ("changed", "unconfirmed", "not_changed")] == [1, 1, 1]
    entry = json.loads(system_log[-1])
    named = {audit.scramble(f"<m{n}@x>", b"k" * 32) for n in moves}
    assert set(entry["emails"]) == named and len(named) == 2
    assert (entry["unconfirmed"], entry["not_changed"]) == (1, 1)
