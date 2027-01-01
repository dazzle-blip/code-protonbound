# How ProtonBound compares

Most email MCP servers compete on **capability**. Every capability an agent holds is also available to a
malicious email that hijacks it. ProtonBound competes on **containment**.

Each entry says where the other project is **stronger than**, the **same as** and **weaker than** ProtonBound.
Where it is stronger, the entry says plainly what ProtonBound does not do. The main tests are:

- **Scoping.** ProtonBound reads only the folders you list, offers only the tools you name and runs one
  workspace per process.
- **Prompt-injection defence.** ProtonBound fences sender-written text as untrusted, including subjects and
  file names, and strips common hidden text.
- **Tokens.** ProtonBound converts HTML to Markdown and folds repeated quotes, so less text reaches the
  model.

## Proton-specific

**[`proton-mail-bridge-client`](https://github.com/googlarz/proton-mail-bridge-client)** — the most-starred
Proton server we found (JavaScript, 114★).
- *Stronger than ProtonBound:* it can make your AI application ask you before sending or deleting, keeps an
  audit log and has a fast local search index. **ProtonBound does none of these.**
- *Same as ProtonBound:* it can be limited to drafts only.
- *Weaker than ProtonBound:* its own default mode sends without approval. No folder restriction found
  (*scoping*). It scores messages for risk but does not fence them (*injection*). Its search index is a second
  copy of your mail to protect.

**[`proton-mcp`](https://github.com/jorgenclaw/proton-mcp)** — jorgenclaw's full Proton suite (JavaScript,
39★).
- *Stronger than ProtonBound:* it covers Pass, Drive, Calendar and VPN. **ProtonBound does not. It is mail
  only.**
- *Weaker than ProtonBound:* one hijacked agent can reach every connected service. It sends directly, with no
  folder restriction (*scoping*) or fencing (*injection*) found. It returns raw HTML when there is no plain
  text (*tokens*). It does not verify Bridge's certificate.

**[`mailpouch`](https://github.com/chandshy/mailpouch)** — a configurable Proton server (TypeScript, 21★).
- *Stronger than ProtonBound:* it has a settings page, separate permissions for each connected application,
  and confirmation prompts for destructive actions. **ProtonBound has none of these.** It requires Bridge's
  certificate by default. **ProtonBound does not, when Bridge is on the same computer.**
- *Same as ProtonBound:* it cannot send by default.
- *Weaker than ProtonBound:* folder limits are optional, and an empty list means no limit (*scoping*). It has
  up to 86 tools, against 16. No fencing (*injection*) or quote folding (*tokens*) found.

**[`proton-bridge-mcp`](https://github.com/miketigerblue/proton-bridge-mcp)** — a close design peer (Python,
macOS only, 11★).
- *Stronger than ProtonBound:* it always pins Bridge's certificate, on first use. **ProtonBound does not pin by
  itself.** You do it through `--setup` or by hand.
- *Same as ProtonBound:* it fences message text as untrusted.
- *Weaker than ProtonBound:* it exposes the whole mailbox (*scoping*). It can send, and the acknowledgement it
  requires comes from the agent, so a hijacked agent can supply it. Its pin trusts whatever answers first,
  without asking you. No Markdown conversion or quote folding found (*tokens*).

**[`proton-safe-mcp`](https://github.com/fbossiere/proton-safe-mcp)** — reads mail and saves drafts (Python,
Linux only, 9★).
- *Stronger than ProtonBound:* it gives the AI the text of PDF, TXT and CSV attachments. **ProtonBound does
  not.** It can only save the file for another program to open. It also has a graphical installer for Ubuntu.
  **ProtonBound does not.** Its setup runs in a terminal.
- *Same as ProtonBound:* neither can send by default. It contains no sending code, and ProtonBound's can be
  [deleted](configuration.md#remove-sending-completely).
- *Weaker than ProtonBound:* no folder restriction or per-tool list found (*scoping*). It tells the AI that
  email is untrusted but does not fence the text (*injection*). **It does not verify Bridge's certificate**, so
  it would not detect another program posing as Bridge. It opens untrusted PDFs in the process connected to
  your mail. Its drafts always carry HTML, and in our tests Bridge kept only that version. No quote folding
  found (*tokens*).

**[`proton-mcp`](https://github.com/kingbin/proton-mcp)** — kingbin's read-only server (TypeScript, macOS
only, 0★).
- *Stronger than ProtonBound:* it always requires a pinned certificate. **ProtonBound does not, when Bridge is
  on the same computer.**
- *Same as ProtonBound:* it requires a folder list and fences untrusted text.
- *Weaker than ProtonBound:* it cannot draft or organise mail. No quote folding found (*tokens*).

## Generic IMAP/SMTP

These can work with Bridge but are not built around it or its self-signed certificate.

**[`mcp-email-server`](https://github.com/Wh1isper/mcp-email-server)** — the popular baseline (Python, 471★).
- *Stronger than ProtonBound:* it has a settings page. **ProtonBound does not.**
- *Same as ProtonBound:* both can restrict who is emailed. It requires a recipient list before it will send.
  In ProtonBound the list is optional.
- *Weaker than ProtonBound:* no limit found on which folders are read (*scoping*). Deleting and organising are
  allowed unless turned off. It warns about untrusted content in tool descriptions but does not fence the text
  (*injection*). No quote folding found (*tokens*).

**[`email-mcp`](https://github.com/codefuturist/email-mcp)** — the feature-rich option (TypeScript, 190★).
- *Stronger than ProtonBound:* it has scheduled sending, templates, alerts and an audit trail. **ProtonBound
  has none of these.**
- *Weaker than ProtonBound:* sending is on unless you choose read-only. No folder restriction (*scoping*) or
  fencing (*injection*) found. It removes quotes only when the agent asks (*tokens*).

**[`mail-mcp`](https://github.com/tecnologicachile/mail-mcp)** — a security-minded generic server (Rust, 140★).
- *Stronger than ProtonBound:* it supports Exchange and Microsoft 365. **ProtonBound does not.**
- *Same as ProtonBound:* it cannot send by default.
- *Weaker than ProtonBound:* no folder restriction found (*scoping*). It sanitises HTML, which removes dangerous
  markup but not plain text that instructs the agent, and no fence was found (*injection*). No Markdown
  conversion or quote folding found (*tokens*).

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
