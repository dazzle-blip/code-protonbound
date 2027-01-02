"""``--setup`` writes a safe workspace, and ``--check`` names what is wrong with one."""

from __future__ import annotations

import hashlib

import pytest

from protonbound import __main__ as cli
from protonbound import check as checkmod
from protonbound import mail as mailmod
from protonbound import server as servermod
from protonbound import setup_wizard
from protonbound.config import load_workspace

CERT = b"bridge certificate"
PIN = hashlib.sha256(CERT).hexdigest()
PASSWORD = "made-up-bridge-password"
USER = "you@example.com"
BOXES = [
    "INBOX", "Drafts", "Trash", "Spam", "Folders", "Labels", "All Mail",
    "Folders/Clients", "Folders/R &- D", "Labels/Caf&AOk-",
]


class Bridge:
    """The part of imaplib.IMAP4 that setup and check use."""

    log: list[str] = []
    boxes = BOXES
    port = 1143

    def __init__(self, host, port, timeout=None):
        if port != self.port:
            raise ConnectionRefusedError("actively refused it")
        self.sock = self

    def starttls(self):
        self.log.append("starttls")

    def getpeercert(self, binary_form=False):
        return CERT

    def login(self, user, password):
        self.log.append("login")
        if (user, password) != (USER, PASSWORD):
            raise mailmod.imaplib.IMAP4.error("no such user")

    def list(self):
        return "OK", [f'(\\HasNoChildren) "/" "{b}"'.encode() for b in self.boxes]

    def logout(self):
        pass


@pytest.fixture(autouse=True)
def bridge(monkeypatch):
    Bridge.log, Bridge.boxes, Bridge.port = [], BOXES, 1143
    Bridge.error = mailmod.imaplib.IMAP4.error
    monkeypatch.setattr(mailmod.imaplib, "IMAP4", Bridge)
    monkeypatch.setattr(mailmod, "_tune_socket", lambda sock: None)
    monkeypatch.delenv(servermod.BRIDGE_PASSWORD_ENV, raising=False)
    monkeypatch.delenv("PROTONBOUND_WORKSPACE", raising=False)
    vault: dict[str, str] = {}
    monkeypatch.setattr(servermod, "_keyring_password", lambda user: vault.get(user, ""))
    monkeypatch.setattr(setup_wizard, "_save_password", vault.__setitem__)
    return vault


def workspace(tmp_path, *, pin=PIN, sources="Folders/Clients", mail="", account=""):
    file = tmp_path / "ws.yaml"
    pinned = f"  bridge_cert_sha256: '{pin}'\n" if pin else ""
    file.write_text(
        f"name: ws\ndescription: d\naccount:\n  username: {USER}\n{pinned}{account}"
        f"mail:\n  permission: read-write\n  scope:\n    sources: ['{sources}']\n"
        f"  write_targets: {{drafts: Drafts, trash: Trash}}\n  tools: [digest]\n{mail}",
        encoding="utf-8",
    )
    return file


def check(file, capsys):
    code = cli.main(["--workspace", str(file), "--check"])
    return code, capsys.readouterr().out


# -- check ---------------------------------------------------------------------------


def test_check_passes_a_working_setup(tmp_path, bridge, capsys):
    bridge[USER] = PASSWORD
    code, out = check(workspace(tmp_path), capsys)
    assert code == 0 and "[FAIL]" not in out and "[warn]" not in out
    assert "Sending is disabled" in out and "smtp.py" in out
    assert PASSWORD not in out


def test_check_names_a_mistyped_folder_and_suggests_the_real_one(tmp_path, bridge, capsys):
    bridge[USER] = PASSWORD
    code, out = check(workspace(tmp_path, sources="Folders/clients"), capsys)
    assert code == 1
    assert "Folders/clients" in out and "Did you mean Folders/Clients?" in out


def test_check_shows_readable_names_beside_the_ones_bridge_uses(tmp_path, bridge, capsys):
    bridge[USER] = PASSWORD
    _, out = check(workspace(tmp_path), capsys)
    assert "Labels/Caf&AOk-  (Labels/Café)" in out
    assert "Folders/R &- D  (Folders/R & D)" in out


@pytest.mark.parametrize("box", ["Drafts", "Trash"])
def test_check_reports_a_missing_drafts_or_trash_folder(tmp_path, bridge, capsys, box):
    bridge[USER] = PASSWORD
    Bridge.boxes = [b for b in BOXES if b != box]
    code, out = check(workspace(tmp_path), capsys)
    assert code == 1 and f"[FAIL] {box}" in out


def test_check_only_confirms_that_a_move_to_folder_exists(tmp_path, bridge, capsys):
    bridge[USER] = PASSWORD
    path = workspace(tmp_path)
    text = path.read_text("utf-8")
    for folder, code in ((next(b for b in BOXES if b.startswith("Labels/")), 0),
                         ("Folders/Nowhere", 1)):
        path.write_text(text.replace("mail:\n", f'mail:\n  move_to: ["{folder}"]\n', 1), "utf-8")
        result, out = check(path, capsys)
        assert result == code
        assert ("never read" in out) == (code == 0) and ("[FAIL] move_to" in out) == (code == 1)


def test_check_reports_bridge_not_running(tmp_path, bridge, capsys):
    bridge[USER] = PASSWORD
    Bridge.port = 9
    code, out = check(workspace(tmp_path), capsys)
    assert code == 1 and "Start Proton Mail Bridge" in out


def test_check_never_sends_the_password_to_the_wrong_certificate(tmp_path, bridge, capsys):
    bridge[USER] = PASSWORD
    code, out = check(workspace(tmp_path, pin="0" * 64), capsys)
    assert code == 1 and "does not match" in out
    assert "login" not in Bridge.log


def test_check_never_sends_the_password_to_an_unpinned_remote_bridge(tmp_path, bridge, capsys):
    bridge[USER] = PASSWORD
    file = workspace(tmp_path, pin=None, account="  imap_host: 192.168.1.20\n")
    code, out = check(file, capsys)
    assert code == 1 and "compare the two" in out
    assert "login" not in Bridge.log


def test_check_fails_an_unpinned_certificate_and_prints_the_line(tmp_path, bridge, capsys):
    bridge[USER] = PASSWORD
    code, out = check(workspace(tmp_path, pin=None), capsys)
    assert code == 1 and "[FAIL] Certificate" in out and f'bridge_cert_sha256: "{PIN}"' in out
    assert "login" not in Bridge.log and "compare the two" not in out


def test_check_reports_a_missing_and_a_wrong_password(tmp_path, bridge, capsys):
    code, out = check(workspace(tmp_path), capsys)
    assert code == 1 and "--set-password" in out and "login" not in Bridge.log
    bridge[USER] = "wrong-one"
    code, out = check(workspace(tmp_path), capsys)
    assert code == 1 and "not your Proton password" in out and "wrong-one" not in out


def test_check_reports_an_invalid_file(tmp_path, capsys):
    file = tmp_path / "ws.yaml"
    file.write_text("name: ws\n", encoding="utf-8")
    code, out = check(file, capsys)
    assert code == 1 and "[FAIL] Workspace file" in out


def test_check_reports_each_state_of_sending(tmp_path, bridge, capsys, monkeypatch):
    bridge[USER] = PASSWORD
    monkeypatch.setattr(checkmod, "_port_open", lambda host, port: True)
    code, out = check(workspace(tmp_path, mail="  allow_smtp: true\n"), capsys)
    assert code == 0 and "ENABLED" in out and "anyone" in out
    monkeypatch.setattr(checkmod, "_smtp_module_available", lambda: False)
    code, out = check(workspace(tmp_path, mail="  allow_smtp: true\n"), capsys)
    assert code == 0 and "Sending code is deleted" in out and "ENABLED" not in out


# -- setup ---------------------------------------------------------------------------


def setup(monkeypatch, answers, secrets=(PASSWORD,), argv=()):
    answers, secrets = iter(answers), iter(secrets)

    def give(source):
        def ask(prompt=""):
            try:
                return next(source)
            except StopIteration:
                raise EOFError("EOF when reading a line") from None
        return ask

    monkeypatch.setattr(setup_wizard, "_interactive", lambda: True)
    monkeypatch.setattr(setup_wizard, "_ask", give(answers))
    monkeypatch.setattr(setup_wizard, "_ask_secret", give(secrets))
    monkeypatch.setattr(setup_wizard, "_default_folder", lambda: setup.home)
    return cli.main([*argv, "--setup"])


@pytest.fixture(autouse=True)
def home(tmp_path):
    setup.home = tmp_path / "home"
    return setup.home


def pick(name):
    return str(setup_wizard._choices(BOXES).index(name) + 1)


def test_setup_writes_a_pinned_workspace_that_passes_the_check(monkeypatch, home, bridge, capsys):
    answers = ["y", USER, pick("Folders/Clients"), "2", "clients", "Client mail", "y"]
    assert setup(monkeypatch, answers) == 0
    out = capsys.readouterr().out
    ws = load_workspace(home / "clients.yaml")
    assert ws.meta.account.bridge_cert_sha256 == PIN
    assert ws.mail.scope.sources == ["Folders/Clients"]
    assert "save_draft" in ws.mail.tools
    assert not ws.mail.allow_smtp and not ws.mail.allow_delete
    assert not ws.mail.allow_local_attachments and ws.mail.save_attachments is None
    assert bridge == {USER: PASSWORD}
    assert PASSWORD not in out and PASSWORD not in (home / "clients.yaml").read_text("utf-8")
    assert '"mcpServers"' in out and "clients.yaml" in out


def test_setup_defaults_to_read_only(monkeypatch, home, bridge):
    assert setup(monkeypatch, ["y", USER, pick("INBOX"), "", "", "", "y"]) == 0
    ws = load_workspace(home / "my-mail.yaml")
    assert ws.mail.permission.value == "readonly"
    assert "save_draft" not in ws.mail.tools


def test_setup_keeps_the_folder_name_bridge_uses(monkeypatch, home, bridge):
    picks = f"{pick('Folders/R &- D')}, {pick('Labels/Caf&AOk-')}"
    assert setup(monkeypatch, ["y", USER, picks, "", "", "", "y"]) == 0
    sources = load_workspace(home / "my-mail.yaml").mail.scope.sources
    assert sources == ["Folders/R &- D", "Labels/Caf&AOk-"]


def test_setup_offers_only_folders_that_hold_mail_to_read():
    choices = setup_wizard._choices(BOXES[::-1])
    assert not {"Folders", "Labels", "Drafts", "Trash", "Spam"} & set(choices)
    assert choices[0] == "INBOX" and choices[-1] == "All Mail"
    assert choices[1:-1] == sorted(choices[1:-1])


@pytest.mark.parametrize("answers", [
    ["n"],
    ["y", USER],
    ["y", USER, "1", "2", "clients", "", "n"],
])
def test_stopping_setup_saves_nothing(monkeypatch, home, bridge, answers, capsys):
    assert setup(monkeypatch, answers) != 0
    assert not home.exists() and bridge == {}
    out = capsys.readouterr().out
    assert "Nothing was saved" in out and "EOF" not in out


def test_declining_the_certificate_stops_before_the_password(monkeypatch, home, bridge):
    setup(monkeypatch, ["n"])
    assert "login" not in Bridge.log


def test_setup_never_overwrites_a_workspace(monkeypatch, home, bridge, tmp_path, capsys):
    home.mkdir()
    (home / "clients.yaml").write_text("mine", encoding="utf-8")
    assert setup(monkeypatch, ["y", USER, "1", "", "clients", "other", "", "y"]) == 0
    assert (home / "clients.yaml").read_text("utf-8") == "mine"
    assert (home / "other.yaml").exists()
    chosen = tmp_path / "chosen.yaml"
    chosen.write_text("mine", encoding="utf-8")
    assert setup(monkeypatch, [], argv=["--workspace", str(chosen)]) != 0
    assert chosen.read_text("utf-8") == "mine"


def test_setup_retries_bad_answers(monkeypatch, home, bridge):
    answers = ["y", USER, USER, "", "99", "x", "1", "7", "1", "bad name", "ok", "", "y"]
    assert setup(monkeypatch, answers, secrets=("wrong", PASSWORD)) == 0
    assert bridge == {USER: PASSWORD}


def test_setup_asks_for_the_port_when_bridge_is_elsewhere(monkeypatch, home, bridge):
    Bridge.port = 1144
    assert setup(monkeypatch, ["1144", "y", USER, "1", "", "", "", "y"]) == 0
    assert load_workspace(home / "my-mail.yaml").meta.account.imap_port == 1144


def test_setup_can_reuse_the_saved_password(monkeypatch, home, bridge):
    bridge[USER] = PASSWORD
    assert setup(monkeypatch, ["y", USER, "1", "", "", "", "y"], secrets=("",)) == 0


def test_setup_survives_having_no_password_store(monkeypatch, home, bridge, capsys):
    def broken(user, password):
        raise RuntimeError("no backend")

    monkeypatch.setattr(setup_wizard, "_save_password", broken)
    assert setup(monkeypatch, ["y", USER, "1", "", "", "", "y"]) == 1
    out = capsys.readouterr().out
    assert servermod.BRIDGE_PASSWORD_ENV in out and PASSWORD not in out
    assert (home / "my-mail.yaml").exists()


def test_setup_needs_a_terminal(monkeypatch, capsys):
    monkeypatch.setattr(setup_wizard, "_interactive", lambda: False)
    assert cli.main(["--setup"]) == 2
    assert "terminal" in capsys.readouterr().err
