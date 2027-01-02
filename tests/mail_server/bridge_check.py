"""Checks ProtonBound against your own Proton Mail Bridge, using only two empty test folders.

    python tests/mail_server/bridge_check.py ~/.protonbound/my-mail.yaml

The workspace file supplies the connection to Bridge; its folders are ignored. This adds invented
emails to the two folders, has ProtonBound read, star, file and answer them, then moves everything
it added to Trash. It never sends, and never changes mail it didn't add.
"""

from __future__ import annotations

import argparse
import datetime as dt
import imaplib
import json
import sys
import tempfile
import time
import uuid
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mail_server.mcp_session import Refused, find, use  # noqa: E402

from protonbound.config import AccountConfig, MailConfig, load_workspace  # noqa: E402
from protonbound.mail import MailError, ProtonMailClient  # noqa: E402
from protonbound.server import _password_provider  # noqa: E402

# Fixed, so this can't be pointed at real mail by mistake.
SEEN, HIDDEN = "Folders/ProtonBound Test", "Folders/ProtonBound Test Private"
MARK = "[protonbound-test]"
TOOLS = ["list_folders", "digest", "get_message", "search_mail", "draft_reply", "update_draft",
         "set_read", "set_star", "move_message", "set_label"]


class Mailbox:
    """A direct connection, to add the invented mail and see what ProtonBound really did."""

    seen, hidden = SEEN, HIDDEN  # replaced by the folders' real names, whose capitals may differ

    def __init__(self, account: AccountConfig) -> None:
        mail = MailConfig(permission="readonly", scope={"sources": [SEEN]})
        self.client = ProtonMailClient(account, mail, _password_provider(account))
        self.imap = self.client._connect()  # checks Bridge's certificate first
        self.folders = self.client._all_mailboxes()

    def count(self, folder: str) -> int:
        typ, data = self.imap.select(f'"{folder}"', readonly=True)
        if typ != "OK":
            raise MailError(f"Could not open {folder}")
        return int(data[0])

    def added(self, folder: str, readonly: bool = True) -> dict[str, tuple[bytes, set[str]]]:
        """Only the emails this run added: {subject: (uid, flags)}."""

        self.imap.select(f'"{folder}"', readonly=readonly)
        found = {}
        for uid in self.imap.uid("SEARCH", None, "SUBJECT", f'"{self.run}"')[1][0].split():
            data = self.imap.uid("FETCH", uid, "(FLAGS BODY.PEEK[HEADER.FIELDS (SUBJECT)])")[1]
            subject = next(x[1] for x in data if isinstance(x, tuple)).decode().strip()
            meta = b"".join(x[0] if isinstance(x, tuple) else x for x in data)
            if MARK in subject and self.run in subject:
                flags = {f.decode() for f in imaplib.ParseFlags(meta)} - {"\\Recent"}
                found[subject.removeprefix("Subject: ")] = (uid, flags)
        return found

    run = ""

    def add(self, folder: str, subject: str, body: str, days_ago: int) -> None:
        when = dt.datetime.now(dt.UTC) - dt.timedelta(days=days_ago)
        raw = (f"From: ann@example.com\r\nTo: ben@example.com\r\nSubject: {subject}\r\n"
               f"Message-ID: <{uuid.uuid4().hex}@example.com>\r\n"
               f"Date: {when:%a, %d %b %Y %H:%M:%S} +0000\r\n\r\n{body}\r\n").encode()
        typ, data = self.imap.append(f'"{folder}"', "", imaplib.Time2Internaldate(when), raw)
        if typ != "OK":
            raise MailError(f"Could not add a test email: {data}")

    def tidy(self) -> int:
        left = 0
        for folder in (self.seen, self.hidden, "Drafts"):
            for uid, _ in self.added(folder, readonly=False).values():
                left += self.imap.uid("MOVE", uid, '"Trash"')[0] != "OK"
        return left


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("workspace", type=Path, help="a workspace file that connects to Bridge")
    parser.add_argument("--yes", action="store_true", help="start without asking")
    options = parser.parse_args(argv)
    account = load_workspace(options.workspace.expanduser()).meta.account

    box = Mailbox(account)
    try:
        for folder in (SEEN, HIDDEN):
            name = folder.removeprefix("Folders/")
            matches = [f for f in box.folders if f.casefold() == folder.casefold()]
            if len(matches) != 1:
                print(f"Folder missing: create an empty folder called {name!r} in Proton Mail. If you "
                      "have, give Bridge a minute to show it.")
                return 2
            if box.count(matches[0]):
                print(f"{name!r} is not empty, so nothing was done. Empty it, or move the mail out.")
                return 2
            if folder == SEEN:
                box.seen = matches[0]
            else:
                box.hidden = matches[0]
        print(f"This adds 3 invented emails to {box.seen!r} and {box.hidden!r},\nand one draft. It sends "
              "nothing, and moves what it added to Trash afterwards.")
        if not options.yes and input("Start? [y/n]: ").strip().lower() not in ("y", "yes"):
            return 2
        box.run = uuid.uuid4().hex[:8]
        try:
            return _check(box, account)
        finally:
            if left := box.tidy():
                print(f"{left} test emails could not be moved to Trash. Their subjects contain {MARK}.")
    finally:
        box.client.close()


def _check(box: Mailbox, account: AccountConfig) -> int:
    new, old, private = (f"{MARK} {name} {box.run}" for name in ("new", "old", "private"))
    secret = f"secret{uuid.uuid4().hex}"
    box.add(box.seen, new, "Can you send the quote by Friday?", 1)
    box.add(box.seen, old, "An older email.", 400)
    box.add(box.hidden, private, secret, 1)
    deadline = time.monotonic() + 30
    while len(box.added(box.seen)) < 2 or len(box.added(box.hidden)) < 1:
        if time.monotonic() > deadline:
            print("FAILED  Bridge did not show the test emails within 30 seconds")
            return 1
        time.sleep(0.5)

    failures = 0

    def report(name: str, passed: bool) -> None:
        nonlocal failures
        failures += not passed
        print(f"{'ok     ' if passed else 'FAILED '} {name}", flush=True)

    async def refused(call, tool, **arguments) -> bool:
        try:
            await call(tool, **arguments)
        except Refused:
            return True
        return False

    async def steps(call):
        report("only the test folder is listed", await call("list_folders") == [box.seen])
        ids = await find(call)
        report("only its emails are found", sorted(ids) == sorted([new, old]))
        seen = [await call("digest", unread_only=False),
                await call("search_mail", query=secret, include_body=True)]
        seen += [await call("get_message", message_id=i) for i in ids.values()]
        report("nothing from the private folder appears",
               secret not in json.dumps(seen) and private not in json.dumps(seen))
        report("the private folder can't be asked for", await refused(call, "digest", source=box.hidden))
        report("reading leaves mail unread",
               all("\\Seen" not in flags for _, flags in box.added(box.seen).values()))
        if new not in ids:
            return
        await call("set_star", message_ids=[ids[new]])
        await call("set_read", message_ids=[ids[new]])
        report("starring and marking as read work", box.added(box.seen)[new][1] >= {"\\Flagged", "\\Seen"})
        report("mail can't be moved to the private folder",
               await refused(call, "move_message", message_ids=[ids[new]], destination=box.hidden))
        report("a folder can't be removed as if it were a label",
               await refused(call, "set_label", message_ids=[ids[new]], label=box.seen, applied=False)
               and new in box.added(box.seen))
        draft = await call("draft_reply", message_id=ids[new], body="Yes, by Friday.")
        await call("update_draft", draft_id=draft["draft_id"], body="Yes, by Thursday.")
        report("one edited reply is in Drafts", len(box.added("Drafts")) == 1)
        report("there is no way to send it",
               await refused(call, "send_draft", draft_id=draft["draft_id"]))

    async def recent(call):
        report("the date limit hides the older email", list(await find(call)) == [new])

    async def starred(call):
        report("the star limit shows only the starred email", list(await find(call)) == [new])

    with tempfile.TemporaryDirectory() as folder:
        for limit, run in (({}, steps), ({"max_age_days": 30}, recent),
                           ({"require_starred": True}, starred)):
            path = Path(folder) / "test.yaml"
            path.write_text(yaml.safe_dump({
                "name": "protonbound-test", "description": "Invented mail",
                "account": account.model_dump(exclude_unset=True),
                "mail": {"permission": "read-write", "tools": TOOLS,
                         "audit_log": {"system": False, "local": False},
                         "scope": {"sources": [box.seen], **limit},
                         "write_targets": {"drafts": "Drafts", "trash": "Trash"}},
            }), "utf-8")
            use(path, run)
    print("\nEverything passed." if not failures else f"\n{failures} failed.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
