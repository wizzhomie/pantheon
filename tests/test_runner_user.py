"""ADR-100: a change's code runs as a user that owns nothing, in its own copy of the tree."""

from __future__ import annotations

import subprocess
import tomllib
from pathlib import Path

import pytest

from harness import box as boxes
from harness import contour, runner_user

RUNNER = """\
schema_version = 1
path = ["/tools/venv/bin"]

[links]
".venv" = "/tools/venv"

[env]
DSN = "dbname=own"
"""

POLICY = """\
name = "probe"

[budget]
max_checks = 2

[[checks]]
id = "tests"
argv = ["python", "-m", "pytest"]
timeout_s = 60

[checks.env]
FLAG = "1"

[[checks]]
id = "lint"
argv = ["ruff", "check"]
"""


def git(project: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(project), "-c", "user.email=t@t", "-c", "user.name=t", *args],
        check=True,
        capture_output=True,
    )


def make_box(tmp_path: Path, runner: str | None = RUNNER) -> boxes.Box:
    project = tmp_path / "proj"
    project.mkdir()
    (project / "app.py").write_text("x = 1\n", encoding="utf-8")
    (project / ".gitignore").write_text("data/\n", encoding="utf-8")
    git(project, "init", "-q")
    git(project, "add", "-A")
    git(project, "commit", "-qm", "base")
    box = boxes.new_box(tmp_path / "castra", project, "probe")
    if runner is not None:
        (box.root / "persona").mkdir(exist_ok=True)
        (box.root / runner_user.CONFIG_FILE).write_text(runner, encoding="utf-8")
    return box


def test_a_box_without_a_runner_has_none(tmp_path: Path) -> None:
    assert runner_user.read(make_box(tmp_path, None)) is None


def test_the_box_declares_its_runner(tmp_path: Path) -> None:
    runner = runner_user.read(make_box(tmp_path))
    assert runner is not None
    assert runner.user == runner_user.USER and runner.box == "probe"
    assert runner.links == {".venv": "/tools/venv"} and runner.env == {"DSN": "dbname=own"}


def test_a_link_that_leaves_the_copy_is_refused(tmp_path: Path) -> None:
    text = RUNNER.replace('".venv" =', '"../x" =')
    with pytest.raises(boxes.HarnessError, match="inside the copy"):
        runner_user.read(make_box(tmp_path, text))


def test_the_command_runs_as_the_runner_with_a_clean_declared_environment() -> None:
    runner = runner_user.Runner("probe", "run", Path("/r"), ("/tools/bin",), {}, {"DSN": "d"})
    argv = runner_user.command(runner, Path("/r/c"), ["python", "-c", "1"], {"FLAG": "1"})
    assert argv[:9] == ["sudo", "-n", "-u", "run", "--", "env", "-i", "-C", "/r/c"]
    assert "PATH=/tools/bin:/usr/local/bin:/usr/bin:/bin" in argv
    assert "DSN=d" in argv and "FLAG=1" in argv and "HOME=/r" in argv
    assert argv[-3:] == ["python", "-c", "1"]


def test_every_check_of_the_policy_is_wrapped_and_the_rest_kept() -> None:
    runner = runner_user.Runner("probe", "run", Path("/r"))
    data = tomllib.loads(runner_user.wrap_policy(runner, Path("/r/c"), POLICY))
    assert data["name"] == "probe" and data["budget"]["max_checks"] == 2
    tests, lint = data["checks"]
    assert tests["argv"][:4] == ["sudo", "-n", "-u", "run"] and "FLAG=1" in tests["argv"]
    assert tests["argv"][-3:] == ["python", "-m", "pytest"] and tests["timeout_s"] == 60
    assert lint["argv"][-2:] == ["ruff", "check"]


def test_the_copy_carries_what_git_shows_and_never_a_secret(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    project = box.project
    (project / "new.py").write_text("y = 2\n", encoding="utf-8")
    (project / ".env").write_text("TOKEN=x\n", encoding="utf-8")
    (project / "data").mkdir()
    (project / "data" / "doc.pdf").write_text("pdf", encoding="utf-8")
    files = runner_user._files(project)
    assert "app.py" in files and "new.py" in files
    assert ".env" not in files and "data/doc.pdf" not in files
    loose = tmp_path / "loose"
    loose.mkdir()
    (loose / "a.py").write_text("", encoding="utf-8")
    (loose / ".env.local").write_text("", encoding="utf-8")
    assert runner_user._files(loose) == ["a.py"]


def test_a_check_runs_through_the_runner_when_one_is_active(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = make_box(tmp_path)
    runner = runner_user.read(box)
    assert runner is not None
    seen: list[list[str]] = []
    monkeypatch.setattr(runner_user, "prepare", lambda runner, tree: Path("/copy"))

    def fake(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        seen.append(list(argv))
        return subprocess.CompletedProcess(argv, 0, "ok\n", "")

    monkeypatch.setattr(subprocess, "run", fake)
    with runner_user.active(runner):
        run = contour.run_check(
            box.project, ("python", "-c", "1"), root=Path("."), python=Path(".")
        )
    assert run.code == 0
    assert seen[0][:5] == ["sudo", "-n", "-u", runner_user.USER, "--"]
    assert runner_user.current() is None
