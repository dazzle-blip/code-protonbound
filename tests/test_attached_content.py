"""The agent reads the message itself, never an attachment shown in its place."""

from __future__ import annotations

import email
from email.message import EmailMessage

import pytest
from test_client import SRC, _client, _FakeIMAP, _mid

from protonbound.mail import _attachment_meta, _extract_text


def _plain(body="the real message"):
    msg = EmailMessage()
    msg["From"], msg["To"] = "a@b.com", "team@example.com"
    msg["Subject"], msg["Message-ID"] = "hello", "<m@x>"
    msg["Date"] = "Mon, 1 Jan 2024 00:00:00 +0000"
    msg.set_content(body)
    return msg


def _inner(body="forwarded plain"):
    msg = EmailMessage()
    msg["From"], msg["Subject"] = "old@b.com", "old news"
    msg.set_content(body)
    msg.add_alternative("<p>forwarded <b>html</b></p>", subtype="html")
    return msg


def _parsed(msg):
    return email.message_from_bytes(msg if isinstance(msg, bytes) else msg.as_bytes())


def _mime(subtype, *parts):
    """A multipart message from (content type, extra headers, body) or ready-made parts."""

    head = b"From: a@b.com\r\nTo: team@example.com\r\nSubject: s\r\nMIME-Version: 1.0\r\n"
    return head + _multi(subtype, "B0", *parts)


def _multi(subtype, boundary, *parts):
    out = f'Content-Type: multipart/{subtype}; boundary="{boundary}"\r\n\r\n'.encode()
    for part in parts:
        if not isinstance(part, bytes):
            ctype, extra, body = part
            part = f"Content-Type: {ctype}\r\n{extra}\r\n{body}".encode()
        out += f"--{boundary}\r\n".encode() + part + b"\r\n"
    return out + f"--{boundary}--\r\n".encode()


@pytest.mark.parametrize("name", ["fwd.eml", None])
def test_an_attached_email_does_not_replace_the_message(name):
    msg = _plain()
    msg.add_attachment(_inner(), **({"filename": name} if name else {}))
    msg = _parsed(msg)
    assert _extract_text(msg).strip() == "the real message"
    (listed,) = _attachment_meta(msg)
    assert listed["type"] == "message/rfc822" and listed["size"] > 50


def test_an_attached_email_without_any_label_is_still_an_attachment():
    inner = b"Content-Type: message/rfc822\r\n\r\n" + _inner().as_bytes()
    msg = _parsed(_mime("mixed", ("text/plain", "", "the real message"), inner))
    assert _extract_text(msg).strip() == "the real message"
    assert len(_attachment_meta(msg)) == 1


def test_an_attached_email_is_not_read_when_the_message_is_empty():
    msg = _plain("")
    msg.add_attachment(_inner())
    assert _extract_text(_parsed(msg)).strip() == ""


@pytest.mark.parametrize("subtype", ["html", "plain"])
def test_an_unnamed_file_is_listed_not_read(subtype):
    msg = _plain()
    msg.add_attachment(b"<p>file text</p>", maintype="text", subtype=subtype)
    msg = _parsed(msg)
    assert _extract_text(msg).strip() == "the real message"
    assert [a["index"] for a in _attachment_meta(msg)] == [0]


def test_files_inside_an_attached_email_are_not_listed_separately():
    inner = _inner()
    inner.add_attachment(b"x", maintype="application", subtype="pdf", filename="in.pdf")
    msg = _plain()
    msg.add_attachment(inner)
    msg.add_attachment(b"y", maintype="application", subtype="pdf", filename="out.pdf")
    listed = _attachment_meta(_parsed(msg))
    assert [a["type"] for a in listed] == ["message/rfc822", "application/pdf"]


def test_every_section_of_the_message_is_read():
    msg = _parsed(_mime(
        "mixed",
        ("text/plain", "", "first section"),
        ("text/html", "", "<p>second section</p>"),
        ("text/plain", "", "list footer"),
    ))
    assert _extract_text(msg).split("\n\n") == ["first section", "second section", "list footer"]


def test_formatted_version_is_still_preferred_over_its_plain_alternative():
    alternative = _multi(
        "alternative", "B1",
        ("text/plain", "", "plain copy"),
        _multi("related", "B2", ("text/html", "", "<p>a <b>formatted</b> copy</p>")),
    )
    msg = _parsed(_mime("mixed", alternative, ("text/plain", "", "footer")))
    text = _extract_text(msg)
    assert "a **formatted** copy" in text and "footer" in text and "plain copy" not in text


def test_plain_is_used_when_alternatives_have_no_html():
    msg = _parsed(_mime(
        "alternative", ("text/plain", "", "come along"), ("text/calendar", "", "BEGIN:VCALENDAR")
    ))
    assert _extract_text(msg).strip() == "come along"


def test_an_email_that_is_only_a_file_is_listed_not_read():
    msg = _parsed(
        b"Subject: s\r\nContent-Type: text/plain\r\n"
        b'Content-Disposition: attachment; filename="only.txt"\r\n\r\nfile text'
    )
    assert _extract_text(msg) == ""
    assert len(_attachment_meta(msg)) == 1


def test_a_message_body_that_merely_has_a_name_is_still_read():
    msg = _parsed(b'Subject: s\r\nContent-Type: text/plain; name="body.txt"\r\n\r\nhello')
    assert _extract_text(msg) == "hello"
    assert _attachment_meta(msg) == []


def test_deep_nesting_does_not_crash():
    raw = b"Content-Type: text/plain\r\n\r\ndeep"
    for i in range(80):
        raw = _multi("mixed", f"N{i}x", raw)
    assert _extract_text(_parsed(b"Subject: s\r\n" + raw)).strip() == "deep"


# -- forwarding ------------------------------------------------------------------------


def _mailbox(raw):
    fake = _FakeIMAP({
        SRC: [{"uid": "1", "raw": raw, "flags": set()}], "Drafts": [], "Trash": [],
    })
    return _client(fake, sources=[SRC]), fake


def test_an_attached_email_is_forwarded_whole():
    msg = _plain()
    msg.add_attachment(_inner("h\u00e9llo"), filename="caf\u00e9.eml")
    client, fake = _mailbox(msg.as_bytes())
    spec = [{"from_message": _mid(client, SRC, "1"), "index": 0}]
    draft = client.save_draft("c@d.com", "fwd", "see attached", attachments=spec)
    client.update_draft(draft["draft_id"], body="see this")

    saved = _parsed(fake._mb["Drafts"][-1]["raw"])
    assert _extract_text(saved).strip() == "see this"
    (part,) = [p for p in saved.get_payload() if p.get_content_type() == "message/rfc822"]
    forwarded = part.get_payload(0)
    assert forwarded["Subject"] == "old news"
    assert "forwarded **html**" in _extract_text(forwarded)
    plain = forwarded.get_payload(0).get_payload(decode=True).decode()
    assert plain.strip() == "h\u00e9llo"


def test_the_listed_index_picks_the_same_file():
    msg = _plain()
    msg.add_attachment(b"<p>unnamed</p>", maintype="text", subtype="html")
    msg.add_attachment(b"PDF", maintype="application", subtype="pdf", filename="a.pdf")
    client, fake = _mailbox(msg.as_bytes())
    mid = _mid(client, SRC, "1")
    listed = client.get_message(mid)["attachments"]
    index = next(a["index"] for a in listed if "a.pdf" in a["name"])
    client.save_draft("c@d.com", "s", "b", attachments=[{"from_message": mid, "index": index}])
    assert _parsed(fake._mb["Drafts"][-1]["raw"]).get_payload(1).get_payload(decode=True) == b"PDF"
