# Connect your AI app

Complete steps 1 to 3 of [Getting started](../GETTING_STARTED.md) first. **Setup prints the exact entry for
your computer, so use that in place of the example paths below.**

Every app needs the same two things, as **full paths**:

| | Windows | macOS and Linux |
|---|---|---|
| **Command** | `C:/Users/you/.local/bin/protonbound.exe` | `/Users/you/.local/bin/protonbound` |
| **Workspace** | `C:/Users/you/.protonbound/my-mail.yaml` | `/Users/you/.protonbound/my-mail.yaml` |

Short paths often fail because apps start ProtonBound from a different folder. On Windows, use `/` in
paths as shown, or double every backslash (`C:\\Users\\you`).

**Never put your Bridge password in an app's settings.** ProtonBound reads it from your computer's
password store.

**Choose an app that cannot run commands or edit your files.** One that can, such as Claude Code, Cursor or
VS Code in agent mode, could get round ProtonBound's limits. See [why](#other-tools-in-the-same-app).

Use your personal settings rather than a project's, so that your mail is not available in every copy
of a shared project.

## Claude Desktop

1. Open **Settings > Developer > Edit Config**.
2. Add the `my-mail` entry inside `mcpServers`:

   ```json
   {
     "mcpServers": {
       "my-mail": {
         "command": "C:/Users/you/.local/bin/protonbound.exe",
         "args": ["--workspace", "C:/Users/you/.protonbound/my-mail.yaml"]
       }
     }
   }
   ```

3. Quit Claude Desktop completely, not just its window, and open it again.

The file is `%APPDATA%\Claude\claude_desktop_config.json` on Windows and
`~/Library/Application Support/Claude/claude_desktop_config.json` on macOS.
[Claude Desktop's guide](https://modelcontextprotocol.io/docs/develop/connect-local-servers)

## Claude Code

**Windows**

```powershell
claude mcp add --scope user --transport stdio my-mail -- C:/Users/you/.local/bin/protonbound.exe --workspace C:/Users/you/.protonbound/my-mail.yaml
```

**macOS and Linux**

```bash
claude mcp add --scope user --transport stdio my-mail -- /Users/you/.local/bin/protonbound --workspace /Users/you/.protonbound/my-mail.yaml
```

Check it with `claude mcp list`, or type `/mcp` inside Claude Code.
[Claude Code's guide](https://code.claude.com/docs/en/mcp)

**Claude Code can run commands and edit files, so ProtonBound's limits may not hold.** Read
[the note on other tools](#other-tools-in-the-same-app) before you connect it.

## Cursor

Add the same `mcpServers` block to `~/.cursor/mcp.json`, in your home folder. Restart Cursor and check
that `my-mail` is switched on in its MCP settings. [Cursor's guide](https://cursor.com/docs/mcp)

## VS Code

1. Open the Command Palette and run **MCP: Open User Configuration**.
2. Add the `my-mail` entry. Newer files call the outer section `mcpServers`; if yours already has a
   section called `servers`, add it there instead.
3. Run **MCP: List Servers** and start `my-mail`.

[VS Code's guide](https://code.visualstudio.com/docs/agents/reference/mcp-configuration)

## Any other app

ProtonBound is a local "stdio" MCP server. Give the app the command and workspace path from the table
above. It does not offer a web address, so apps that accept only remote servers cannot use it.

## More than one workspace

Add one entry for each workspace file, with a different name:

```json
{
  "mcpServers": {
    "work-mail": {
      "command": "C:/Users/you/.local/bin/protonbound.exe",
      "args": ["--workspace", "C:/Users/you/.protonbound/work.yaml"]
    },
    "club-mail": {
      "command": "C:/Users/you/.local/bin/protonbound.exe",
      "args": ["--workspace", "C:/Users/you/.protonbound/club.yaml"]
    }
  }
}
```

Each runs separately and cannot reach the other's mail. An assistant connected to both can still read
from one and write in the other, so for full separation connect them to different apps or profiles.

## Other tools in the same app

ProtonBound controls only its own tools. If the same assistant can also browse the web or send messages
another way, a malicious email could try to use those instead.

**An assistant that can run commands or edit files as you can go round ProtonBound completely.** It could
change ProtonBound's code or your workspace file, or read the Bridge password from your password store and
connect to your mail directly. ProtonBound cannot prevent this.

Use an app or profile with as few other tools as possible. If you do connect an assistant that can run
commands, keep its approval prompts on and read each one. That lowers the risk but does not remove it.
