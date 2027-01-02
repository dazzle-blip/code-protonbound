# Troubleshooting

Start with this command. It tests each part of the setup and says how to fix what fails:

```bash
protonbound --check --workspace ~/.protonbound/my-mail.yaml
```

If it ends with "Ready to use", ProtonBound works. See
[the AI app cannot see it](#the-ai-app-cannot-see-it). If the command itself is not recognised, run
`uv tool update-shell` and open a new terminal.

## Error messages

| Message contains | What is wrong | What to do |
|---|---|---|
| `Workspace file not found` | The path is wrong, or the app started ProtonBound from another folder | Use the file's full path |
| `failed to load workspace` | There is a mistake in the workspace file | See [the workspace file will not load](#the-workspace-file-will-not-load) |
| `No Bridge password available` | No password is saved for that username | Run `--set-password` again. The `username` must be exactly the same as before |
| `actively refused` or `Connection refused` | Bridge is not running, or uses another port | Start Bridge. Compare its IMAP port with `imap_port` (normally 1143) |
| `no such user` | The username or password is not the one Bridge expects | Copy both again from Bridge. Use Bridge's password, **not** your Proton one |
| `certificate does not match the pinned` | Something other than the Bridge you recorded answered, or its certificate changed | If you have just reinstalled or reset Bridge, [record it again](configuration.md#pin-bridges-certificate). If not, find out why first |
| `its certificate is not pinned in the workspace file` | The workspace file has no `bridge_cert_sha256` line | [Record Bridge's certificate](configuration.md#pin-bridges-certificate), then restart your AI application |
| `audit log could not be written` | The [audit log](configuration.md#audit-log) is failing, for example because the disk is full | Run `--check`, which tests it. To carry on without one, set `audit_log: false` |
| `not a file in one of this workspace's local_attachment_folders` | The file is missing, or outside the folders you allowed | Move it into one of them, or add its folder |
| `No module named protonbound` or `protonbound` is not recognised | It is not installed, or the terminal cannot find it | Run `uv tool update-shell`, open a new terminal, then [reinstall](../GETTING_STARTED.md#2-install) if needed |

## The workspace file will not load

The message names the setting:

- **`Extra inputs are not permitted`**: that setting is misspelt or in the wrong section. Check it
  against [all settings](configuration.md#all-settings).
- **`Field required`**: a required setting is missing, or misspelt.
- **`tools allowlist includes ..., which needs ...`**: the tool needs another setting. Turn that on, or
  remove the tool.
- **An error about `scanning` or `mapping`**: the spacing is wrong. Use spaces, not tabs, and line up
  items as in the [example](../workspaces/example-clients.yaml). Put quotes around entries that start
  with `@`.

## The list is empty

ProtonBound connected, but none of your `sources` exist in Bridge, or no email passes your limits. `--check` lists the real names and
suggests the closest match. Check that:

- any [dates](configuration.md#dates) you set include the mail you expect
- folders start with `Folders/` and labels with `Labels/`
- a folder inside another includes both names: `Folders/Clients/Acme`
- capital letters and spaces match exactly
- names containing `&` or accented letters are written as `--check` lists them
- Bridge has finished syncing, if you have just made the folder

## The AI app cannot see it

1. **Quit the app completely and reopen it.** Closing the window often is not enough.
2. **Check that both paths are full paths**, and that the program file exists.
3. **On Windows, check the slashes.** Use `/`, or `\\` in place of each `\`.
4. **Check the file is valid JSON.** A missing or extra comma stops the whole file loading.
5. **Look at the app's log.** For Claude Desktop, that is `%APPDATA%\Claude\logs` on Windows or
   `~/Library/Logs/Claude` on macOS. Open the file with your workspace's name.

If it is connected but a tool is missing, add the tool to `tools:` in the workspace file and restart.

## Common questions

**The AI says there is no mail, but there is.**
Its list shows only unread mail by default. Ask it to include mail you have read. If that does not help,
check `require_starred` and `addresses` in your workspace file.

**I changed the workspace file and nothing happened.**
Restart your AI app. Settings are read only at the start.

**My reply shows up as a separate conversation.**
Bridge drops the link between a saved reply and the original email. Press Reply in Proton Mail and
paste the draft's text there.

**The draft I edited went back to an old version.**
Your change may not have reached Bridge when the AI edited the draft. Look for your version in Trash.

**An old version of a draft reappeared.**
Bridge occasionally does this just after an edit. ProtonBound moves it to Trash the next time it works
with drafts.

**Why cannot the AI read my attachments?**
By design, it sees only their names, types and sizes. You can
[let it save them](configuration.md#let-the-ai-read-attachments).

**Does it work with a free Proton account?**
No. Bridge needs a paid plan.

**Who can see my mail?**
ProtonBound runs on your computer and sends mail only to your AI app. If the app uses an online AI
service, that service receives the emails the assistant reads.

**How do I remove it?**
Delete its entry from your AI app's settings, remove the `protonbound` entry from your computer's
password store, run `uv tool uninstall protonbound`, then delete the `.protonbound` folder in your home
folder.

## Reporting a problem

[Open an issue](https://github.com/dazzle-blip/code-protonbound/issues) with your operating system, AI
app and the exact error. **Remove email addresses, folder names and message text first**, as issues
are public. Report security problems [privately](../SECURITY.md) instead.
