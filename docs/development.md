# Development

## Run the tests

```bash
git clone https://github.com/dazzle-blip/code-protonbound.git
cd code-protonbound
uv sync
uv run pytest
```

Most use a stand-in for Bridge, so you do not need a Proton account. GitHub runs them on Windows, macOS
and Linux, along with a check for known vulnerabilities in dependencies.

[How ProtonBound is tested](testing.md) lists what the tests cover and what they don't.

### Against a real mail server

These start ProtonBound as an AI application does and connect it to [pymap](https://github.com/icgood/pymap),
a small mail server holding invented mail in memory. Without pymap they are skipped.

```bash
uv run --with pymap==0.36.7 --with proxy-protocol==0.11.3 --with pysasl==1.2.0 pytest tests/test_mail_server.py
```

pymap is not Bridge, and these tests cannot cover sending.

### Against your own Bridge

This is optional, and never runs by itself. In Proton Mail, create two **empty** folders called
`ProtonBound Test` and `ProtonBound Test Private`. Then give it any workspace file that connects to Bridge:

```bash
uv run python tests/mail_server/bridge_check.py ~/.protonbound/my-mail.yaml
```

It adds three invented emails and a draft, checks that ProtonBound can use the first folder but not the
second, and moves what it added to Trash. It sends nothing, does not change your other mail, and stops if
either folder is missing or not empty. Only the connection details are taken from your workspace file.

Before proposing a change, also run the formatting checks:

```bash
uvx pre-commit run --all-files
```

Please add a test that fails without your change. If you touch a protection described in the
[security model](../SECURITY_MODEL.md), update that page too.

## See what the AI sees

`--inspect` runs the same tools as your AI app and prints the exact result, without involving an AI.
It reads your real mail, so be careful what you share from it.

```bash
uv run protonbound --workspace ~/.protonbound/my-mail.yaml --inspect digest --limit 5
uv run protonbound --workspace ~/.protonbound/my-mail.yaml --inspect search "invoice"
uv run protonbound --workspace ~/.protonbound/my-mail.yaml --inspect --raw search "invoice"
```

`--raw` prints plain JSON for use in other programs.

Ids work only within one session, so to open a conversation, start without a command:

```text
uv run protonbound --workspace ~/.protonbound/my-mail.yaml --inspect
inspect> digest --all
inspect> thread <thread_id>
inspect> message <message_id>
inspect> help
inspect> quit
```

It covers the reading tools only.

## Where things are

| File in `src/protonbound/` | What it does |
|---|---|
| `__main__.py` | The command line |
| `config.py` | Workspace settings and their checks |
| `scope.py` | Decides whether a folder, email, sender or recipient is allowed |
| `server.py` | The tools offered to the AI |
| `mail.py` | Talks to Bridge: reading, searching and drafts |
| `visible.py` | Removes hidden text |
| `compose.py` | Turns draft text into formatted mail |
| `saving.py` | Checks and saves attachments |
| `local_files.py` | Decides which files on this computer may be attached |
| `audit.py` | Records tool calls |
| `smtp.py` | Sending. The only file that can, and safe to delete |
| `inspector.py` | `--inspect` |
| `setup_wizard.py` | `--setup`. Offers only the restricted starting point |
| `check.py` | `--check` |

## Design notes

**No copy of your mail.** Bridge already keeps one on your computer. A second would add another thing to
protect and keep up to date. ProtonBound reads from Bridge each time and keeps only ids and reply links
in memory.

**Emails become Markdown.** This drops code and layout the AI does not need, makes hidden text easier to
remove, and uses fewer tokens.

**Fixed jobs are done in code.** Adding signatures, removing repeated quotes, filling in reply headers and
choosing the sender do not need an AI, so a malicious email cannot influence them through one.

**Only one way to send.** `send_draft` takes a draft's id and nothing else, so what is sent is what was in
Drafts.

**Opening files is someone else's job.** ProtonBound checks that an attachment is the type it claims but
never reads the document. Programs that open untrusted documents are often attacked, so that work stays
out of the program holding your mail connection.
