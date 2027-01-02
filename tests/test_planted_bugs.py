"""Keeps planted_bugs.py in step with the code. It is run by hand, so it could quietly go stale."""

from __future__ import annotations

import pytest
from planted_bugs import BUGS, PACKAGE, ROOT


@pytest.mark.parametrize("bug", BUGS, ids=lambda bug: bug[0])
def test_each_planted_bug_still_fits_the_code(bug):
    _, name, code, replacement = bug
    text = (ROOT / PACKAGE / name).read_text("utf-8")
    assert text.count(code) == 1
    compile(text.replace(code, replacement), name, "exec")
