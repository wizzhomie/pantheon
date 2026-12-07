"""The harness keeps its own declared architecture: Aurelius's check, run on Pantheon itself.

The declaration in ``.pantheon/architecture.toml`` was checked by nobody for two weeks, and two
layer breaks sat in it unseen. CI installs the boundary tool, so there this test runs; on a
machine without it the test is skipped and says why.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

from harness import aurelius

ROOT = Path(__file__).resolve().parents[1]


def _tool() -> str | None:
    beside = Path(sys.executable).parent / "lint-imports"
    if beside.is_file():
        return str(beside)
    return shutil.which("lint-imports")


def test_the_harness_keeps_its_declared_layers(tmp_path: Path) -> None:
    tool = _tool()
    if tool is None:
        pytest.skip("lint-imports is not installed: the architecture was not checked")
    model = aurelius.read_model(ROOT / ".pantheon" / "architecture.toml")
    result = aurelius.check(tmp_path, ROOT, model, tool=tool)
    report = (result.directory / "lint.stdout.txt").read_text(encoding="utf-8")
    assert result.status == "ok", report
