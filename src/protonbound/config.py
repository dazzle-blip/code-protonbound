"""Workspace configuration models and loader.

A workspace is a single committed YAML file (``workspaces/<name>.yaml``) with two parts:

* top level — ``name``, agent-facing ``description``, and the Bridge IMAP ``account``;
* a ``mail:`` section — permission tier, read scope (deny-by-default allow-lists) and the
  named write-target mailboxes.

No secrets live in this file; the Bridge password is read from the environment at connect
time (see :mod:`protonbound.mail`). All models use ``extra="forbid"`` so an unknown key is
a hard error rather than a silently ignored typo.
"""

from __future__ import annotations

import ipaddress
import re
import sys
from datetime import date
from enum import Enum
from pathlib import Path
from typing import Literal

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)

#: A workspace name flows into the MCP server id ``protonbound-<name>`` and the tool-name
#: prefix ``mcp__protonbound-<name>__<tool>``. Those break on spaces and punctuation, so the
#: name must be a conservative slug: start alphanumeric, then alphanumerics / ``-`` / ``_``.
_SAFE_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")

#: Decides which audit logs are available and used by default.
_PLATFORM = sys.platform
#: Where Linux's journal takes entries. Missing in most containers.
JOURNAL = Path("/run/systemd/journal/socket")

#: What ``move_to`` may name. Leaves out Trash, Spam, Drafts and Sent, which have their own rules.
_MOVE_TO_RE = re.compile(r"INBOX|Archive|(?:Folders|Labels)/(?:\S|\S.*\S)")
#: Mailboxes that show mail from every folder, so nothing filed elsewhere would be out of reach.
_SHOWS_EVERYTHING = ("All Mail", "Starred")

#: A ``send_to`` entry: ``user@domain``, ``@domain`` or ``@*.domain`` (subdomains only).
_SEND_TO_RE = re.compile(
    r"(?:[^\s@<>()\[\]\\,:;\"*]+@|@(?:\*\.)?)[a-z0-9-]+(?:\.[a-z0-9-]+)*"
)


class Permission(str, Enum):
    """Mail permission tiers. Sending is a separate opt-in (allow_smtp on MailConfig)."""

    readonly = "readonly"
    read_write = "read-write"


class AccountConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    imap_host: str = "127.0.0.1"
    imap_port: int = 1143
    smtp_host: str = "127.0.0.1"
    smtp_port: int = 1025
    # The Bridge IMAP/SMTP login (the primary account address). Same across all workspaces.
    username: str
    # Default sender identity for newly composed drafts. Use this to draft *as* an alias
    # rather than the primary account. If unset, falls back to `username`. Replies prefer
    # whichever workspace alias the original was addressed to (see ProtonMailClient).
    from_address: str | None = None
    # Pin Proton Bridge's TLS certificate by SHA-256 fingerprint (hex, colons
    # optional). The server refuses to connect — before sending credentials — if Bridge
    # presents a different cert, or if this is unset (see unpinned_error). It stays optional
    # here because `protonbound --show-cert --workspace <file>`, which captures it, has to
    # load the file first.
    bridge_cert_sha256: str | None = None

    @field_validator("bridge_cert_sha256")
    @classmethod
    def _normalize_cert_fingerprint(cls, value: str | None) -> str | None:
        if value is None:
            return None
        norm = value.replace(":", "").replace(" ", "").strip().lower()
        if not re.fullmatch(r"[0-9a-f]{64}", norm):
            raise ValueError(
                "bridge_cert_sha256 must be a SHA-256 fingerprint (64 hex chars, colons "
                "optional)"
            )
        return norm


def is_this_computer(host: str) -> bool:
    """True only for ``localhost`` or a literal loopback address; no name is ever looked up,
    so anything unusual counts as another computer."""

    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def unpinned_error(pin: str | None) -> str | None:
    """Why Bridge must not be connected to, or None if it may be.

    Bridge's certificate is self-signed, so only a pin shows that the answer came from Bridge
    and not from another program, here or on the network, collecting its password.
    """

    if pin:
        return None
    return (
        "Bridge was not contacted, because its certificate is not pinned in the workspace file. "
        "The user needs to run `protonbound --show-cert --workspace <file>` with Bridge running, "
        "add the bridge_cert_sha256 line it prints under 'account:', and restart ProtonBound"
    )


class ScopeConfig(BaseModel):
    """What the agent may *read*. Deny-by-default, combination (AND) semantics."""

    model_config = ConfigDict(extra="forbid")

    # Allowed source mailboxes (folders + labels). Required and non-empty: an empty
    # allow-list means the agent sees nothing, so we make that explicit, not accidental.
    sources: list[str]
    # Curation gate, ANDed with sources: when true only starred messages are in scope.
    require_starred: bool = False
    # Optional address allow-list, ANDed with sources. Empty => sources alone gate.
    addresses: list[str] = Field(default_factory=list)
    # Optional limits on when mail arrived, ANDed with the rest: on or after `since`, and before
    # `before` (midnight on this computer), or within the last `max_age_days`.
    since: date | None = None
    before: date | None = None
    max_age_days: int | None = Field(default=None, strict=True, gt=0, le=36_500)

    @property
    def limits_dates(self) -> bool:
        return any(v is not None for v in (self.since, self.before, self.max_age_days))

    @field_validator("since", "before", "max_age_days", mode="before")
    @classmethod
    def _date_limit_given(cls, value: object, info: ValidationInfo) -> object:
        # Runs only when the key is present, where blank must not quietly mean "no limit".
        if value is None:
            raise ValueError(f"{info.field_name} is present but blank; set it or remove the key")
        if info.field_name != "max_age_days" and not isinstance(value, date | str):
            raise ValueError(f"{info.field_name} must be a date such as 2026-01-31")
        return value

    @model_validator(mode="after")
    def _possible_dates(self) -> ScopeConfig:
        for name in ("since", "before"):
            value = getattr(self, name)
            if value and not 1971 <= value.year <= 2999:  # Windows can't convert all others
                raise ValueError(
                    f"{name}: {value} must be from 1971 to 2999. For no limit, remove the key"
                )
            if value and self.max_age_days:
                raise ValueError(f"max_age_days can't be combined with {name}; use one or the other")
        if self.since and self.before and self.since >= self.before:
            raise ValueError("since must be earlier than before, or no mail could match")
        return self

    @field_validator("sources")
    @classmethod
    def _sources_non_empty(cls, value: list[str]) -> list[str]:
        if not value:
            raise ValueError(
                "scope.sources must be a non-empty allow-list (scope is deny-by-default)"
            )
        return value


class WriteTargets(BaseModel):
    """Named system mailboxes used as write destinations only (not read scope)."""

    model_config = ConfigDict(extra="forbid")

    drafts: str | None = None
    trash: str | None = None


#: Canonical catalog of every tool the server can expose, mapped to the capability gate that
#: is its hard prerequisite:
#:   "read"   — always permitted (a workspace always has read scope);
#:   "write"  — requires ``permission: read-write``;
#:   "delete" — requires ``allow_delete`` (and a trash target);
#:   "send"   — requires ``allow_smtp`` (and the smtp module present, checked at build time).
#: The deny-first ``tools:`` allow-list may name only tools whose prerequisite the config
#: already satisfies; it *selects* among permitted tools, it never grants a capability.
#: ``server.build_server`` registers exactly the named tools, and ``test_tool_surface`` asserts
#: this catalog never drifts from the tools the server actually defines.
TOOL_GATES: dict[str, str] = {
    "get_workspace_info": "read",
    "list_folders": "read",
    "digest": "read",
    "get_thread": "read",
    "get_message": "read",
    "search_mail": "read",
    "save_attachment": "save",
    "draft_reply": "write",
    "draft_forward": "write",
    "save_draft": "write",
    "update_draft": "write",
    "set_read": "write",
    "set_star": "write",
    "move_message": "write",
    "set_label": "write",
    "delete_message": "delete",
    "send_draft": "send",
}


#: File types save_attachment can check, and so the only ones it can be allowed to save.
SAVEABLE_TYPES = ("pdf", "docx", "xlsx", "pptx", "odt", "ods", "odp", "txt", "csv")


class SaveAttachments(BaseModel):
    """Where, and for how long, save_attachment may put files on this computer."""

    model_config = ConfigDict(extra="forbid")

    # Files go in an "untrusted-attachments" folder inside this one.
    folder: str
    types: list[
        Literal["pdf", "docx", "xlsx", "pptx", "odt", "ods", "odp", "txt", "csv"]
    ] = Field(default_factory=lambda: list(SAVEABLE_TYPES), min_length=1)
    keep_hours: int = Field(default=24, gt=0)

    @field_validator("folder")
    @classmethod
    def _folder_is_absolute(cls, value: str) -> str:
        path = Path(value).expanduser()
        if not path.is_absolute():
            raise ValueError("save_attachments.folder must be a full path")
        return str(path)


def _has_system_log() -> bool:
    return _PLATFORM != "darwin" and (_PLATFORM == "win32" or JOURNAL.exists())


class AuditLog(BaseModel):
    """Where tool calls are recorded (see :mod:`protonbound.audit`)."""

    model_config = ConfigDict(extra="forbid")

    # The Windows Event Log or the Linux journal: erased only with administrator rights, but the
    # system decides how long entries last. Not offered on macOS, where it is untested.
    system: bool = Field(default_factory=_has_system_log)
    # This workspace's own files, kept for 90 days: true for the usual folder, or a full path.
    # On by default only where there is no system log.
    local: bool | str = Field(default_factory=lambda: not _has_system_log())
    # When the log can't be written: false carries on with a warning; true allows only reading.
    read_only_if_log_fails: bool = False

    @model_validator(mode="after")
    def _usable(self) -> AuditLog:
        if isinstance(self.local, str) and not Path(self.local).expanduser().is_absolute():
            raise ValueError("audit_log.local must be true, false or a full path")
        if self.system and _PLATFORM == "darwin":
            raise ValueError("audit_log.system is not available on macOS; use 'local: true'")
        if self.read_only_if_log_fails:
            if not (self.system or self.local):
                raise ValueError("audit_log.read_only_if_log_fails needs a log to be turned on")
            if not self.local and _PLATFORM != "win32":
                raise ValueError(
                    "audit_log.read_only_if_log_fails also needs 'local: true' on this system, "
                    "because its journal does not confirm that an entry was saved"
                )
        return self


class MailConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    permission: Permission
    scope: ScopeConfig
    write_targets: WriteTargets = Field(default_factory=WriteTargets)
    # Folders and labels mail can be filed into but that are never opened, so what is in them can't
    # be read, changed or taken out again. Folders in scope.sources can always be moved into.
    move_to: list[str] = Field(default_factory=list)
    # Whether delete_message is offered (moves to write_targets.trash).
    allow_delete: bool = False
    # Whether drafts may attach arbitrary *local files* by path. Off by default: re-attaching
    # a file already on in-scope mail is always allowed, but reading the local filesystem is
    # an extra surface the workspace owner must deliberately opt into.
    allow_local_attachments: bool = False
    # Optional: the only folders (and their subfolders) those files may come from. Unset => any
    # file on this computer. Ignored while allow_local_attachments is false.
    local_attachment_folders: list[str] | None = None
    # Lets save_attachment copy attachments to a folder on this computer, for other tools to
    # read. Unset => the tool can't be enabled and no mail content is ever written to disk.
    save_attachments: SaveAttachments | None = None
    # Per-attachment size ceiling in megabytes (Proton's own message limit is ~25 MB total).
    max_attachment_mb: int = Field(default=25, gt=0)
    # Ceiling on all of one draft's attachments together.
    max_total_attachment_mb: int = Field(default=25, gt=0)
    # How much mail one tool call may put in front of the model. Anything held back is always
    # reported in the result, and stays reachable through `offset` or get_message.
    max_body_chars: int = Field(default=20_000, gt=0)  # one message body
    max_thread_chars: int = Field(default=60_000, gt=0)  # all bodies in one get_thread
    max_results: int = Field(default=50, gt=0)  # rows per listing, messages per thread
    # Enable outbound SMTP send via Bridge. Off by default: when False, smtplib is never
    # imported and the send tool is never registered, so the agent is structurally blind to
    # any send capability. Set True only in workspaces where human-supervised sending is
    # intentional and accepted.
    allow_smtp: bool = False
    # Optional allow-list of who send_draft may deliver to (every To/Cc/Bcc address must match):
    # "user@domain", "@domain" (that exact domain) or "@*.domain" (its subdomains). Unset =>
    # any recipient; an empty list => none. Drafting is never restricted by this.
    send_to: list[str] | None = None
    # How new draft bodies are saved. Bridge keeps and sends one version only, so this decides
    # what recipients get: "plain" text, or "formatted" (HTML). The model supplies plain text
    # either way and can't choose. Editing other fields of a draft never converts its body.
    draft_format: Literal["plain", "formatted"] = "plain"
    # Optional, workspace-defined plain-text signature. When set, the draft/send tools can
    # append it beneath the message (separated by the RFC 3676 "-- " delimiter). The text is
    # appended verbatim by code — the model never authors or edits it, it only passes a bool
    # choosing whether to include it. Unset => no signature is ever added.
    signature: str | None = None
    # Optional, workspace-defined drafting voice/style guidance. When set on a read-write
    # workspace it is rendered into the always-on server ``instructions`` (next to the draft
    # guidance), so every reply composed here is authored in this voice. Keep it to *how* to
    # write (tone, sign-off, CC policy) — *when* to use the workspace belongs in ``description``.
    # Unset => no voice line is added.
    voice: str | None = None
    # Records every tool call, never what the mail says. `false` turns it off.
    audit_log: AuditLog = Field(default_factory=AuditLog)
    # Explicit allow-list of the exact tools to expose to the model. DENY-FIRST: the surface is
    # exactly the tools named here and nothing else — not even get_workspace_info unless listed.
    # The default is an empty list, so a workspace that names no tools exposes none (the safe
    # default). A name may appear only if its prerequisite capability is enabled (see
    # TOOL_GATES): the list *narrows* what the permission tier + allow_* flags permit, it never
    # grants a capability. So the live surface is always (tier/flag-permitted) ∩ (this list).
    tools: list[str] = Field(default_factory=list)

    @property
    def size_limits(self) -> dict[str, int]:
        """The ceilings worth telling the model about (see get_workspace_info)."""

        return {
            "max_body_chars": self.max_body_chars,
            "max_thread_chars": self.max_thread_chars,
            "max_results": self.max_results,
            "max_total_attachment_mb": self.max_total_attachment_mb,
        }

    @field_validator("audit_log", mode="before")
    @classmethod
    def _audit_log_switch(cls, value: object) -> object:
        if value is None:
            raise ValueError("audit_log is present but blank; use false to turn it off")
        if value is False:
            return {"system": False, "local": False}
        return {} if value is True else value

    @field_validator("move_to", mode="before")
    @classmethod
    def _move_to_not_blank(cls, value: object) -> object:
        if value is None:
            raise ValueError("move_to is present but blank; list a folder or remove the key")
        return value

    @model_validator(mode="after")
    def _usable_move_to(self) -> MailConfig:
        taken = {s.casefold() for s in self.scope.sources}
        targets = {t.casefold() for t in (self.write_targets.drafts, self.write_targets.trash) if t}
        for name in self.move_to:
            if not _MOVE_TO_RE.fullmatch(name):
                raise ValueError(
                    f"move_to: {name!r} must be INBOX, Archive, or a name starting with 'Folders/' "
                    "or 'Labels/'"
                )
            if name.casefold() in taken:
                raise ValueError(
                    f"move_to: {name!r} is also in scope.sources. Mail can already be moved there; "
                    "list it in only one, depending on whether it may be read"
                )
            if name.casefold() in targets:
                raise ValueError(f"move_to: {name!r} is also set under write_targets")
        for name in _SHOWS_EVERYTHING:
            if self.move_to and name.casefold() in taken:
                raise ValueError(
                    f"move_to can't be used with {name!r} in scope.sources, which would still show "
                    "mail after it was filed"
                )
        return self

    @field_validator("send_to", mode="before")
    @classmethod
    def _send_to_not_blank(cls, value: object) -> object:
        # Runs only when the key is present. A bare `send_to:` (every entry commented out) is
        # null in YAML; treating that as "unset" would silently open sending to anyone.
        if value is None:
            raise ValueError(
                "send_to is present but blank; use [] to block all sends, or remove the key "
                "to allow any recipient"
            )
        return value

    @field_validator("send_to")
    @classmethod
    def _normalize_send_to(cls, value: list[str]) -> list[str]:
        entries = [entry.strip().lower() for entry in value]
        for entry in entries:
            if not _SEND_TO_RE.fullmatch(entry):
                raise ValueError(
                    f"send_to entry {entry!r} must be 'user@domain', '@domain' or '@*.domain'"
                )
        return entries

    @model_validator(mode="after")
    def _usable_attachment_folders(self) -> MailConfig:
        if self.allow_local_attachments and "local_attachment_folders" in self.model_fields_set:
            folders = self.local_attachment_folders
            if not folders:  # blank must not quietly mean "anywhere"
                raise ValueError(
                    "local_attachment_folders is present but empty; list at least one folder, or "
                    "remove the key to allow files from anywhere on this computer"
                )
            for folder in folders:
                if not Path(folder).expanduser().is_absolute():
                    raise ValueError(f"local_attachment_folders: {folder!r} must be a full path")
        return self

    @model_validator(mode="after")
    def _require_targets(self) -> MailConfig:
        if self.permission is Permission.read_write and not self.write_targets.drafts:
            raise ValueError(
                "write_targets.drafts is required when permission is 'read-write'"
            )
        if self.allow_delete and not self.write_targets.trash:
            raise ValueError(
                "write_targets.trash is required when allow_delete is true"
            )
        return self

    @model_validator(mode="after")
    def _validate_tool_allowlist(self) -> MailConfig:
        """The ``tools:`` allow-list must name real tools whose prerequisite is already enabled.

        This keeps the list a pure *selection* of permitted tools: it cannot name a tool the
        tiers/flags don't permit (which would be a silent no-op or, worse, read as granting a
        capability). Unknown names are rejected too, so a typo fails loudly rather than silently
        dropping a tool the owner meant to expose. An empty list is valid — it exposes nothing.
        """

        unknown = [t for t in self.tools if t not in TOOL_GATES]
        if unknown:
            raise ValueError(
                f"tools allowlist names unknown tool(s) {unknown}; valid names are "
                f"{sorted(TOOL_GATES)}"
            )
        for tool in self.tools:
            gate = TOOL_GATES[tool]
            if gate == "write" and not self.can_write:
                raise ValueError(
                    f"tools allowlist includes {tool!r}, which needs 'permission: read-write'"
                )
            if tool == "update_draft" and not self.write_targets.trash:
                # An edit replaces the draft, so without Trash the old version would be lost.
                raise ValueError(
                    "tools allowlist includes 'update_draft', which needs write_targets.trash "
                    "so that replaced drafts can be recovered"
                )
            if gate == "delete" and not self.allow_delete:
                raise ValueError(
                    f"tools allowlist includes {tool!r}, which needs 'allow_delete: true'"
                )
            if gate == "save" and not self.save_attachments:
                raise ValueError(
                    f"tools allowlist includes {tool!r}, which needs 'save_attachments:' to be set"
                )
            if gate == "send" and not self.allow_smtp:
                raise ValueError(
                    f"tools allowlist includes {tool!r}, which needs 'allow_smtp: true'"
                )
        return self

    @property
    def can_write(self) -> bool:
        return self.permission is Permission.read_write

    def exposes(self, tool: str) -> bool:
        """Whether ``tool`` is selected by the deny-first allow-list. Only names present in
        ``tools`` pass; an empty list exposes nothing. Prerequisite gating (read-write /
        allow_delete / allow_smtp) is applied separately in build_server, so the live surface
        is the intersection of the two."""

        return tool in self.tools


class WorkspaceMeta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    description: str
    account: AccountConfig

    @field_validator("name")
    @classmethod
    def _name_is_safe_slug(cls, value: str) -> str:
        if not _SAFE_NAME_RE.fullmatch(value):
            raise ValueError(
                f"workspace name {value!r} must be a slug (letters, digits, '-' or '_', "
                "starting alphanumeric). It becomes the MCP server id 'protonbound-<name>' "
                "and the tool-name prefix, which break on spaces or other characters. Put any "
                "display/stage name in 'description' instead."
            )
        return value


class Workspace(BaseModel):
    """A fully loaded workspace: metadata + mail config + its on-disk location."""

    model_config = ConfigDict(extra="forbid")

    meta: WorkspaceMeta
    mail: MailConfig
    path: Path

    @model_validator(mode="after")
    def _send_identity_in_scope(self) -> Workspace:
        """A send-enabled workspace may only send *as* one of its in-scope addresses.

        When ``allow_smtp`` is on and ``scope.addresses`` declares the workspace's own
        aliases, the configured sender (``from_address`` else ``username``) must be one of
        them — so e.g. a 'career' workspace can never send from the 'comedy' alias. With no
        ``scope.addresses`` there is nothing to restrict against, so the check is skipped.
        """

        if not self.mail.allow_smtp or not self.mail.scope.addresses:
            return self
        # Local import: scope imports from config, so importing it at call time (not module
        # load) avoids a circular import while reusing the one canonical address normaliser.
        from .scope import normalize_address

        sender = self.meta.account.from_address or self.meta.account.username
        allowed = {normalize_address(a) for a in self.mail.scope.addresses}
        if normalize_address(sender) not in allowed:
            raise ValueError(
                f"account sender {sender!r} is not within scope.addresses "
                f"{self.mail.scope.addresses!r}: a send-enabled (allow_smtp) workspace may "
                "only send as one of its in-scope addresses. Set account.from_address to one "
                "of them."
            )
        return self


def _read_yaml(path: Path) -> dict:
    if not path.is_file():
        raise FileNotFoundError(f"Missing required config file: {path}")
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ValueError(f"Config file {path} must contain a YAML mapping at its root")
    return data


def load_workspace(path: str | Path) -> Workspace:
    """Load and validate a workspace YAML file into a :class:`Workspace`.

    ``path`` is the workspace file (``workspaces/<name>.yaml``): ``name``/``description``/
    ``account`` at the top level and the permission/scope settings under a ``mail:`` key.
    """

    file = Path(path).expanduser().resolve()
    if not file.is_file():
        raise FileNotFoundError(f"Workspace file not found: {file}")

    data = _read_yaml(file)
    if "mail" not in data:
        raise ValueError(f"{file.name} must contain a 'mail:' section")
    mail_data = data.pop("mail")
    if not isinstance(mail_data, dict):
        raise ValueError(f"{file.name} 'mail:' section must be a mapping")

    meta = WorkspaceMeta(**data)  # extra="forbid" rejects stray top-level keys
    mail = MailConfig(**mail_data)
    return Workspace(meta=meta, mail=mail, path=file)
