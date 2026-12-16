"""The corridor to GitHub: only commits go out, never over history, and each push is recorded."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from harness import box as boxes
from harness import publish
from harness.cli import main

URL = "https://github.com/owner/probe.git"


def git(project: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(project), "-c", "user.email=t@t", "-c", "user.name=t", *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout


def setup(tmp_path: Path) -> tuple[Path, Path, boxes.Box]:
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    project = tmp_path / "probe"
    project.mkdir()
    (project / "app.py").write_text("value = 1\n", encoding="utf-8")
    git(project, "init", "-q", "-b", "main")
    git(project, "add", "-A")
    git(project, "commit", "-qm", "base")
    git(project, "remote", "add", "github", URL)
    git(project, "config", f"url.{bare}.insteadOf", URL)
    return project, bare, boxes.new_box(tmp_path / "castra", project)


def commit(project: Path, value: int) -> str:
    (project / "app.py").write_text(f"value = {value}\n", encoding="utf-8")
    git(project, "commit", "-qam", f"value {value}")
    return git(project, "rev-parse", "HEAD").strip()


def remote_head(bare: Path) -> str:
    return git(bare, "rev-parse", "main").strip()


def events(box: boxes.Box) -> list[dict[str, object]]:
    return [
        json.loads(line)
        for path in sorted((box.root / "fasti").glob("*.jsonl"))
        for line in path.read_text(encoding="utf-8").splitlines()
    ]


def test_the_commits_go_out_and_the_push_is_recorded(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project, bare, box = setup(tmp_path)
    assert main(["--castra", str(box.root.parent), "push", "probe"]) == 0
    assert "pushed 1 commit(s) to github/main: a new branch" in capsys.readouterr().out
    head = commit(project, 2)
    assert publish.push(box).commits == 1
    assert remote_head(bare) == head
    pushed = [event for event in events(box) if event["type"] == "git.pushed"]
    assert len(pushed) == 2 and pushed[-1]["data"]["after"] == head  # type: ignore[index]
    assert publish.push(box).status == "current"


def test_a_remote_that_moved_on_is_never_overwritten(tmp_path: Path) -> None:
    project, bare, box = setup(tmp_path)
    publish.push(box)
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", str(bare), str(other)], check=True)
    theirs = commit(other, 9)
    git(other, "push", "-q", "origin", "main")
    commit(project, 2)
    with pytest.raises(boxes.HarnessError, match="never overwrites"):
        publish.push(box)
    assert remote_head(bare) == theirs


def test_a_dirty_tree_sends_nothing(tmp_path: Path) -> None:
    project, bare, box = setup(tmp_path)
    publish.push(box)
    before = remote_head(bare)
    commit(project, 2)
    (project / "app.py").write_text("value = 3\n", encoding="utf-8")
    with pytest.raises(boxes.HarnessError, match="no gate let in"):
        publish.push(box)
    assert remote_head(bare) == before


def test_a_project_without_a_github_remote_is_refused(tmp_path: Path) -> None:
    project, _bare, box = setup(tmp_path)
    git(project, "remote", "set-url", "github", "/somewhere/else.git")
    with pytest.raises(boxes.HarnessError, match="no GitHub remote"):
        publish.push(box)
