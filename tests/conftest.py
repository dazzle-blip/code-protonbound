"""Keeps every test away from this computer's real system log, password store and home folder."""

from __future__ import annotations

import pytest

from protonbound import audit, config


@pytest.fixture(autouse=True)
def system_log(monkeypatch, tmp_path_factory):
    """Entries sent to the system log, in order."""

    entries: list[str] = []
    monkeypatch.setattr(config, "_PLATFORM", "win32")  # the same defaults everywhere
    monkeypatch.setattr(audit, "_write_system", lambda text, ok: entries.append(text))
    monkeypatch.setattr(audit, "load_key", lambda create=False: b"k" * 32)
    monkeypatch.setattr(audit, "default_folder", lambda: tmp_path_factory.getbasetemp() / "logs")
    return entries
