"""Bridge drops reply headers when it saves a draft; send_draft puts them back."""

from __future__ import annotations

import asyncio
import email

import pytest
from test_client import SRC, _FakeIMAP, _mid, _msg
from test_send_to import _mail, _server

from protonbound.config import AccountConfig
from protonbound.mail import ProtonMailClient

DRAFT_REF = "<draft-id@protonmail.internalid>"
SOURCE_REF = "<source-id@protonmail.internalid>"


class _BridgeLikeIMAP(_FakeIMAP):
    """Stores drafts as real Bridge does: reply headers replaced by the draft's internal id."""

    def append(self, mailbox, flags, date, message):
        msg = email.message_from_bytes(message)
        del msg["In-Reply-To"]
        del msg["References"]
        msg["References"] = DRAFT_REF
        return super().append(mailbox, flags, date, msg.as_bytes())


def _setup(references=f"<root@x> <mid@x> {SOURCE_REF}", message_id="<parent@x>", mail=None):
    raw = _msg(message_id)
    if references:
        raw = raw.replace(b"Date:", f"References: {references}\r\nDate:".encode(), 1)
    fake = _BridgeLikeIMAP({
        SRC: [{"uid": "1", "raw": raw, "flags": set()}], "Drafts": [], "Trash": [],
    })
    client = ProtonMailClient(
        AccountConfig(username="me@proton.me"), mail or _mail(), lambda: "pw"
    )
    client._conn = fake
    return client, fake


def _sent(client, draft_id):
    prepared = client.prepare_draft_send(draft_id)
    return prepared, email.message_from_bytes(prepared["message_bytes"])


def test_sent_reply_gets_its_headers_back():
    client, _ = _setup()
    draft = client.draft_reply(_mid(client, SRC, "1"), "hi")

    prepared, msg = _sent(client, draft["draft_id"])

    assert prepared["reply_headers_restored"] is True
    assert msg.get_all("In-Reply-To") == ["<parent@x>"]
    assert len(msg.get_all("References")) == 1
    # Bridge reads the last external reference as the parent, so it must come last; the
    # draft's own reference stays so Bridge can clean that draft up.
    assert msg["References"].split() == [
        DRAFT_REF, "<root@x>", "<mid@x>", SOURCE_REF, "<parent@x>"
    ]


def test_headers_survive_edits_and_old_ids_are_forgotten():
    client, _ = _setup()
    draft_id = client.draft_reply(_mid(client, SRC, "1"), "hi")["draft_id"]
    for text in ("v2", "v3"):
        draft_id = client.update_draft(draft_id, "a@b.com", "s", text)["draft_id"]

    _, msg = _sent(client, draft_id)
    assert msg["In-Reply-To"] == "<parent@x>"
    assert len(client._reply_headers) == 1


def test_discarding_a_draft_forgets_its_headers():
    client, _ = _setup()
    draft_id = client.draft_reply(_mid(client, SRC, "1"), "hi")["draft_id"]
    client.discard_draft(draft_id)
    assert client._reply_headers == {}


def test_new_mail_is_sent_without_reply_headers():
    client, _ = _setup()
    prepared, msg = _sent(client, client.save_draft("a@b.com", "s", "b")["draft_id"])
    assert prepared["reply_headers_restored"] is False
    assert msg["In-Reply-To"] is None
    assert msg["References"] == DRAFT_REF


def test_sender_planted_internal_references_are_dropped():
    """Bridge deletes drafts named by internal references, so a sender must not supply any."""

    planted = "<victim-draft@protonmail.internalid>"
    client, _ = _setup(references=f"{planted} <root@x> {SOURCE_REF}")
    _, msg = _sent(client, client.draft_reply(_mid(client, SRC, "1"), "hi")["draft_id"])
    assert planted not in msg["References"]
    assert SOURCE_REF in msg["References"]


def test_long_chains_are_bounded_and_malformed_ids_ignored():
    refs = " ".join(f"<r{i}@x>" for i in range(500)) + " junk <unclosed"
    client, _ = _setup(references=refs)
    _, msg = _sent(client, client.draft_reply(_mid(client, SRC, "1"), "hi")["draft_id"])
    chain = msg["References"].split()
    assert len(chain) <= 25
    # ... then Bridge's own id for the source, then the parent
    assert (chain[-3], chain[-1]) == ("<r499@x>", "<parent@x>")


@pytest.mark.parametrize("message_id", ["", "no-brackets@x", "<two words@x>"])
def test_source_without_a_usable_message_id_restores_nothing(message_id):
    client, _ = _setup(references="", message_id=message_id)
    draft = client.draft_reply(_mid(client, SRC, "1"), "hi")
    prepared, msg = _sent(client, draft["draft_id"])
    assert prepared["reply_headers_restored"] is False
    assert msg["In-Reply-To"] is None


def test_draft_reply_warns_and_only_mentions_sending_when_available():
    client, _ = _setup()
    warning = client.draft_reply(_mid(client, SRC, "1"), "hi")["threading_note"]
    assert "separate conversation" in warning and "send_draft" in warning

    no_send = _mail().model_copy(update={"allow_smtp": False})
    client, _ = _setup(mail=no_send)
    warning = client.draft_reply(_mid(client, SRC, "1"), "hi")["threading_note"]
    assert "separate conversation" in warning and "send_draft" not in warning


def test_send_draft_tool_transmits_the_restored_headers(monkeypatch):
    import protonbound.smtp as smtp

    calls = []
    monkeypatch.setattr(smtp, "send_prepared_via_bridge", lambda **kw: calls.append(kw))
    monkeypatch.setattr("protonbound.server._password_provider", lambda _a: lambda: "pw")
    client, _ = _setup()
    _, server = _server(_mail(), client)
    draft = client.draft_reply(_mid(client, SRC, "1"), "hi")

    result = asyncio.run(server.call_tool("send_draft", {"draft_id": draft["draft_id"]}))

    assert email.message_from_bytes(calls[0]["message_bytes"])["In-Reply-To"] == "<parent@x>"
    assert "reply_headers_restored" in str(result)
    assert client._reply_headers == {}
