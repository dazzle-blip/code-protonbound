"""Save an emailed attachment to one folder on this computer (opt-in, see ``save_attachments``).

This is the only module that writes mail content to disk. The folder and the allowed types come
from the workspace file, never from the model. Each file is checked to be what its name claims,
then written under a new name that says it is untrusted.

The check catches a file posing as another type. It is not a malware scan: a genuine PDF or Word
file can still be harmful to whatever opens it, or carry instructions aimed at an AI.
"""

from __future__ import annotations

import io
import os
import re
import secrets
import time
import zipfile
import zlib
from pathlib import Path

from .config import SAVEABLE_TYPES, SaveAttachments

FOLDER_NAME = "untrusted-attachments"
#: Most saved files kept at once, so a misled agent can't fill the disk.
MAX_FILES = 50
_MAX_UNPACKED_BYTES = 250_000_000
_MAX_TYPES_XML_BYTES = 1_000_000

_SAVED_NAME_RE = re.compile(rf"UNTRUSTED-[0-9a-f]{{8}}-[^.]+\.(?:{'|'.join(SAVEABLE_TYPES)})")

#: For each Office type, the content type its main part must declare. Macro-enabled files,
#: templates and add-ins all declare different ones.
_OFFICE_MAIN_TYPES = {
    kind: f"application/vnd.openxmlformats-officedocument.{name}.main+xml"
    for kind, name in {
        "docx": "wordprocessingml.document",
        "xlsx": "spreadsheetml.sheet",
        "pptx": "presentationml.presentation",
    }.items()
}

#: For each OpenDocument type (LibreOffice, OpenOffice), the type its first entry must state.
_OPEN_MAIN_TYPES = {
    kind: f"application/vnd.oasis.opendocument.{name}".encode()
    for kind, name in {"odt": "text", "ods": "spreadsheet", "odp": "presentation"}.items()
}


class SaveError(Exception):
    """The attachment was not saved; the message says why."""


def save(settings: SaveAttachments, name: str, data: bytes) -> Path:
    """Check an attachment and write it to the workspace's folder, returning the new path."""

    stem, dot, kind = name.rpartition(".")
    kind = kind.lower()
    if not dot or kind not in settings.types:
        raise SaveError(f"Not saved: this workspace only saves {', '.join(settings.types)} files")
    if problem := problem_with(kind, data):
        raise SaveError(f"Not saved: {problem}")

    tidy(settings)
    folder = _folder(settings)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if len(_saved_files(folder)) >= MAX_FILES:
        raise SaveError(
            f"Not saved: {folder} already holds {MAX_FILES} saved files. The user can delete "
            "some, or wait for them to expire"
        )
    path = folder / f"UNTRUSTED-{secrets.token_hex(4)}-{_clean(stem)}.{kind}"
    # O_EXCL: never follow or overwrite something already there.
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags, 0o600), "wb") as file:
        try:
            file.write(data)
        except OSError:
            file.close()
            path.unlink(missing_ok=True)
            raise
    _mark_as_downloaded(path)
    return path


def tidy(settings: SaveAttachments) -> None:
    """Delete files older than ``keep_hours``, touching only those named by :func:`save`."""

    oldest = time.time() - settings.keep_hours * 3600
    for path in _saved_files(_folder(settings)):
        try:
            if path.stat().st_mtime < oldest:
                path.unlink()
        except OSError:
            pass  # open in another program, or already gone: try again next time


def _folder(settings: SaveAttachments) -> Path:
    return Path(settings.folder) / FOLDER_NAME


def _saved_files(folder: Path) -> list[Path]:
    try:
        with os.scandir(folder) as entries:
            return [
                Path(e.path)
                for e in entries
                if _SAVED_NAME_RE.fullmatch(e.name) and e.is_file(follow_symlinks=False)
            ]
    except OSError:
        return []  # not created yet


def _clean(stem: str) -> str:
    """A recognisable but harmless version of the sender's file name."""

    base = re.split(r"[\\/]", stem)[-1]
    kept = "".join(c if c.isalnum() else "-" for c in base)
    return re.sub(r"-+", "-", kept).strip("-")[:40].strip("-") or "file"


def _mark_as_downloaded(path: Path) -> None:
    """Tell Windows the file came from the internet, so Office opens it in Protected View."""

    if os.name != "nt":
        return
    try:
        with open(f"{path}:Zone.Identifier", "w", encoding="ascii") as mark:
            mark.write("[ZoneTransfer]\nZoneId=3\n")
    except OSError:
        pass  # the drive's file system has no such marks


# -- is it what it claims to be? -------------------------------------------------------


def problem_with(kind: str, data: bytes) -> str | None:
    """Why ``data`` isn't a sound file of this kind, or None if it is."""

    if not data:
        return "the file is empty"
    if kind == "pdf":
        return _pdf_problem(data)
    if kind in _OFFICE_MAIN_TYPES or kind in _OPEN_MAIN_TYPES:
        return _document_problem(kind, data)
    return _text_problem(data)


def _pdf_problem(data: bytes) -> str | None:
    if not re.match(rb"%PDF-\d\.\d", data):
        return "the contents are not a PDF"
    if b"%%EOF" not in data:
        return "the PDF is incomplete"
    return None


def _text_problem(data: bytes) -> str | None:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        encoding = "utf-16"
    else:
        encoding = "latin-1"  # accepts any byte; control characters give binary data away
    try:
        text = data.decode(encoding)
    except UnicodeDecodeError:
        return "the contents are not text"
    if re.search(r"[\x00-\x08\x0b\x0e-\x1f\x7f]", text):
        return "the contents are not plain text"
    return None


def _document_problem(kind: str, data: bytes) -> str | None:
    """Both document families are zip archives; they differ in how they state their type."""

    wrong = f"the contents are not a usable .{kind} file (it may be damaged, password-protected"
    wrong += " or really another type)"
    if not data.startswith(b"PK\x03\x04"):
        return wrong
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            parts = archive.infolist()
            if sum(part.file_size for part in parts) > _MAX_UNPACKED_BYTES:
                return "it unpacks to far too much data"
            names = [part.filename.lower() for part in parts]
            if (
                len(set(names)) != len(names)
                or any(part.flag_bits & 1 for part in parts)  # encrypted
                or any(n.startswith("/") or "\\" in n or ".." in n.split("/") for n in names)
            ):
                return wrong
            if any(
                "vbaproject" in n or "/activex/" in n or n.startswith(("basic/", "scripts/"))
                for n in names
            ):
                return "it contains macros or active content"
            if kind in _OPEN_MAIN_TYPES:
                declared = _is_open_document(kind, archive, parts)
            else:
                declared = _is_office_document(kind, _read(archive, "[Content_Types].xml"), names)
            if not declared or archive.testzip() is not None:
                return wrong
    except (zipfile.BadZipFile, zlib.error, KeyError, ValueError, EOFError, OSError,
            NotImplementedError, RuntimeError):
        return wrong
    return None


def _read(archive: zipfile.ZipFile, name: str) -> bytes:
    with archive.open(name) as file:
        data = file.read(_MAX_TYPES_XML_BYTES + 1)
    if len(data) > _MAX_TYPES_XML_BYTES:
        raise ValueError("unreasonably large")
    return data


def _is_open_document(kind: str, archive: zipfile.ZipFile, parts: list[zipfile.ZipInfo]) -> bool:
    """OpenDocument: the very first entry is ``mimetype``, holding exactly the type."""

    first = min(parts, key=lambda part: part.header_offset)
    return (
        first.filename == "mimetype"
        and _read(archive, "mimetype") == _OPEN_MAIN_TYPES[kind]
        and "content.xml" in archive.namelist()
        # Password-protected files would be unreadable anyway. Older ones mark each part in the
        # manifest; newer ones also wrap everything in a single encrypted part.
        and b"encryption-data" not in _read(archive, "META-INF/manifest.xml")
        and "encrypted-package" not in archive.namelist()
    )


def _is_office_document(kind: str, types: bytes, names: list[str]) -> bool:
    """Microsoft Office: the table of contents says its main part is this kind of document."""

    try:
        xml = types.decode("utf-8-sig")
    except UnicodeDecodeError:
        return False
    # Office never writes comments or entities here; they could hide what is really declared.
    if "<!" in xml or "&" in xml or "macroenabled" in xml.lower():
        return False
    for tag in re.findall(r"<(?:\w+:)?Override\b[^>]*>", xml):
        found = dict(re.findall(r"""(\w+)\s*=\s*["']([^"']*)["']""", tag))
        if found.get("ContentType") == _OFFICE_MAIN_TYPES[kind]:
            return found.get("PartName", "").lstrip("/").lower() in names
    return False
