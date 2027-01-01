# Tools

This is every tool ProtonBound has. None is available until you list it under `tools:` in the
[workspace file](configuration.md#tools). Each works only within the workspace's scope.

| Tool | What it does | Changes your mail? | Needs |
|---|---|---|---|
| `get_workspace_info` | Shows this workspace's folders, tools and limits | No | |
| `list_folders` | Lists the folders the AI can see | No | |
| `digest` | Lists recent conversations, newest first | No | |
| `get_thread` | Reads a conversation | No | |
| `get_message` | Reads one email in full | No | |
| `search_mail` | Finds emails | No | |
| `draft_reply` | Saves a reply to Drafts | Adds a draft | `read-write` |
| `save_draft` | Saves a new message to Drafts | Adds a draft | `read-write` |
| `update_draft` | Changes a draft | Old version goes to Trash | `read-write` and a Trash folder |
| `set_read` | Marks as read or unread | Yes | `read-write` |
| `set_star` | Adds or removes a star | Yes | `read-write` |
| `move_message` | Moves mail between allowed folders | Yes | `read-write` |
| `set_label` | Adds or removes an allowed label | Yes | `read-write` |
| `delete_message` | Moves mail to Trash | Yes | `allow_delete` and a Trash folder |
| `save_attachment` | Saves an attachment to your computer | No, but writes a file | `save_attachments` |
| `send_draft` | **Sends a saved draft** | Sends email | `allow_smtp` |

Nothing here empties Trash or changes folders, filters or account settings.

## Suggested sets

**Read only**, with `permission: readonly`:

```yaml
tools: [get_workspace_info, list_folders, digest, get_thread, get_message, search_mail]
```

**Read and draft**, with `permission: read-write`: add `draft_reply`, `save_draft` and `update_draft`.

**Read, draft and organise:** also add `set_read`, `set_star`, `move_message` and `set_label`.

## Inputs

For reviewing exactly what an agent can request. Inputs marked * are required.

### Reading

| Tool | Inputs |
|---|---|
| `digest` | `unread_only` (on unless turned off), `since_days`, `limit` (20), `source` (one folder), `with_snippets`, `snippet_chars`, `offset` |
| `get_thread` | `thread_id`* |
| `get_message` | `message_id`*, `offset` (to continue a long email) |
| `search_mail` | `query`, `from_addr`, `to_addr`, `since_days`, `unread_only`, `include_body` (also search the text; slower), `offset` |

`digest` shows only **unread** conversations unless asked otherwise. If you expected more, ask the AI
to include mail you have read.

Ids work only after the AI has been given them in the same session, so it cannot guess its way to
other emails. In conversations, repeated quoted text is left out and marked.

### Writing

| Tool | Inputs |
|---|---|
| `draft_reply` | `message_id`*, `body`*, `reply_all`, `attachments`, `append_signature` |
| `save_draft` | `to`*, `subject`*, `body`*, `attachments`, `append_signature` |
| `update_draft` | `draft_id`*, and any of `to`, `cc`, `bcc`, `subject`, `body`, `attachments`, `append_signature` |
| `send_draft` | `draft_id`* |

- `update_draft` changes only what it is given and keeps everything else, including formatting added in
  Proton Mail.
- To add Cc or Bcc to a new message, the AI saves the draft and then updates it.
- Recipients must be real email addresses. A new draft can also have none.
- Attachments come from emails the AI can see, or from your computer if you have set
  `allow_local_attachments`.

### Organising and files

| Tool | Inputs |
|---|---|
| `set_read` | `message_id`*, `read` |
| `set_star` | `message_id`*, `starred` |
| `move_message` | `message_id`*, `destination`* |
| `set_label` | `message_id`*, `label`*, `applied` |
| `delete_message` | `message_id`* |
| `save_attachment` | `message_id`*, `index`* (which attachment) |
