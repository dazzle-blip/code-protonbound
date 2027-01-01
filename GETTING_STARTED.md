# Getting started

This guide sets up the recommended starting configuration: chosen folders, no sending, and Bridge's
certificate pinned. Access is denied by default, so the agent gets only what you allow in step 3.

## 1. Requirements

- **Proton Mail Bridge**, installed, signed in and running. It needs a paid Proton plan.
  [Get Bridge](https://proton.me/mail/bridge).
- **Git**.
- **uv**, which also supplies Python if you do not have a suitable version.
  [Get uv](https://docs.astral.sh/uv/getting-started/installation/), or
  [use pip instead](#using-pip-instead-of-uv).

In Bridge, open your account's mailbox details and note the **username** and **password** shown there.
This is not your Proton password, which ProtonBound never needs.

## 2. Install

```bash
uv tool install git+https://github.com/dazzle-blip/code-protonbound
```

If `protonbound` is not recognised afterwards, run `uv tool update-shell` and open a new terminal.

## 3. Run setup

```bash
protonbound --setup
```

Setup asks for each of these in turn, and saves nothing until you confirm at the end:

1. **Bridge's certificate.** ProtonBound records its fingerprint and refuses anything else that later
   answers in Bridge's place.
2. **The username and password from Bridge.** The password goes into your computer's own password store
   (Windows Credential Manager, macOS Keychain or Linux Secret Service), not into a file.
3. **The folders the agent may read**, chosen from a list. Start with one that holds nothing sensitive:
   everything the agent reads is passed to your AI provider. Folders inside a chosen folder are not
   included.
4. **Read only, or read and save drafts.** Setup never enables sending, deleting or access to your files.

It then checks the result and prints the entry your AI application needs. The settings are in
`.protonbound/my-mail.yaml` in your home folder.

## 4. Connect your AI application

Copy the entry that setup printed into your application's MCP settings, then restart the application.
For Claude Desktop, those are under **Settings > Developer > Edit Config**. If the file already has an
`mcpServers` section, add the entry inside it.

[AI applications](docs/clients.md) covers Claude Desktop, Claude Code, Cursor and VS Code.

## 5. Verify the limits

1. Ask: **"Show the workspace info for my-mail."** Confirm that it lists only your folders and reports
   that it cannot send.
2. Ask: **"List recent conversations in my-mail, including read ones."** Confirm that all of them belong to
   those folders.
3. If you allowed drafts, ask: **"Save a test draft addressed to me."** Confirm that it appears in Drafts
   and was not sent.

Review every draft before sending it. A malicious email can influence what the agent writes.

## Checking a setup

Run this whenever something does not work, and after every update:

```bash
protonbound --check --workspace ~/.protonbound/my-mail.yaml
```

It tests the workspace file, Bridge, the certificate, the password and each folder, and says how to fix
what fails. It also reports whether sending is disabled, enabled or deleted, and lists your folders as
they must be written in the file.

## Next steps

- **[Remove the sending code](docs/configuration.md#remove-sending-completely)** if this installation should
  never send.
- [Settings](docs/configuration.md): scope, attachments, signatures and limits
- [Tools](docs/tools.md): what each tool does
- [Security model](SECURITY_MODEL.md#what-it-does-not-protect-against): what ProtonBound cannot protect
  you from

For a second, separate set of folders, run `protonbound --setup` again and give it a different name. Each
workspace runs on its own and cannot reach the other's mail.

## Updating

Read the [changelog](CHANGELOG.md), then run:

```bash
uv tool upgrade protonbound
```

Restart your AI application afterwards. If you deleted the sending code, updating can restore it: run
`--check` to see.

## Writing the file yourself

Setup is optional. In your home folder, create a folder called `.protonbound` and a file in it called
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

Where this guide says `protonbound`, use `.\.venv\Scripts\protonbound.exe` on Windows or
`.venv/bin/protonbound` elsewhere, from that folder. To update, run `git pull` and the `pip install`
command again.

On Windows, the `python` shortcut that opens the Microsoft Store is not a real Python. Install it from
[python.org](https://www.python.org/downloads/).
