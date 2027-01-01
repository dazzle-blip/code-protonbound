# How ProtonBound compares

Most email MCP servers compete on capability. Every capability an agent holds is also available to a
malicious email that hijacks it. **ProtonBound competes on containment.**

We found no other server that combines all of these:

- **Mandatory scope.** ProtonBound will not start without a list of permitted folders.
- **An explicit tool list.** Nothing is exposed unless you name it, including after an update.
- **Sending that can be removed**, not only disabled.
- **Untrusted text fenced at the source**, including subjects and attachment names.
- **Drafting inside those limits**, for a person to review and send.
- **One isolated process per workspace.**
- **Fewer tokens.** HTML becomes Markdown and repeated quotes are folded, which costs less and leaves less
  room for hidden instructions.

> Written by the ProtonBound project, with AI assistance, from each project's public code and
> documentation in January 2027. It compares security controls and token use, not
> features. Star counts are from 1 January 2027. We did not run most of
> these projects. "None found" means we looked and did not find it. Projects change, so verify before
> relying on this. [Report corrections](https://github.com/dazzle-blip/code-protonbound/issues).

## Proton Mail servers

| Project | Stars | Folder scope | Sending | Untrusted content | Bridge certificate |
|---|---|---|---|---|---|
| **ProtonBound** | | Mandatory | Disabled by default; can be enabled or deleted | Fenced, including subjects and file names | Explicit pin; mandatory for a remote Bridge |
| [proton-mail-bridge-client](#proton-mail-bridge-client) | 114 | None found | Enabled unless a mode is set; its Claude Desktop setup allows drafts only | Risk scoring and warnings | Not verified on the local machine unless supplied |
| [jorgenclaw/proton-mcp](#jorgenclawproton-mcp) | 39 | None found | Enabled | None found | Not verified |
| [Mailpouch](#mailpouch) | 21 | Optional | Disabled by default | None found | Required unless overridden |
| [proton-bridge-mcp](#proton-bridge-mcp) | 11 | None found | Enabled | Fenced | Trusts the first certificate it sees |
| [Proton Safe](#proton-safe) | 9 | None found | No sending code | General instruction to the AI; no fence found | Not verified |
| [kingbin/proton-mcp](#kingbinproton-mcp) | 0 | Mandatory | No sending; read-only | Fenced | Explicit pin, mandatory |

## General email servers

These can work with Bridge but are not built around it or its self-signed certificate.

| Project | Stars | Folder scope | Sending | Untrusted content |
|---|---|---|---|---|
| **ProtonBound** | | Mandatory | Disabled by default; can be enabled or deleted | Fenced, including subjects and file names |
| [mcp-email-server](#mcp-email-server) | 471 | None found | Blocked until recipients are listed | Noted in tool descriptions |
| [email-mcp](#email-mcp) | 190 | None found | Enabled unless set to read-only | None found |
| [mail-mcp](#mail-mcp) | 140 | None found | Disabled by default | HTML sanitised; no fence found |

## Proton Safe

[fbossiere/proton-safe-mcp](https://github.com/fbossiere/proton-safe-mcp) · 9 stars · Python · MIT. Version
2.4.2 has 14 tools, which read Proton Mail through Bridge and save drafts. It has the closest purpose to
ProtonBound.

| | ProtonBound | Proton Safe |
|---|---|---|
| **Readable mail** | Only the folders you list | No folder restriction found |
| **Tools** | Only the tools you list | No per-tool list found |
| **Bridge certificate** | Can be pinned. An impostor is then refused before the password is sent | Checking is disabled. Another program answering on Bridge's port would not be detected |
| **Sender-written text** | Fenced wherever it appears, with forged fences neutralised | The AI is told in general terms that email is untrusted |
| **Sending** | Your choice: disabled (default), enabled, or [deleted](configuration.md#remove-sending-completely) | No sending code |
| **Tokens** | HTML becomes Markdown, and repeated quotes are folded | HTML becomes plain text. No quote folding found |
| **Draft format** | Plain text, or formatted if you choose | Writes plain text and HTML. In our tests Bridge kept only the HTML |
| **Reading attachments** | Saves the file, if enabled, for another program to open | Returns text from PDF, TXT and CSV files directly to the AI |
| **Setup** | Guided in the terminal, pinning Bridge's certificate, with a command that checks the setup | Guided installer on Ubuntu, with a command that checks the setup |
| **Platforms** | Windows, macOS and Linux | Linux; Windows support not yet released |

**Attachments.** Proton Safe returns attachment text to the AI in one step. ProtonBound leaves attachments
to another program by design: documents from strangers are a common way to attack software, so it never
opens them in the process connected to your mail. Proton Safe opens PDFs in that process.

## Other Proton servers

### proton-mail-bridge-client

[googlarz/proton-mail-bridge-client](https://github.com/googlarz/proton-mail-bridge-client) · 114 stars ·
JavaScript · MIT. 129 tools, including local search, automation and a command line. The most-starred
Proton-specific server we found.

- **Scope:** no folder restriction found. ProtonBound requires one.
- **Sending:** its own default mode permits sending without approval. ProtonBound's default cannot send.
- **Injection:** scores messages for risk. ProtonBound fences every message, whether or not it looks
  suspicious.
- **Data at rest:** keeps a local index of your mail, a second copy to protect. ProtonBound keeps none.
- **Tokens:** folds quoted history in plain text. ProtonBound also converts HTML to Markdown first, so
  quotes in HTML mail are folded too.

### jorgenclaw/proton-mcp

[jorgenclaw/proton-mcp](https://github.com/jorgenclaw/proton-mcp) · 39 stars · JavaScript · MIT. 36 tools
across Mail, Pass, Drive, Calendar and VPN. No changes since its first release in March 2026.

- **Scope:** no folder restriction found, and one hijacked agent can reach every connected service.
  ProtonBound is mail only.
- **Sending:** sends directly, with no draft step.
- **Injection:** no fencing found. Message text goes straight to the model.
- **Tokens:** returns raw HTML when a message has no plain text. No quote folding found.

### Mailpouch

[chandshy/mailpouch](https://github.com/chandshy/mailpouch) · 21 stars · TypeScript · MIT. Up to 86 tools,
with a settings page and separate permissions for each connected application.

- **Scope:** folder restriction is optional, and an empty list means no restriction. In ProtonBound an
  empty list is an error.
- **Surface:** up to 86 tools against ProtonBound's 16, each of which must be listed.
- **Injection:** no fencing found.
- **Tokens:** reduces HTML to text. No quote folding found.

### proton-bridge-mcp

[miketigerblue/proton-bridge-mcp](https://github.com/miketigerblue/proton-bridge-mcp) · 11 stars · Python ·
MIT. 10 tools, macOS only. Fences message text and removes invisible characters.

- **Scope:** exposes the whole mailbox.
- **Sending:** requires an acknowledgement, but the agent supplies it, so a hijacked agent can too.
- **Certificate:** trusts whatever answers first. ProtonBound pins a fingerprint you confirm.
- **Tokens:** returns plain text, with HTML on request. No Markdown conversion or quote folding found.

### kingbin/proton-mcp

[kingbin/proton-mcp](https://github.com/kingbin/proton-mcp) · 0 stars · TypeScript · MIT. 4 tools, macOS
only. Shares ProtonBound's approach to scope, fencing and pinning.

- **Capability:** reads only. It cannot draft or organise mail.
- **Platforms:** ProtonBound with `permission: readonly` covers the same role on Windows, macOS and Linux.
- **Tokens:** converts HTML to text. No quote folding found.

## General servers

### mcp-email-server

[Wh1isper/mcp-email-server](https://github.com/Wh1isper/mcp-email-server) · 471 stars · Python · BSD-3.
The most widely used server here. Restricts who can be emailed.

- **Scope:** restricts recipients, but no restriction found on which folders are read.
- **Defaults:** organising and deleting are permitted unless turned off. ProtonBound permits neither
  unless configured.
- **Injection:** warns in its tool descriptions. No fence found around the text itself.
- **Tokens:** converts HTML to text. No quote folding found.

### email-mcp

[codefuturist/email-mcp](https://github.com/codefuturist/email-mcp) · 190 stars · TypeScript · LGPL-3.0.
52 tools, including scheduling, templates and alerts.

- **Scope:** no folder restriction found.
- **Sending:** enabled unless set to read-only.
- **Injection:** no fencing found.
- **Tokens:** converts HTML to text, and removes quotes when the agent asks. ProtonBound always folds
  repeated quotes in conversations.

### mail-mcp

[tecnologicachile/mail-mcp](https://github.com/tecnologicachile/mail-mcp) · 140 stars · Rust · MIT. Also
supports Exchange and Microsoft 365. Sending is disabled by default.

- **Scope:** no folder restriction found.
- **Injection:** sanitises HTML, which removes dangerous markup but does not stop plain text that
  instructs the agent. No fence found.
- **Tokens:** no Markdown conversion or quote folding found.

## Not assessed

Smaller Proton projects not reviewed in detail:
[Considus/proton-bridge-mcp](https://github.com/Considus/proton-bridge-mcp),
[legalaspro/proton-mail-mcp](https://github.com/legalaspro/proton-mail-mcp),
[uru-sh/proton-bridge-mcp](https://github.com/uru-sh/proton-bridge-mcp) and
[tuxity/proton-mcp](https://github.com/tuxity/proton-mcp). We found no official Proton MCP server.
