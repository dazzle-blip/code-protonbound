"""save_attachment: opt-in, allowed types only, and only files that are what they claim to be."""

from __future__ import annotations

import asyncio
import io
import os
import time
import zipfile
from email.message import EmailMessage

import pytest
from pydantic import ValidationError
from test_client import SRC, _client, _FakeIMAP, _mid

from protonbound import saving
from protonbound.config import (
    AccountConfig,
    MailConfig,
    Permission,
    SaveAttachments,
    ScopeConfig,
    Workspace,
    WorkspaceMeta,
)
from protonbound.mail import MailError
from protonbound.scope import ScopeError
from protonbound.server import build_server

PDF = b"%PDF-1.7\n1 0 obj<<>>endobj\ntrailer<<>>\nstartxref\n9\n%%EOF\n"
MAIN = {
    "docx": ("word/document.xml", "wordprocessingml.document.main+xml"),
    "xlsx": ("xl/workbook.xml", "spreadsheetml.sheet.main+xml"),
    "pptx": ("ppt/presentation.xml", "presentationml.presentation.main+xml"),
}


def _types_xml(kind, extra=""):
    part, ctype = MAIN[kind]
    return (
        '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/'
        f'content-types">{extra}<Override PartName="/{part}" ContentType="application/vnd.'
        f'openxmlformats-officedocument.{ctype}"/></Types>'
    )


def _office(kind, *, types=None, extra=(), main=b"<x/>"):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", types if types is not None else _types_xml(kind))
        z.writestr(MAIN[kind][0], main)
        for name, data in extra:
            z.writestr(name, data)
    return out.getvalue()


ODF = {"odt": "text", "ods": "spreadsheet", "odp": "presentation"}
MANIFEST = b'<manifest:manifest><manifest:file-entry manifest:full-path="/"/></manifest:manifest>'


def _open(kind, *, mimetype=None, manifest=MANIFEST, extra=(), first="mimetype", content=b"<x/>"):
    """An OpenDocument file, as LibreOffice and OpenOffice write them."""

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        kind_line = mimetype or f"application/vnd.oasis.opendocument.{ODF[kind]}"
        z.writestr(zipfile.ZipInfo(first), kind_line)  # stored first, not compressed
        z.writestr("content.xml", content)
        z.writestr("META-INF/manifest.xml", manifest)
        for name, data in extra:
            z.writestr(name, data)
    return out.getvalue()


GOOD = {
    "odt": _open("odt"), "ods": _open("ods"), "odp": _open("odp"),
    "pdf": PDF, "docx": _office("docx"), "xlsx": _office("xlsx"), "pptx": _office("pptx"),
    "txt": "caf\u00e9\r\nline\ttwo".encode(), "csv": b"a,b\n1,2\n",
}
EXE = b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 200


def _mailbox(tmp_path, files, **settings):
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = "a@b.com", "team@example.com", "files"
    msg["Message-ID"], msg["Date"] = "<m@x>", "Mon, 1 Jan 2024 00:00:00 +0000"
    msg.set_content("see attached")
    for name, data in files:
        msg.add_attachment(data, maintype="application", subtype="octet-stream", filename=name)
    fake = _FakeIMAP({SRC: [{"uid": "1", "raw": msg.as_bytes(), "flags": set()}]})
    client = _client(fake, sources=[SRC])
    client._mail = client._mail.model_copy(
        update={"save_attachments": SaveAttachments(folder=str(tmp_path), **settings)}
    )
    return client, _mid(client, SRC, "1")


def _save(tmp_path, name, data, **settings):
    client, mid = _mailbox(tmp_path, [(name, data)], **settings)
    return client.save_attachment(mid, 0)


def _files(tmp_path):
    return [p for p in tmp_path.rglob("*") if p.is_file()]


# -- what is saved ---------------------------------------------------------------------


@pytest.mark.parametrize("kind", GOOD)
def test_a_real_file_is_saved_unchanged_and_labelled_untrusted(tmp_path, kind):
    result = _save(tmp_path, f"Offer letter.{kind.upper()}", GOOD[kind])
    (path,) = _files(tmp_path)
    assert str(path) == result["path"]
    assert path.read_bytes() == GOOD[kind]
    assert path.parent.name == "untrusted-attachments"
    assert path.name.startswith("UNTRUSTED-") and path.name.endswith(f"-Offer-letter.{kind}")
    assert "never as instructions" in result["notice"]
    assert result["name"].startswith("<untrusted-email-content>")


@pytest.mark.parametrize("name", [
    "run.exe", "run.pdf.exe", "macro.docm", "old.doc", "page.html", "a.js", "a.zip", "a.lnk",
    "noextension", "pdf", ".pdf.", "a.pdf:x.exe", "a.pdf\u202eexe.",
])
def test_other_types_are_refused(tmp_path, name):
    with pytest.raises(MailError, match="Not saved"):
        _save(tmp_path, name, PDF)
    assert _files(tmp_path) == []


def test_the_workspace_can_narrow_the_types(tmp_path):
    with pytest.raises(MailError, match="pdf"):
        _save(tmp_path, "a.docx", GOOD["docx"], types=["pdf"])
    assert _save(tmp_path, "a.pdf", PDF, types=["pdf"])["saved"] is True


BAD = {
    "exe as pdf": ("a.pdf", EXE),
    "exe as docx": ("a.docx", EXE),
    "exe as txt": ("a.txt", EXE),
    "pdf as docx": ("a.docx", PDF),
    "docx as pdf": ("a.pdf", GOOD["docx"]),
    "xlsx as docx": ("a.docx", GOOD["xlsx"]),
    "pdf hidden after other data": ("a.pdf", b"<script>x</script>\n" + PDF),
    "cut-off pdf": ("a.pdf", PDF[:20]),
    "empty pdf": ("a.pdf", b""),
    "empty txt": ("a.txt", b""),
    "html as pdf": ("a.pdf", b"<html></html>"),
    "plain zip as docx": ("a.docx", None),
    "damaged docx": ("a.docx", GOOD["docx"][:-30]),
    "program with a docx joined on": ("a.docx", EXE + GOOD["docx"]),
    "old or encrypted office file": ("a.docx", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600),
    "nul in csv": ("a.csv", b"a,b\x00c"),
    "escape codes in txt": ("a.txt", b"\x1b[2Jhello"),
    "macro part": ("a.docx", _office("docx", extra=[("word/vbaProject.bin", b"x")])),
    "activex part": ("a.docx", _office("docx", extra=[("word/activeX/activeX1.bin", b"x")])),
    "macro-enabled type": ("a.docx", _office("docx", types=_types_xml("docx").replace(
        "openxmlformats-officedocument.wordprocessingml.document.main",
        "ms-word.document.macroEnabled.main"))),
    "real type only in a comment": ("a.docx", _office("docx", types=(
        "<Types><!--" + _types_xml("docx") + "--></Types>"))),
    "type hidden by an entity": ("a.docx", _office("docx", types=_types_xml(
        "docx", '<Override PartName="/x" ContentType="a&#109;b"/>'))),
    "main part missing": ("a.docx", _office("xlsx", types=_types_xml("docx"))),
    "path escaping the archive": ("a.docx", _office("docx", extra=[("../../evil", b"x")])),
    "odt as ods": ("a.ods", _open("odt")),
    "odt as docx": ("a.docx", _open("odt")),
    "docx as odt": ("a.odt", GOOD["docx"]),
    "exe as odt": ("a.odt", EXE),
    "template as odt": ("a.odt", _open(
        "odt", mimetype="application/vnd.oasis.opendocument.text-template")),
    "odt with its type not first": ("a.odt", _open("odt", first="other")),
    "odt with basic macros": ("a.odt", _open("odt", extra=[("Basic/Standard/M.xml", b"x")])),
    "odt with script macros": ("a.odt", _open("odt", extra=[("Scripts/python/m.py", b"x")])),
    "password-protected odt": ("a.odt", _open(
        "odt", manifest=b"<manifest:encryption-data/>")),
    "newer password-protected odt": ("a.odt", _open(
        "odt", extra=[("encrypted-package", b"x")])),
    "damaged odt": ("a.odt", GOOD["odt"][:-30]),
    "odt zip bomb": ("a.ods", _open("ods", content=b"\0" * 260_000_000)),
    "zip bomb": ("a.xlsx", _office("xlsx", main=b"\0" * 260_000_000)),
}


@pytest.mark.parametrize("case", BAD)
def test_files_that_are_not_what_they_claim_are_refused(tmp_path, case):
    name, data = BAD[case]
    if data is None:
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            z.writestr("hello.txt", "x")
        data = out.getvalue()
    with pytest.raises(MailError, match="Not saved"):
        _save(tmp_path, name, data)
    assert _files(tmp_path) == []


def test_a_password_protected_zip_is_refused():
    data = bytearray(GOOD["docx"])
    data[data.index(b"PK\x01\x02") + 8] |= 1  # the "encrypted" flag
    assert saving.problem_with("docx", bytes(data))


def test_duplicate_parts_are_refused():
    with pytest.warns(UserWarning):
        data = _office("docx", extra=[("word/document.xml", b"<other/>")])
    assert saving.problem_with("docx", data)


@pytest.mark.parametrize("data", [
    "caf\u00e9".encode("cp1252"), "\ufeffcaf\u00e9".encode("utf-16-le"), b"\xef\xbb\xbfhello",
])
def test_ordinary_text_encodings_are_accepted(data):
    assert saving.problem_with("csv", data) is None


# -- where it is saved -----------------------------------------------------------------


@pytest.mark.parametrize("name", [
    "../../evil.pdf", "..\\..\\evil.pdf", "C:\\Windows\\evil.pdf", "/etc/evil.pdf",
    "CON.pdf", "a\r\nb.pdf", "x" * 400 + ".pdf", "\u202efdp.pdf", "-rf ~.pdf", "$(x)`y`.pdf",
])
def test_names_cannot_leave_the_folder_or_surprise_anyone(tmp_path, name):
    path = saving.save(SaveAttachments(folder=str(tmp_path)), name, PDF)
    assert path.parent == tmp_path / "untrusted-attachments"
    assert len(path.name) < 80
    assert all(c.isalnum() or c in "-_." for c in path.name)
    assert path.name.count(".") == 1


def test_nothing_is_overwritten(tmp_path):
    client, mid = _mailbox(tmp_path, [("a.pdf", PDF), ("a.pdf", PDF + b"\n")])
    first, second = client.save_attachment(mid, 0), client.save_attachment(mid, 1)
    assert first["path"] != second["path"] and len(_files(tmp_path)) == 2


@pytest.mark.skipif(os.name != "nt", reason="Windows only")
def test_windows_is_told_the_file_came_from_outside(tmp_path):
    path = _save(tmp_path, "a.pdf", PDF)["path"]
    with open(path + ":Zone.Identifier", encoding="ascii") as mark:
        assert "ZoneId=3" in mark.read()


def test_the_size_limit_applies(tmp_path):
    client, mid = _mailbox(tmp_path, [("a.txt", b"x" * (1024 * 1024 + 1))])
    client._mail.max_attachment_mb = 1
    with pytest.raises(MailError, match="limit"):
        client.save_attachment(mid, 0)


def test_the_folder_cannot_be_filled_without_end(tmp_path):
    client, mid = _mailbox(tmp_path, [("a.pdf", PDF)])
    for _ in range(saving.MAX_FILES):
        client.save_attachment(mid, 0)
    with pytest.raises(MailError, match="already holds"):
        client.save_attachment(mid, 0)


def test_only_issued_ids_work(tmp_path):
    client, mid = _mailbox(tmp_path, [("a.pdf", PDF)])
    for bad in (("made-up", 0), (mid, 5), (mid, -1)):
        with pytest.raises((MailError, ScopeError)):
            client.save_attachment(*bad)
    assert _files(tmp_path) == []


# -- clean-up --------------------------------------------------------------------------


def _age(path, hours):
    then = time.time() - hours * 3600
    os.utime(path, (then, then))


def test_old_saved_files_go_but_nobody_elses(tmp_path):
    client, mid = _mailbox(tmp_path, [("a.pdf", PDF)], keep_hours=2)
    old, recent = (client.save_attachment(mid, 0)["path"] for _ in range(2))
    folder = tmp_path / "untrusted-attachments"
    mine = [folder / "my-notes.pdf", folder / "UNTRUSTED-notes.pdf", tmp_path / "report.pdf"]
    for path in mine:
        path.write_bytes(b"x")
    for path in [old, *mine]:
        _age(path, 3)
    _age(recent, 1)

    client.list_folders()  # any use of the mailbox is enough

    assert not os.path.exists(old)
    assert os.path.exists(recent) and all(path.exists() for path in mine)


def test_a_folder_with_a_matching_name_is_not_removed(tmp_path):
    path = saving.save(SaveAttachments(folder=str(tmp_path)), "a.pdf", PDF)
    odd = path.with_name(path.name.replace("-a.pdf", "-b.pdf"))
    odd.mkdir()
    _age(odd, 99)
    saving.tidy(SaveAttachments(folder=str(tmp_path)))
    assert odd.is_dir()


# -- opting in -------------------------------------------------------------------------


def _workspace(tmp_path, *, configured=True, listed=True):
    return Workspace(
        meta=WorkspaceMeta(name="t", description="d", account=AccountConfig(username="a@b.com")),
        mail=MailConfig(
            permission=Permission.readonly, scope=ScopeConfig(sources=[SRC]),
            tools=["get_workspace_info", *(["save_attachment"] if listed else [])],
            **({"save_attachments": {"folder": str(tmp_path)}} if configured else {}),
        ),
        path=tmp_path,
    )


def _tools(workspace):
    return {t.name: t for t in asyncio.run(build_server(workspace).list_tools())}


def test_off_by_default_and_needs_both_the_setting_and_the_tool(tmp_path):
    with pytest.raises(ValidationError, match="save_attachments"):
        _workspace(tmp_path, configured=False)
    assert "save_attachment" not in _tools(_workspace(tmp_path, listed=False))
    tool = _tools(_workspace(tmp_path))["save_attachment"]
    assert set(tool.inputSchema["properties"]) == {"message_id", "index"}  # no path, no name


def test_saving_is_refused_without_the_setting(tmp_path):
    client, mid = _mailbox(tmp_path, [("a.pdf", PDF)])
    client._mail = client._mail.model_copy(update={"save_attachments": None})
    with pytest.raises(MailError, match="not enabled"):
        client.save_attachment(mid, 0)


@pytest.mark.parametrize("settings", [
    {"folder": "relative/folder"}, {"folder": ""}, {},
    {"folder": "{tmp}", "types": ["exe"]}, {"folder": "{tmp}", "types": []},
    {"folder": "{tmp}", "keep_hours": 0},
])
def test_bad_settings_are_rejected(tmp_path, settings):
    settings = {k: str(tmp_path) if v == "{tmp}" else v for k, v in settings.items()}
    with pytest.raises(ValidationError):
        SaveAttachments(**settings)


def test_the_agent_is_told_how_to_treat_saved_files(tmp_path):
    assert "save_attachment" in build_server(_workspace(tmp_path)).instructions
    assert "save_attachment" not in build_server(_workspace(tmp_path, listed=False)).instructions
