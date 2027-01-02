"""ProtonBound run as an AI application runs it, against a real mail server that we didn't write.

Every other test uses a stand-in for Bridge that behaves the way we believe a mail server does.
Here the program is started for real and its tools are called over MCP, with invented mail in
pymap (https://github.com/icgood/pymap). pymap isn't Bridge: see docs/development.md.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import imaplib
import importlib.util
import json
import os
import re
import socket
import ssl
import subprocess
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from mail_server import bridge_check
from mail_server.mcp_session import Refused, find, use

if not importlib.util.find_spec("pymap"):
    if os.environ.get("REQUIRE_MAIL_SERVER_TESTS"):  # set on GitHub, where skipping would hide it
        raise RuntimeError("pymap is not installed")
    pytest.skip("needs pymap: see docs/development.md", allow_module_level=True)

USER, PASSWORD = "demo@example.com", "invented-password"
CLIENTS, BANK, FILED, REVIEW = "Folders/Clients", "Folders/Bank", "Folders/Filed", "Labels/Review"
SECRET = "private-bank-details"
# Never this computer's own password store.
ENVIRONMENT = {"PROTONBOUND_BRIDGE_PASSWORD": PASSWORD,
               "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring"}
READ = ["get_workspace_info", "list_folders", "digest", "get_thread", "get_message", "search_mail"]
WRITE = ["draft_reply", "draft_forward", "save_draft", "update_draft", "set_read", "set_star",
         "move_message", "set_label", "delete_message"]


def _certificate(folder: Path) -> tuple[Path, Path, str]:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "127.0.0.1")])
    now = dt.datetime.now(dt.UTC)
    cert = (
        x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(1).not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=1)).sign(key, hashes.SHA256())
    )
    pem, der = serialization.Encoding.PEM, serialization.Encoding.DER
    (folder / "cert.pem").write_bytes(cert.public_bytes(pem))
    (folder / "key.pem").write_bytes(key.private_bytes(
        pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return folder / "cert.pem", folder / "key.pem", hashlib.sha256(cert.public_bytes(der)).hexdigest()


class Server:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        cert, key, self.pin = _certificate(folder)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.log = folder / "server.log"
        with self.log.open("wb") as log:
            self.process = subprocess.Popen(
                [sys.executable, str(Path(__file__).parent / "mail_server" / "run_pymap.py"),
                 "--debug", "--host", "127.0.0.1", "--port", str(self.port),
                 "--cert", str(cert), "--key", str(key),
                 "dict", "--demo-user", USER, "--demo-password", PASSWORD],
                stdout=log, stderr=log)
        self.imap = self._sign_in()

    def _sign_in(self) -> imaplib.IMAP4:
        context = ssl.create_default_context()
        context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
        deadline = time.monotonic() + 20
        while True:
            try:
                imap = imaplib.IMAP4("127.0.0.1", self.port, timeout=10)
                break
            except OSError:
                if self.process.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError(self.log.read_text("utf-8", "replace")) from None
                time.sleep(0.05)
        imap.starttls(context)
        imap.login(USER, PASSWORD)
        return imap

    def add(self, folder: str, subject: str, body: str = "Hello", *, flags="", days_ago=1,
            sender="ann@example.com") -> None:
        when = dt.datetime.now(dt.UTC) - dt.timedelta(days=days_ago)
        raw = (f"From: {sender}\r\nTo: {USER}\r\nSubject: {subject}\r\n"
               f"Message-ID: <{subject.replace(' ', '-')}@example.com>\r\n"
               f"Date: {when:%a, %d %b %Y %H:%M:%S} +0000\r\n\r\n{body}\r\n").encode()
        typ, data = self.imap.append(f'"{folder}"', flags, imaplib.Time2Internaldate(when), raw)
        assert typ == "OK", data

    def mail(self, folder: str) -> dict[str, tuple[set[str], str]]:
        """What the folder really holds: each subject with its flags and text."""

        assert self.imap.select(f'"{folder}"', readonly=True)[0] == "OK"
        found = {}
        for uid in self.imap.uid("SEARCH", None, "ALL")[1][0].split():
            data = self.imap.uid("FETCH", uid, "(FLAGS BODY.PEEK[])")[1]
            raw = next(item[1] for item in data if isinstance(item, tuple)).decode()
            meta = b"".join(x[0] if isinstance(x, tuple) else x for x in data)
            subject = raw.split("Subject: ", 1)[1].split("\r\n", 1)[0]
            found[subject] = ({f.decode() for f in imaplib.ParseFlags(meta)} - {"\\Recent"}, raw)
        return found

    def close(self) -> None:
        with contextlib.suppress(Exception):
            self.imap.logout()
        self.process.kill()
        self.process.wait()


@pytest.fixture
def server(tmp_path):
    running = Server(tmp_path)
    try:
        for folder in (CLIENTS, BANK, FILED, REVIEW, "Drafts", "Trash"):
            assert running.imap.create(f'"{folder}"')[0] == "OK"
        running.add(CLIENTS, "Quote", "Can you send it by Friday?")
        running.add(CLIENTS, "Invoice", "Attached is invoice 12.", flags="\\Flagged", days_ago=40)
        running.add(BANK, "Statement", SECRET)
        running.add("INBOX", "Password reset", SECRET)
        yield running
    finally:
        running.close()


def _use(server: Server, steps, *, tools=(*READ, *WRITE), pin=None, scope="", extra=""):
    """Runs ``steps(call)`` with ProtonBound connected to this server."""

    path = server.folder / f"{uuid.uuid4().hex}.yaml"
    path.write_text(
        f"name: test\ndescription: Invented mail\naccount:\n  username: {USER}\n"
        f"  imap_port: {server.port}\n  bridge_cert_sha256: '{pin or server.pin}'\n"
        "mail:\n  permission: read-write\n  allow_delete: true\n"
        "  audit_log: {system: false, local: false}\n"
        f"  scope:\n    sources: [{CLIENTS}, {REVIEW}]\n{scope}"
        f"  write_targets: {{drafts: Drafts, trash: Trash}}\n{extra}"
        f"  tools: [{', '.join(tools)}]\n", "utf-8")
    return use(path, steps, ENVIRONMENT)


# -- what it can see -------------------------------------------------------------------


def test_only_mail_in_the_listed_folders_can_be_found(server):
    async def steps(call):
        assert sorted(await call("list_folders")) == [CLIENTS, REVIEW]
        everything = [await call("digest", unread_only=False), await call("search_mail"),
                      await call("search_mail", query=SECRET, include_body=True)]
        assert sorted(await find(call)) == ["Invoice", "Quote"]
        for message_id in (await find(call)).values():
            everything.append(await call("get_message", message_id=message_id))
        for hidden in (SECRET, "Statement", "Password reset", BANK):
            assert hidden not in json.dumps(everything)
        with pytest.raises(Refused):
            await call("digest", source=BANK)

    _use(server, steps)


def test_reading_leaves_mail_unread(server):
    async def steps(call):
        for row in await call("digest", unread_only=False):
            thread = await call("get_thread", thread_id=row["thread_id"])
            assert thread["messages"]
        ids = await find(call)
        assert "by Friday" in json.dumps(await call("get_message", message_id=ids["Quote"]))

    _use(server, steps)
    assert server.mail(CLIENTS)["Quote"][0] == set()


def test_star_and_date_limits(server):
    async def steps(call):
        return sorted(await find(call))

    day = (dt.datetime.now() - dt.timedelta(days=20)).date()
    limits = {"require_starred: true": ["Invoice"], "max_age_days: 30": ["Quote"],
              f"before: {day}": ["Invoice"], f"since: {day}": ["Quote"]}
    with ThreadPoolExecutor(4) as pool:
        found = pool.map(lambda limit: _use(server, steps, scope=f"    {limit}\n"), limits)
        assert dict(zip(limits, found, strict=True)) == limits


def test_an_email_that_leaves_the_scope_can_no_longer_be_used(server):
    async def steps(call):
        ids = await find(call)
        server.imap.select(f'"{CLIENTS}"')
        for uid in server.imap.uid("SEARCH", None, "ALL")[1][0].split():
            server.imap.uid("STORE", uid, "-FLAGS", "(\\Flagged)")  # the user removes the star
        for tool in ("get_message", "draft_reply", "draft_forward"):
            with pytest.raises(Refused):
                await call(tool, message_id=ids["Invoice"],
                           **({"body": "Hi"} if tool == "draft_reply" else {}))

    _use(server, steps, scope="    require_starred: true\n")
    assert server.mail("Drafts") == {}


def test_an_id_from_an_earlier_session_or_a_guess_is_refused(server):
    old = _use(server, find)

    async def steps(call):
        for message_id in (old["Quote"], "1", "../../etc/passwd"):
            with pytest.raises(Refused):
                await call("get_message", message_id=message_id)

    _use(server, steps)


# -- what it can change ----------------------------------------------------------------


def test_drafts_are_saved_edited_and_never_sent(server):
    async def steps(call):
        ids = await find(call)
        reply = await call("draft_reply", message_id=ids["Quote"], body="Yes, by Friday.")
        assert list(server.mail("Drafts")) == ["Re: Quote"]
        await call("update_draft", draft_id=reply["draft_id"], body="Yes, by Thursday.")
        with pytest.raises(Refused, match="Unknown tool"):
            await call("send_draft", draft_id=reply["draft_id"])

    _use(server, steps)
    (_, draft), = server.mail("Drafts").values()
    assert "by Thursday" in draft and "To: ann@example.com" in draft
    assert "by Friday" in server.mail("Trash")["Re: Quote"][1]  # the old version is recoverable


def test_marking_and_starring(server):
    async def steps(call):
        ids = await find(call)
        await call("set_read", message_ids=list(ids.values()))
        await call("set_star", message_ids=[ids["Quote"]])
        await call("set_star", message_ids=[ids["Invoice"]], starred=False)

    _use(server, steps)
    assert {k: v[0] for k, v in server.mail(CLIENTS).items()} == {
        "Quote": {"\\Seen", "\\Flagged"}, "Invoice": {"\\Seen"}}


def test_moving_and_deleting(server):
    async def steps(call):
        ids = await find(call)
        for folder in (BANK, "INBOX", "Trash"):
            with pytest.raises(Refused):
                await call("move_message", message_ids=[ids["Quote"]], destination=folder)
        await call("move_message", message_ids=[ids["Quote"]], destination=FILED)
        assert sorted(await find(call)) == ["Invoice"]
        with pytest.raises(Refused):
            await call("digest", source=FILED)
        await call("delete_message", message_id=ids["Invoice"])

    _use(server, steps, extra=f"  move_to: [{FILED}]\n")
    assert server.mail(CLIENTS) == {}
    assert list(server.mail(FILED)) == ["Quote"] and list(server.mail("Trash")) == ["Invoice"]
    assert list(server.mail(BANK)) == ["Statement"]


def test_labels_are_added_and_removed(server):
    async def add(call):
        await call("set_label", message_ids=[(await find(call))["Quote"]], label=REVIEW)

    _use(server, add)
    assert list(server.mail(REVIEW)) == ["Quote"]

    async def remove(call):
        threads = await call("digest", unread_only=False, source=CLIENTS)
        thread = next(t["thread_id"] for t in threads if "Quote" in t["subject"])
        messages = (await call("get_thread", thread_id=thread))["messages"]
        found = [m for m in messages if m["mailbox"] == CLIENTS]
        await call("set_label", message_ids=[found[0]["id"]], label=REVIEW, applied=False)

    _use(server, remove)
    assert server.mail(REVIEW) == {} and sorted(server.mail(CLIENTS)) == ["Invoice", "Quote"]


def test_removing_a_folder_as_if_it_were_a_label_deletes_nothing(server):
    """A label is removed by deleting the copy under it. For a folder, that is the email."""

    async def steps(call):
        ids = await find(call)
        with pytest.raises(Refused, match="label"):
            await call("set_label", message_ids=[ids["Quote"]], label=CLIENTS, applied=False)

    _use(server, steps, tools=[*READ, "set_label"])
    assert sorted(server.mail(CLIENTS)) == ["Invoice", "Quote"]


# -- connecting ------------------------------------------------------------------------


def test_a_server_with_another_certificate_never_gets_the_password(server):
    async def steps(call):
        return await call("list_folders")

    def logins():
        return len(re.findall(r"-->\| \w+ (?:LOGIN|AUTHENTICATE) ", server.log.read_text("utf-8", "replace")))

    before = logins()
    with pytest.raises(BaseException) as refused:
        _use(server, steps, pin="00" * 32)
    assert "does not match" in _all_text(refused.value)
    assert logins() == before
    _use(server, steps)
    assert logins() == before + 1  # so a login would have been seen


def _all_text(error: BaseException) -> str:
    return str(error) + "".join(_all_text(e) for e in getattr(error, "exceptions", ()))


# -- the check people can run on their own Bridge ----------------------------------------


@pytest.fixture
def own_bridge(server, monkeypatch):
    """bridge_check.py, pointed at this server as if it were someone's Bridge."""

    for name, value in ENVIRONMENT.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(bridge_check, "_password_provider", lambda account: lambda: PASSWORD)
    account = server.folder / "mine.yaml"
    account.write_text(
        f"name: mine\ndescription: d\naccount:\n  username: {USER}\n  imap_port: {server.port}\n"
        f"  bridge_cert_sha256: '{server.pin}'\n"
        "mail:\n  permission: readonly\n  scope: {sources: [INBOX]}\n", "utf-8")
    return lambda: bridge_check.main([str(account), "--yes"])


def test_the_bridge_check_passes_and_tidies_up(server, own_bridge, capsys):
    hidden = bridge_check.HIDDEN.replace("ProtonBound", "Protonbound")  # capitals don't matter
    for folder in (bridge_check.SEEN, hidden):
        server.imap.create(f'"{folder}"')
    server.add("Drafts", "My own draft")
    assert own_bridge() == 0, capsys.readouterr().out
    assert server.mail(bridge_check.SEEN) == server.mail(hidden) == {}
    assert list(server.mail("Drafts")) == ["My own draft"]
    assert all(bridge_check.MARK in subject for subject in server.mail("Trash"))
    assert sorted(server.mail(CLIENTS)) == ["Invoice", "Quote"]


@pytest.mark.parametrize("problem", ["missing", "not empty"])
def test_the_bridge_check_touches_nothing_unless_both_folders_are_empty(
    server, own_bridge, capsys, problem
):
    server.imap.create(f'"{bridge_check.SEEN}"')
    if problem == "not empty":
        server.imap.create(f'"{bridge_check.HIDDEN}"')
        server.add(bridge_check.HIDDEN, "Real mail")
    assert own_bridge() == 2
    assert problem in capsys.readouterr().out
    assert server.mail(bridge_check.SEEN) == {} and server.mail("Trash") == {}
