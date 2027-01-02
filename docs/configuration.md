# Settings

All settings are in the workspace file, such as `.protonbound/my-mail.yaml` in your home folder. **Everything is denied unless
that file allows it.** The agent cannot read or change the file through ProtonBound.

- **Restart your AI app after any change.** Settings are read only when ProtonBound starts.
- **Mistakes stop it starting.** An unknown or misspelt setting is an error, never ignored.
- For every setting in one place with comments, see
  [`example-clients.yaml`](../workspaces/example-clients.yaml).

**On this page:** [Scope](#scope) · [Tools](#tools) ·
[Drafts](#drafts) · [Signature and style](#signature-and-writing-style) ·
[Bridge's certificate](#pin-bridges-certificate) · [Sending](#sending) ·
[Attachments](#attachments) · [Audit log](#audit-log) · [Limits](#limit-how-much-the-ai-sees-at-once) ·
[Move-only folders](#folders-the-ai-can-file-into-but-not-read) · [All settings](#all-settings)

## Scope

```yaml
mail:
  scope:
    sources: [Folders/Clients, Labels/Important]
    require_starred: false
    addresses: []
```

An email is visible only if it passes **every** filter you set:

1. It is in one of the `sources`. Folders inside a listed folder are not included.
2. If `require_starred` is `true`, it is starred.
3. If `addresses` is not empty, one of those addresses sent or received it. This includes mail BCC'd
   to one of your aliases.
4. If you set [dates](#dates), it arrived within them.

| Limit by | How |
|---|---|
| Folder | List it in `sources` |
| Label | List it in `sources`, as `Labels/Name` |
| Whole mailbox | `sources: [All Mail]`. Read [the warnings](../GETTING_STARTED.md#your-whole-mailbox) first |
| Star | `require_starred: true` |
| Address | `addresses` |
| Read or unread | Not possible. The AI can ask for unread mail only, but that is its choice, not a limit |
| Date | [`since`, `before` or `max_age_days`](#dates) |
| A folder **and** a label together | Not directly: two `sources` mean mail in either one. Instead, make a label just for the AI, such as `Labels/AI`, and list only that |

These filters are checked again each time the AI reads or changes an email. If you move one out of these
folders, or remove a star that `require_starred` needs, the AI can no longer reach it. It still has
whatever it read earlier in the chat.

### Dates

```yaml
mail:
  scope:
    sources: [Folders/Clients]
    since: 2024-01-01
    before: 2026-01-01
```

| To show the AI | Set |
|---|---|
| Only old mail | `before: 2026-01-01` |
| One period, such as a tax year or a project | `since` and `before` |
| Everything from a date onwards | `since: 2026-01-01` |
| Only recent mail, moving forward each day | `max_age_days: 90`, on its own |

- `since` includes that day. `before` does not. Both take dates from 1971 to 2999.
- **With only old mail in view, a new malicious email cannot reach the AI.** One already in that period still
  can.
- **The date is when the email arrived, according to Bridge.** The date written in an email is ignored,
  because the sender chooses it. Mail imported from another provider may carry a different date from the one
  you expect, so check what the AI can see.
- A conversation may appear without the emails outside the period, but a newer email can still quote them.

### Folders the AI can file into but not read

The AI can always move mail between its `sources`. To let it file mail somewhere it cannot read, list
that folder or label under `move_to`:

```yaml
mail:
  scope:
    sources: [INBOX]
  move_to: [Folders/Receipts, Labels/Filed]
```

- **ProtonBound never opens these folders**, so the AI cannot see what is in them, or take mail out.
- **Only you can undo it.** If the AI files something wrongly, move it back in Proton Mail. ProtonBound
  has the AI tell you what it moved, and the [audit log](#audit-log) records when and to which folder,
  but a tricked AI might not tell you.
- **Labels here can be added but not removed.** Adding one does not take the email out of reach.
- **Mail stays readable through any other source it is in.** For example, if the email also has a label
  listed under `sources`, the AI can still read it there. `All Mail` and `Starred` show every folder, so
  they cannot be used with `move_to`.
- Trash, Spam, Drafts and Sent cannot be listed.

## Tools

The AI gets exactly the tools under `tools:` and no others. With no list, it gets none. See
[Tools](tools.md) for what each one does.

```yaml
mail:
  permission: readonly
  tools: [digest, get_thread, get_message, search_mail]
```

Some tools also need a setting. Listing one without its setting stops ProtonBound starting, so a
tool cannot be enabled by accident:

| Tools | Also need |
|---|---|
| Drafting, marking, starring, moving and labelling | `permission: read-write` |
| `update_draft` | `write_targets.trash` |
| `delete_message` | `allow_delete: true` and `write_targets.trash` |
| `save_attachment` | `save_attachments:` |
| `send_draft` | `allow_smtp: true` |

## Drafts

```yaml
mail:
  write_targets:
    drafts: Drafts
    trash: Trash
  draft_format: plain
```

**Editing.** Bridge cannot change a saved draft, so an edit saves a new one and moves the old one to
Trash. If you change the draft in Proton at the same time, your version stays and the AI's goes to
Trash. ProtonBound can see only changes that have reached Bridge, so if a draft you have just edited
looks wrong, check Trash for your version.

**Replies.** Bridge forgets which email a saved reply belongs to, so if you send one from Proton Mail
it may appear as a separate conversation. To keep it in the conversation, press Reply in Proton Mail
and paste the text in. If a sender asked for replies to go to a different address, the AI is told to
warn you. Mailing lists do this normally, but so do scams.

**Plain or formatted.** `draft_format: formatted` gives proper paragraphs, quote blocks and clickable
links. It also changes what people receive, because Bridge keeps only one version of each draft. Some
mailing lists reject formatted mail. Either way, HTML inside the text is shown as text and never run.

**Sending as an alias.** `account.from_address` sets who new drafts come from. Replies come from
whichever address in `scope.addresses` the email was sent to.

## Signature and writing style

```yaml
mail:
  signature: |
    Jane Doe
    Acme Co
  voice: >
    Professional and concise. Use British spelling. Sign off as Jane.
```

Bridge does not add your Proton signature to these drafts. ProtonBound adds the `signature` text
exactly as written; the AI can only choose to leave it off. `voice` is guidance for the AI about how
to write.

## Pin Bridge's certificate

Bridge identifies itself with a certificate that it made itself, so ordinary checks cannot confirm it.
ProtonBound needs its fingerprint instead, and refuses to connect, **before sending your password**, if
anything else answers. Without a recorded fingerprint it does not contact Bridge at all.

`protonbound --setup` does this for you. To do it by hand:

1. With Bridge running, get the fingerprint:

   ```bash
   protonbound --show-cert --workspace ~/.protonbound/my-mail.yaml
   ```

2. Copy the line it prints into the `account:` section:

   ```yaml
   account:
     username: you@proton.me
     bridge_cert_sha256: "ab:cd:ef:..."
   ```

3. Restart your AI application.

This trusts whatever is answering when you run it, so make sure that Bridge is running.

If Bridge is later reinstalled, its certificate may change and ProtonBound will stop connecting. If
you know why it changed, repeat these steps.

**Bridge on another computer.** Run `--show-cert` on the computer running Bridge too and check that the
two match, because one fetched over the network could come from an impostor.

## Sending

Sending is off by default and should stay off unless you need it. Enabling it removes the strongest
protection ProtonBound has: that a person sends every message.

```yaml
mail:
  permission: read-write
  allow_smtp: true
  send_to:
    - ann@example.com          # one address
    - "@example.org"           # anyone at exactly this domain
    - "@*.example.net"         # any subdomain, but not example.net itself
  tools:
    - save_draft               # plus the tools you already list
    - send_draft
```

The AI must save a draft first, then ask to send **that draft**. It cannot pass recipients or text to
the send tool.

- **The AI is told to get your approval, but ProtonBound cannot check that it did.** Turn on your AI
  app's own approval prompt for `send_draft`.
- **Set `send_to`.** Unlike asking for approval, it is enforced in code. If any To, Cc or Bcc address
  is not allowed, nothing is sent. Without it, the AI can send to anyone. Avoid shared domains such as
  `gmail.com`, which anyone can join. `send_to: []` blocks all sending.
- **The sender is limited.** If `scope.addresses` is set, the AI can send only as one of those.

After sending, the draft is removed and Proton keeps the sent copy. Replies written since ProtonBound
last started stay in their conversation.

### Remove sending completely

Delete one file, `smtp.py`. To see where it is on your computer, run:

```bash
protonbound --check --workspace ~/.protonbound/my-mail.yaml
```

Delete the file it names, then restart your AI app. Run the check again and it reports "Sending code is
deleted. ProtonBound cannot send."

That file holds the only code that can send email. Without it, **ProtonBound cannot send**, even with
`allow_smtp: true`, and everything else keeps working. Updating or reinstalling can bring the file
back, so leave `allow_smtp` off too, and run the check after each update. Reinstalling restores it if you
need it.

## Attachments

The AI sees each attachment's name, type and size, **but not what is inside**. It can attach a file
from one of your visible emails to a draft without opening it.

### Let the AI read attachments

ProtonBound can save a file to a folder on your computer, where your AI app's own tools can open it:

```yaml
mail:
  save_attachments:
    folder: C:/Users/you/Documents/ProtonBound   # a full path
    types: [pdf, docx]                           # leave out to allow every type below
    keep_hours: 24
  tools:
    - save_attachment                            # plus the tools you already list
```

Allowed types are `pdf`, `docx`, `xlsx`, `pptx`, `odt`, `ods`, `odp`, `txt` and `csv`. ProtonBound
checks that the contents match the type, and refuses documents with macros or a password. Files go in
a folder called `untrusted-attachments`, with names like `UNTRUSTED-1a2b3c4d-Offer-letter.pdf`.
They are deleted after `keep_hours`, the next time ProtonBound starts or is used.

Before you turn it on:

- **It is not a virus scan.** A genuine PDF or Word file can still be harmful.
- A file can contain orders aimed at the AI, so avoid combining this with sending.
- Your AI provider receives whatever the AI reads, and other programs can read the folder. Avoid
  folders that sync to the cloud.
- A CSV opened in Excel can run formulas.

### Attach files from your computer

`allow_local_attachments: true` lets the AI attach a file to a draft by its path.

**On its own, this covers every file your account can open.** A malicious email could try to get a private
file attached. Leave it off unless you need it, never combine it with sending, and list the folders you
want to allow:

```yaml
mail:
  allow_local_attachments: true
  local_attachment_folders:
    - C:/Users/you/Documents/ToAttach
```

| `allow_local_attachments` | `local_attachment_folders` | The AI can attach |
|---|---|---|
| `false` | ignored | No local files |
| `true` | left out | Any file on this computer that you can open |
| `true` | one or more full paths | Files in those folders and their subfolders |

A shortcut or link that leads out of a listed folder is refused. On Windows, network paths such as
`\\server\share` are always refused unless you list their folder.

## Audit log

ProtonBound records every tool the AI calls, including calls it refuses. These are the settings on Windows
and most Linux computers if you leave them out:

```yaml
mail:
  audit_log:
    system: true                     # Windows Event Log or Linux journal
    local: false                     # true, or a full path to a folder
    read_only_if_log_fails: false
```

`audit_log: false` turns it all off.

- **`system`** is harder for an AI to erase, because that needs administrator rights. The system decides
  how long entries last, which may be only weeks. On Windows, other users of the computer can read them.
- **`local`** keeps this workspace's own files for 90 days, in `.protonbound/logs/` in your home folder or
  the folder you give. An AI that can run commands as you could change or delete them.
- **Use both** for the best evidence. On macOS, only `local` is available, and it is on. It is also on by
  default, in place of `system`, on Linux without the systemd journal, such as in a container.
- **`read_only_if_log_fails`** decides what happens when an entry can't be written, for example because
  the disk is full. With `false`, everything still works, with a warning. With `true`, the AI can only
  read until logging works again: it cannot write, edit or send drafts, move, label, star, mark or delete
  mail, or save attachments. On Linux this also needs `local`.

An entry holds the time, workspace, tool, result, and the folder or label involved. Emails appear only as
a code, up to 200 in one entry, and the rest are counted. It **never** holds their text, subjects, addresses or attachment names, or what was searched for.

**To read it on Windows**, run this in PowerShell:

```powershell
Get-WinEvent -LogName Application -FilterXPath "*[System[Provider[@Name='ProtonBound']]]" | ForEach-Object { $_.Properties[0].Value }
```

**On Linux**, run `journalctl -t protonbound`. The local files are plain text, one entry per line.

**To find one email's entries**, copy the `Message-ID` from its headers in Proton Mail. This prints the
code to search for:

```bash
protonbound --audit-id "<the-message-id>"
```

Codes need your computer's password store. Without one, entries leave them out.

## Limit how much the AI sees at once

These stop one huge email or a broad search from swamping the AI. The values shown are the defaults:

```yaml
mail:
  max_body_chars: 20000        # text from one email
  max_thread_chars: 60000      # text from one conversation
  max_results: 50              # results in one search or list
```

The AI is told when something was left out and can ask for the rest, but it cannot raise the limits.

## Password

ProtonBound looks in your computer's password store first. Save a password there with:

```bash
protonbound --set-password --workspace ~/.protonbound/my-mail.yaml
```

If there is none, it uses the `PROTONBOUND_BRIDGE_PASSWORD` environment variable. That is meant for
computers without a password store. Do not put it in your AI app's settings file, where it would be
stored as readable text.

## All settings

Only `name`, `description`, `account.username`, `account.bridge_cert_sha256`, `mail.permission` and
`mail.scope.sources` are required, plus `write_targets.drafts` for `read-write`.

**Top level**

| Setting | What it does |
|---|---|
| `name` | Short name using letters, digits, `-` or `_` |
| `description` | Tells the AI when to use this workspace |

**`account:`**

| Setting | Default | What it does |
|---|---|---|
| `username` | | The username shown in Bridge |
| `from_address` | `username` | Who new drafts come from |
| `imap_host`, `imap_port` | `127.0.0.1`, `1143` | Where Bridge listens for reading |
| `smtp_host`, `smtp_port` | `127.0.0.1`, `1025` | Where Bridge listens for sending |
| `bridge_cert_sha256` | | [Bridge's certificate fingerprint](#pin-bridges-certificate). Nothing works without it |

**`mail:`**

| Setting | Default | What it does |
|---|---|---|
| `permission` | | `readonly` or `read-write` |
| `tools` | none | The tools the AI gets |
| `scope.sources` | | Folders and labels the AI can see |
| `scope.require_starred` | `false` | Show only starred mail |
| `scope.since`, `scope.before` | any | Show only mail that arrived [in this period](#dates) |
| `scope.max_age_days` | any | Show only mail from the last so many days |
| `scope.addresses` | any | Show only mail involving these addresses |
| `move_to` | none | Folders and labels the AI can [file mail into but not read](#folders-the-ai-can-file-into-but-not-read) |
| `write_targets.drafts` | | Where drafts go |
| `write_targets.trash` | | Where replaced drafts and deleted mail go |
| `allow_delete` | `false` | Allow `delete_message`, which moves mail to Trash |
| `draft_format` | `plain` | `plain` or `formatted` |
| `signature` | | Text added below drafts |
| `voice` | | Writing style for the AI |
| `allow_smtp` | `false` | Allow `send_draft` |
| `send_to` | anyone | Who the AI may send to |
| `save_attachments` | off | Allow `save_attachment` |
| `allow_local_attachments` | `false` | Let the AI attach files from your computer |
| `local_attachment_folders` | anywhere | The only folders those files may come from |
| `audit_log` | [on](#audit-log) | Where tool calls are recorded |
| `max_attachment_mb` | `25` | Largest single attachment |
| `max_total_attachment_mb` | `25` | Largest total for one draft |
| `max_body_chars` | `20000` | Most text from one email |
| `max_thread_chars` | `60000` | Most text from one conversation |
| `max_results` | `50` | Most results at once |

ProtonBound is built for Proton Mail Bridge. Bridge uses standard mail protocols, so another provider
may work, but that is not tested.
