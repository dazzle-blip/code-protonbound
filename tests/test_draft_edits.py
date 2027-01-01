"""update_draft changes only the fields it is given; everything else survives exactly."""

from __future__ import annotations

import email
from email import policy
from email.message import EmailMessage

import pytest
from test_client import SRC, _client, _FakeIMAP, _mid, _msg_with_attachment
from test_reply_threading import _sent, _setup

from protonbound.mail import MailError, _extract_text


def _formatted_draft() -> bytes:
    """A draft as a person leaves it in Proton: formatted, with Cc, Bcc and a file."""

    msg = EmailMessage()
    msg["From"], msg["To"] = "me@proton.me", "Ann <ann@example.com>, bob@example.com"
    msg["Cc"], msg["Bcc"] = "cc@example.com", "bcc@example.com"
    msg["Subject"] = "Café plans"
    msg.set_content("plain café text")
    msg.add_alternative("<p>rich <b>café</b> text</p>", subtype="html")
    msg.add_attachment(b"%PDF-1.4", maintype="application", subtype="pdf", filename="a.pdf")
    return msg.as_bytes()


def _open(raw: bytes | None = None, signature=None):
    fake = _FakeIMAP({
        SRC: [{"uid": "1", "raw": _msg_with_attachment("<s@x>"), "flags": set()}],
        "Drafts": [{"uid": "1", "raw": raw or _formatted_draft(), "flags": set()}],
        "Trash": [],
    })
    client = _client(fake, sources=[SRC], signature=signature)
    return client, fake, _mid(client, "Drafts", "1")


def _saved(fake):
    (draft,) = fake._mb["Drafts"]
    return email.message_from_bytes(draft["raw"], policy=policy.default)


def _view(msg) -> dict:
    """Everything a person would notice about a draft."""

    return {
        **{h.lower(): str(msg[h] or "") for h in ("From", "To", "Cc", "Bcc", "Subject")},
        "plain": msg.get_body(("plain",)).get_content(),
        "html": (html := msg.get_body(("html",))) and html.get_content(),
        "files": [(p.get_filename(), p.get_content()) for p in msg.iter_attachments()],
    }


@pytest.mark.parametrize(("field", "value"), [
    ("to", "new@example.com"),
    ("cc", "new@example.com"),
    ("bcc", "new@example.com"),
    ("subject", "New subject"),
])
def test_changing_one_header_leaves_everything_else_identical(field, value):
    client, fake, draft_id = _open()
    before = _view(_saved(fake))

    result = client.update_draft(draft_id, **{field: value})

    assert _view(_saved(fake)) == {**before, field: value}
    assert result["changed"] == [field]


def test_changing_only_the_body_keeps_recipients_subject_and_files():
    client, fake, draft_id = _open()
    before = _view(_saved(fake))

    client.update_draft(draft_id, body="new text")

    after = _view(_saved(fake))
    assert after.pop("plain").strip() == "new text" and after.pop("html") is None
    assert after == {k: v for k, v in before.items() if k not in ("plain", "html")}


@pytest.mark.parametrize("attachments", ["none", "one"])
def test_changing_only_the_files_keeps_the_formatted_body(attachments):
    client, fake, draft_id = _open()
    before = _view(_saved(fake))
    spec = [{"from_message": _mid(client, SRC, "1"), "index": 0}]

    client.update_draft(draft_id, attachments=[] if attachments == "none" else spec)

    files = [] if attachments == "none" else [("invoice.pdf", b"%PDF-1.4 fake")]
    assert _view(_saved(fake)) == {**before, "files": files}


@pytest.mark.parametrize("field", ["cc", "bcc"])
def test_blank_clears_an_optional_recipient_field(field):
    client, fake, draft_id = _open()
    result = client.update_draft(draft_id, **{field: ""})
    assert _saved(fake)[field] is None
    assert result[field] == []


def test_several_fields_can_change_together():
    client, fake, draft_id = _open()
    result = client.update_draft(draft_id, cc="c2@example.com", subject="S2")
    assert (_saved(fake)["Cc"], _saved(fake)["Subject"]) == ("c2@example.com", "S2")
    assert result["changed"] == ["subject", "cc"]


def test_an_edit_that_changes_nothing_is_refused_and_keeps_the_draft():
    client, fake, draft_id = _open()
    with pytest.raises(MailError, match="at least one"):
        client.update_draft(draft_id)
    assert [d["uid"] for d in fake._mb["Drafts"]] == ["1"]


def test_signature_is_not_added_again_when_the_body_is_kept():
    client, fake, draft_id = _open(signature="Regards, Me")
    draft_id = client.update_draft(draft_id, body="hello")["draft_id"]
    client.update_draft(draft_id, subject="S2")
    assert _extract_text(_saved(fake)).count("Regards, Me") == 1


@pytest.mark.parametrize("raw", [
    "From: me@proton.me\r\nTo: a@b.com\r\nSubject: s\r\n"
    "Content-Type: text/plain; charset=iso-8859-1\r\n"
    "Content-Transfer-Encoding: quoted-printable\r\n\r\ncaf=E9",
    "From: me@proton.me\r\nTo: a@b.com\r\nSubject: s\r\n"
    "Content-Type: text/plain; charset=utf-8\r\nContent-Transfer-Encoding: 8bit\r\n\r\ncafé",
], ids=["latin-1", "raw 8-bit"])
def test_a_simple_body_keeps_its_encoding(raw):
    client, fake, draft_id = _open(raw.encode())
    client.update_draft(draft_id, subject="S2")
    assert _extract_text(email.message_from_bytes(fake._mb["Drafts"][0]["raw"])).strip() == "café"


def test_result_shows_the_whole_envelope():
    client, _, draft_id = _open()
    result = client.update_draft(draft_id, subject="S2")
    assert result["to"] == ["ann@example.com", "bob@example.com"]
    assert (result["cc"], result["bcc"]) == (["cc@example.com"], ["bcc@example.com"])
    assert "S2" in result["subject"]


@pytest.mark.parametrize("field", ["to", "cc", "bcc", "subject"])
def test_a_line_break_cannot_add_a_header(field):
    client, fake, draft_id = _open()
    for value in ("a@b.com\r\nX-Evil: 1", "=?utf-8?Q?x=0D=0AX-Evil:_1?= <a@b.com>"):
        try:
            draft_id = client.update_draft(draft_id, **{field: value})["draft_id"]
        except (MailError, ValueError):
            pass  # refusing is fine
        assert _saved(fake)["X-Evil"] is None


def test_reply_link_survives_a_series_of_single_field_edits():
    """Bridge drops the reply headers on every save, so every edit must carry them over."""

    client, _ = _setup()
    draft_id = client.draft_reply(_mid(client, SRC, "1"), "hi")["draft_id"]
    for change in ({"subject": "S2"}, {"cc": "c@example.com"}, {"body": "b"}, {"bcc": ""}):
        draft_id = client.update_draft(draft_id, **change)["draft_id"]

    prepared, msg = _sent(client, draft_id)
    assert prepared["reply_headers_restored"] is True
    assert msg["In-Reply-To"] == "<parent@x>"
    assert msg["References"].split()[-1] == "<parent@x>"
