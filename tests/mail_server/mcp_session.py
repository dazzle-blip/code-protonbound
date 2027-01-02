"""Runs ProtonBound as a program and calls its tools over MCP, as an AI application does."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class Refused(Exception):
    """A tool call came back as an error."""


def use(workspace: Path, steps, environment: dict | None = None):
    """Starts `protonbound` with this workspace file and returns ``await steps(call)``."""

    async def run():
        command = StdioServerParameters(
            command=sys.executable, args=["-m", "protonbound", "--workspace", str(workspace)],
            env={**os.environ, **(environment or {})})
        async with stdio_client(command) as streams, ClientSession(*streams) as session:
            await session.initialize()

            async def call(tool, **arguments):
                result = await session.call_tool(tool, arguments)
                text = "\n".join(part.text for part in result.content)
                if result.isError:
                    raise Refused(text)
                content = result.structuredContent
                if content is None:
                    return json.loads(text)
                return content["result"] if set(content) == {"result"} else content

            return await steps(call)

    return asyncio.run(asyncio.wait_for(run(), 120))


async def find(call) -> dict[str, str]:
    """Every email the AI can find, as {subject: id}."""

    return {row["subject"].split(">")[1].split("<")[0]: row["id"]
            for row in await call("search_mail") if "id" in row}
