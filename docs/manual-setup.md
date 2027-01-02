# Setting up by hand

[Getting started](../GETTING_STARTED.md) covers the usual way, which is quicker. This page is for writing the
workspace file yourself, or installing without uv.

## Write the workspace file

In your home folder, create a folder called `.protonbound` and a file in it called
`my-mail.yaml`. Paste this in, then change the two marked lines:

```yaml
name: my-mail
description: Mail from my clients. Use it for questions about client work.

account:
  username: you@proton.me          # change this: the username from Bridge

mail:
  permission: read-write           # may save drafts, but not send
  scope:
    sources:
      - Folders/Clients            # change this: the folder the AI can see
  write_targets:
    drafts: Drafts
    trash: Trash
  tools:
    - get_workspace_info
    - list_folders
    - digest
    - get_thread
    - get_message
    - search_mail
    - draft_reply
    - save_draft
    - update_draft
```

Write folder names the way Bridge does. `--check` lists them exactly as they must be written, which
matters for names containing `&` or accented letters:

| In Proton Mail | In this file |
|---|---|
| A folder called Clients | `Folders/Clients` |
| A folder inside it called Acme | `Folders/Clients/Acme` |
| A label called Important | `Labels/Important` |
| Your inbox | `INBOX` |

Including a folder does not include the folders inside it, so list each one you want. Capital letters
matter.

To let the AI read but not draft, change `read-write` to `readonly` and remove the last three tools.

With Bridge running, get its certificate fingerprint:

```bash
protonbound --show-cert --workspace ~/.protonbound/my-mail.yaml
```

Add the `bridge_cert_sha256` line it prints under `account:`, below `username`. ProtonBound uses it to
recognise Bridge and [will not connect without it](configuration.md#pin-bridges-certificate).

Then save the Bridge password and check the result:

```bash
protonbound --set-password --workspace ~/.protonbound/my-mail.yaml
protonbound --check --workspace ~/.protonbound/my-mail.yaml
```

## Using pip instead of uv

This needs Python 3.11.5 or newer.

**Windows (PowerShell)**

```powershell
git clone https://github.com/dazzle-blip/code-protonbound.git
cd code-protonbound
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
```

**macOS and Linux**

```bash
git clone https://github.com/dazzle-blip/code-protonbound.git
cd code-protonbound
python3 -m venv .venv
.venv/bin/python -m pip install -e .
```

Where the guides say `protonbound`, use `.\.venv\Scripts\protonbound.exe` on Windows or
`.venv/bin/protonbound` elsewhere, from that folder. To update, run `git pull` and the `pip install`
command again.

On Windows, the `python` shortcut that opens the Microsoft Store is not a real Python. Install it from
[python.org](https://www.python.org/downloads/).
