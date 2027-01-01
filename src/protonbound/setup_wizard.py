"""``--setup``: ask a few questions and write a restricted workspace file.

It writes only the recommended starting point: chosen folders, reading or drafting, and a pinned
certificate. Sending, deleting and file access are never offered, so turning one on stays a
deliberate edit. Nothing is saved until the final confirmation.
"""

from __future__ import annotations

import contextlib
import getpass
import json
import os
import shlex
import sys
import sysconfig
from pathlib import Path

import yaml

from .check import readable, run_check, time_limit
from .config import _SAFE_NAME_RE, AccountConfig, MailConfig, WorkspaceMeta
from .mail import MailError, ProtonMailClient
from .server import BRIDGE_PASSWORD_ENV, KEYRING_SERVICE, _password_provider

_READ_TOOLS = [
    "get_workspace_info", "list_folders", "digest", "get_thread", "get_message", "search_mail",
]
_DRAFT_TOOLS = ["draft_reply", "save_draft", "update_draft"]
#: Not offered as something to read: two bare parents, and folders that are targets or junk.
_NOT_OFFERED = {"Folders", "Labels", "Drafts", "Trash", "Spam"}


class _Stop(Exception):
    """The person chose not to continue."""


def _ask(prompt: str = "") -> str:
    return input(prompt)


def _ask_secret(prompt: str = "") -> str:
    return getpass.getpass(prompt)


def _interactive() -> bool:
    return sys.stdin.isatty()


def _default_folder() -> Path:
    return Path.home() / ".protonbound"


def _save_password(username: str, password: str) -> None:
    import keyring

    keyring.set_password(KEYRING_SERVICE, username, password)


def _yes(prompt: str) -> bool:
    while True:
        answer = _ask(f"{prompt} [y/n]: ").strip().lower()
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no"):
            return False


def _choices(boxes: list[str]) -> list[str]:
    """The folders to offer: the inbox, then by name, then All Mail, which is everything."""

    offered = [box for box in boxes if box not in _NOT_OFFERED]
    return sorted(offered, key=lambda box: (box == "All Mail", box != "INBOX", box))


def run_setup(target: str | None = None) -> int:
    """Create a workspace file, at ``target`` if given. Returns a process exit code."""

    if not _interactive():
        print("protonbound: --setup asks questions, so run it in a terminal window.",
              file=sys.stderr)
        return 2
    with contextlib.suppress(Exception):
        sys.stdout.reconfigure(errors="replace")
    chosen = Path(target).expanduser().resolve() if target else None
    if chosen and chosen.exists():
        print(f"protonbound: {chosen} already exists and will not be replaced.", file=sys.stderr)
        return 2
    try:
        file, content, username, password = _questions(chosen)
    except _Stop as exc:
        print(f"\n{exc} Nothing was saved.")
        return 1
    except (EOFError, KeyboardInterrupt):
        print("\nSetup stopped. Nothing was saved.")
        return 1
    return _save(file, content, username, password)


def _questions(chosen: Path | None) -> tuple[Path, str, str, str]:
    print("ProtonBound setup. Access is denied by default: the agent gets only what you choose\n"
          "here. It will not be able to send or delete. Press Ctrl+C to stop.\n")

    port, fingerprint = _find_bridge()
    print("\nBridge's certificate fingerprint is:\n"
          f"  {fingerprint}\n"
          "ProtonBound will record it and refuse anything else that answers in Bridge's place.\n"
          "This trusts the program answering now, so continue only if Bridge is running.")
    if not _yes("Trust this certificate?"):
        raise _Stop("The certificate was not trusted.")

    account, password, boxes = _sign_in(port, fingerprint)
    sources = _pick_folders(_choices(boxes))
    tools, permission = list(_READ_TOOLS), "readonly"
    print("\nWhat may the agent do?\n  1. Read only (default)\n  2. Read, and save drafts for you")
    while (access := _ask("Choose 1 or 2: ").strip()) not in ("", "1", "2"):
        pass
    mail: dict = {"permission": permission, "scope": {"sources": sources}}
    if access == "2":
        mail["permission"] = "read-write"
        mail["write_targets"] = {"drafts": "Drafts", "trash": "Trash"}
        tools += _DRAFT_TOOLS
    mail["tools"] = tools

    name, file = _pick_name(chosen)
    shown = ", ".join(readable(source) for source in sources)
    description = _ask("What is this mail about? This tells the agent when to use it "
                       f"[Mail in {shown}]: ").strip() or f"Mail in {shown}"
    data = {"name": name, "description": description, "account": account, "mail": mail}
    WorkspaceMeta(**{k: v for k, v in data.items() if k != "mail"})
    MailConfig(**mail)

    print(f"\nReady to save:\n  File:    {file}\n  Folders: {shown}\n"
          f"  Access:  {'read and save drafts' if access == '2' else 'read only'}\n"
          "  Sending: disabled")
    if not _yes("Save this?"):
        raise _Stop("Setup was not confirmed.")
    header = ("# Written by `protonbound --setup`. Anything not listed here is denied.\n"
              "# Restart your AI application after changing this file.\n")
    body = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=1000)
    return file, header + body, account["username"], password


def _find_bridge() -> tuple[int, str]:
    port = 1143
    while True:
        try:
            with time_limit():
                client = _client({"username": "-", "imap_port": port}, "")
                return port, client.bridge_cert_fingerprint()
        except Exception as exc:  # noqa: BLE001 - whatever failed, the answer is the same
            print(f"Proton Mail Bridge did not answer on port {port} ({exc}).\n"
                  "Check that it is running and signed in. Its mailbox details show the IMAP port.")
        while not (answer := _ask(f"IMAP port [{port}]: ").strip() or str(port)).isdecimal() or not (
            0 < int(answer) < 65536
        ):
            pass
        port = int(answer)


def _client(account: dict, password: str) -> ProtonMailClient:
    return ProtonMailClient(
        AccountConfig(**account),
        MailConfig(permission="readonly", scope={"sources": ["INBOX"]}),
        lambda: password,
    )


def _sign_in(port: int, fingerprint: str) -> tuple[dict, str, list[str]]:
    """Returns the account settings, a password to save ("" if already saved) and the folders."""

    print("\nUse the username and password shown in Bridge, not your Proton password.")
    while True:
        while not (username := _ask("Bridge username: ").strip()):
            pass
        account = {"username": username, "bridge_cert_sha256": fingerprint}
        if port != 1143:
            account["imap_port"] = port
        saved = _password_provider(AccountConfig(**account))()
        entered = _ask_secret("Bridge password (not shown" +
                              ("; Enter to use the saved one" if saved else "") + "): ").strip()
        if not (entered or saved):
            continue
        client = _client(account, entered or saved)
        try:
            with time_limit():
                return account, entered, client._all_mailboxes()
        except MailError as exc:
            print(f"{exc}\nCheck both in Bridge and try again.")
        finally:
            client.close()


def _pick_folders(choices: list[str]) -> list[str]:
    print("\nFolders and labels the agent could read. Folders inside a chosen folder are not\n"
          "included, and everything it reads goes to your AI provider.")
    for number, box in enumerate(choices, 1):
        note = "  (gives the agent everything)" if box == "All Mail" else ""
        print(f"  {number}. {readable(box)}{note}")
    while True:
        answer = _ask("Numbers to allow, separated by commas: ").replace(",", " ").split()
        if answer and all(a.isdecimal() and 1 <= int(a) <= len(choices) for a in answer):
            return [choices[n - 1] for n in sorted({int(a) for a in answer})]
        print(f"Enter one or more numbers from 1 to {len(choices)}.")


def _pick_name(chosen: Path | None) -> tuple[str, Path]:
    while True:
        default = chosen.stem if chosen and _SAFE_NAME_RE.fullmatch(chosen.stem) else "my-mail"
        name = _ask(f"Short name for this workspace [{default}]: ").strip() or default
        if not _SAFE_NAME_RE.fullmatch(name):
            print("Use letters, digits, '-' or '_', starting with a letter or digit.")
            continue
        file = chosen or _default_folder() / f"{name}.yaml"
        if not file.exists():
            return name, file
        print(f"{file} already exists. Choose another name.")


def _save(file: Path, content: str, username: str, password: str) -> int:
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        with file.open("x", encoding="utf-8") as out:  # never replaces a file
            out.write(content)
    except OSError as exc:
        print(f"Could not write {file}: {exc}\nNothing was saved.")
        return 1
    print(f"\nSaved {file}")
    if password:
        try:
            _save_password(username, password)
            print("Saved the password in this computer's password store.")
        except Exception as exc:  # noqa: BLE001 - no backend, locked, refused...
            print(f"The password store is unavailable ({type(exc).__name__}), so the password was "
                  f"not saved.\nSet the {BRIDGE_PASSWORD_ENV} environment variable instead.")
    print("\nChecking the saved setup:")
    result = run_check(file)
    _print_connection(file)
    return result


def _command() -> list[str]:
    """The full path that starts this installation from any folder."""

    suffix = ".exe" if os.name == "nt" else ""
    script = Path(sysconfig.get_path("scripts")) / f"protonbound{suffix}"
    return [script.as_posix()] if script.exists() else [
        Path(sys.executable).as_posix(), "-m", "protonbound"
    ]


def _print_connection(file: Path) -> None:
    command, *rest = _command()
    args = [*rest, "--workspace", file.as_posix()]
    name = file.stem if _SAFE_NAME_RE.fullmatch(file.stem) else "my-mail"
    entry = {"mcpServers": {name: {"command": command, "args": args}}}
    words = [command, *args]
    line = " ".join(f'"{w}"' if " " in w else w for w in words) if os.name == "nt" else (
        shlex.join(words))
    print("\nTo connect Claude Desktop, Cursor or a similar application, add this to its MCP\n"
          f"settings and restart it:\n\n{json.dumps(entry, indent=2, ensure_ascii=False)}\n\n"
          f"For Claude Code, run:\n\nclaude mcp add --scope user --transport stdio {name} -- {line}\n")
