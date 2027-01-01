"""A Bridge on another computer is refused unless its certificate is pinned.

STARTTLS alone doesn't prove who answered: Bridge's certificate is self-signed, so without a pin
anyone on the network path could pose as Bridge and collect the password.
"""

from __future__ import annotations

import hashlib

import pytest
from test_client import SRC

from protonbound import __main__ as cli
from protonbound import mail as mailmod
from protonbound import smtp
from protonbound.config import AccountConfig, MailConfig, Permission, ScopeConfig
from protonbound.mail import MailError, ProtonMailClient

CERT = b"bridge certificate"
PIN = hashlib.sha256(CERT).hexdigest()
LOCAL = ["127.0.0.1", "127.0.0.53", "::1", "localhost", "LOCALHOST"]
REMOTE = [
    "192.168.1.20", "10.0.0.5", "bridge.example.com", "host.docker.internal", "0.0.0.0", "::",
    "", "localhost.example.com", "127.0.0.1.example.com", "127.1", "fe80::1",
]


class _Conn:
    """Stands in for both imaplib.IMAP4 and smtplib.SMTP, recording what reaches the network."""

    log: list[str] = []

    def __init__(self, host, port, timeout=None):
        self.log.append("connect")
        self.sock = self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return None

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return lambda *args, **kwargs: self.log.append(name)

    def getpeercert(self, binary_form=False):
        return CERT


@pytest.fixture(autouse=True)
def network(monkeypatch):
    _Conn.log = []
    monkeypatch.setattr(mailmod.imaplib, "IMAP4", _Conn)
    monkeypatch.setattr(mailmod, "_tune_socket", lambda sock: None)
    monkeypatch.setattr(smtp.smtplib, "SMTP", _Conn)
    return _Conn


def _read(host, pin=None, password=lambda: "pw"):
    client = ProtonMailClient(
        account=AccountConfig(username="me@proton.me", imap_host=host, bridge_cert_sha256=pin),
        mail=MailConfig(permission=Permission.readonly, scope=ScopeConfig(sources=[SRC])),
        password_provider=password,
    )
    client._connect()


def _send(host, pin=None):
    smtp.send_prepared_via_bridge(
        smtp_host=host, smtp_port=1025, username="me@proton.me", password="pw",
        from_addr="me@proton.me", recipients=["a@b.com"], message_bytes=b"x",
        bridge_cert_sha256=pin,
    )


@pytest.mark.parametrize("host", LOCAL)
@pytest.mark.parametrize("connect", [_read, _send])
def test_this_computer_needs_no_pin(connect, host, network):
    connect(host)
    assert "login" in network.log


@pytest.mark.parametrize("host", REMOTE)
@pytest.mark.parametrize("connect", [_read, _send])
def test_another_computer_without_a_pin_is_never_contacted(connect, host, network):
    with pytest.raises((MailError, smtp.SmtpError), match="bridge_cert_sha256"):
        connect(host)
    assert network.log == []


def test_the_password_is_not_even_looked_up():
    def provider():
        raise AssertionError("password was read")

    with pytest.raises(MailError, match="another computer"):
        _read("192.168.1.20", password=provider)


@pytest.mark.parametrize("connect", [_read, _send])
def test_another_computer_with_the_right_pin_is_allowed(connect, network):
    connect("192.168.1.20", PIN)
    assert "login" in network.log


@pytest.mark.parametrize("connect", [_read, _send])
def test_another_computer_with_the_wrong_pin_never_gets_the_password(connect, network):
    with pytest.raises((MailError, smtp.SmtpError), match="does not match"):
        connect("192.168.1.20", "00" * 32)
    assert "login" not in network.log


# -- the command line ------------------------------------------------------------------


def _workspace(tmp_path, imap="127.0.0.1", smtp_host="127.0.0.1", pin=None, allow_smtp=False):
    path = tmp_path / "w.yaml"
    path.write_text(
        "name: t\ndescription: d\naccount:\n  username: me@proton.me\n"
        f"  imap_host: {imap}\n  smtp_host: {smtp_host}\n"
        + (f'  bridge_cert_sha256: "{pin}"\n' if pin else "")
        + f"mail:\n  permission: read-write\n  allow_smtp: {str(allow_smtp).lower()}\n"
        "  scope:\n    sources: [Folders/Clients]\n"
        "  write_targets:\n    drafts: Drafts\n",
        encoding="utf-8",
    )
    return ["--workspace", str(path)]


@pytest.fixture
def started(monkeypatch):
    runs = []

    class Server:
        def run(self):
            runs.append(True)

    monkeypatch.setattr(cli, "build_server", lambda workspace: Server())
    return runs


@pytest.mark.parametrize("settings", [
    {"imap": "192.168.1.20"},
    {"smtp_host": "192.168.1.20", "allow_smtp": True},
])
def test_server_does_not_start_with_an_unpinned_remote_bridge(tmp_path, started, capsys, settings):
    assert cli.main(_workspace(tmp_path, **settings)) == 2
    assert not started
    message = capsys.readouterr().err
    assert "192.168.1.20" in message and "--show-cert" in message


@pytest.mark.parametrize("settings", [
    {},
    {"imap": "192.168.1.20", "smtp_host": "192.168.1.20", "allow_smtp": True, "pin": PIN},
    {"smtp_host": "192.168.1.20"},  # never used when sending is off
])
def test_server_starts_otherwise(tmp_path, started, settings):
    assert cli.main(_workspace(tmp_path, **settings)) == 0
    assert started


def test_show_cert_works_before_pinning_and_says_to_check_it(tmp_path, capsys, network):
    assert cli.main([*_workspace(tmp_path, imap="192.168.1.20"), "--show-cert"]) == 0
    out = capsys.readouterr().out
    assert PIN in out and "on the computer running Bridge" in out
    assert "login" not in network.log


def test_show_cert_on_this_computer_has_no_such_warning(tmp_path, capsys):
    assert cli.main([*_workspace(tmp_path), "--show-cert"]) == 0
    assert "on the computer running Bridge" not in capsys.readouterr().out
