"""The audit log records every tool call, and never what the mail says."""

from __future__ import annotations

import asyncio
import email
import json
import os
import shutil
import time
from pathlib import Path

import pytest
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import ValidationError
from test_client import _FakeIMAP
from test_setup_and_check import PASSWORD, USER, bridge, check, workspace  # noqa: F401

from protonbound import __main__ as cli
from protonbound import audit, config
from protonbound.config import TOOL_GATES, AccountConfig, MailConfig, Workspace, WorkspaceMeta
from protonbound.mail import ProtonMailClient
from protonbound.server import build_server

SRC, OTHER = "Folders/Clients", "Folders/Done"
SECRET = "zebra"  # appears in every part of the message that must never be logged
RAW = (
    f"From: {SECRET} <{SECRET}@example.com>\r\nTo: me@proton.me\r\nSubject: {SECRET}\r\n"
    "Date: Mon, 01 Jan 2027 10:00:00 +0000\r\nMessage-ID: <{0}@example.com>\r\n"
    f'Content-Type: text/plain; name="{SECRET}.txt"\r\n\r\n{SECRET}\r\n'
)
ACTIONS = {name for name, gate in TOOL_GATES.items() if gate != "read"}


def _server(*, tools=None, messages=("one",), **settings):
    """A real server and client over a fake mailbox."""

    mail = MailConfig(
        permission="read-write", scope={"sources": [SRC, OTHER]}, allow_delete=True,
        write_targets={"drafts": "Drafts", "trash": "Trash"},
        tools=tools if tools is not None else [
            t for t, gate in TOOL_GATES.items() if gate in ("read", "write", "delete")],
        **settings,
    )
    account = AccountConfig(username="me@proton.me")
    client = ProtonMailClient(account, mail, lambda: "pw")
    fake = client._conn = _FakeIMAP({
        SRC: [{"uid": str(n), "raw": RAW.replace("{0}", mid).encode(), "flags": set()}
              for n, mid in enumerate(messages, 1)],
        OTHER: [], "Drafts": [], "Trash": [],
    })
    ws = Workspace(meta=WorkspaceMeta(name="ws", description="d", account=account), mail=mail,
                   path=Path("."))
    return build_server(ws, client=client), fake


def _call(server, tool, **arguments):
    """What the agent receives: the result, and any extra text after it."""

    answer = asyncio.run(server.call_tool(tool, arguments))
    content = answer[0] if isinstance(answer, tuple) else answer
    return [block.text for block in content]


def _message_id(server) -> str:
    return json.loads(_call(server, "search_mail")[0])["id"]


def _last(entries) -> dict:
    return json.loads(entries[-1])


def _break(monkeypatch):
    def fail(text, ok):
        raise OSError("disk full")

    monkeypatch.setattr(audit, "_write_system", fail)


# -- what is recorded ------------------------------------------------------------------


def test_a_move_records_the_tool_folder_result_and_email(system_log):
    server, _ = _server()
    _call(server, "move_message", message_ids=[_message_id(server)], destination=OTHER)
    entry = _last(system_log)
    assert entry["workspace"] == "ws" and entry["tool"] == "move_message"
    assert entry["outcome"] == "success" and entry["folder"] == OTHER
    assert entry["emails"] == [audit.scramble("<one@example.com>", b"k" * 32)]
    assert entry["time"].endswith("+00:00")


def test_reading_a_conversation_records_each_email_in_it(system_log):
    server, _ = _server()
    row = json.loads(_call(server, "digest", unread_only=False)[0])
    _call(server, "get_thread", thread_id=row["thread_id"])
    assert _last(system_log)["emails"] == [audit.scramble("one@example.com", b"k" * 32)]


def test_reattaching_a_file_records_the_email_it_came_from(system_log):
    server, _ = _server()
    mid = _message_id(server)
    with pytest.raises(ToolError):
        _call(server, "save_draft", to="", subject="", body="",
              attachments=[{"from_message": mid, "index": 9}])
    entry = _last(system_log)
    assert entry["outcome"] == "error" and entry["folder"] == "Drafts"
    assert entry["emails"] == [audit.scramble("one@example.com", b"k" * 32)]


def test_editing_and_sending_record_which_draft(system_log, monkeypatch):
    from protonbound import smtp

    monkeypatch.setattr(smtp, "send_prepared_via_bridge", lambda **kwargs: None)
    server, fake = _server(tools=["save_draft", "update_draft", "send_draft"], allow_smtp=True)
    made = json.loads(_call(server, "save_draft", to="a@b.com", subject="s", body="b")[0])
    for tool, more in (("update_draft", {"body": "c"}), ("send_draft", {})):
        (draft,) = fake._mb["Drafts"]
        expected = audit.scramble(
            email.message_from_bytes(draft["raw"])["Message-ID"], b"k" * 32)
        made = json.loads(_call(server, tool, draft_id=made["draft_id"], **more)[0])
        entry = _last(system_log)
        assert (entry["tool"], entry["emails"]) == (tool, [expected])


def test_inputs_a_tool_does_not_have_are_not_recorded(system_log):
    server, _ = _server(messages=("one", "two"))
    one, two = (json.loads(t)["id"] for t in _call(server, "search_mail"))
    _call(server, "get_message", message_id=one)
    expected = _last(system_log)["emails"]
    _call(server, "get_message", message_id=one, draft_id=two, thread_id=two, message_ids=[two],
          attachments=[{"from_message": two}])
    assert _last(system_log)["emails"] == expected and len(expected) == 1


def test_a_long_list_of_emails_still_fits_in_one_entry(system_log):
    count = 1000  # Windows takes at most 31,839 characters
    server, _ = _server(messages=[f"m{n}" for n in range(count)], max_results=count)
    ids = [json.loads(t)["id"] for t in _call(server, "search_mail")]
    assert len(ids) == count
    with pytest.raises(ToolError):
        _call(server, "set_read", message_ids=ids)
    entry = _last(system_log)
    assert len(system_log[-1]) < 31_839
    assert entry["emails"] and len(entry["emails"]) + entry["emails_left_out"] == count


@pytest.mark.parametrize(("tool", "arguments"), [
    ("send_draft", {"draft_id": "x"}),          # not enabled in this workspace
    ("get_message", {"message_id": "guessed"}),  # never issued
])
def test_refused_calls_are_recorded(system_log, tool, arguments):
    with pytest.raises(ToolError):
        _call(_server()[0], tool, **arguments)
    entry = _last(system_log)
    assert (entry["tool"], entry["outcome"]) == (tool, "refused") and "emails" not in entry


def test_a_call_with_missing_arguments_is_recorded(system_log):
    with pytest.raises(ToolError):
        _call(_server()[0], "get_message")
    assert _last(system_log)["outcome"] == "error"


def test_nothing_written_by_a_sender_or_the_agent_is_recorded(system_log):
    server, _ = _server()
    mid = _message_id(server)
    _call(server, "search_mail", query=SECRET, from_addr=f"{SECRET}@example.com")
    _call(server, "get_message", message_id=mid)
    _call(server, "save_draft", to=f"{SECRET}@example.com", subject=SECRET, body=SECRET)
    for tool, arguments in [
        ("move_message", {"message_ids": [mid], "destination": SECRET}),
        ("set_label", {"message_ids": [mid], "label": [SECRET]}),
        ("get_message", {"message_id": SECRET}),
        ("save_draft", {"to": SECRET, "subject": "", "body": "", "attachments": SECRET}),
        (SECRET, {}),
    ]:
        with pytest.raises(ToolError):
            _call(server, tool, **arguments)
    assert len(system_log) == 9
    assert SECRET not in "".join(system_log) and "example.com" not in "".join(system_log)
    assert json.loads(system_log[-1])["tool"] == "(unknown)"
    assert json.loads(system_log[4])["folder"] == "(not allowed)"


def test_emails_are_left_out_when_there_is_no_key(system_log, monkeypatch):
    monkeypatch.setattr(audit, "load_key", lambda create=False: None)
    server, _ = _server()
    _call(server, "get_message", message_id=_message_id(server))
    assert _last(system_log)["outcome"] == "success" and "emails" not in _last(system_log)


def test_it_can_be_turned_off(system_log):
    server, _ = _server(audit_log=False)
    assert len(_call(server, "get_workspace_info")) == 1
    assert system_log == []


# -- when the log can't be written -----------------------------------------------------


def test_by_default_everything_works_with_a_warning(monkeypatch, capsys):
    server, fake = _server()
    mid = _message_id(server)
    _break(monkeypatch)
    *_, warning = _call(server, "move_message", message_ids=[mid], destination=OTHER)
    assert "not recorded" in warning and "disk full" not in warning
    assert len(fake._mb[OTHER]) == 1
    _call(server, "get_workspace_info")
    assert capsys.readouterr().err.count("audit log") == 1  # said once, not on every call


def test_read_only_if_log_fails_blocks_every_action_and_no_reading(monkeypatch):
    monkeypatch.setattr(config, "_PLATFORM", "win32")
    server, fake = _server(audit_log={"read_only_if_log_fails": True})
    mid = _message_id(server)
    before = repr(fake._mb)
    _break(monkeypatch)
    for tool, arguments in {
        "draft_reply": {"message_id": mid, "body": "b"},
        "draft_forward": {"message_id": mid},
        "save_draft": {"to": "", "subject": "s", "body": "b"},
        "update_draft": {"draft_id": mid},
        "set_read": {"message_ids": [mid]},
        "set_star": {"message_ids": [mid]},
        "move_message": {"message_ids": [mid], "destination": OTHER},
        "set_label": {"message_ids": [mid], "label": OTHER},
        "delete_message": {"message_id": mid},
    }.items():
        with pytest.raises(ToolError, match="read-only until"):
            _call(server, tool, **arguments)
    assert repr(fake._mb) == before
    assert "not recorded" in _call(server, "get_message", message_id=mid)[-1]


def test_the_blocked_tools_are_exactly_those_that_act():
    assert ACTIONS == {
        "draft_reply", "draft_forward", "save_draft", "update_draft", "send_draft",
        "move_message", "set_label", "set_read", "set_star", "delete_message", "save_attachment",
    }
    assert {t for t in TOOL_GATES if audit.acts(t)} == ACTIONS


def test_actions_resume_once_the_log_works_again(monkeypatch, system_log):
    monkeypatch.setattr(config, "_PLATFORM", "win32")
    server, fake = _server(audit_log={"read_only_if_log_fails": True})
    mid = _message_id(server)
    with monkeypatch.context() as patch:
        _break(patch)
        with pytest.raises(ToolError):
            _call(server, "move_message", message_ids=[mid], destination=OTHER)
    _call(server, "move_message", message_ids=[mid], destination=OTHER)
    started, finished = (json.loads(text) for text in system_log[-2:])
    assert (started["outcome"], finished["outcome"]) == ("started", "success")
    assert started["call"] == finished["call"] and len(fake._mb[OTHER]) == 1


# -- the local log ---------------------------------------------------------------------


def _lines(folder) -> list[dict]:
    return [json.loads(line) for file in sorted(folder.glob("*.jsonl"))
            for line in file.read_text("utf-8").splitlines()]


def test_the_local_log_is_kept_per_workspace_alongside_the_system_log(tmp_path, system_log):
    server, _ = _server(audit_log={"system": True, "local": str(tmp_path)})
    _call(server, "get_workspace_info")
    _call(server, "list_folders")
    assert [e["tool"] for e in _lines(tmp_path / "ws")] == ["get_workspace_info", "list_folders"]
    assert [json.loads(t) for t in system_log] == _lines(tmp_path / "ws")


def test_local_alone_uses_the_default_folder(system_log):
    server, _ = _server(audit_log={"system": False, "local": True})
    count = len(_lines(audit.default_folder() / "ws"))
    _call(server, "get_workspace_info")
    assert len(_lines(audit.default_folder() / "ws")) == count + 1 and system_log == []


def test_old_local_logs_are_deleted_and_nothing_else(tmp_path):
    folder = tmp_path / "ws"
    folder.mkdir()
    old, recent, other = (folder / name for name in (
        "audit-2026-01-01-12.jsonl", "audit-2026-12-31-12.jsonl", "notes.jsonl"))
    for file in (old, recent, other):
        file.write_text("", "utf-8")
    for file in (old, other):
        os.utime(file, (time.time() - 91 * 86400,) * 2)
    _call(_server(audit_log={"local": str(tmp_path)})[0], "get_workspace_info")
    assert not old.exists() and recent.exists() and other.exists()


def test_deleting_the_log_folder_does_not_stop_the_log(tmp_path):
    server, _ = _server(audit_log={"local": str(tmp_path)})
    for _ in range(2):
        assert len(_call(server, "get_workspace_info")) == 1  # no warning
        assert len(_lines(tmp_path / "ws")) == 1
        shutil.rmtree(tmp_path / "ws")


def test_an_unwritable_local_folder_counts_as_a_failure(tmp_path):
    (tmp_path / "ws").write_text("a file, not a folder", "utf-8")
    server, _ = _server(audit_log={"local": str(tmp_path)})
    assert "not recorded" in _call(server, "get_workspace_info")[-1]


# -- settings --------------------------------------------------------------------------


@pytest.mark.parametrize(("platform", "journal", "system", "local"), [
    ("win32", False, True, False), ("linux", True, True, False), ("linux", False, False, True),
    ("darwin", False, False, True)])
def test_the_default_suits_the_computer(monkeypatch, tmp_path, platform, journal, system, local):
    monkeypatch.setattr(config, "_PLATFORM", platform)
    # A container, for example, has no journal to write to.
    monkeypatch.setattr(config, "JOURNAL", tmp_path if journal else tmp_path / "none")
    log = MailConfig(permission="readonly", scope={"sources": [SRC]}).audit_log
    assert (log.system, log.local, log.read_only_if_log_fails) == (system, local, False)


@pytest.mark.parametrize(("platform", "value", "problem"), [
    ("win32", None, "blank"),
    ("win32", {"local": "relative/folder"}, "full path"),
    ("win32", {"system": False, "read_only_if_log_fails": True}, "needs a log"),
    ("linux", {"read_only_if_log_fails": True}, "local"),
    ("darwin", {"system": True}, "system"),
])
def test_unusable_settings_are_errors(monkeypatch, tmp_path, platform, value, problem):
    monkeypatch.setattr(config, "_PLATFORM", platform)
    monkeypatch.setattr(config, "JOURNAL", tmp_path)
    with pytest.raises(ValidationError, match=problem):
        MailConfig(permission="readonly", scope={"sources": [SRC]}, audit_log=value)


# -- the command line ------------------------------------------------------------------


def test_audit_id_matches_what_the_log_shows(capsys, system_log):
    server, _ = _server()
    _call(server, "get_message", message_id=_message_id(server))
    for form in ("<one@example.com>", "one@example.com"):
        assert cli.main(["--audit-id", form]) == 0
        assert capsys.readouterr().out.strip() == _last(system_log)["emails"][0]


def test_audit_id_without_a_key_says_so(capsys, monkeypatch):
    monkeypatch.setattr(audit, "load_key", lambda create=False: None)
    assert cli.main(["--audit-id", "<one@example.com>"]) == 2
    assert "password store" in capsys.readouterr().err


def test_check_writes_a_test_entry_and_reports_failure(
    tmp_path, bridge, capsys, system_log, monkeypatch  # noqa: F811
):
    bridge[USER] = PASSWORD
    local = f"  audit_log: {{local: '{tmp_path / 'log'}'}}\n"
    code, out = check(workspace(tmp_path, mail=local), capsys)
    assert code == 0 and "Audit log" in out and str(tmp_path / "log") in out
    assert _last(system_log)["tool"] == "(check)"
    _break(monkeypatch)
    code, out = check(workspace(tmp_path, mail=local), capsys)
    assert code == 1 and "[FAIL] Audit log" in out
