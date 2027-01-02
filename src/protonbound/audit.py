"""The audit log: one entry for every tool call, including refused ones (see ``audit_log``).

Entries say which tool ran, on which folder and email, and what came of it. They never hold
anything a sender or the agent wrote: names are logged only if they are known in advance, and an
email appears only as a keyed hash of its Message-ID.

The agent's computer account is normally the one ProtonBound runs under, so an agent with a shell
could alter the local log. The system log takes entries from anyone but is erased only with
administrator rights. Neither stops the agent from doing anything; they are records.
"""

from __future__ import annotations

import ctypes
import hashlib
import hmac
import json
import os
import re
import secrets
import socket
import sys
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import TextContent

from .config import JOURNAL, TOOL_GATES, MailConfig, Workspace
from .saving import SaveError
from .scope import ScopeError

KEEP_DAYS = 90
#: Most emails one entry names; it counts the rest. Windows refuses an entry over 31,839 characters.
MAX_EMAILS = 200
_KEYRING_SERVICE = "protonbound-audit"
_LOCAL_NAME_RE = re.compile(r"audit-\d{4}-\d\d-\d\d-\d+\.jsonl")


def acts(tool: str) -> bool:
    """True for a tool that alters mail, sends it or writes a file, rather than only reading."""

    return TOOL_GATES.get(tool, "read") != "read"


def default_folder() -> Path:
    return Path.home() / ".protonbound" / "logs"


# -- naming an email without revealing it ----------------------------------------------


def scramble(message_id: str, key: bytes) -> str:
    """A stable stand-in for an email's Message-ID, meaningless without the key."""

    plain = message_id.strip().strip("<>").strip()
    return hmac.new(key, plain.encode("utf-8", "replace"), hashlib.sha256).hexdigest()[:32]


def load_key(create: bool = False) -> bytes | None:
    """This computer's key from its password store, or None if there is none to be had."""

    try:
        import keyring

        saved = keyring.get_password(_KEYRING_SERVICE, "key")
        if not saved and create:
            keyring.set_password(_KEYRING_SERVICE, "key", secrets.token_hex(32))
            # Read back: another server starting at the same moment may have saved its own.
            saved = keyring.get_password(_KEYRING_SERVICE, "key")
        return bytes.fromhex(saved) if saved else None
    except Exception:  # noqa: BLE001 - no password store, locked, refused...
        return None


# -- where entries go ------------------------------------------------------------------


def _write_system(text: str, ok: bool) -> None:
    """Add an entry to the operating system's own log. Raises OSError if it was not taken."""

    if sys.platform == "win32":
        _write_event_log(text, ok)
    else:
        _write_journal(text, ok)


def _write_event_log(text: str, ok: bool) -> None:
    api = ctypes.WinDLL("advapi32", use_last_error=True)
    api.RegisterEventSourceW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
    api.RegisterEventSourceW.restype = ctypes.c_void_p
    api.DeregisterEventSource.argtypes = [ctypes.c_void_p]
    api.ReportEventW.argtypes = [
        ctypes.c_void_p, ctypes.c_ushort, ctypes.c_ushort, ctypes.c_uint32, ctypes.c_void_p,
        ctypes.c_ushort, ctypes.c_uint32, ctypes.POINTER(ctypes.c_wchar_p), ctypes.c_void_p,
    ]
    source = api.RegisterEventSourceW(None, "ProtonBound")
    if not source:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        kind = 4 if ok else 2  # information or warning
        if not api.ReportEventW(
            source, kind, 0, 1, None, 1, 0, (ctypes.c_wchar_p * 1)(text), None
        ):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        api.DeregisterEventSource(source)


def _write_journal(text: str, ok: bool) -> None:
    entry = f"MESSAGE={text}\nPRIORITY={6 if ok else 4}\nSYSLOG_IDENTIFIER=protonbound\n"
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as journal:
        journal.connect(str(JOURNAL))
        journal.sendall(entry.encode("ascii"))


class _LocalLog:
    """This workspace's own files: one per day and process, so two servers never share one."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._today = ""

    def write(self, text: str) -> None:
        today = datetime.now(UTC).strftime("%Y-%m-%d")
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)  # it may have been deleted
        if today != self._today:
            self._delete_old()
            self._today = today
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND
        flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
        line = (text + "\n").encode("ascii")
        file = os.open(self.folder / f"audit-{today}-{os.getpid()}.jsonl", flags, 0o600)
        try:
            if os.write(file, line) != len(line):
                raise OSError("the entry was cut short")
        finally:
            os.close(file)

    def _delete_old(self) -> None:
        oldest = time.time() - KEEP_DAYS * 86400
        with os.scandir(self.folder) as entries:
            for entry in entries:
                if not _LOCAL_NAME_RE.fullmatch(entry.name):
                    continue
                try:
                    if (entry.is_file(follow_symlinks=False)
                            and entry.stat(follow_symlinks=False).st_mtime < oldest):
                        os.unlink(entry.path)
                except OSError:
                    pass  # in use: try again tomorrow


# -- recording -------------------------------------------------------------------------


class Auditor:
    def __init__(
        self, workspace: Workspace, message_ids: Callable[[str], list[str]] = lambda token: []
    ) -> None:
        self._name = workspace.meta.name
        self._mail: MailConfig = workspace.mail
        self._message_ids = message_ids
        self._key: bytes | None = None
        self._key_sought = False
        self._warned = False
        log = workspace.mail.audit_log
        self._sinks: list[Callable[[str, bool], None]] = []
        self.places: list[str] = []
        if log.system:
            self._sinks.append(lambda text, ok: _write_system(text, ok))
            self.places.append(
                "Windows Event Log" if sys.platform == "win32" else "system journal"
            )
        if log.local:
            folder = default_folder() if log.local is True else Path(log.local).expanduser()
            local = _LocalLog(folder / self._name)
            self._sinks.append(lambda text, ok: local.write(text))
            self.places.append(str(local.folder))
        self.enabled = bool(self._sinks)
        self.required = log.read_only_if_log_fails

    def record(self, tool: str, outcome: str, **details: Any) -> bool:
        """Write one entry everywhere it should go. False if any of those places failed."""

        entry = {
            "time": datetime.now(UTC).isoformat(timespec="seconds"),
            "workspace": self._name, "tool": tool, "outcome": outcome,
            **{name: value for name, value in details.items() if value},
        }
        text = json.dumps(entry)  # ASCII, so no character can start a new line or entry
        written = True
        for sink in self._sinks:
            try:
                sink(text, outcome in ("success", "started"))
            except Exception as exc:  # noqa: BLE001 - whatever failed, it was not recorded
                written = False
                if not self._warned:
                    print(f"protonbound: could not write to the audit log ({type(exc).__name__})",
                          file=sys.stderr)
        self._warned = not written
        return written

    def describe(
        self, tool: str, arguments: dict[str, Any], unchanged: Sequence[str] = (),
        unconfirmed: Sequence[str] = (),
    ) -> dict[str, Any]:
        """The folder and emails a call concerns, leaving out anything not already known. Emails
        that may have changed are named like those that did."""

        emails = self._emails(arguments, unchanged)
        return {
            "folder": self._folder(tool, arguments),
            "emails": emails[:MAX_EMAILS],
            "emails_left_out": len(emails[MAX_EMAILS:]),
            "unconfirmed": len(unconfirmed),
            "not_changed": len(unchanged),
        }

    def _folder(self, tool: str, arguments: dict[str, Any]) -> str | None:
        targets = self._mail.write_targets
        if tool in ("draft_reply", "draft_forward", "save_draft", "update_draft"):
            return targets.drafts
        if tool == "delete_message":
            return targets.trash
        name = {"move_message": "destination", "set_label": "label"}.get(tool)
        if name is None:
            return None
        chosen = arguments.get(name)
        allowed = isinstance(chosen, str) and chosen in (
            *self._mail.scope.sources, *self._mail.move_to)
        return chosen if allowed else "(not allowed)"

    def _emails(self, arguments: dict[str, Any], unchanged: Sequence[str]) -> list[str]:
        tokens = [arguments.get(name) for name in ("message_id", "draft_id", "thread_id")]
        tokens += _as_list(arguments.get("message_ids"))
        tokens += [a.get("from_message") for a in _as_list(arguments.get("attachments"))
                   if isinstance(a, dict)]
        found = [mid for t in tokens if isinstance(t, str) and t not in unchanged
                 for mid in self._message_ids(t)]
        if found and not self._key_sought:
            self._key, self._key_sought = load_key(create=True), True
        if not self._key:
            return []
        return [scramble(mid, self._key) for mid in dict.fromkeys(found)]


def _as_list(value: Any) -> list[Any]:
    if isinstance(value, str):  # some applications send lists as text
        try:
            value = json.loads(value)
        except ValueError:
            return []
    return value if isinstance(value, list) else []


def _listed(result: Any, key: str) -> list[str]:
    """The ids that a tool given several emails lists in its result under ``key``."""

    content = result[0] if isinstance(result, tuple) else result
    try:
        return [entry["message_id"] for entry in json.loads(content[0].text)[key]]
    except (LookupError, TypeError, ValueError, AttributeError):
        return []


def _outcome(error: BaseException | None) -> str:
    while error is not None:
        if isinstance(error, ScopeError | SaveError | PermissionError):
            return "refused"
        error = error.__cause__
    return "error"


_NOT_RECORDED = (
    "Warning from ProtonBound: this call was not recorded, because the audit log could not be "
    "written. Tell the user."
)


class AuditedServer(FastMCP):
    """Records calls where they arrive, so that those refused before reaching a tool count too."""

    auditor: Auditor | None = None

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Sequence[Any] | Any:
        auditor = self.auditor
        if auditor is None or not auditor.enabled:
            return await super().call_tool(name, arguments)
        known = name in TOOL_GATES
        offered = known and self._tool_manager.get_tool(name) is not None
        tool = name if known else "(unknown)"
        call = secrets.token_hex(4)
        # A tool ignores inputs it doesn't have, so they say nothing about what it did.
        inputs = (self._tool_manager.get_tool(name).parameters["properties"] if offered
                  else ("destination", "label"))
        given = {key: value for key, value in arguments.items() if key in inputs}
        if (
            auditor.required and offered and acts(name)
            and not auditor.record(tool, "started", call=call, **auditor.describe(tool, given))
        ):
            raise ToolError(
                "Blocked: the audit log could not be written, and this workspace is read-only "
                "until it can be (read_only_if_log_fails). Nothing was changed. Tell the user"
            )
        try:
            result = await super().call_tool(name, arguments)
        except Exception as exc:
            outcome = _outcome(exc) if offered else "refused"
            auditor.record(tool, outcome, call=call, **auditor.describe(tool, given))
            raise
        # Described afterwards, once reading a conversation has shown which emails are in it.
        unchanged, unconfirmed = (
            _listed(result, key) if "message_ids" in given else []
            for key in ("not_changed", "unconfirmed"))
        details = auditor.describe(tool, given, unchanged, unconfirmed)
        if auditor.record(tool, "success", call=call, **details):
            return result
        # Never an error here: the tool has done its work, and might be told to do it twice.
        note = TextContent(type="text", text=_NOT_RECORDED)
        if isinstance(result, tuple):
            return [*result[0], note], *result[1:]
        return [*result, note]
