"""Limiting a workspace by when mail arrived, going only by the date Bridge gives."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta

import pytest
from pydantic import ValidationError
from test_audit import _call
from test_client import SRC, MailError, _client, _FakeIMAP, _mid, _msg
from test_tool_surface import _workspace

from protonbound import mail as mailmod
from protonbound.config import MailConfig, Permission, ScopeConfig, load_workspace
from protonbound.mail import _parse_fetch
from protonbound.scope import ScopeError, message_in_scope
from protonbound.server import build_server


def _local(*when) -> datetime:
    return datetime(*when).astimezone()


def _scope(**limits) -> ScopeConfig:
    return ScopeConfig(sources=[SRC], **limits)


def _allowed(received, **limits) -> bool:
    return message_in_scope(SRC, [], False, _scope(**limits), received)


def _setup(arrivals, **limits):
    fake = _FakeIMAP({
        SRC: [{"uid": str(n), "raw": _msg(f"<m{n}@x>", subject=f"Mail {n}"), "flags": set(),
               **({"received": when} if when else {})} for n, when in enumerate(arrivals, 1)],
        "Drafts": [], "Trash": [],
    })
    client = _client(fake, sources=[SRC], allow_delete=True)
    data = client._mail.model_dump(exclude_unset=True)
    client._mail = MailConfig(**{**data, "scope": {"sources": [SRC], **limits}})
    client._scope = client._mail.scope
    return client, fake


def _seen(client) -> list[str]:
    return sorted(client._ids.decode(row["id"])[1] for row in client.search_mail() if "id" in row)


# -- the rule --------------------------------------------------------------------------


def test_since_includes_its_day_and_before_does_not():
    limits = {"since": date(2024, 1, 1), "before": date(2026, 1, 1)}
    assert not _allowed(_local(2023, 12, 31, 23, 59, 59), **limits)
    assert _allowed(_local(2024, 1, 1), **limits)
    assert _allowed(_local(2025, 12, 31, 23, 59, 59), **limits)
    assert not _allowed(_local(2026, 1, 1), **limits)


def test_each_limit_works_alone():
    assert _allowed(_local(2001, 1, 1), before=date(2026, 1, 1))
    assert _allowed(_local(2030, 1, 1), since=date(2026, 1, 1))
    now = datetime.now(UTC)
    assert _allowed(now - timedelta(days=89), max_age_days=90)
    assert not _allowed(now - timedelta(days=91), max_age_days=90)


def test_mail_with_no_arrival_date_is_out_of_scope_only_when_dates_are_limited():
    assert _allowed(None)
    for limits in ({"since": date(2000, 1, 1)}, {"before": date(2100, 1, 1)}, {"max_age_days": 9999}):
        assert not _allowed(None, **limits)


@pytest.mark.parametrize("limits", [
    {"since": None}, {"before": None}, {"max_age_days": None},  # blank must not mean "any"
    {"since": 20240101}, {"since": "01/02/2024"}, {"since": "yesterday"},
    # Windows can't work out midnight on these.
    {"since": date(1970, 1, 1)}, {"before": date(3000, 1, 1)}, {"before": date(3500, 1, 1)},
    {"max_age_days": 0}, {"max_age_days": -1}, {"max_age_days": True}, {"max_age_days": 1.5},
    {"since": date(2026, 1, 1), "before": date(2026, 1, 1)},
    {"since": date(2026, 1, 1), "before": date(2024, 1, 1)},
    {"max_age_days": 90, "since": date(2024, 1, 1)},
    {"max_age_days": 90, "before": date(2024, 1, 1)},
])
def test_unusable_limits_stop_it_loading(limits):
    with pytest.raises(ValidationError, match="|".join(limits)):
        _scope(**limits)


def test_the_earliest_and_latest_dates_allowed_work():
    assert _allowed(datetime.now(UTC), since=date(1971, 1, 1), before=date(2999, 12, 31))


def test_dates_can_be_written_plainly_in_the_file(tmp_path):
    path = tmp_path / "w.yaml"
    path.write_text(
        "name: w\ndescription: d\naccount: {username: me@proton.me}\nmail:\n  permission: readonly\n"
        "  scope:\n    sources: [All Mail]\n    since: 2024-01-01\n    before: '2026-01-01'\n",
        "utf-8")
    scope = load_workspace(path).mail.scope
    assert (scope.since, scope.before) == (date(2024, 1, 1), date(2026, 1, 1))


# -- through the client ----------------------------------------------------------------

OLD, NEW = datetime(2020, 5, 1, tzinfo=UTC), datetime(2026, 5, 1, tzinfo=UTC)


def test_only_mail_from_the_period_is_listed():
    client, _ = _setup([OLD, NEW, None], before=date(2024, 1, 1))
    assert _seen(client) == ["1"]
    assert len(client.digest(unread_only=False)) == 1
    client, _ = _setup([OLD, NEW, None], since=date(2024, 1, 1))
    assert _seen(client) == ["2"]
    client, _ = _setup([OLD, NEW, None])
    assert _seen(client) == ["1", "2", "3"]


@pytest.mark.parametrize("action", [
    lambda c, i: c.get_message(i), lambda c, i: c.draft_reply(i, "b"),
    lambda c, i: c.draft_forward(i), lambda c, i: c.set_seen(i, True),
    lambda c, i: c.set_star(i, True), lambda c, i: c.delete_message(i),
])
def test_mail_outside_the_period_cannot_be_reached_by_id(action):
    client, fake = _setup([NEW], before=date(2024, 1, 1))
    before = repr(fake._mb)
    with pytest.raises(ScopeError):
        action(client, _mid(client, SRC, "1"))
    assert repr(fake._mb) == before


def test_an_email_ages_out_during_a_session(monkeypatch):
    client, fake = _setup([datetime.now(UTC) - timedelta(days=5)], max_age_days=10)
    mid = client.search_mail()[0]["id"]
    assert client.get_message(mid)
    fake._mb[SRC][0]["received"] -= timedelta(days=6)
    with pytest.raises((ScopeError, MailError)):
        client.get_message(mid)


def test_the_date_written_by_the_sender_is_ignored():
    client, fake = _setup([NEW], before=date(2025, 1, 1))
    fake._mb[SRC][0]["raw"] = (
        b'X-Fake: INTERNALDATE "01-Jan-2020 00:00:00 +0000"\r\n' + _msg("<s@x>"))  # Date: 2024
    assert _seen(client) == []


def test_old_mail_is_found_behind_a_lot_of_newer_mail(monkeypatch):
    monkeypatch.setattr(mailmod, "_MAX_SCAN_PER_SOURCE", 3)
    client, _ = _setup([OLD, *[NEW] * 10], before=date(2024, 1, 1))
    assert _seen(client) == ["1"]


@pytest.mark.parametrize("raw", [
    b'INTERNALDATE "01-May-2026 09:30:00 +0200"', b'INTERNALDATE " 1-May-2026 09:30:00 +0200"'])
def test_arrival_dates_are_read_from_either_side_of_the_headers(raw):
    when = datetime(2026, 5, 1, 7, 30, tzinfo=UTC)
    before = [(b"1 (UID 7 " + raw + b" BODY[] {0}", b""), b")"]
    after = [(b"1 (UID 7 BODY[] {0}", b""), b" " + raw + b")"]
    assert [_parse_fetch(SRC, data)[0].received for data in (before, after)] == [when, when]


@pytest.mark.parametrize("raw", [b"", b'INTERNALDATE "99-May-2026 09:30:00 +0200"',
                                 b'INTERNALDATE "nonsense"'])
def test_a_missing_or_impossible_arrival_date_is_none(raw):
    assert _parse_fetch(SRC, [(b"1 (UID 7 " + raw + b" BODY[] {0}", b""), b")"])[0].received is None


def test_the_agent_is_told_the_period():
    client, _ = _setup([OLD], since=date(2019, 1, 1), before=date(2024, 1, 1))
    ws = _workspace(Permission.read_write, allow_delete=True)
    client._mail.tools = ws.mail.tools
    ws.mail = client._mail
    server = build_server(ws, client=client)
    shown = json.loads(_call(server, "get_workspace_info")[0])["scope"]["received"]
    assert shown == {"since": "2019-01-01", "before": "2024-01-01"}
    assert "on or after 2019-01-01 and before 2024-01-01" in server.instructions
    ws.mail.scope = _scope(max_age_days=30)
    assert "in the last 30 days" in build_server(ws, client=client).instructions
    ws.mail.scope = _scope()
    assert "received" not in build_server(ws, client=client).instructions.lower().split("workspace")[-1]
