# Security model

What ProtonBound protects against, where each protection is in the code, and **what it cannot do**. For
a short version, see [Why this project](README.md#why-this-project)

## In brief

ProtonBound assumes that a malicious email will one day fool the AI, and limits what happens next. With
the default settings, a fooled AI:

- **can** read mail in the folders you allowed (and everything it reads goes to your AI provider)
- **can** write misleading drafts, and mark, move or label mail in those folders, if you gave it those
  tools
- **cannot** send email, see other folders, permanently delete received mail, or read files on your
  computer through ProtonBound

If the same AI has other tools, such as a web browser, it can misuse those too. ProtonBound cannot stop
that.

## Threat model

The primary adversary is **indirect prompt injection**: every message body, subject, and
sender string is text an outsider chose, and an agent reading your mail can be steered by a
malicious message into misusing its tools. Secondary concerns are **scope escape** (touching
mail the workspace shouldn't see), **protocol injection** (IMAP/header), **credential
exposure**, and **local-file exfiltration**.

The design goal is therefore not "trust the model" but **bound what a fully-hijacked agent
can do** to the mailbox. It cannot stop an agent from misleading the user, or from leaking mail it
has read through its other tools.

## Trust boundaries

| Party | Trusted? |
|---|---|
| The workspace owner editing YAML / running the CLI | Trusted (sets the policy) |
| The host OS, Proton Bridge, the OS keyring | Trusted (out of scope to defend) |
| The LLM / MCP client | **Untrusted** — may be hijacked by injected content |
| Email content (bodies, subjects, senders, attachments) | **Untrusted** — passive data only |

## Enforced invariants

Each is enforced in code, not by prompting.

### 1. The server cannot send mail unless the owner opts in — and is structurally blind to sending otherwise
By default (`allow_smtp: false`) no send tool is registered and `smtplib` is never imported:
the agent has no knowledge of any send capability, so what a hijacked agent writes through this server
can only be a **draft the human reviews**, never a sent email. Sending is a deliberate,
launch-time opt-in the agent cannot reach over MCP (`allow_smtp: true`), which is the *only*
condition under which the send tool (`send_draft`) is registered and `smtp.py` — the sole module
that touches `smtplib` — is lazily imported. Even then a runtime `PermissionError` guard is the
first line of the send function, so the boundary holds even if a future refactor broke the
registration gate. The SMTP transport checks the pinned certificate after
STARTTLS and fails closed before credentials are sent (see #9).

The single send tool is `send_draft`, which takes **only an opaque `draft_id`**: it sends the
referenced draft's stored content and removes it from Drafts on success. The only header changes
are stripping `Bcc` and, for a reply drafted this session, restoring the reply headers Bridge drops
(held in memory only; Bridge-internal ids planted by a sender are discarded). There is
deliberately **no content-taking send tool** — with no recipient/body parameters, an injected
instruction cannot smuggle arbitrary mail through the send call. At most it can send a draft that
already exists in Drafts (composed via `save_draft`/`draft_reply`/`draft_forward`/`update_draft`) and is visible
for human review. `Bcc` recipients on the draft are delivered via the envelope but stripped from
the transmitted message (RFC 5322 §3.6.3).

For a guarantee independent of config, the owner can **physically delete `smtp.py`** (the sole
module importing `smtplib`). The server detects its absence at startup via
`importlib.util.find_spec` — which locates without importing, so the check never pulls in
`smtplib` — and then runs exactly as if `allow_smtp: false`: the send tool is unregistered,
`can_send` is reported false, and the instructions advertise never-sends, even if the YAML
still says `allow_smtp: true` (a one-line stderr notice flags the mismatch). With no module
present there is simply no send code in the package; this is a stronger, **non-config** kill
switch that an injected instruction or a YAML edit cannot undo.
*Where:* `src/protonbound/server.py` (`_smtp_module_available` presence check, conditional `send_draft` registration + in-function guard); `src/protonbound/smtp.py` (lazy `smtplib`, cert pin); `tests/test_tool_surface.py::test_only_smtp_module_imports_smtplib`, `::test_smtplib_not_loaded_with_smtp_disabled`, `::test_deleted_smtp_module_disables_send_despite_allow_smtp`, `::test_building_send_enabled_server_does_not_import_smtplib`.

### 2. Reads and writes are deny-by-default scoped
A message is in scope only if it lives in an allowed source mailbox **and** (if configured)
matches the address allow-list **and** (if `require_starred`) is starred **and** (if dates are set)
arrived within them. Arrival is the server's date (`INTERNALDATE`), never the sender's `Date` header, and
mail without one is out of scope. Every id-addressed
operation on an email re-checks the live message first, so an id stops working once the user moves the
email away or removes a star that is required. What the agent has already read cannot be taken back.

Mail can be moved only into the sources or the `move_to` folders. Those are never opened: `_select`, which
every read and change goes through, refuses them. One call can change at most 25 emails, or 10 when filing
into `move_to`, and each is checked separately.

**Outbound identity is scoped too:**
when `allow_smtp` and `scope.addresses` are both set, a send may only go out *as* one of those
addresses — validated at launch (the workspace refuses to load otherwise) and re-checked at
send time. The model has no parameter to choose or override the sender.
*Where:* `src/protonbound/scope.py` (`message_in_scope`, `assert_source_in_scope`,
`assert_sendable_from`); `config.py` (`Workspace._send_identity_in_scope`); re-checked in
`get_message`, `draft_reply`, `draft_forward`, `_require_changeable` (every change to an email), `prepare_draft_send` (the send path), etc.

### 3. Capabilities are absent unless enabled
Write tools exist only in `read-write` workspaces; `delete_message` only when `allow_delete`;
local-file attachments only when `allow_local_attachments`. A disabled capability is **not in
the tool schema**, so the model cannot call it — and the toggles live in launch-time config
the agent cannot reach over MCP.

The LLM-facing surface is pinned **deny-first** by the workspace's `tools:` list: only the named
tools are registered — nothing implicit, not even `get_workspace_info` unless listed. The field
defaults to an empty list, so a workspace that names no tools exposes none (the safe default). The
list can only *narrow* — a tool may be named only if its prerequisite capability is already enabled
(write tools need `read-write`, `delete_message` needs `allow_delete`, `send_draft` needs
`allow_smtp`, `save_attachment` needs `save_attachments`), so the exposed surface is always `(tier/flag-permitted) ∩ (tools list)` and the list
can never grant a capability or bypass a gate. An unknown or unsatisfiable name fails validation at
load time. The canonical tool↔prerequisite catalog (`config.TOOL_GATES`) drives both validation and
registration, and a test asserts it matches the tools `build_server` actually registers.
*Where:* `src/protonbound/server.py` (conditional `@mcp.tool()` registration via `_register` +
the allow-list filter); `src/protonbound/config.py` (`TOOL_GATES`, `MailConfig._validate_tool_allowlist`,
`MailConfig.exposes`); `tests/test_tool_surface.py::test_full_surface_matches_tool_catalog`,
`::test_allowlist_exposes_exactly_the_listed_tools`, `::test_allowlist_still_intersects_hard_gates`.

### 4. Message ids are opaque, integrity-checked, and unforgeable-by-guessing
Ids encode a mailbox **index + UID + CRC**, base64url. Decoding validates the UID is numeric,
the index is in range, and the CRC matches — so sequential-id guessing or a tampered token is
rejected before any IMAP call, and a stale id from a changed mailbox set fails loudly instead
of resolving to the wrong box. In addition, a **session whitelist** records only the ids
actually handed back by a list/thread/search pass, and every by-id tool rejects an id that
is not on it — so an id must be *obtained*, not guessed or reused across sessions. That includes
the `from_message` id used to re-attach a file. Thread ids are a per-session keyed digest of the
thread's root Message-ID, so the sender-chosen Message-ID itself never reaches the model.
*Where:* `src/protonbound/mail.py` (`_MailboxIndex.encode`/`decode`, `_issue`/`_require_issued`).

### 5. Sender-written content is fenced as untrusted data
`get_message` wraps the body in an explicit `<untrusted-email-content>` boundary with a
security note, and defangs any attempt by the body to forge that boundary, including near-miss
spellings (extra whitespace, attributes, invisible characters). The destructive
tool's description tells the agent to get human confirmation if a deletion was *suggested by
email content*.
Subjects and attachment names carry the same tag (on one line, length-bounded), as does any
address unusual enough to hold prose; ordinary addresses stay bare. Dates are re-rendered from
their parsed value, and malformed attachment types are replaced, so neither can carry free text.
Attachment contents, including those of an attached email, are never returned as the body, so a
sender cannot use one to replace the message the user sees (`mail.py`, `_body_parts`).
When `get_thread` folds a conversation it omits only quoted history, and marks where. Thread
headers are forgeable, so text a sender wrote themselves is never dropped for matching an earlier
message: a spoofed email cannot erase words from a genuine one.
*Where:* `src/protonbound/mail.py` (`_wrap_untrusted_body`, `_fold_thread`, `fence_field`, `fence_odd_address`, `_clean_date`); `tests/test_untrusted_fields.py`; `delete_message` description in `server.py`.

One tool call can show only so much mail (`max_body_chars`, `max_thread_chars`, `max_results`), so
a huge email or a flood of them cannot crowd out the user's instructions in a single result. The
model cannot raise these limits. Cuts are always reported, in a field outside the fenced body where
a sender cannot forge it, and the rest stays readable in further calls.
*Where:* `src/protonbound/mail.py` (`digest`, `get_thread`, `get_message`, `search_mail`); `tests/test_size_limits.py`.

Text a person could not see in the original is removed before the model gets it: hiding styles
(inline or in a `<style>` block), unreadably small or off-screen text, text the colour of its
background, page titles and link tooltips, and invisible Unicode characters. `hidden_text_note`
reports how much was removed from a message's HTML. This is a filter for common tricks, not a browser: it errs towards
keeping text, so some hidden text can still get through and the fence remains the main defence.
*Where:* `src/protonbound/visible.py`; `tests/test_hidden_text.py`.

### 6. Protocol injection is blocked
Model- and config-supplied strings that reach IMAP are escaped and **reject CR/LF**: mailbox
names (`_quote_mailbox`), the `from_addr` search term, and the numeric-UID check. So a value
like `x@y"\r\nA1 DELETE INBOX` is refused, not executed. Subjects and filenames are decoded to one
plain line, and a draft is refused if its written headers differ from those composed, so an encoded
line break in a received subject cannot add a hidden `Bcc` to a reply.
*Where:* `src/protonbound/mail.py` (`_imap_quoted`, `_search_criteria`, `_MailboxIndex.decode`).

### 7. Reads never mutate mailbox state
Every fetch uses IMAP `BODY.PEEK[...]`, so reading does not clear the unread flag.
*Where:* `src/protonbound/mail.py` (`_fetch_message`, `_fetch_headers`); `tests/test_client.py::test_reading_never_marks_mail_as_read`.

### 8. No local-filesystem or shell surface
The MCP schema exposes mail tools only — no `exec`/`eval`, shell, or directory-navigation
tools. Outgoing attachments default to **re-attaching files already on in-scope mail**;
reading a **local file** is an explicit opt-in (`allow_local_attachments`) with a
size cap (`max_attachment_mb`), and `local_attachment_folders` can confine it to chosen folders.
Links, junctions and `..` are resolved before that check. On Windows, network and device paths outside
the listed shares are refused from their text alone, because merely opening one can send the user's
hashed credentials to that server. All of a draft's attachments together are capped too
(`max_total_attachment_mb`).

Writing to disk is a second opt-in. With `save_attachments` set, `save_attachment` copies one
attachment of an in-scope message into `<folder>/untrusted-attachments`:

- The model supplies only a message id and an index. The folder and allowed types are
  launch-time config, and the saved name is rebuilt from letters and digits with an
  `UNTRUSTED-` prefix, so no name can leave the folder, and nothing is overwritten.
- Only `pdf`, `docx`, `xlsx`, `pptx`, `odt`, `ods`, `odp`, `txt` and `csv` can ever be allowed,
  and the contents must match: a PDF header and end marker; an intact Microsoft Office or
  OpenDocument archive that declares that exact type, with no macros, ActiveX, encryption or
  excessive unpacked size; or text without binary data.
- At most 50 files are kept, each for `keep_hours` (default 24).

This is **not a malware scan**, and links, embedded objects and PDF scripts are not looked for.
ProtonBound never parses the document itself, so the risk of opening it moves to the program
that does. The saved file also leaves ProtonBound's scope and fence: any program or agent session
with access to the folder can read it, and only its name and the tool's notice say it is untrusted.
*Where:* `src/protonbound/server.py` tool list; `mail.py` (`_resolve_attachment`); `local_files.py`; `saving.py`.

### 9. Secrets stay out of the repo, and the Bridge channel is cert-pinned
The Bridge password is read from the **OS keyring** (preferred) or the
`PROTONBOUND_BRIDGE_PASSWORD` env var — never from a committed file. Both transports use
STARTTLS and compare the presented cert with `account.bridge_cert_sha256`. The connection
**fails closed before credentials are sent** on mismatch — on the
IMAP read path and, when `allow_smtp` is enabled, on the SMTP send path too. This defeats a
local TLS-interception proxy on the loopback. The fingerprint is captured with
`protonbound --show-cert`.

A pin is **required wherever Bridge runs**: without one, neither transport opens a connection and the
password is not looked up. The server still starts, so that the AI application can show what to do.
Only `--show-cert`, `--setup` and `--check` contact Bridge without a pin, to read its certificate; none
of them signs in until a pin is set or, in `--setup`, accepted.

The first capture trusts whatever is answering at that moment, so a program already posing as Bridge
then would be pinned instead.
*Where:* `config.py` (`unpinned_error`); `src/protonbound/server.py` (`_password_provider`); `__main__.py` (`--set-password`); `mail.py` (`_verify_pinned_cert`, IMAP); `smtp.py` (`_verify_pinned_cert`, SMTP).

### 10. One workspace per process
Each server instance binds exactly one workspace, so the "career" agent cannot reach "comedy"
mail — isolation is structural, not policy.
*Where:* `src/protonbound/__main__.py`.

### 11. No local persistence of mail
ProtonBound keeps **no cache and no database** — no SQLite, no on-disk index, no copy of any
message. Reads go to Proton Bridge live; the only state is an in-memory IMAP connection and a
session-scoped id whitelist plus reply headers for drafted replies, all discarded when the process exits. Bridge already maintains
the local cache, so ProtonBound adds no second copy of your mail at rest to secure or leak —
kill the process and no message data is left behind it. (Signatures are config text, not mail.)

The one exception is opt-in: files saved by `save_attachment` (#8) stay until `keep_hours` has
passed **and** ProtonBound is next started or used. Deleting the folder removes them at once.
*Where:* `src/protonbound/mail.py` (lazy connection; `_issued_ids` is in-memory only);
`saving.py` (the only code that writes mail content to a file, and only when `save_attachments` is set).

The audit log (#13) is not mail: it holds the names of tools and folders, and keyed hashes.

### 12. Draft edits are recoverable, and redirected replies are reported
`update_draft` saves a replacement and moves the original to Trash; it never deletes it, and will not
run without a Trash folder. Just before the move it reads the original again. If that has changed or
gone, the user's version stays, the replacement goes to Trash and the edit fails. IMAP has no
lock, and a change made in Proton is invisible until Bridge has it, so a small gap remains.

`Reply-To` is chosen by the sender. It has to be honoured, since aliases and mailing lists rely on it,
but `draft_reply` returns a `recipient_warning` with every address used when they differ from `From`.
To, Cc and Bcc values from the model must read entirely as email addresses, or nothing is saved.
*Where:* `src/protonbound/mail.py` (`_retire_draft`, `_redirect_warning`, `_check_recipients`); `config.py` (`_validate_tool_allowlist`); `tests/test_draft_safety.py`.

### 13. Tool calls are recorded, without what the mail says
Every call that reaches ProtonBound is recorded, whether it succeeds, fails or is refused, and including
calls to tools the workspace does not offer. An entry holds the time, workspace, tool, outcome, a random
call number, the destination folder or label, and a keyed hash of each email's Message-ID. Folder and tool
names supplied by the model are recorded only if they match known ones, and nothing else it or a sender
wrote is recorded: no text, subjects, addresses, search terms, file names or error messages. Entries for
lists and searches do not say which emails were shown. Where only some of a list of emails were changed,
the entry names those and counts the rest. If the connection is lost during a change, that email is named
too and counted as unconfirmed. An entry names at most 200 emails and counts any others. Inputs that a tool
does not have are ignored, so they cannot add emails to its entry.

With `read_only_if_log_fails`, a tool that acts first records that it is starting, and does nothing if
that fails. Otherwise a failure is reported and work continues.

**It is a record, not a barrier.** ProtonBound runs as the user, so an agent with a shell can alter or
delete the local log. It can also add false entries to the system log, and enough entries push out old
ones, but erasing that log needs administrator rights. On Windows, other users of the computer can read
the system log, including the folder names. The hash key is in the OS keyring, which the user's own
programs can read. `--inspect` is run by the user and is not recorded.
*Where:* `src/protonbound/audit.py`; `tests/test_audit.py`.

## What it does not protect against

ProtonBound deliberately does **not** defend against these:

- **Your AI provider seeing your mail.** Whatever the assistant reads goes to the service behind your
  AI app, and Proton's encryption no longer covers it there. Limit `scope.sources` accordingly.
- **A human acting on a malicious draft.** In the default no-send posture the agent can only
  draft; if the human reviews a poisoned draft and clicks Send in Proton, that is outside the
  boundary. The fence (#5) and the draft-disclosure of recipients/attachments exist to make
  that review meaningful.
- **A human approving a malicious send.** When `allow_smtp: true`, the send tool's description
  requires explicit human confirmation of recipient and content, but that confirmation is a
  prompt-level mitigation, not a code-enforced one — a human who confirms a poisoned send is
  outside the boundary. Enable `allow_smtp` only where supervised sending is intended, and set
  `send_to` to bound in code who a hijacked agent could reach.
- **An agent that can run commands or edit files as you.** Every control on this page applies only to what
  an agent does through ProtonBound. With a shell, or a tool that writes files, it could change ProtonBound's
  code or the workspace file, or read the Bridge password and connect to Bridge directly. Reading mail also
  gives a malicious sender a way to try to make it do so. Connect ProtonBound to an app without such tools.
  A compiled or signed program would not change this, because the settings and the password would still be
  within reach.
- **Other programs reading the Bridge password.** The OS keyring keeps it out of files and away from other
  user accounts. It does not reliably keep it from programs running as you: on Windows, any of them can read it
  without a prompt. ProtonBound's entry is a copy of the password, saved under a name that is public in this code.
- **An agent with other tools.** They can send out mail it has read, independently of ProtonBound.
  With `allow_smtp: false` (default), ProtonBound contributes no send capability, so it only becomes an *autonomous* exfiltration
  path if a sibling tool can send; with `allow_smtp: true` ProtonBound itself is that path,
  gated only by the human-confirmation prompt.
- **Mail being hidden from you.** An agent that can move mail can be tricked into filing away something you
  needed to see, such as a security alert. With `move_to` it cannot find that email again for you. The
  audit log shows when and to which folder, but not which email.
- **Local files, if you allow them.** With `allow_local_attachments: true` and no
  `local_attachment_folders`, the model can name any file your account can read, and that file ends up in
  a draft. With folders listed, another program on your computer could still swap a file for a link
  between the check and the read, or place a hard link to another file in a listed folder.
- **Host / Bridge / keyring compromise.** A compromised machine or Bridge process is game over;
  ProtonBound trusts them.
- **Availability under huge scope.** `_MAX_SCAN_PER_SOURCE` bounds work, which can drop the
  oldest mail from a giant folder — a confidentiality-preserving cap, not an availability
  guarantee.

## Settings that change the protections

[Settings](docs/configuration.md) explains each one.

| Setting | Effect when enabled |
|---|---|
| `permission: read-write` | adds drafting + housekeeping tools (still no send) |
| `allow_smtp` | registers `send_draft` and imports `smtplib`; the agent can send a reviewed draft via Bridge (human-supervised) |
| `send_to` | with `allow_smtp`, `send_draft` refuses unless every To/Cc/Bcc address matches this list (addresses, `@domain`, `@*.domain`); unset allows any recipient |
| `move_to` | lets mail be filed into the listed folders and labels, which are never opened |
| `allow_delete` | adds `delete_message` (move to Trash) |
| `allow_local_attachments` | lets drafts read arbitrary local files (size-capped) |
| `local_attachment_folders` | with `allow_local_attachments`, confines those files to the listed folders |
| `audit_log` | where tool calls are recorded; `false` records nothing. `read_only_if_log_fails` blocks every tool but the reading ones while it can't be written |
| `save_attachments` | allows `save_attachment`, which writes checked attachments to one folder on this computer |
| `max_body_chars`, `max_thread_chars`, `max_results` | bound how much mail one tool call shows the model (defaults 20,000 / 60,000 / 50) |
| `require_starred` | narrows scope to starred messages only |
| `scope.since`, `scope.before`, `scope.max_age_days` | narrow scope to mail that arrived in a period. With `before` set to a past date, newly sent mail cannot reach the agent |
| `scope.addresses` | narrows read scope to mail involving those addresses (incl. BCC); with `allow_smtp`, also restricts the send-from identity to those addresses |
| `signature` | code appends this fixed text below drafts/sends when the tool's `append_signature` flag is set; the model never authors it |

Defaults are the conservative choice in every case.

## Extra hardening

You can run ProtonBound under a separate, low-privilege account on your computer that cannot read your
own files. We have not tested this, and the details differ between systems, so check that it does what
you expect before relying on it.
