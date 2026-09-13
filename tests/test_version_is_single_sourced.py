"""The version is declared in two files and nothing checked they agreed.

THE DEFECT. `pyproject.toml` was bumped to 0.1.4 by the release commit
(`42f4a71`, which touched that file and nothing else) while
`gyza/__init__.py` stayed at 0.1.3. `scripts/cut_release.py` treats
`__init__.py` as the source of truth and rewrites it, so the release was cut
by editing the other one.

The consequence is not cosmetic. `gyza/release.py` builds `CURRENT_RELEASE`
from `__version__`, so a signed release record would have carried 0.1.3 while
the wheel metadata carried 0.1.4 -- two different answers to "which bytes are
this?" from one tree. `tests/test_release.py` asserts
`CURRENT_RELEASE.version == __version__`, which passes, because both sides of
that comparison read the same file. A test comparing a value to itself cannot
see the divergence.

AN UNENFORCED INVARIANT IS AN ASSUMPTION. Two literals for one value is this
program's most frequently recorded species, and the remedy is always the same:
write the check, or write down that there is no check.
"""
from __future__ import annotations

import re
from pathlib import Path

import gyza

_ROOT = Path(__file__).resolve().parent.parent
_PYPROJECT = _ROOT / "pyproject.toml"


def _pyproject_version() -> str:
    """Read the version without tomllib: it is 3.11+ and this package is 3.10+.

    Anchored to the `[project]` table's own `version` key rather than the first
    match in the file, so a dependency pin or a build-system entry cannot be
    picked up instead.
    """
    text = _PYPROJECT.read_text(encoding="utf-8")
    project = text.split("[project]", 1)[1]
    # Stop at the next top-level table so we cannot stray into [tool.*].
    project = re.split(r"^\[", project, maxsplit=1, flags=re.MULTILINE)[0]
    m = re.search(r'^version\s*=\s*"([^"]+)"', project, re.MULTILINE)
    assert m is not None, "no version in pyproject.toml's [project] table"
    return m.group(1)


def test_pyproject_and_dunder_version_agree():
    assert gyza.__version__ == _pyproject_version(), (
        f"gyza.__version__ is {gyza.__version__!r} but pyproject.toml declares "
        f"{_pyproject_version()!r}. Bump BOTH: scripts/cut_release.py rewrites "
        f"gyza/__init__.py, and the packaging metadata is read from "
        f"pyproject.toml."
    )


def test_the_release_record_carries_that_same_version():
    """The signed-release surface must not be able to disagree with either."""
    from gyza.release import CURRENT_RELEASE

    assert CURRENT_RELEASE.version == gyza.__version__ == _pyproject_version()
