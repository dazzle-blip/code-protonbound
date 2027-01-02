"""Starts pymap, a mail server kept in memory. Its own command doesn't start on Windows, where
asyncio has no signal handlers, so this skips them: the tests end the process instead."""

import asyncio

from pymap.main import main

asyncio.BaseEventLoop.add_signal_handler = lambda self, *args: None
if hasattr(asyncio, "ProactorEventLoop"):
    asyncio.ProactorEventLoop.add_signal_handler = lambda self, *args: None

if __name__ == "__main__":
    main()
