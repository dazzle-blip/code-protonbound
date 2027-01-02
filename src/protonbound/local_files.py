"""Decide whether a file on this computer may be attached to a draft (opt-in, see
``allow_local_attachments``).

The path comes from the model. The folders it is checked against come from the workspace file.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path, PureWindowsPath

from .scope import ScopeError


def find(path: str, folders: Sequence[str] | None) -> Path:
    """The real location of ``path``, if it may be attached. ``folders`` of None allows any.

    Links are followed before the check, so neither ``..`` nor a symlink or junction can lead out
    of a listed folder. Raises FileNotFoundError only where no list applies: with one, the refusal
    must not reveal which files exist elsewhere.
    """

    if is_unlisted_network_path(path, folders):
        raise ScopeError(_NETWORK)
    real = _real(Path(path).expanduser())
    if folders is None:
        if real is None or not real.is_file():
            raise FileNotFoundError(path)
        if is_unlisted_network_path(str(real), None):  # a mapped drive, or a link to a share
            raise ScopeError(_NETWORK)
        return real
    allowed = [root for folder in folders if (root := _real(Path(folder).expanduser()))]
    if real is None or not any(real.is_relative_to(root) for root in allowed) or not real.is_file():
        raise ScopeError(
            f"{path}: not a file in one of this workspace's local_attachment_folders"
        )
    return real


_NETWORK = (
    "Network paths can't be attached unless their folder is in local_attachment_folders. "
    "Nothing was contacted"
)


def is_unlisted_network_path(path: str, folders: Sequence[str] | None) -> bool:
    r"""True for ``\\server\share\...`` and Windows device paths outside the listed shares.

    Judged from the text alone: merely opening such a path makes Windows sign in to that server,
    which would hand an attacker the user's hashed credentials.
    """

    if os.name != "nt" or not _is_network(path):
        return False
    share = PureWindowsPath(path).drive.lower()
    return not share or share not in {
        PureWindowsPath(folder).drive.lower() for folder in folders or () if _is_network(folder)
    }


def _is_network(path: str) -> bool:
    return path.replace("/", "\\").startswith(("\\\\", "\\??\\"))


def _real(path: Path) -> Path | None:
    try:
        return path.resolve(strict=True)
    except (OSError, RuntimeError, ValueError):  # missing, a loop of links, or not a valid path
        return None
