"""Deleting smtp.py really removes sending. Other tests only pretend that it is missing."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import protonbound

SCRIPT = """
import asyncio, importlib, sys
from pathlib import Path
import protonbound
from protonbound.config import load_workspace
from protonbound.server import build_server

assert Path(protonbound.__file__).parent == Path(sys.argv[1]), protonbound.__file__
workspace = load_workspace(sys.argv[2])
assert workspace.mail.allow_smtp and "send_draft" in workspace.mail.tools
server = build_server(workspace)
print("TOOLS", *sorted(tool.name for tool in asyncio.run(server.list_tools())))
print("NEVER", "can NEVER send" in server.instructions)
try:
    asyncio.run(server.call_tool("send_draft", {"draft_id": "x"}))
except Exception as exc:
    print("CALL", exc)
print("SMTPLIB", "smtplib" in sys.modules)
"""


def _run(package: Path, workspace: Path) -> str:
    result = subprocess.run(
        [sys.executable, "-c", SCRIPT, str(package), str(workspace)],
        capture_output=True, text=True, env={**os.environ, "PYTHONPATH": str(package.parent)},
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_without_the_file_nothing_can_send_even_with_sending_turned_on(tmp_path):
    package = tmp_path / "copy" / "protonbound"
    shutil.copytree(Path(protonbound.__file__).parent, package,
                    ignore=shutil.ignore_patterns("__pycache__"))
    workspace = tmp_path / "w.yaml"
    workspace.write_text(
        "name: t\ndescription: d\naccount: {username: me@proton.me}\n"
        "mail:\n  audit_log: {system: false, local: false}\n"
        "  permission: read-write\n  allow_smtp: true\n"
        "  scope: {sources: [Folders/Clients]}\n  write_targets: {drafts: Drafts}\n"
        "  tools: [draft_reply, send_draft]\n", "utf-8")

    assert "TOOLS draft_reply send_draft" in _run(package, workspace)  # the file is what matters

    (package / "smtp.py").unlink()
    out = _run(package, workspace)
    assert "TOOLS draft_reply\n" in out and "NEVER True" in out
    assert "CALL Unknown tool: send_draft" in out and "SMTPLIB False" in out
    for file in package.rglob("*.py"):
        assert not re.search(r"^\s*(import|from) smtplib", file.read_text("utf-8"), re.M), file
