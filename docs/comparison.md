# How ProtonBound compares

Other email MCP servers exist, both Proton-specific and generic IMAP/SMTP. The constant across almost all of
them is that they optimise for **capability**, and a capability a hijacked agent holds *is* the blast radius
an injected message can abuse.

ProtonBound instead competes on four axes the others mostly leave on the table. Each entry below is rated
against them. *Strengths* are only things ProtonBound does not do:

- **Scoping** — ProtonBound is deny-by-default (only the folders, addresses or starred mail you list) and runs
  one scope per process. Most others expose the **full mailbox**.
- **Prompt-injection defence** — ProtonBound wraps every body, subject and attachment name in an
  `<untrusted-email-content>` fence, defangs attempts to forge that boundary, strips common hidden text and
  hands out opaque, session-scoped message ids. Most others pass sender-written text to the model unfenced.
- **Mail at rest** — ProtonBound keeps no cache, index or database. Bridge already holds a local copy, and a
  second one is a new copy of your decrypted mail to secure, sync and leak. Several others create exactly that.
- **Token optimisation** — ProtonBound converts HTML to Markdown and folds repeated quotes, so far less text
  reaches the model (cheaper, and a smaller surface for content-borne tricks). Most others return the full
  quoted chain.

## Proton-specific

**[`proton-mail-bridge-client`](https://github.com/googlarz/proton-mail-bridge-client)** — the most-starred
Proton server we found (JavaScript, 129 tools, 114★).
- *Strengths:* broad mail automation and an audit log, neither of which ProtonBound has. If you turn it
  on, the server forces a manual approval: nothing is sent or deleted until you click yes. ProtonBound does not
  force this. It relies on your AI application's own approval prompts.
- *Same as ProtonBound:* it can be restricted to drafts only.
- *Where it's weaker:* unless a mode is set, it **sends without approval**. It **copies your mail into a SQLite
  database on disk**: subjects, addresses and message previews, from Inbox and Sent by default, with no
  encryption found (*mail at rest*). It has no folder scoping that we found (*scoping*). It scores messages for
  risk instead of fencing them, so an attack it does not recognise goes through unmarked (*injection*).

**[`proton-mcp`](https://github.com/jorgenclaw/proton-mcp)** — the maximal Proton suite, by jorgenclaw (Node, 36
tools, 39★).
- *Strengths:* broadest reach by far: Mail, **Pass, Drive, Calendar and VPN** in one server. ProtonBound is mail
  only.
- *Where it's weaker:* that breadth is the blast radius. It sends directly, with no folder scoping (*scoping*) and
  no body fencing (*injection*) that we found, and returns raw HTML when a message has no plain text
  (*tokens*). It does not verify Bridge's certificate. A hijacked agent has far more to abuse. No changes since
  its first release in March 2026.

**[`mailpouch`](https://github.com/chandshy/mailpouch)** — the configurable one (TypeScript, up to 86 tools, 21★).
- *Strengths:* the server forces a manual approval before a destructive action, such as deleting: nothing happens
  until you click yes. This needs an AI application that supports it; otherwise the agent can confirm for you.
  ProtonBound does not force this. It relies on your AI application's own approval prompts.
- *Same as ProtonBound:* it cannot send by default, and applications can be given separate permissions.
- *Where it's weaker:* folder limits are optional, and an empty list means *no* limit (*scoping*); in ProtonBound
  an empty list is an error. It does not fence message text (*injection*). Its optional search index stores
  **decrypted message bodies** in SQLite (*mail at rest*). No quote folding found (*tokens*). A very large
  surface for a hijacked agent.

**[`proton-bridge-mcp`](https://github.com/miketigerblue/proton-bridge-mcp)** — closest in construction (Python,
macOS only, 10 tools, 11★).
- *Strengths:* None.
- *Same as ProtonBound:* Python over Bridge, fenced message text and a pinned Bridge certificate.
- *Where it's weaker:* it exposes the **full mailbox** (*scoping*). It can send, and the acknowledgement flag it
  asks for is supplied by the agent, so a hijacked agent can supply it too. Its pin trusts whatever certificate is
  present on the first run, without asking you. No Markdown conversion or quote folding found (*tokens*).

**[`proton-safe-mcp`](https://github.com/fbossiere/proton-safe-mcp)** — closest in purpose (Python, Linux only, 14
tools, 9★).
- *Strengths:* it can give the AI the text of PDF, TXT and CSV attachments, which ProtonBound does not do.
- *Same as ProtonBound:* it cannot send. It has no sending code, and ProtonBound has none once you
  [delete `smtp.py`](configuration.md#remove-sending-completely).
- *Where it's weaker:* it reads the **full mailbox**, with no folder scoping that we found (*scoping*). It tells the
  AI that email is untrusted but does not fence the text (*injection*). It **turns off certificate checking**, so
  it cannot tell Bridge from another program posing as it. It opens strangers' PDFs inside the process connected
  to your mail. Its drafts always carry HTML, and in our tests Bridge kept only that version. No quote folding
  found (*tokens*).

**[`proton-mcp`](https://github.com/kingbin/proton-mcp)** — closest in spirit, by kingbin (TypeScript, macOS only, 4
tools, 0★).
- *Strengths:* None.
- *Same as ProtonBound:* mandatory folder scoping, fenced text and certificate pinning.
- *Where it's weaker:* it only reads. It cannot draft, organise or send. ProtonBound with `permission: readonly`
  does the same job on Windows, macOS and Linux. No quote folding found (*tokens*).

## Generic IMAP/SMTP (not built around Bridge)

**[`mcp-email-server`](https://github.com/Wh1isper/mcp-email-server)** — the popular baseline (Python, 471★).
- *Strengths:* None.
- *Same as ProtonBound:* it can restrict who is emailed.
- *Where it's weaker:* its limits cover recipients, not reading: there is **no folder-level scope** that we found
  (*scoping*). Deleting and organising are allowed unless you turn them off. It warns about untrusted content in
  its tool descriptions but does not fence the text itself (*injection*). Its local index stores subjects and
  senders in SQLite (*mail at rest*). No quote folding found (*tokens*).

**[`email-mcp`](https://github.com/codefuturist/email-mcp)** — the feature-rich generic (TypeScript, 52 tools, 190★).
- *Strengths:* scheduling, templates and alerts, which ProtonBound does not have.
- *Where it's weaker:* capability over containment. Sending is on unless you choose read-only. By default it keeps
  an **unencrypted SQLite mirror of your mail**, including message text, plus a store for attachments (*mail at
  rest*). It
  has no folder scoping (*scoping*) or fencing (*injection*) that we found. It strips quotes only when the agent
  asks (*tokens*).

**[`mail-mcp`](https://github.com/tecnologicachile/mail-mcp)** — the most security-minded generic peer (Rust, 140★).
- *Strengths:* supports Exchange and Microsoft 365, which ProtonBound does not.
- *Same as ProtonBound:* it cannot send by default.
- *Where it's weaker:* it has no deny-by-default folder scope that we found (*scoping*). It *sanitises* bodies but
  does not *fence* them, which removes dangerous markup but not plain text that gives the agent orders
  (*injection*). No Markdown conversion or quote folding found (*tokens*). ProtonBound contains the agent rather
  than relying on sanitisation alone.

## The common thread

ProtonBound is the only one of these we found that is **deny-by-default scoped and isolated per process**, **drafts
without any send capability loaded**, **fences every message as untrusted**, **keeps no copy of your mail** and
**trims HTML and quotes to cut tokens**, all at once. Some of the others are more capable. That capability is
precisely what an injected instruction turns against you. See the [security model](../SECURITY_MODEL.md).

> **Note:** this comparison was compiled by the ProtonBound project with **AI assistance**, from each project's
> public code and documentation, as of January 2027. It covers only the projects we reviewed, and we did not run
> most of them. Other projects move fast and details may be out of date or incomplete, so verify against each
> project's own source before relying on these claims. [Corrections are welcome](https://github.com/dazzle-blip/code-protonbound/issues).
