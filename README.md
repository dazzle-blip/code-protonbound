# ProtonBound

**Deny-by-default Proton Mail access for AI agents.**

You decide what the agent sees and what it can do. ProtonBound refuses everything else.

- **It sees only the folders you list.** The rest of your mailbox is out of reach.
- **It has only the tools you name.** None are on by default.
- **It cannot send email.** Sending is off until you turn it on.
- **Sending can be deleted.** Remove `smtp.py` and
  [no sending code remains](docs/configuration.md#remove-sending-completely).
- **It cannot permanently delete received mail.** There is no tool for it.
- **Every email is hostile.** Sender-written text is fenced as untrusted. Common hidden text is stripped.
- **Your mail is not stored.** No database. No index. No cache.
- **Fewer tokens.** HTML becomes Markdown. Repeated quotes are folded.

**Enforced in code. Not by prompting.**

ProtonBound is an MCP server. It runs on your computer and connects to Proton Mail through
[Proton Mail Bridge](https://proton.me/mail/bridge). The agent reads, searches and drafts. You review and
send.

**[Getting started](GETTING_STARTED.md)** · [Security model](SECURITY_MODEL.md) ·
[Settings](docs/configuration.md) · [Comparison](docs/comparison.md)

## Why this project

**An agent that reads your mail is an attack surface.** Anyone can email you. Anything they write reaches
your agent. One malicious message can turn the agent's tools against you. This is indirect prompt
injection, and no current model resists it reliably.

**ProtonBound does not trust the model.** It bounds what a fully hijacked agent can do. In the default
setup, the worst it can do through ProtonBound is write a bad draft. You delete it.

**Proton's posture, carried into the AI layer.** Encryption. Privacy by default. Minimal trust. An AI
bridge must not undo them. ProtonBound keeps no copy of your mail, writes no password to its files and
exposes only what you configure.

## Security posture

| Control | How it is enforced |
|---|---|
| **Scope** | Deny by default. Only listed folders and labels are readable, optionally narrowed to starred mail or named addresses. Checked on every operation |
| **Tools** | Deny by default. An unlisted tool is not offered to the agent and cannot be called |
| **Sending** | Off. Once enabled, the agent can send only a saved draft, and `send_to` can restrict the recipients |
| **Isolation** | One workspace per process. An agent connected to one workspace cannot reach another's mail |
| **Untrusted content** | Sender-written text is fenced as untrusted. Attempts to forge the fence are neutralised, and common hidden text is removed |
| **Message ids** | Opaque and valid for one session. Guessed or altered ids are rejected before Bridge is contacted |
| **Bridge identity** | Bridge's certificate can be pinned, and must be if Bridge is on another computer. A mismatch stops the connection before the password is sent |
| **Attachments** | Contents are never returned to the agent. Saving to disk is off by default, restricted by type and checked |
| **Data minimisation** | HTML markup, hidden text and repeated quotes are dropped, and result sizes are limited. Less of your mail reaches the AI provider, at lower token cost |
| **Data at rest** | No database, index or cache of your mail |

The [security model](SECURITY_MODEL.md) sets out the threat model, where each control is implemented,
and [what ProtonBound does not protect against](SECURITY_MODEL.md#what-it-does-not-protect-against).

## Capabilities

| Capability | Default |
|---|---|
| Read and search mail within scope, without marking it as read | Requires listing the tools |
| Save and edit drafts for your review | Requires `read-write` |
| Mark, star, move and label within scope | Requires `read-write` |
| Move mail to Trash | Off |
| Save attachments to disk | Off |
| Attach files from your computer | Off |
| Send a saved draft | Off, and removable |
| Permanently delete received mail | Not implemented |
| Contacts, calendar, Drive, Pass | Not implemented |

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
| [AI applications](docs/clients.md) | Claude Desktop, Claude Code, Cursor and VS Code |
| [Settings](docs/configuration.md) | Scope, tools, sending, certificates, attachments and limits |
| [Tools](docs/tools.md) | Every tool and the permission it requires |
| [Troubleshooting](docs/troubleshooting.md) | Error messages and their causes |
| [Security model](SECURITY_MODEL.md) | Threat model, enforced controls and limits |
| [Reporting a vulnerability](SECURITY.md) | Private disclosure |
| [Comparison](docs/comparison.md) | ProtonBound against other email MCP servers |
| [Development](docs/development.md) | Tests, inspection and design decisions |
| [Changelog](CHANGELOG.md) | Changes by version |

## Status

Version 0.2. No licence has been chosen yet.

ProtonBound is an independent project, not affiliated with or endorsed by Proton AG. "Proton" and
"Proton Mail" are trademarks of their owner. Proton's [terms](https://proton.me/legal/terms) (section
2.10) restrict automated access that does not resemble normal use. ProtonBound contacts Bridge only when
the agent calls a tool; do not leave an agent polling your mailbox.
