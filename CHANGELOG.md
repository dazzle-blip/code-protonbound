# Changelog

## 0.2.0 (January 2027)

Hardens drafts, sending and the handling of untrusted mail, and adds controls over how much the agent
receives.

### Action required when upgrading

- Python 3.11.5 or newer is required.
- A workspace that lists `update_draft` must set `write_targets.trash`.
- A Bridge on another computer must have its certificate pinned in `bridge_cert_sha256`.
- Results now have size limits. The defaults can be changed in the workspace file.

### Security

- Subjects, attachment names and unusual addresses are fenced as untrusted, as well as message bodies.
- Text that imitates the fence is neutralised in more forms.
- Common kinds of hidden text are removed before the agent sees a message, and the removal is reported.
- A received subject can no longer add a hidden Bcc recipient to a reply.
- Thread ids are opaque and valid for one session. They were previously chosen by the sender.
- Attaching a file from another email requires a message id issued in the same session.
- A forged quotation can no longer hide text within a conversation.
- An attached email or unnamed file can no longer be shown in place of the message it arrived with.
- A Bridge on another computer is refused unless its certificate is pinned.
- Dependencies are updated, and the automated vulnerability check covers the versions actually
  installed.

### Added

- `--setup`: creates a restricted workspace by asking a few questions. It lists Bridge's folders, pins the
  certificate and never enables sending.
- `--check`: tests a workspace against Bridge, explains what fails, and reports whether sending is
  disabled, enabled or deleted.
- Installation with one command, using `uv tool install`.
- `send_to`: restricts who the agent can send to, by address, domain or subdomain.
- `save_attachment`: saves checked PDF, Microsoft Office, OpenDocument, TXT and CSV files for another
  program to open. Off by default.
- `draft_format`: plain or formatted drafts. Plain by default.
- `max_body_chars`, `max_thread_chars`, `max_results` and `max_total_attachment_mb`: limit how much is
  returned or attached at once.
- `offset` in `get_message`, `digest` and `search_mail`, to continue past a limit.
- A warning when a sender has directed replies to a different address.
- A warning when a reply may appear as a separate conversation.
- Documentation for settings, tools, AI applications, troubleshooting and development, and a revised
  comparison.

### Changed

- `update_draft` changes only what it is given. It keeps the sender, Cc, Bcc, reply headers, formatting
  and attachments.
- An edited draft's previous version goes to Trash and is never permanently deleted.
- If a draft is changed in Proton during an edit, the user's version is kept.
- A replaced draft that Bridge brings back is moved to Trash again.
- Draft recipients must be valid email addresses.
- `search_mail` returns the newest results first.
- The agent is told about attaching local files only when that is enabled.

### Fixed

- Replies sent with `send_draft` in the same session stay in their conversation.
- The first message of a conversation is no longer separated from its replies.
- Accented and emoji subjects and file names are readable and searchable.
- Malformed headers no longer stop a folder from being listed.
- `--inspect` no longer fails on Windows when its output is sent to another program.

## 0.1.0 (June 2026)

Initial version.

### Access control

- Deny-by-default scope: only listed folders and labels, optionally narrowed to starred mail or named
  addresses, including mail received by Bcc.
- Deny-by-default tools: only those listed in the workspace file.
- `readonly` and `read-write` permissions.
- One workspace per process.

### Mail

- Reading by conversation, with repeated quotations folded.
- Search by text, sender, recipient, date and read status.
- New drafts, replies and draft edits, saved for review.
- Marking, starring, moving and labelling within scope.
- Optional deletion, to Trash only.
- Attaching files from mail within scope, and optionally from the local computer.
- A signature added by code, and optional writing-style guidance, for each workspace.

### Sending

- Disabled by default, with the sending code not loaded.
- Limited to saved drafts once enabled.
- Removable by deleting `smtp.py`.

### Security

- Message bodies fenced as untrusted.
- Opaque message ids, valid for one session.
- Optional pinning of Bridge's certificate.
- Bridge password held in the operating system's password store.
- No local copy of mail.

### Tooling

- `--inspect`: shows exactly what the agent receives.
- `--set-password` and `--show-cert`.
