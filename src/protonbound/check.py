"""``--check``: test a workspace against the real Bridge and name what needs fixing.

Output is for the person at the terminal; none of this is offered to the agent. The password is
never printed, and is sent only once the certificate checks that the server itself makes pass.
"""

from __future__ import annotations

import base64
import contextlib
import difflib
import re
import socket
import sys
from collections.abc import Iterator
from pathlib import Path

from .audit import Auditor
from .config import Workspace, is_this_computer, load_workspace
from .mail import MailError, ProtonMailClient
from .server import _password_provider, _smtp_module_available

_TIMEOUT_SECONDS = 15


def readable(name: str) -> str:
    """A mailbox name as Proton shows it. IMAP encodes accents, and ``&`` itself, as ``&...-``."""

    def decode(match: re.Match) -> str:
        code = match.group(1)
        if not code:
            return "&"
        raw = base64.b64decode(code.replace(",", "/") + "=" * (-len(code) % 4))
        return raw.decode("utf-16-be")

    try:
        return re.sub(r"&([^-]*)-", decode, name)
    except ValueError:  # not encoded after all
        return name


def label(name: str) -> str:
    """The name to put in a workspace file, with the readable form when that differs."""

    shown = readable(name)
    return name if shown == name else f"{name}  ({shown})"


@contextlib.contextmanager
def time_limit() -> Iterator[None]:
    """Give up on a program that accepts the connection but never answers."""

    before = socket.getdefaulttimeout()
    socket.setdefaulttimeout(_TIMEOUT_SECONDS)
    try:
        yield
    finally:
        socket.setdefaulttimeout(before)


def _port_open(host: str, port: int) -> bool:
    try:
        socket.create_connection((host, port), timeout=5).close()
    except OSError:
        return False
    return True


class _Report:
    def __init__(self) -> None:
        self.failed = False

    def ok(self, text: str) -> None:
        print(f"[ok]   {text}")

    def warn(self, text: str) -> None:
        print(f"[warn] {text}")

    def fail(self, text: str) -> None:
        self.failed = True
        print(f"[FAIL] {text}")


def run_check(path: str | Path) -> int:
    """Run every check that can still be made. Returns 0 when nothing failed."""

    with contextlib.suppress(Exception):  # a folder name must not crash a narrow console
        sys.stdout.reconfigure(errors="replace")
    report = _Report()
    try:
        workspace = load_workspace(path)
    except Exception as exc:  # noqa: BLE001 - any problem with the file is the finding
        report.fail(f"Workspace file: {exc}")
    else:
        report.ok(f"Workspace file: {workspace.path}")
        _check_tools(workspace, report)
        _check_audit(workspace, report)
        with time_limit():
            _check_bridge(workspace, report)
        _check_sending(workspace, report)
    print("\nProblems found. Fix each [FAIL] and run the check again."
          if report.failed else "\nReady to use.")
    return 1 if report.failed else 0


def _check_tools(workspace: Workspace, report: _Report) -> None:
    mail = workspace.mail
    if mail.tools:
        report.ok(f"Tools: {', '.join(mail.tools)}")
    else:
        report.warn("Tools: none listed, so the agent can do nothing. Add them under 'tools:'.")
    if not mail.allow_local_attachments:
        return
    if not mail.local_attachment_folders:
        report.warn("allow_local_attachments is on: the agent can attach any file you can open.\n"
                    "         To limit it, list folders under 'local_attachment_folders:'.")
    for folder in mail.local_attachment_folders or ():
        if Path(folder).expanduser().is_dir():
            report.ok(f"Files may be attached from: {folder}")
        else:
            report.fail(f"local_attachment_folders: {folder} does not exist.")


def _check_audit(workspace: Workspace, report: _Report) -> None:
    auditor = Auditor(workspace)
    where = " and ".join(auditor.places)
    if not auditor.enabled:
        report.ok("Audit log: off")
    elif auditor.record("(check)", "success"):
        report.ok(f"Audit log: {where}")
    else:
        report.fail(f"Audit log: could not write to every place it should go ({where}).")


def _check_bridge(workspace: Workspace, report: _Report) -> None:
    account = workspace.meta.account
    where = f"{account.imap_host}:{account.imap_port}"
    password = _password_provider(account)()
    client = ProtonMailClient(account, workspace.mail, lambda: password)
    try:
        fingerprint = client.bridge_cert_fingerprint()
    except Exception as exc:  # noqa: BLE001 - reported, whatever it was
        report.fail(f"Bridge: no answer at {where} ({exc}). Start Proton Mail Bridge, and compare "
                    "its IMAP port with 'imap_port'.")
        return
    report.ok(f"Bridge: answering at {where}")

    pin = account.bridge_cert_sha256
    if not pin:
        compare = "" if is_this_computer(account.imap_host) else (
            "\n         It came over the network, so run --show-cert on the computer running Bridge "
            "too\n         and compare the two.")
        report.fail("Certificate: not pinned, so the password was not sent. Add under 'account:'\n"
                    f'         bridge_cert_sha256: "{fingerprint}"{compare}')
        return
    if pin != fingerprint:
        report.fail("Certificate: does not match the pinned one, so the password was not sent. "
                    "Unless Bridge was reinstalled or reset, find out what is answering first.")
        return
    report.ok("Certificate: matches the pinned one")

    if not password:
        report.fail("Password: none saved for this username. Run: protonbound --set-password "
                    f'--workspace "{workspace.path}"')
        return
    try:
        boxes = client._all_mailboxes()
    except MailError as exc:
        report.fail(f"Sign-in: {exc}. Copy the username and password from Bridge. This is "
                    "not your Proton password.")
        return
    finally:
        client.close()
    report.ok("Sign-in: accepted")
    _check_folders(workspace, boxes, report)


def _check_folders(workspace: Workspace, boxes: list[str], report: _Report) -> None:
    by_lower = {form.lower(): box for box in boxes for form in (box, readable(box))}
    for source in workspace.mail.scope.sources:
        if source in boxes:
            report.ok(f"Folder: {label(source)}")
            continue
        close = difflib.get_close_matches(source.lower(), by_lower, n=1)
        hint = f" Did you mean {by_lower[close[0]]}?" if close else ""
        report.fail(f"Folder: {source} is not in Bridge.{hint}")
    targets = workspace.mail.write_targets
    for target in (targets.drafts, targets.trash):
        if target and target not in boxes:
            report.fail(f"{target}: this folder is set under 'write_targets' but is not in Bridge.")
    for folder in workspace.mail.move_to:
        if folder in boxes:
            report.ok(f"Folder: {label(folder)} (mail can be moved in, never read)")
        else:
            report.fail(f"move_to: {folder} is not in Bridge.")
    print("\nFolders and labels in Bridge, as they must be written in the file:")
    for box in boxes:
        if box not in ("Folders", "Labels"):
            print(f"  {label(box)}")
    print()


def _check_sending(workspace: Workspace, report: _Report) -> None:
    mail, account = workspace.mail, workspace.meta.account
    if not _smtp_module_available():
        report.ok("Sending code is deleted. ProtonBound cannot send.")
        return
    code = Path(__file__).with_name("smtp.py")
    if not mail.allow_smtp:
        report.ok(f"Sending is disabled. To remove the sending code as well, delete:\n"
                  f"         {code}")
        return
    who = "anyone" if mail.send_to is None else ", ".join(mail.send_to) or "nobody"
    report.warn(f"Sending is ENABLED. Permitted recipients: {who}.")
    if not _port_open(account.smtp_host, account.smtp_port):
        report.fail(f"Sending: nothing answers at {account.smtp_host}:{account.smtp_port}. "
                    "Compare Bridge's SMTP port with 'smtp_port'.")
