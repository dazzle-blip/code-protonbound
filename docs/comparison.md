# How ProtonBound compares

Most email MCP servers compete on **capability**. Every capability an agent holds is also available to a
malicious email that hijacks it. ProtonBound competes on **containment**.

Each project below is rated on three things:

- **Scoping.** ProtonBound reads only the folders you list, offers only the tools you name and runs one
  workspace per process.
- **Prompt-injection defence.** ProtonBound fences sender-written text as untrusted, including subjects and
  file names, and strips common hidden text.
- **Tokens.** ProtonBound converts HTML to Markdown and folds repeated quotes, so less text reaches the
  model.

## Proton-specific

**[`proton-mail-bridge-client`](https://github.com/googlarz/proton-mail-bridge-client)** — the most-starred
Proton server we found (JavaScript, 114★).
- *Strengths:* 129 tools, local search, approval prompts and an audit log.
- *Where it's weaker:* its own default mode sends without approval, though its Claude Desktop setup allows
  drafts only. No folder restriction found (*scoping*). It scores messages for risk but does not fence them
  (*injection*). It keeps a local index of your mail, a second copy to protect.

**[`proton-mcp`](https://github.com/jorgenclaw/proton-mcp)** — jorgenclaw's full Proton suite (JavaScript,
39★).
- *Strengths:* covers Mail, Pass, Drive, Calendar and VPN in one server.
- *Where it's weaker:* that breadth is the blast radius. One hijacked agent can reach every connected
  service. It sends directly, with no folder restriction (*scoping*) or fencing (*injection*) found, and
  returns raw HTML when there is no plain text (*tokens*). It does not verify Bridge's certificate.

**[`mailpouch`](https://github.com/chandshy/mailpouch)** — a configurable Proton server (TypeScript, 21★).
- *Strengths:* read-only by default, with separate permissions for each connected application.
- *Where it's weaker:* up to 86 tools. Folder limits are optional, and an empty list means no limit
  (*scoping*). No fencing (*injection*) or quote folding (*tokens*) found.

**[`proton-bridge-mcp`](https://github.com/miketigerblue/proton-bridge-mcp)** — a close design peer (Python,
macOS only, 11★).
- *Strengths:* fences message text and pins Bridge's certificate automatically.
- *Where it's weaker:* it exposes the whole mailbox (*scoping*). Sending needs an acknowledgement, but the
  agent supplies it, so a hijacked agent can too. Its pin trusts whatever answers first; ProtonBound pins a
  fingerprint you confirm. No Markdown conversion or quote folding found (*tokens*).

**[`proton-safe-mcp`](https://github.com/fbossiere/proton-safe-mcp)** — reads mail and saves drafts (Python,
Linux only, 9★).
- *Strengths:* contains no sending code, and returns text from PDF, TXT and CSV attachments.
- *Where it's weaker:* no folder restriction or per-tool list found (*scoping*). It tells the AI that email is
  untrusted but does not fence the text (*injection*). **It does not verify Bridge's certificate**, so it
  would not detect another program posing as Bridge. It opens untrusted PDFs in the process connected to your
  mail. Its drafts carry plain text and HTML, and in our tests Bridge kept only the HTML. No quote folding
  found (*tokens*).
- *On sending:* ProtonBound's can be disabled (default), enabled or
  [deleted](configuration.md#remove-sending-completely).

**[`proton-mcp`](https://github.com/kingbin/proton-mcp)** — kingbin's read-only server (TypeScript, macOS
only, 0★).
- *Strengths:* mandatory folder list, fenced text and a mandatory certificate pin.
- *Where it's weaker:* it only reads. It cannot draft or organise mail. No quote folding found (*tokens*).
  ProtonBound with `permission: readonly` covers the same role on Windows, macOS and Linux.

## Generic IMAP/SMTP

These can work with Bridge but are not built around it or its self-signed certificate.

**[`mcp-email-server`](https://github.com/Wh1isper/mcp-email-server)** — the popular baseline (Python, 471★).
- *Strengths:* the most widely used here. Sending is blocked until you list who can be emailed.
- *Where it's weaker:* it limits recipients, but no limit found on which folders are read (*scoping*). Deleting
  and organising are allowed unless turned off. It warns about untrusted content in tool descriptions but does
  not fence the text (*injection*). No quote folding found (*tokens*).

**[`email-mcp`](https://github.com/codefuturist/email-mcp)** — the feature-rich option (TypeScript, 190★).
- *Strengths:* 52 tools, including scheduling, templates and alerts.
- *Where it's weaker:* sending is on unless you choose read-only. No folder restriction (*scoping*) or fencing
  (*injection*) found. It removes quotes only when the agent asks (*tokens*).

**[`mail-mcp`](https://github.com/tecnologicachile/mail-mcp)** — a security-minded generic server (Rust, 140★).
- *Strengths:* sending is off by default, HTML is sanitised, and it supports Exchange and Microsoft 365.
- *Where it's weaker:* no folder restriction found (*scoping*). Sanitising removes dangerous markup but not
  plain text that instructs the agent, and no fence was found (*injection*). No Markdown conversion or quote
  folding found (*tokens*).

## The common thread

We found no other server that combines **mandatory folder limits**, **a tool list you write yourself**,
**drafting with sending you can delete**, **fenced untrusted text**, **one process per workspace** and
**folded quotes**. The others are often more capable. That capability is what an injected instruction turns
against you.

> **Note:** written by the ProtonBound project with AI assistance, from each project's public code and
> documentation, as of January 2027. We did not run most of them. "None found" means we looked and did not
> find it. Projects change, so verify before relying on this.
> [Report corrections](https://github.com/dazzle-blip/code-protonbound/issues).
>
> Not assessed in detail: [Considus/proton-bridge-mcp](https://github.com/Considus/proton-bridge-mcp),
> [legalaspro/proton-mail-mcp](https://github.com/legalaspro/proton-mail-mcp),
> [uru-sh/proton-bridge-mcp](https://github.com/uru-sh/proton-bridge-mcp) and
> [tuxity/proton-mcp](https://github.com/tuxity/proton-mcp). We found no official Proton MCP server.
