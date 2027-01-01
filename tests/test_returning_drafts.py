"""Bridge sometimes shows a replaced draft again. Tidy it away, but never fight the user."""

from __future__ import annotations

import email

import pytest
from test_client import SRC, _client, _FakeIMAP, _mid, _msg, _msg_with_attachment

from protonbound import mail as mailmod


class _FakeBridge(_FakeIMAP):
    """Like Bridge, gives each stored draft one lasting internal id of its own."""

    saved = 0

    def append(self, mailbox, flags, date, message):
        self.saved += 1
        msg = email.message_from_bytes(message)
        del msg["References"]
        msg["References"] = f"<draft-{self.saved}@protonmail.internalid>"
        return super().append(mailbox, flags, date, msg.as_bytes())


def _edited(**kwargs):
    """A draft that has just been replaced by an edit."""

    fake = _FakeBridge({
        SRC: [{"uid": "1", "raw": _msg("<s@x>"), "flags": set()}], "Drafts": [], "Trash": [],
    })
    client = _client(fake, sources=[SRC], **kwargs)
    first = client.save_draft("a@b.com", "version one", "body")
    second = client.update_draft(first["draft_id"], subject="version two")
    return client, fake, second


def _come_back(fake, change=lambda raw: raw):
    """The replaced draft leaves Trash and shows up in Drafts under a new uid."""

    old = fake._mb["Trash"].pop()
    uid = str(max(int(m["uid"]) for m in fake._mb["Drafts"]) + 1)
    fake._mb["Drafts"].append({**old, "uid": uid, "raw": change(old["raw"])})


def _subjects(fake, box):
    return [str(email.message_from_bytes(m["raw"])["Subject"]) for m in fake._mb[box]]


@pytest.mark.parametrize("action", ["edit", "save", "reply", "send"])
def test_next_draft_action_moves_a_returned_draft_back_to_trash(action):
    client, fake, draft = _edited()
    _come_back(fake)

    result = {
        "edit": lambda: client.update_draft(draft["draft_id"], subject="version three"),
        "save": lambda: client.save_draft("a@b.com", "another", "b"),
        "reply": lambda: client.draft_reply(_mid(client, SRC, "1"), "hi"),
        "send": lambda: client.prepare_draft_send(draft["draft_id"]),
    }[action]()

    assert "version one" not in _subjects(fake, "Drafts")
    assert "version one" in _subjects(fake, "Trash")
    assert result["returned_drafts_trashed"] == 1


def test_nothing_is_reported_when_nothing_came_back():
    client, fake, draft = _edited()
    result = client.update_draft(draft["draft_id"], subject="version three")
    assert "returned_drafts_trashed" not in result
    assert _subjects(fake, "Drafts") == ["version three"]


def test_an_older_version_is_still_recognised_after_more_edits():
    client, fake, draft = _edited()
    draft = client.update_draft(draft["draft_id"], subject="version three")
    fake._mb["Trash"].reverse()  # version one is the one that returns
    _come_back(fake)
    client.update_draft(draft["draft_id"], subject="version four")
    assert _subjects(fake, "Drafts") == ["version four"]


def test_a_returned_draft_with_files_is_recognised():
    fake = _FakeBridge({
        SRC: [{"uid": "1", "raw": _msg_with_attachment("<s@x>"), "flags": set()}],
        "Drafts": [], "Trash": [],
    })
    client = _client(fake, sources=[SRC])
    spec = [{"from_message": _mid(client, SRC, "1"), "index": 0}]
    first = client.save_draft("a@b.com", "version one", "b", attachments=spec)
    client.update_draft(first["draft_id"], subject="version two")
    # Bridge rebuilds a message each time it serves it, so boundaries needn't match.
    boundary = email.message_from_bytes(fake._mb["Trash"][0]["raw"]).get_boundary().encode()
    _come_back(fake, lambda raw: raw.replace(boundary, b"another-boundary"))
    client.save_draft("a@b.com", "another", "b")
    assert _subjects(fake, "Drafts") == ["version two", "another"]


# -- the user's own actions ------------------------------------------------------------


@pytest.mark.parametrize("change", [
    lambda raw: raw.replace(b"version one", b"my own edit"),
    lambda raw: raw.replace(b"\nbody", b"\nmy words"),
    lambda raw: raw.replace(b"To: a@b.com", b"To: c@d.com"),
], ids=["subject", "body", "recipient"])
def test_a_returned_draft_the_user_has_edited_is_left_alone(change):
    client, fake, _ = _edited()
    _come_back(fake, change)
    client.save_draft("a@b.com", "another", "b")
    assert len(fake._mb["Drafts"]) == 3


def test_an_old_version_restored_after_deleting_the_new_one_is_left_alone():
    client, fake, _ = _edited()
    _come_back(fake)
    del fake._mb["Drafts"][0]
    client.save_draft("a@b.com", "another", "b")
    assert _subjects(fake, "Drafts") == ["version one", "another"]


def test_an_old_version_restored_later_is_left_alone(monkeypatch):
    client, fake, _ = _edited()
    _come_back(fake)
    now = mailmod.time.monotonic()
    monkeypatch.setattr(mailmod.time, "monotonic", lambda: now + 121)
    client.save_draft("a@b.com", "another", "b")
    assert "version one" in _subjects(fake, "Drafts")


def test_a_draft_that_comes_back_twice_is_left_alone():
    client, fake, _ = _edited()
    _come_back(fake)
    client.save_draft("a@b.com", "another", "b")
    _come_back(fake)
    client.save_draft("a@b.com", "yet another", "b")
    assert "version one" in _subjects(fake, "Drafts")


def test_an_identical_draft_of_the_users_own_is_left_alone():
    client, fake, _ = _edited()
    _come_back(fake, lambda raw: raw.replace(b"draft-1@", b"someone-elses@"))
    client.save_draft("a@b.com", "another", "b")
    assert "version one" in _subjects(fake, "Drafts")


def test_nothing_is_deleted_when_the_workspace_has_no_trash():
    client, fake, _ = _edited()
    _come_back(fake)
    client._mail.write_targets.trash = None
    client.save_draft("a@b.com", "another", "b")
    assert "version one" in _subjects(fake, "Drafts")


def test_a_failed_tidy_up_does_not_stop_the_new_draft(monkeypatch):
    client, fake, _ = _edited()
    _come_back(fake)

    def fail(*args):
        raise mailmod.MailError("no")

    monkeypatch.setattr(client, "_move_uid", fail)
    assert client.save_draft("a@b.com", "another", "b")["drafted"] is True
