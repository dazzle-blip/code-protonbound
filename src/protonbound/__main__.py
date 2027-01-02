"""CLI entry point: ``protonbound --workspace <file>``.

Each server instance is bound to exactly one workspace YAML file, selected here at launch
(via the ``--workspace`` flag or the ``PROTONBOUND_WORKSPACE`` environment variable). The
agent therefore cannot reference any other workspace — isolation is structural.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys

from .config import is_this_computer, load_workspace, unpinned_error
from .server import KEYRING_SERVICE, build_server


def _set_password(workspace) -> int:
    """Prompt for the Bridge password and store it in the OS keyring for this workspace's
    IMAP username, so the secret never lives in an env var or config file."""

    try:
        import keyring
    except Exception:  # noqa: BLE001
        print(
            "protonbound: the 'keyring' package is required for --set-password "
            "(pip install keyring).",
            file=sys.stderr,
        )
        return 2
    username = workspace.meta.account.username
    secret = getpass.getpass(f"Bridge password for {username}: ")
    if not secret:
        print("protonbound: no password entered; nothing stored.", file=sys.stderr)
        return 2
    keyring.set_password(KEYRING_SERVICE, username, secret)
    print(f"Stored Bridge password for {username} in the OS keyring.")
    return 0


def _show_cert(workspace) -> int:
    """Print Bridge's TLS cert SHA-256 so the user can pin it via account.bridge_cert_sha256."""

    from .mail import ProtonMailClient
    from .server import _password_provider

    client = ProtonMailClient(
        account=workspace.meta.account,
        mail=workspace.mail,
        password_provider=_password_provider(workspace.meta.account),
    )
    try:
        fingerprint = client.bridge_cert_fingerprint()
    except Exception as exc:  # noqa: BLE001
        print(f"protonbound: {exc}", file=sys.stderr)
        return 2
    print(f"Bridge TLS cert SHA-256: {fingerprint}")
    print('Pin it by adding under "account:" in the workspace file:')
    print(f'  bridge_cert_sha256: "{fingerprint}"')
    if not is_this_computer(workspace.meta.account.imap_host):
        print(
            "This came over the network, so check it before pinning: run --show-cert "
            "on the computer running Bridge and compare the two."
        )
    return 0


def _audit_id(message_id: str) -> int:
    """Print an email's audit log name, so its entries can be searched for."""

    from .audit import load_key, scramble

    key = load_key()
    if key is None:
        print("protonbound: this computer's password store holds no audit key, so no emails "
              "have been named in the audit log.", file=sys.stderr)
        return 2
    print(scramble(message_id, key))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="protonbound",
        description="Scoped, draft-only MCP server for Proton Mail via Proton Bridge.",
    )
    parser.add_argument(
        "--workspace",
        help="Path to the workspace YAML file (or set PROTONBOUND_WORKSPACE).",
    )
    parser.add_argument(
        "--setup",
        action="store_true",
        help="Create a workspace file by answering a few questions, then exit.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Test this workspace against Bridge, list Bridge's folders, then exit.",
    )
    parser.add_argument(
        "--set-password",
        action="store_true",
        help="Store this workspace's Bridge password in the OS keyring, then exit.",
    )
    parser.add_argument(
        "--show-cert",
        action="store_true",
        help="Print Proton Bridge's TLS cert SHA-256 fingerprint (for pinning), then exit.",
    )
    parser.add_argument(
        "--inspect",
        nargs=argparse.REMAINDER,
        metavar="CMD [ARGS...]",
        help=(
            "Launch the developer inspection CLI instead of the MCP server. "
            "Shows the exact tool payloads the LLM receives, including "
            "<untrusted-email-content> fencing and opaque message tokens. "
            "Omit CMD for an interactive REPL; add --raw for bare JSON output. "
            "Example: --inspect search 'invoice'  or  --inspect threads --limit 5"
        ),
    )
    parser.add_argument(
        "--audit-id",
        metavar="MESSAGE-ID",
        help="Show how the audit log names the email with this Message-ID header, then exit.",
    )
    args = parser.parse_args(argv)

    if args.setup:
        from .setup_wizard import run_setup
        return run_setup(args.workspace)

    if args.audit_id:
        return _audit_id(args.audit_id)

    args.workspace = args.workspace or os.environ.get("PROTONBOUND_WORKSPACE")
    if not args.workspace:
        parser.error("a workspace is required (--workspace or PROTONBOUND_WORKSPACE). "
                     "To create one, run: protonbound --setup")

    if args.check:
        from .check import run_check
        return run_check(args.workspace)

    try:
        workspace = load_workspace(args.workspace)
    except Exception as exc:  # noqa: BLE001 - surface a clean message, not a traceback
        print(f"protonbound: failed to load workspace: {exc}", file=sys.stderr)
        return 2

    if args.set_password:
        return _set_password(workspace)

    if args.show_cert:
        return _show_cert(workspace)

    if args.inspect is not None:
        from .inspector import run_inspect
        return run_inspect(workspace, list(args.inspect))

    # Start anyway: every connection to Bridge is refused with this same message, which the user
    # then sees in the AI application. Exiting would look there like an unexplained failure.
    if problem := unpinned_error(workspace.meta.account.bridge_cert_sha256):
        print(f"protonbound: {problem}", file=sys.stderr)

    server = build_server(workspace)
    server.run()  # stdio transport by default
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
