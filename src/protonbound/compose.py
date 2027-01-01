"""Turn a plain-text body into the formatted (HTML) version of a draft.

The text may quote mail written by anyone, so every character of it is escaped: the only markup
that can come out is the handful of tags written here. Nothing in the text is interpreted as
HTML or Markdown.
"""

from __future__ import annotations

import html
import re

#: Quote levels shown as nested blocks; any deeper ``>`` stays as text.
_MAX_QUOTE_DEPTH = 10

_QUOTE_RE = re.compile(rf"(?:> ?){{1,{_MAX_QUOTE_DEPTH}}}")
_URL_RE = re.compile(r"https?://[^\s<>\"'`]{1,2000}", re.IGNORECASE)
_BLOCKQUOTE = (
    '<blockquote type="cite" style="margin:0 0 0 .8ex;'
    'border-left:1px solid #ccc;padding-left:1ex">'
)


def as_html(text: str) -> str:
    """Render text as HTML: paragraphs, line breaks, nested quotes, and clickable links."""

    out = ["<html><body>"]
    depth = 0
    paragraph: list[str] = []

    def end_paragraph() -> None:
        if paragraph:
            out.append("<p>" + "<br>".join(paragraph) + "</p>")
            paragraph.clear()

    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        prefix = _QUOTE_RE.match(line)
        line_depth = prefix.group().count(">") if prefix else 0
        if line_depth != depth:
            end_paragraph()
            out.append(_BLOCKQUOTE * (line_depth - depth) or "</blockquote>" * (depth - line_depth))
            depth = line_depth
        content = line[prefix.end() :] if prefix else line
        if content.strip():
            paragraph.append(_line(content))
        else:
            end_paragraph()
    end_paragraph()
    out.append("</blockquote>" * depth + "</body></html>")
    return "".join(out)


def _line(text: str) -> str:
    out = []
    end = 0
    for match in _URL_RE.finditer(text):
        url = _trim_url(match.group())
        out.append(_escape(text[end : match.start()]))
        # The address shown is always the address opened.
        out.append(f'<a href="{html.escape(url)}">{html.escape(url)}</a>')
        end = match.start() + len(url)
    out.append(_escape(text[end:]))
    return "".join(out)


def _trim_url(url: str) -> str:
    """Leave out punctuation that belongs to the sentence rather than the address."""

    unmatched = url.count(")") - url.count("(")
    end = len(url)
    while url[end - 1] in ".,;:!?)":
        if url[end - 1] == ")":
            if unmatched <= 0:
                break
            unmatched -= 1
        end -= 1
    return url[:end]


def _escape(text: str) -> str:
    """Escape text, keeping indents and runs of spaces that HTML would otherwise collapse."""

    spaced = re.sub(r"^ | (?= )", "\u00a0", text.replace("\t", "    "))
    return html.escape(spaced)
