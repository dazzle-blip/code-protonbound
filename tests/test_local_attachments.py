"""Attaching a file from this computer: where it may come from, whatever the agent asks for."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from pydantic import ValidationError
from test_client import SRC, _draft_attachments, _FakeIMAP
from test_setup_and_check import PASSWORD, USER, bridge, check, workspace  # noqa: F401
from test_tool_surface import _descriptions

from protonbound import local_files
from protonbound.config import AccountConfig, MailConfig, load_workspace
from protonbound.mail import ProtonMailClient
from protonbound.scope import ScopeError

NETWORK = [
    r"\\evil.example\share\a.txt", "//evil.example/share/a.txt", r"\/evil.example\share\a.txt",
    r"\\evil.example", r"\\?\UNC\evil.example\share\a.txt", r"\??\UNC\evil.example\share\a.txt",
    r"\\.\UNC\evil.example\share\a.txt",
]


def _mail(**settings) -> MailConfig:
    return MailConfig(
        permission="read-write", scope={"sources": [SRC]},
        write_targets={"drafts": "Drafts", "trash": "Trash"}, **settings,
    )


def _attach(path, **settings):
    """Save a draft with one local file through the real client; returns what was attached."""

    fake = _FakeIMAP({SRC: [], "Drafts": []})
    client = ProtonMailClient(
        AccountConfig(username="me@proton.me"),
        _mail(allow_local_attachments=True, **settings), lambda: "pw",
    )
    client._conn = fake
    client.save_draft("x@y.com", "s", "b", attachments=[{"path": str(path)}])
    return _draft_attachments(fake)


@pytest.fixture
def folders(tmp_path):
    allowed, outside = tmp_path / "allowed", tmp_path / "allowed-not"
    for folder in (allowed / "sub", outside):
        folder.mkdir(parents=True)
    (allowed / "a.txt").write_bytes(b"ok")
    (allowed / "sub" / "b.txt").write_bytes(b"ok too")
    (outside / "secret.txt").write_bytes(b"secret")
    return allowed, outside


def _link_folder(link: Path, target: Path) -> None:
    """A junction on Windows, which needs no special rights, or a symlink elsewhere."""

    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True,
                       capture_output=True)
    else:
        link.symlink_to(target, target_is_directory=True)


def test_files_in_a_listed_folder_and_its_subfolders_are_allowed(folders):
    allowed, _ = folders
    listed = {"local_attachment_folders": [str(allowed)]}
    assert _attach(allowed / "a.txt", **listed) == {"a.txt": b"ok"}
    assert _attach(allowed / "sub" / "b.txt", **listed) == {"b.txt": b"ok too"}
    assert _attach(allowed / "sub" / ".." / "a.txt", **listed) == {"a.txt": b"ok"}


def test_files_elsewhere_are_refused(folders):
    allowed, outside = folders
    for path in (outside / "secret.txt", allowed / ".." / outside.name / "secret.txt"):
        with pytest.raises(ScopeError, match="local_attachment_folders"):
            _attach(path, local_attachment_folders=[str(allowed)])


def test_a_linked_folder_cannot_lead_outside(folders):
    allowed, outside = folders
    _link_folder(allowed / "link", outside)
    assert (allowed / "link" / "secret.txt").read_bytes() == b"secret"
    with pytest.raises(ScopeError):
        _attach(allowed / "link" / "secret.txt", local_attachment_folders=[str(allowed)])


def test_a_linked_file_cannot_lead_outside(folders):
    allowed, outside = folders
    try:
        (allowed / "link.txt").symlink_to(outside / "secret.txt")
    except OSError:
        pytest.skip("this account may not create symlinks")
    with pytest.raises(ScopeError):
        _attach(allowed / "link.txt", local_attachment_folders=[str(allowed)])


def test_the_refusal_does_not_reveal_whether_a_file_exists(folders):
    allowed, outside = folders
    messages = []
    for name in ("secret.txt", "missing.txt"):
        with pytest.raises(ScopeError) as caught:
            _attach(outside / name, local_attachment_folders=[str(allowed)])
        messages.append(str(caught.value).replace(name, ""))
    assert messages[0] == messages[1]


def test_without_a_list_any_folder_is_allowed(folders):
    assert _attach(folders[1] / "secret.txt") == {"secret.txt": b"secret"}


@pytest.mark.skipif(os.name != "nt", reason="only Windows opens these as network paths")
@pytest.mark.parametrize("path", NETWORK)
@pytest.mark.parametrize("listed", [False, True])
def test_an_unlisted_network_path_is_refused_without_being_touched(
    folders, monkeypatch, path, listed
):
    def touched(*args, **kwargs):
        raise AssertionError("the path was opened")

    with monkeypatch.context() as patch:
        for name in ("resolve", "is_file"):
            patch.setattr(Path, name, touched)
        with pytest.raises(ScopeError, match="Network paths"):
            local_files.find(path, [str(folders[0])] if listed else None)


@pytest.mark.skipif(os.name != "nt", reason="Windows paths")
def test_only_the_listed_share_may_be_contacted():
    listed = [r"\\Server\Share\Docs"]
    assert not local_files.is_unlisted_network_path(r"\\server\share\docs\a.txt", listed)
    for other in (r"\\server2\share\docs\a.txt", r"\\server\other\a.txt"):
        assert local_files.is_unlisted_network_path(other, listed)


# -- settings --------------------------------------------------------------------------


@pytest.mark.parametrize("value", [None, [], ["relative/folder"]])
def test_an_unusable_list_is_an_error_when_attaching_is_on(value):
    with pytest.raises(ValidationError, match="local_attachment_folders"):
        _mail(allow_local_attachments=True, local_attachment_folders=value)


@pytest.mark.parametrize("value", [None, [], ["relative/folder"], ["/somewhere"]])
def test_the_list_is_ignored_when_attaching_is_off(value):
    assert not _mail(local_attachment_folders=value).allow_local_attachments


def test_the_agent_is_told_which_folders_it_may_use(folders, monkeypatch):
    import test_tool_surface as surface

    real = surface.MailConfig
    monkeypatch.setattr(surface, "MailConfig", lambda **kw: real(
        **kw, local_attachment_folders=[str(folders[0])]))
    assert str(folders[0]) in _descriptions(allow_local_attachments=True)["save_draft"]
    assert str(folders[0]) not in _descriptions()["save_draft"]


def test_check_reports_where_files_may_come_from(tmp_path, folders, bridge, capsys):  # noqa: F811
    bridge[USER] = PASSWORD
    on = "  allow_local_attachments: true\n"
    code, out = check(workspace(tmp_path, mail=on), capsys)
    assert code == 0 and "[warn]" in out and "any file" in out
    listed = on + f"  local_attachment_folders: ['{folders[0]}']\n"
    code, out = check(workspace(tmp_path, mail=listed), capsys)
    assert code == 0 and "any file" not in out and str(folders[0]) in out
    missing = on + f"  local_attachment_folders: ['{tmp_path / 'gone'}']\n"
    code, out = check(workspace(tmp_path, mail=missing), capsys)
    assert code == 1 and "gone" in out
    assert load_workspace(tmp_path / "ws.yaml").mail.allow_local_attachments
