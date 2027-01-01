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

> Written by the ProtonBound project, with AI assistance, from each project's public code and
> documentation in January 2027. It compares security controls, not features. We did not run most of
> these projects. "None found" means we looked and did not find it. Projects change, so verify before
> relying on this. [Report corrections](https://github.com/dazzle-blip/code-protonbound/issues).

## Proton Mail servers

| Project | Folder scope | Sending | Untrusted content | Bridge certificate |
|---|---|---|---|---|
| **ProtonBound** | **Mandatory** | **Disabled (default), enabled or deleted** | **Fenced, including subjects and file names** | **Explicit pin; mandatory for a remote Bridge** |
| [Proton Safe](https://github.com/fbossiere/proton-safe-mcp) | None found | No sending code | General instruction to the AI; no fence found | **Not verified** |
| [proton-bridge-mcp](https://github.com/miketigerblue/proton-bridge-mcp) | None found | Available | Fenced | Trusts the first certificate it sees |
| [proton-mail-bridge-client](https://github.com/googlarz/proton-mail-bridge-client) | None found | On unless a mode is set; its Claude Desktop setup sets drafts only | Risk scoring and warnings | Not verified on the local machine unless supplied |
| [Mailpouch](https://github.com/chandshy/mailpouch) | Optional | Off by default | None found | Required unless overridden |
| [jorgenclaw/proton-mcp](https://github.com/jorgenclaw/proton-mcp) | None found | **On** | None found | **Not verified** |
| [kingbin/proton-mcp](https://github.com/kingbin/proton-mcp) | Mandatory | Read-only | Fenced | Explicit pin, mandatory |

## General email servers

| Project | Folder scope | Sending | Untrusted content |
|---|---|---|---|
| **ProtonBound** | **Mandatory** | **Disabled (default), enabled or deleted** | **Fenced** |
| [mcp-email-server](https://github.com/Wh1isper/mcp-email-server) | None found | Blocked until recipients are listed | Noted in tool descriptions |
| [email-mcp](https://github.com/codefuturist/email-mcp) | None found | **On** unless set to read-only | None found |
| [mail-mcp](https://github.com/tecnologicachile/mail-mcp) | None found | Off by default | HTML sanitised; no fence found |

These servers are not built around Proton Bridge or its self-signed certificate.

## Proton Safe

[fbossiere/proton-safe-mcp](https://github.com/fbossiere/proton-safe-mcp), version 2.4.2, is a Python
server that reads Proton Mail through Bridge and saves drafts. It has the closest purpose to
ProtonBound.

| | ProtonBound | Proton Safe |
|---|---|---|
| **Readable mail** | Only the folders you list | No folder restriction found |
| **Tools** | Only the tools you list | No per-tool list found |
| **Bridge certificate** | Can be pinned. An impostor is then refused before the password is sent | **Checking is disabled.** Another program answering on Bridge's port would not be detected |
| **Sender-written text** | Fenced wherever it appears, with forged fences neutralised | The AI is told in general terms that email is untrusted |
| **Sending** | Your choice: disabled (default), enabled, or [deleted](configuration.md#remove-sending-completely) | No sending code |
| **Draft format** | Plain text, or formatted if you choose | Writes plain text and HTML. In our tests Bridge kept only the HTML |
| **Reading attachments** | Saves the file, if enabled, for another program to open | Returns text from PDF, TXT and CSV files directly to the AI |
| **Setup** | Guided in the terminal, pinning Bridge's certificate, with a command that checks the setup | Guided installer on Ubuntu, with a command that checks the setup |
| **Platforms** | Windows, macOS and Linux | Linux; Windows support not yet released |

**Attachments.** Proton Safe returns attachment text to the AI in one step. ProtonBound leaves attachments
to another program by design: documents from strangers are a common way to attack software, so it never
opens them in the process connected to your mail. Proton Safe opens PDFs in that process.

## Other Proton servers

**proton-bridge-mcp.** Exposes the whole mailbox and includes a send tool. Sending requires an
acknowledgement, but the agent supplies it, so a hijacked agent can too. Its certificate pin trusts
whatever answers first; ProtonBound pins a fingerprint you record yourself.

**proton-mail-bridge-client.** 129 tools, with no folder restriction found. Its own default mode permits
sending without approval. It keeps a local index of your mail, which is a second copy to protect.
ProtonBound keeps none.

**Mailpouch.** Up to 86 tools. Folder restriction exists but is optional; an empty list means no
restriction. In ProtonBound an empty list is an error.

**jorgenclaw/proton-mcp.** One server with access to Mail, Pass, Drive, Calendar and VPN, and direct
sending. A single hijacked agent can reach all of them. ProtonBound is mail only.

**kingbin/proton-mcp.** Shares ProtonBound's approach to scope, fencing and pinning, but only reads. It
cannot draft or organise mail, and runs only on macOS. ProtonBound with `permission: readonly` covers
the same role on Windows, macOS and Linux.

## General servers

**mcp-email-server.** Restricts recipients, but we found no restriction on which folders are read.
Organising and deleting are permitted unless you turn them off. ProtonBound permits neither unless
configured.

**email-mcp.** 52 tools, with sending enabled by default and no folder restriction or fencing found.

**mail-mcp.** Sanitises HTML and disables sending by default, but we found no folder restriction or
fencing. Sanitising removes dangerous markup; it does not stop plain text that instructs the agent.

## Not assessed

Smaller Proton projects not reviewed in detail:
[Considus/proton-bridge-mcp](https://github.com/Considus/proton-bridge-mcp),
[legalaspro/proton-mail-mcp](https://github.com/legalaspro/proton-mail-mcp),
[uru-sh/proton-bridge-mcp](https://github.com/uru-sh/proton-bridge-mcp) and
[tuxity/proton-mcp](https://github.com/tuxity/proton-mcp). We found no official Proton MCP server.
