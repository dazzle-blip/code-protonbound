"""draft_format: plain text by default, or a formatted version built only by our own code."""

from __future__ import annotations

import email
import time
from email import policy

import pytest
from bs4 import BeautifulSoup
from pydantic import ValidationError
from test_client import SRC, _client, _FakeIMAP, _mid, _msg

from protonbound.compose import as_html
from protonbound.config import MailConfig
from protonbound.mail import _extract_text


def _setup(body="original", signature=None, **settings):
    fake = _FakeIMAP({
        SRC: [{"uid": "1", "raw": _msg("<s@x>", body=body), "flags": set()}],
        "Drafts": [], "Trash": [],
    })
    client = _client(fake, sources=[SRC], signature=signature)
    client._mail = MailConfig(**{**client._mail.model_dump(exclude_unset=True), **settings})
    return client, fake


def _draft(fake):
    return email.message_from_bytes(fake._mb["Drafts"][-1]["raw"], policy=policy.default)


def _types(msg):
    return [p.get_content_type() for p in msg.walk()]


def _soup(text):
    return BeautifulSoup(as_html(text), "html.parser")


# -- the setting -----------------------------------------------------------------------


def test_drafts_are_plain_unless_the_workspace_says_otherwise():
    client, fake = _setup()
    draft = client.save_draft("a@b.com", "s", "hello")
    assert _types(_draft(fake)) == ["text/plain"]
    client.update_draft(draft["draft_id"], body="again")
    assert _types(_draft(fake)) == ["text/plain"]
    client.draft_reply(_mid(client, SRC, "1"), "hi")
    assert _types(_draft(fake)) == ["text/plain"]


def test_unknown_format_is_rejected():
    with pytest.raises(ValidationError):
        _setup(draft_format="markdown")


def test_every_way_of_writing_a_body_honours_formatted():
    client, fake = _setup(draft_format="formatted")
    draft = client.save_draft("a@b.com", "s", "one")
    # Only the formatted version: Bridge would throw a plain copy away.
    assert _types(_draft(fake)) == ["text/html"]
    client.update_draft(draft["draft_id"], body="two")
    assert _types(_draft(fake)) == ["text/html"] and "two" in _extract_text(_draft(fake))
    client.draft_reply(_mid(client, SRC, "1"), "hi")
    assert _types(_draft(fake)) == ["text/html"]


def test_an_untouched_body_keeps_its_format_whatever_the_setting():
    client, fake = _setup(draft_format="formatted")
    draft = client.save_draft("a@b.com", "s", "hello")
    client._mail.draft_format = "plain"
    draft = client.update_draft(draft["draft_id"], subject="s2")
    assert _types(_draft(fake)) == ["text/html"]
    client.update_draft(draft["draft_id"], body="new")
    assert _types(_draft(fake)) == ["text/plain"]


def test_formatted_reply_has_signature_and_quoted_original():
    client, fake = _setup("line one\r\nline two", "Regards,\nMe", draft_format="formatted")
    client.draft_reply(_mid(client, SRC, "1"), "my answer")
    soup = BeautifulSoup(_draft(fake).get_content(), "html.parser")
    assert soup.blockquote.get_text("|") == "line one|line two"
    outside = soup.get_text("|").replace(soup.blockquote.get_text("|"), "")
    assert "my answer" in outside and "Regards,|Me" in outside


def test_formatted_draft_can_carry_attachments():
    client, fake = _setup(draft_format="formatted", allow_local_attachments=True)
    from test_client import _msg_with_attachment
    fake._mb[SRC].append({"uid": "2", "raw": _msg_with_attachment("<f@x>"), "flags": set()})
    spec = [{"from_message": _mid(client, SRC, "2"), "index": 0}]
    draft = client.save_draft("a@b.com", "s", "see file", attachments=spec)
    client.update_draft(draft["draft_id"], body="see this file")
    assert _types(_draft(fake)) == ["multipart/mixed", "text/html", "application/pdf"]


# -- the formatted version -------------------------------------------------------------


def test_paragraphs_and_line_breaks():
    soup = _soup("one\ntwo\n\n\nthree\r\nfour")
    assert [p.get_text("|") for p in soup.find_all("p")] == ["one|two", "three|four"]


def test_quotes_become_nested_blocks():
    soup = _soup("top\n> a\n> > b\n>> c\n> d\nend")
    outer = soup.find("blockquote")
    inner = outer.find("blockquote")
    assert inner.get_text("|") == "b|c"
    assert outer.get_text("|") == "a|b|c|d"
    assert ">" not in soup.get_text()
    assert soup.get_text("|") == "top|a|b|c|d|end"


@pytest.mark.parametrize("line", ["    indented", "a  b   c", "\tx"])
def test_spacing_survives(line):
    shown = _soup(line).get_text().replace("\xa0", " ")
    assert shown == line.replace("\t", "    ")
    assert "  " not in as_html(line)  # plain runs of spaces would collapse on display


@pytest.mark.parametrize("text", [
    "<b>x</b>", "<script>alert(1)</script>", "<img src=http://t.example/p.gif>",
    "> <div style='display:none'>hidden</div>", "&lt;b&gt; & &amp;", '"><svg onload=x>',
])
def test_markup_in_the_text_is_only_ever_shown(text):
    soup = _soup(text)
    assert {t.name for t in soup.find_all(True)} <= {"html", "body", "p", "br", "blockquote", "a"}
    assert soup.get_text() == text.removeprefix("> ")


@pytest.mark.parametrize(("text", "href"), [
    ("see https://example.com/a?b=1&c=2.", "https://example.com/a?b=1&c=2"),
    ("(http://example.com/x)", "http://example.com/x"),
    ("https://en.example.org/Foo_(bar)", "https://en.example.org/Foo_(bar)"),
    ('https://e.example/"onmouseover="x', "https://e.example/"),
])
def test_links_are_clickable_and_go_exactly_where_they_say(text, href):
    soup = _soup(text)
    (link,) = soup.find_all("a")
    assert link["href"] == link.get_text() == href
    assert set(link.attrs) == {"href"}
    assert soup.get_text() == text


@pytest.mark.parametrize("text", ["javascript:alert(1)", "data:text/html,x", "www.example.com"])
def test_only_web_addresses_are_linked(text):
    assert _soup(text).find("a") is None


def test_the_agent_reads_back_what_was_written():
    text = "Hi,\n\nFirst para.\n\nOn Monday, a@b.com wrote:\n> quoted"
    client, fake = _setup(draft_format="formatted")
    client.save_draft("a@b.com", "s", text)
    assert [x.strip() for x in _extract_text(_draft(fake)).split("\n") if x.strip()] == [
        "Hi,", "First para.", "On Monday, a@b.com wrote:", "> quoted",
    ]


@pytest.mark.parametrize("text", [
    ">" * 100_000, "\n".join(">" * (i % 50) + "x" for i in range(20_000)),
    "https://a.example/" + "(" * 100_000, " " * 200_000, "https://x.example/ " * 20_000,
], ids=["deep", "zigzag", "brackets", "spaces", "links"])
def test_hostile_quotes_stay_cheap(text):
    start = time.perf_counter()
    html = as_html(text)
    assert time.perf_counter() - start < 2
    assert len(html) < 40 * len(text) + 1000
