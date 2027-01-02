"""Bridge is never contacted unless its certificate is pinned, wherever it runs.

STARTTLS alone doesn't prove who answered: Bridge's certificate is self-signed, so without a pin
anyone on the network path, or any program on this computer, could pose as Bridge and collect
the password.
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
HOSTS = ["127.0.0.1", "::1", "localhost", "192.168.1.20", "host.docker.internal", ""]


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


@pytest.mark.parametrize("host", HOSTS)
@pytest.mark.parametrize("connect", [_read, _send])
def test_bridge_is_never_contacted_without_a_pin(connect, host, network):
    with pytest.raises((MailError, smtp.SmtpError), match="--show-cert"):
        connect(host)
    assert network.log == []


def test_the_password_is_not_even_looked_up():
    def provider():
        raise AssertionError("password was read")

    with pytest.raises(MailError, match="--show-cert"):
        _read("127.0.0.1", password=provider)


@pytest.mark.parametrize("host", ["127.0.0.1", "192.168.1.20"])
@pytest.mark.parametrize("connect", [_read, _send])
def test_the_right_pin_is_allowed(connect, host, network):
    connect(host, PIN)
    assert "login" in network.log


@pytest.mark.parametrize("host", ["127.0.0.1", "192.168.1.20"])
@pytest.mark.parametrize("connect", [_read, _send])
def test_the_wrong_pin_never_gets_the_password(connect, host, network):
    with pytest.raises((MailError, smtp.SmtpError), match="does not match"):
        connect(host, "00" * 32)
    assert "login" not in network.log


@pytest.mark.parametrize("connect", [_read, _send])
def test_a_server_showing_no_certificate_never_gets_the_password(connect, network, monkeypatch):
    monkeypatch.setattr(network, "getpeercert", lambda self, binary_form=False: None)
    with pytest.raises((MailError, smtp.SmtpError), match="no TLS certificate"):
        connect("127.0.0.1", PIN)
    assert "starttls" in network.log and "login" not in network.log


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
    {},
    {"imap": "192.168.1.20"},
    {"allow_smtp": True},
])
def test_server_without_a_pin_starts_and_says_how_to_fix_it(tmp_path, started, capsys, settings):
    # Exiting would show up in most AI applications only as a server that failed to connect.
    assert cli.main(_workspace(tmp_path, **settings)) == 0
    assert started
    captured = capsys.readouterr()
    assert "--show-cert" in captured.err and "bridge_cert_sha256" in captured.err
    assert captured.out == ""  # stdout carries the MCP protocol


def test_server_with_a_pin_starts_quietly(tmp_path, started, capsys):
    assert cli.main(_workspace(tmp_path, pin=PIN, allow_smtp=True)) == 0
    assert started and capsys.readouterr().err == ""


def test_show_cert_works_before_pinning_and_says_to_check_it(tmp_path, capsys, network):
    assert cli.main([*_workspace(tmp_path, imap="192.168.1.20"), "--show-cert"]) == 0
    out = capsys.readouterr().out
    assert PIN in out and "on the computer running Bridge" in out
    assert "login" not in network.log


def test_show_cert_on_this_computer_has_no_such_warning(tmp_path, capsys):
    assert cli.main([*_workspace(tmp_path), "--show-cert"]) == 0
    assert "on the computer running Bridge" not in capsys.readouterr().out
