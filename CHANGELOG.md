# Changelog

## 0.3.0 (January 2027)

Adds an audit log, draft forwards, date limits and move-only folders, and requires Bridge's certificate to be
pinned.

### Action required when upgrading

- Every workspace must have Bridge's certificate pinned in `bridge_cert_sha256`, including when Bridge is
  on the same computer. Without it, every mail request is refused and the message says what to do.
  Workspaces made with `--setup` already have it. For others, see
  [Pin Bridge's certificate](docs/configuration.md#pin-bridges-certificate).
- Tool calls are now recorded in an [audit log](docs/configuration.md#audit-log). To turn it off, set
  `audit_log: false`.

### Added

- `audit_log`: records every tool call in the Windows Event Log or Linux journal, in files of the
  workspace's own, or both. It never records what the mail says. `read_only_if_log_fails` allows only
  reading while the log can't be written.
- `draft_forward`: saves a copy of an email and its attachments to Drafts. The AI chooses only which email;
  you add the recipient. Off until listed under `tools`.
- `since`, `before` and `max_age_days` under `scope`: limit what the AI can see by when it arrived.
- `move_to`: folders and labels the AI can file mail into but never read.
- `set_read`, `set_star`, `move_message` and `set_label` take up to 25 emails at a time. Their
  `message_id` input is now the list `message_ids`.
- `--audit-id`: shows how the audit log names an email.
- `local_attachment_folders`: limits which folders local files may be attached from.

### Security

- `set_label` no longer accepts a folder. Adding one could move the email without saying so.
  Removing one took the email out of that folder even with deletion off, and could delete it permanently if
  Trash or Drafts was among your `sources`.
- Changing an email now checks it is still in scope, as reading already did. Before, in a workspace with
  `require_starred`, the AI could change an email after you removed its star, and star it again to read it.
- Bridge is never contacted unless its certificate is pinned, so another program on the same computer can
  no longer pose as Bridge and collect its password.
- On Windows, a file on a network path can't be attached unless its folder is listed. Opening one can
  give the user's hashed Windows credentials to that server.

### Changed

- [How ProtonBound is tested](docs/testing.md) links each promise to its tests and says what is not tested.
- The documentation now says plainly that ProtonBound's limits do not hold against an AI that can also run
  commands or edit files as you, and advises against connecting it to one.
- Getting started is shorter and covers giving the AI your whole mailbox. Writing the workspace file by hand
  and installing with pip have moved to their own page.
- A server without a pinned certificate now starts and explains the problem in the AI application. It
  previously exited if Bridge was on another computer.
- `--check` reports a missing pin as a failure.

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
