"""Breaks one protection at a time, in throwaway copies, and checks that the tests notice.

    uv run python tests/planted_bugs.py

Passing tests show little if they would also pass with the protection gone. Your own files are not
changed, and no Bridge is needed. It takes a few minutes.
"""

from __future__ import annotations

import os
import queue
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = Path("src/protonbound")

#: What breaks, the file, the code that prevents it, and what replaces that code.
BUGS = [
    ("any folder can be read", "scope.py",
     "    return mailbox in set(scope.sources)", "    return True"),
    ("the star limit is ignored", "scope.py",
     "    if scope.require_starred and not is_starred:", "    if False:"),
    ("the address limit is ignored", "scope.py",
     "    return bool(allowed & present)", "    return True"),
    ("the date limit is ignored", "scope.py",
     "    if not received_allowed(received, scope):", "    if False:"),
    ("mail can be moved to any folder", "scope.py",
     "    if mailbox not in mail.move_to:", "    if False:"),
    ("move-only folders can be opened", "mail.py",
     "        if mailbox in self._mail.move_to:\n            raise scope_mod.ScopeError("
     "f\"{mailbox!r} only",
     "        if False:\n            raise scope_mod.ScopeError(f\"{mailbox!r} only"),
    ("an email is not checked again before a change", "mail.py",
     "        return self._require_header(mailbox, uid)\n",
     "        return self._fetch_headers(mailbox, [uid])[0]\n"),
    ("guessed ids are accepted", "mail.py",
     "        if message_id not in self._issued_ids:", "        if False:"),
    ("tools that are not listed are offered", "config.py",
     "        return tool in self.tools\n", "        return True\n"),
    ("mail can be deleted without permission", "mail.py",
     "        if not self._mail.allow_delete:", "        if False:"),
    ("removing a folder as a label deletes the email", "mail.py",
     "        if not label.startswith(\"Labels/\"):\n            # The copy",
     "        if False:\n            # The copy"),
    ("adding a folder as a label moves the email", "mail.py",
     "        if not label.startswith(\"Labels/\"):\n            # Mail is",
     "        if False:\n            # Mail is"),
    ("the send_to limit is ignored", "mail.py",
     "        scope_mod.assert_recipients_allowed(recipients, self._mail.send_to)\n", ""),
    ("send_to matches lookalike domains", "scope.py",
     "domain.endswith(entry[2:])", "domain.endswith(entry[3:])"),
    ("mail can be sent from another address", "mail.py",
     "        scope_mod.assert_sendable_from(from_addr, self._scope, self._default_from())\n", ""),
    ("sending is offered with smtp.py deleted", "server.py",
     "mail_cfg.allow_smtp and _smtp_module_available()", "mail_cfg.allow_smtp"),
    ("another file can send", "mail.py", "import imaplib\n", "import imaplib\nimport smtplib\n"),
    ("the wrong certificate is accepted for reading", "mail.py",
     "if _normalize_fp(actual) != _normalize_fp(expected):", "if False:"),
    ("the wrong certificate is accepted for sending", "smtp.py",
     "if _normalize_fp(actual) != _normalize_fp(expected):", "if False:"),
    ("the password is sent before the certificate check", "mail.py",
     "            self._verify_pinned_cert(conn)  # fail closed BEFORE sending credentials\n"
     "            conn.login(self._account.username, password)\n",
     "            conn.login(self._account.username, password)\n"
     "            self._verify_pinned_cert(conn)\n"),
    ("an email can forge the untrusted marker", "mail.py",
     "lambda m: m.group(0).replace(\"<\", \"&lt;\").replace(\">\", \"&gt;\"), text",
     "lambda m: m.group(0), text"),
    ("line breaks reach Bridge's commands", "mail.py",
     "    if \"\\r\" in value or \"\\n\" in value:\n        raise MailError(f\"{what} may",
     "    if False:\n        raise MailError(f\"{what} may"),
    ("reading marks mail as read", "mail.py", '"(BODY.PEEK[])"', '"(BODY[])"'),
    ("deleting a draft erases other deleted mail", "mail.py",
     "            typ, _ = conn.uid(\"EXPUNGE\", uid)", "            typ = \"BAD\""),
    ("local files can come from any folder", "local_files.py",
     "not any(real.is_relative_to(root) for root in allowed)", "False"),
    ("the log names emails a call never touched", "audit.py",
     "if key in inputs}", "}"),
    ("actions continue when the log is required but fails", "audit.py",
     "            auditor.required and offered", "            False and offered"),
]

# The first only checks this list, and the second needs a mail server.
_LEFT_OUT = {"test_planted_bugs.py", "test_mail_server.py"}
# Time limits can fail just because several copies run at once.
_NOT_TIMED = "not quick and not cheap"
_SLOW = ("test_hidden_text.py", "test_draft_format.py", "test_audit.py")


def _copy(to: Path) -> None:
    """Everything git would publish, so never your own workspace files."""

    listed = subprocess.run(["git", "ls-files", "-z", "-co", "--exclude-standard"], cwd=ROOT,
                            check=True, capture_output=True).stdout.decode()
    for name in filter(None, listed.split("\0")):
        if (ROOT / name).is_file():
            (to / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, to / name)


def _run_tests(copy: Path) -> str | None:
    """The first test that fails, or None."""

    files = [f for f in sorted((copy / "tests").glob("test_*.py")) if f.name not in _LEFT_OUT]
    files.sort(key=lambda f: f.name in _SLOW)
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "-k", _NOT_TIMED,
         "--basetemp", str(copy / "tmp"), *map(str, files)],
        cwd=copy, capture_output=True, text=True, encoding="utf-8", errors="replace",
        env={**os.environ, "PYTHONPATH": str(copy / "src"), "PYTHONDONTWRITEBYTECODE": "1"})
    if done.returncode == 0:
        return None
    for line in done.stdout.splitlines():
        if line.startswith("FAILED "):
            return line.split(" - ")[0].removeprefix("FAILED ").removeprefix("tests/")
    raise RuntimeError(f"The tests did not run:\n{done.stdout[-1500:]}{done.stderr[-1500:]}")


def main() -> int:
    workers = max(1, min(8, (os.cpu_count() or 2) // 2))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        copies: queue.Queue[Path] = queue.Queue()
        for number in range(workers):
            _copy(Path(folder) / str(number))
            copies.put(Path(folder) / str(number))

        def plant(bug) -> str | None:
            copy = copies.get()
            try:
                if bug is None:
                    return _run_tests(copy)
                _, name, code, replacement = bug
                file = copy / PACKAGE / name
                before = file.read_bytes()
                try:
                    text = file.read_text("utf-8")
                    if text.count(code) != 1:
                        raise RuntimeError(f"Out of date: {bug[0]!r} no longer matches {name}")
                    file.write_text(text.replace(code, replacement), "utf-8", newline="\n")
                    return _run_tests(copy)
                finally:
                    file.write_bytes(before)
            finally:
                copies.put(copy)

        with ThreadPoolExecutor(workers) as pool:
            unbroken = pool.submit(plant, None)
            results = pool.map(plant, BUGS)
            missed = 0
            for bug, caught in zip(BUGS, results, strict=True):
                missed += caught is None
                print(f"{'caught' if caught else 'MISSED'}  {bug[0]:54} {caught or ''}", flush=True)
            if failed := unbroken.result():
                print(f"\nThese results mean nothing: {failed} fails without any planted bug.")
                return 2
    print(f"\n{len(BUGS) - missed} of {len(BUGS)} planted bugs were caught.")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main())
