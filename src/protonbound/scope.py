"""Deterministic scope enforcement — the security core.

This module is intentionally pure (no I/O, no IMAP, no network) so the whole access
model can be unit-tested in isolation. Every read returned by the server and every
mailbox a tool touches is gated here.

Model: scope is **deny-by-default** with **combination (AND)** semantics. A message is
in scope only if all of the following hold:

1. it lives in an allowed *source* mailbox (``scope.sources``);
2. if ``scope.require_starred`` is set, it is starred (IMAP ``\\Flagged``);
3. if ``scope.addresses`` is non-empty, one of those addresses appears in the message's
   From/To/Cc **or** its delivery headers (Delivered-To / X-Original-To / Envelope-To);
4. if ``scope`` limits dates, it arrived within them, going by the server's date for it and
   never the ``Date`` header, which the sender writes.

Step 3's delivery-header check is what makes BCC work: a BCC'd message has no ``Bcc``
header and shows ``To: Undisclosed Recipients``, but Proton records the receiving alias
in the delivery headers.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta

from .config import MailConfig, ScopeConfig

#: Headers (lower-cased) that reveal the true recipient of a BCC'd message.
DELIVERY_HEADERS: tuple[str, ...] = ("delivered-to", "x-original-to", "envelope-to")


class ScopeError(Exception):
    """Raised when a tool attempts something outside the workspace's configured scope."""


def normalize_address(address: str) -> str:
    """Lower-case an address and drop ``+tag`` sub-addressing for comparison.

    ``Me+Project@Proton.me`` and ``me@proton.me`` are the same Proton mailbox, so we
    compare on the base address. Display names are expected to be stripped by the caller
    (use :func:`email.utils.getaddresses`).
    """

    address = address.strip().lower()
    if "@" not in address:
        return address
    local, _, domain = address.partition("@")
    local = local.split("+", 1)[0]
    return f"{local}@{domain}"


def _normalized_set(addresses: Iterable[str]) -> set[str]:
    return {normalize_address(a) for a in addresses if a and "@" in a}


def is_source_allowed(mailbox: str, scope: ScopeConfig) -> bool:
    """Whether ``mailbox`` is one of the configured source mailboxes (exact match)."""

    return mailbox in set(scope.sources)


def allowed_sources(all_mailboxes: Iterable[str], scope: ScopeConfig) -> set[str]:
    """The readable source mailboxes that actually exist on the server.

    Deny-by-default: the result is the intersection of the configured allow-list with the
    mailboxes the server reports, so it is empty when nothing is configured.
    """

    available = set(all_mailboxes)
    return {source for source in scope.sources if source in available}


def address_allowed(message_addresses: Iterable[str], scope: ScopeConfig) -> bool:
    """Whether the message satisfies the address allow-list.

    ``message_addresses`` must already include addresses gathered from From/To/Cc *and*
    the delivery headers. Returns ``True`` when no address allow-list is configured.
    """

    if not scope.addresses:
        return True
    allowed = _normalized_set(scope.addresses)
    present = _normalized_set(message_addresses)
    return bool(allowed & present)


def _midnight(day: date) -> datetime:
    return datetime.combine(day, time.min).astimezone()  # as the user's computer sees it


def received_allowed(received: datetime | None, scope: ScopeConfig) -> bool:
    """Whether mail that arrived at ``received`` is within the date limits, if there are any."""

    if not scope.limits_dates:
        return True
    if received is None:
        return False
    if scope.max_age_days and received < datetime.now(UTC) - timedelta(days=scope.max_age_days):
        return False
    if scope.since and received < _midnight(scope.since):
        return False
    return not (scope.before and received >= _midnight(scope.before))


def message_in_scope(
    mailbox: str,
    message_addresses: Iterable[str],
    is_starred: bool,
    scope: ScopeConfig,
    received: datetime | None = None,
) -> bool:
    """The AND combiner applied to every fetched message."""

    if not is_source_allowed(mailbox, scope):
        return False
    if scope.require_starred and not is_starred:
        return False
    if not received_allowed(received, scope):
        return False
    return address_allowed(message_addresses, scope)


def assert_source_in_scope(mailbox: str, scope: ScopeConfig) -> None:
    """Guard called by every read tool before selecting a mailbox."""

    if not is_source_allowed(mailbox, scope):
        raise ScopeError(
            f"Mailbox {mailbox!r} is not in this workspace's scope. "
            f"Allowed sources: {sorted(scope.sources)}"
        )


def assert_destination_allowed(mailbox: str, mail: MailConfig) -> None:
    """Guard for putting mail into a folder or label: a source, or one that only takes mail in."""

    if mailbox not in mail.move_to:
        assert_source_in_scope(mailbox, mail.scope)


def sendable_from_addresses(scope: ScopeConfig, default_from: str) -> set[str]:
    """Normalised set of addresses this workspace is permitted to send *as*.

    When ``scope.addresses`` is configured, sending is restricted to those (the workspace's
    own aliases). Otherwise there is nothing to restrict against, so the single configured
    identity (``default_from``) is the only sendable address — a no-op restriction.
    """

    if scope.addresses:
        return _normalized_set(scope.addresses)
    return _normalized_set([default_from])


def assert_sendable_from(from_addr: str, scope: ScopeConfig, default_from: str) -> None:
    """Guard called before an SMTP send: the sender must be an in-scope address.

    This mirrors the launch-time check in ``Workspace`` validation, re-applied at the moment
    of sending so the boundary holds even if the sender were ever made dynamic.
    """

    allowed = sendable_from_addresses(scope, default_from)
    if normalize_address(from_addr) not in allowed:
        raise ScopeError(
            f"Refusing to send as {from_addr!r}: a workspace may only send from its "
            f"in-scope address(es) {sorted(allowed)}."
        )


#: A plain ``local@domain``. Anything fancier (quoted locals, a second ``@``, separators) is
#: refused under an allow-list: the SMTP layer re-parses addresses, and could read it differently.
_PLAIN_ADDRESS_RE = re.compile(r"[^\s@<>()\[\]\\,:;\"]+@([a-z0-9-]+(?:\.[a-z0-9-]+)*)")


def _recipient_allowed(address: str, send_to: Iterable[str]) -> bool:
    address = address.lower()
    match = _PLAIN_ADDRESS_RE.fullmatch(address)
    if not match:
        return False
    domain = match.group(1)
    for entry in send_to:
        if entry.startswith("@*."):
            if domain.endswith(entry[2:]):  # ".example.net": subdomains, not the domain itself
                return True
        elif entry in (address, f"@{domain}"):
            return True
    return False


def assert_recipients_allowed(recipients: Iterable[str], send_to: list[str] | None) -> None:
    """Guard called before an SMTP send: every recipient must match ``mail.send_to``.

    ``None`` means no allow-list is configured; an empty list allows no one.
    """

    if send_to is None:
        return
    blocked = [r for r in recipients if not _recipient_allowed(r, send_to)]
    if blocked:
        raise ScopeError(
            f"Not sent: {blocked} not in this workspace's send_to allow-list. The draft is "
            "still in Drafts for the user to review and send from Proton Mail."
        )


def resolve_write_target(name: str, mail: MailConfig) -> str:
    """Resolve a named write target (e.g. ``'drafts'``) to its real mailbox name.

    Write targets are resolved *only* from ``write_targets`` and are never read scope —
    a draft destination does not become readable by the agent.
    """

    value = getattr(mail.write_targets, name, None)
    if not value:
        raise ScopeError(f"No write target configured for {name!r} in this workspace")
    return value
