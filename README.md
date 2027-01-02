# ProtonBound

[![Tests](https://github.com/dazzle-blip/code-protonbound/actions/workflows/ci.yml/badge.svg)](docs/testing.md)

**Deny-by-default Proton Mail access for AI agents.**

ProtonBound is an MCP server that connects Claude, Cursor and other AI apps to Proton Mail through
[Proton Mail Bridge](https://proton.me/mail/bridge). Make it read-only, or let the AI write drafts that you
review and send. You set the limits, and code enforces them, not prompts.

**[Get started](GETTING_STARTED.md)** · [Security model](SECURITY_MODEL.md) ·
[Settings](docs/configuration.md) · [Comparison](docs/comparison.md)

### You choose what the AI sees

- **Only the folders and labels you list**, or your whole mailbox if you prefer.
- **Narrow it further** to starred mail, certain addresses, or a date range.
- **Keep work and personal mail apart.** An AI connected to one workspace cannot reach another's mail.

### You choose what it can do

- **Read only:** search, read and summarise, without marking anything as read.
- **Draft only:** it writes replies and new emails, and prepares forwards. You review and send them in Proton Mail.
- **Organise:** mark, star, label and move emails, up to 25 at a time. You can also let it file mail into
  folders it cannot read.
- **Send:** off by default. Turn it on, and you can limit who it may send to.
- **Never send:** [delete one file, `smtp.py`](docs/configuration.md#remove-sending-completely), and
  ProtonBound has no code that can send email, whatever its settings say.

### Protection built in

- **Denied by default.** A tool you have not listed is never offered to the AI.
- **Every email is treated as hostile.** Text from senders is marked as untrusted, and common hidden text is
  removed.
- **No permanent deletion of received mail.** There is no tool for it.
- **Checks that it is really talking to Bridge** before sending your password.
- **Records what the AI did.** Every tool call is logged, without what your emails say.

### Fewer copies of your mail

- **No second copy.** Bridge already keeps one on your computer, and ProtonBound reads from that. It adds no
  database, index or cache of its own. Attachments are saved only if you allow it.
- **Less goes to your AI's provider.** Repeated quotes, HTML and hidden text are dropped, which also uses
  fewer tokens.

## Why this project

**An agent that reads your mail is an attack surface.** Anyone can email you. Anything they write reaches
your agent. One malicious message can turn the agent's tools against you. This is indirect prompt
injection, and no current model resists it reliably.

**ProtonBound does not trust the model.** It limits what a hijacked agent can do to your mailbox: only the
folders you list, only the tools you name, and no sending unless you turn it on. It cannot stop an agent
from misleading you, or from leaking mail it has read through its other tools.

**Use it with an AI app that cannot run commands or edit your files.** ProtonBound limits what an AI does
through ProtonBound. It does not protect your mail from an AI that can also run commands as you, such as a
coding assistant. That AI could change ProtonBound's code or settings, or read the Bridge password and connect
to your mail directly. Reading email also gives a malicious sender a way to try to influence it.

**Proton's posture, carried into the AI layer.** Encryption. Privacy by default. Minimal trust. An AI
bridge must not undo them. ProtonBound reads from the copy Bridge already keeps instead of making another,
writes no password to its files and exposes only what you configure.

The [security model](SECURITY_MODEL.md) sets out how each control is enforced and where to find it in the
code, and [what ProtonBound does not protect against](SECURITY_MODEL.md#what-it-does-not-protect-against).

## What is on by default

| | Default |
|---|---|
| Any folder, label or tool | Off until you list it |
| Saving drafts, forwarding as a draft, organising mail | Off. Needs `read-write` |
| Moving mail to Trash | Off |
| Saving attachments, or attaching files from your computer | Off |
| Sending a saved draft | Off, and removable |
| Checking Bridge's certificate | Always on |
| Audit log | On |
| Permanently deleting received mail | Not possible |
| Contacts, calendar, Drive, Pass | Not supported |

## Data flow

```text
AI application  <-->  ProtonBound  <-->  Proton Mail Bridge  <-->  Proton Mail
      |              (your computer)      (your computer)
      v
AI provider: receives all mail the agent reads
```

ProtonBound opens no network port. However, Bridge decrypts your mail locally, and **whatever the agent
reads is passed to your AI application's provider**, outside Proton's encryption. Set the scope
accordingly.

## Requirements

- A paid Proton plan that includes Proton Mail Bridge, installed and signed in
- Git and [uv](https://docs.astral.sh/uv/), or Python 3.11.5 or newer with pip
- An AI application that supports local MCP servers, such as Claude Desktop, Claude Code, Cursor or
  VS Code

## Installation

```bash
uv tool install git+https://github.com/dazzle-blip/code-protonbound
protonbound --setup
```

Setup lists your folders, pins Bridge's certificate and writes a restricted configuration. It never enables
sending. Full instructions: **[Getting started](GETTING_STARTED.md)**.

## Documentation

| Page | Contents |
|---|---|
| [Getting started](GETTING_STARTED.md) | Installation, first workspace and verification |
| [Setting up by hand](docs/manual-setup.md) | Writing the workspace file, and installing with pip |
| [AI applications](docs/clients.md) | Claude Desktop, Claude Code, Cursor and VS Code |
| [Settings](docs/configuration.md) | Scope, tools, sending, certificates, attachments and limits |
| [Tools](docs/tools.md) | Every tool and the permission it requires |
| [Troubleshooting](docs/troubleshooting.md) | Error messages and their causes |
| [Security model](SECURITY_MODEL.md) | Threat model, enforced controls and limits |
| [How it is tested](docs/testing.md) | Each promise and its tests, and what is not tested |
| [Reporting a vulnerability](SECURITY.md) | Private disclosure |
| [Comparison](docs/comparison.md) | ProtonBound against other email MCP servers |
| [Development](docs/development.md) | Tests, inspection and design decisions |
| [Changelog](CHANGELOG.md) | Changes by version |

## Status

Version 0.3. No licence has been chosen yet.

ProtonBound is an independent project, not affiliated with or endorsed by Proton AG. "Proton" and
"Proton Mail" are trademarks of their owner. Proton's [terms](https://proton.me/legal/terms) (section
2.10) restrict automated access that does not resemble normal use. ProtonBound contacts Bridge only when
the agent calls a tool; do not leave an agent polling your mailbox.
