# Getting started

Five steps. At the end, your AI can read the mail you choose, and cannot send anything.

## 1. Before you start

- **Proton Mail Bridge**, running and signed in. It needs a paid Proton plan.
  [Get Bridge](https://proton.me/mail/bridge)
- **Git** and **uv**. [Get uv](https://docs.astral.sh/uv/getting-started/installation/), or
  [install with pip](docs/manual-setup.md#using-pip-instead-of-uv)

## 2. Install

In a terminal:

```bash
uv tool install git+https://github.com/dazzle-blip/code-protonbound
```

## 3. Run setup

```bash
protonbound --setup
```

If that is not recognised, run `uv tool update-shell`, open a new terminal and try again.

| Setup asks | What to answer |
|---|---|
| Trust this certificate? | `y`, if Bridge is running. ProtonBound will then refuse anything posing as Bridge |
| Bridge username and password | Copy both from your account's mailbox details in Bridge. This is **not** your Proton password |
| Which folders and labels? | The numbers of the ones the AI may read. See [what to choose](#what-should-the-ai-see) |
| Read only, or save drafts? | `1` to read only, or `2` to let it write drafts for you to send |
| A name and description | Press Enter to accept the suggestions |
| Save this? | `y`. Nothing is saved before this |

Your password goes into your computer's password store, never into a file.

## 4. Connect your AI app

Setup prints an entry for your app. In Claude Desktop, open **Settings > Developer > Edit Config**, add the
entry, then quit Claude completely and open it again.

Using something else, or not sure where it goes? See [AI apps](docs/clients.md).

## 5. Try it

Ask your AI:

1. **"Show the workspace info for my-mail."** It should list only the folders you chose, and say that it
   cannot send.
2. **"List recent conversations in my-mail, including read ones."** They should all come from those folders.

Something wrong? This tests each part and says how to fix it:

```bash
protonbound --check --workspace ~/.protonbound/my-mail.yaml
```

## What should the AI see?

Everything the AI reads goes to its provider, so start small. You can change this later.

| You want it to see | Choose in setup |
|---|---|
| One topic | That folder or label |
| Only your inbox | `INBOX` |
| **Your whole mailbox** | `All Mail`, the last one in the list |
| Only mail you star | `All Mail`, then [add one line](#only-mail-you-star) |

- **A folder does not include the folders inside it.** Choose each one you want.
- **`INBOX` is only your inbox.** Mail you have archived, sent or filed in a folder is not in it.

### Your whole mailbox

`All Mail` covers every folder, including sent and archived mail. Proton leaves out Spam and Trash unless you
change that in its settings. Before you choose it:

- **Any email you have could reach your AI's provider**, including password resets and bank messages.
- **Choose read only.** One malicious email could otherwise misuse your whole mailbox.
- **Consider leaving out old mail.** Adding `max_age_days: 90` under `scope:` hides everything older than 90
  days. See [Dates](docs/configuration.md#dates).
- It looks at the 5,000 emails most recently added to each folder or label, so older mail may not be found.
- If `All Mail` is missing from the list, turn on **Show All Mail** in Bridge's advanced settings.

In the workspace file, it looks like this:

```yaml
mail:
  permission: readonly
  scope:
    sources: [All Mail]
```

### Only mail you star

Open `.protonbound/my-mail.yaml` in your home folder and add `require_starred`:

```yaml
  scope:
    sources: [All Mail]
    require_starred: true
```

Restart your AI app. Starring an email in Proton Mail now shows it to the AI, and removing the star hides it
again.

You can also limit it to certain addresses or dates. See [Scope](docs/configuration.md#scope).

## Next steps

- **Keep work and personal mail apart:** run `protonbound --setup` again with a different name. Neither can
  reach the other's mail.
- **Never want it to send?** [Remove the sending code](docs/configuration.md#remove-sending-completely).
- **Know the limits:** read [what ProtonBound cannot protect you
  from](SECURITY_MODEL.md#what-it-does-not-protect-against).
- **Change something:** see [Settings](docs/configuration.md) and [Tools](docs/tools.md), or
  [write the file by hand](docs/manual-setup.md).

## Updating

Read the [changelog](CHANGELOG.md), then run this and restart your AI app:

```bash
uv tool upgrade protonbound
```

If you removed the sending code, an update can bring it back. Run `--check` to see.
