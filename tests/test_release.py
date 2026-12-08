"""The way out (ADR-101): the box releases only what it passed, by the project's own script."""

from __future__ import annotations

import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from harness import box as boxes
from harness import release, remote

WHEN = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)


def git(project: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(project), "-c", "user.email=t@t", "-c", "user.name=t", *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def make_box(tmp_path: Path, rule: str = "owner") -> boxes.Box:
    project = tmp_path / "proj"
    project.mkdir()
    (project / "a.txt").write_text("one\n", encoding="utf-8")
    git(project, "init", "-q")
    git(project, "add", "-A")
    git(project, "commit", "-qm", "base")
    box = boxes.new_box(tmp_path / "castra", project, "probe")
    (box.root / "persona").mkdir(exist_ok=True)
    marker = tmp_path / "released"
    (box.root / release.CONFIG_FILE).write_text(
        f'argv = ["sh", "-c", "echo out; touch {marker}"]\n'
        'check = ["sh", "-c", "echo checked"]\n'
        f'rule = "{rule}"\n',
        encoding="utf-8",
    )
    return box


def box_commits(box: boxes.Box, *shas: str) -> None:
    ledger = box.root / "fasti"
    ledger.mkdir(exist_ok=True)
    with (ledger / "2026-12-07.jsonl").open("a", encoding="utf-8") as handle:
        for sha in shas:
            event = {"type": "commit.made", "actor": "caesar", "reason": sha}
            handle.write(json.dumps(event) + "\n")


def commit(box: boxes.Box, text: str) -> str:
    (box.project / "a.txt").write_text(text, encoding="utf-8")
    git(box.project, "commit", "-qam", text)
    return git(box.project, "rev-parse", "HEAD")


def test_a_commit_the_box_made_is_released_and_recorded(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    box_commits(box, commit(box, "two\n"))
    result = release.release(box, note="выкладывай", when=WHEN)
    assert result.status == "released", result.reason
    assert (tmp_path / "released").exists()
    assert result.tail == ("out",)
    lines = (box.root / "fasti" / "2026-12-08.jsonl").read_text(encoding="utf-8").splitlines()
    event = json.loads(lines[-1])
    assert event["type"] == "release.made"
    assert "выкладывай" in event["reason"]


def test_a_commit_that_came_another_way_is_refused(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    box_commits(box, commit(box, "two\n"))
    outside = commit(box, "three\n")
    result = release.release(box, note="yes")
    assert result.status == "refused"
    assert outside[:12] in result.reason
    assert not (tmp_path / "released").exists()


def test_only_commits_since_the_last_release_are_asked_for(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    box_commits(box, commit(box, "two\n"))
    assert release.release(box, note="yes", when=WHEN).status == "released"
    box_commits(box, commit(box, "three\n"))
    assert release.release(box, note="yes", when=WHEN).status == "released"


def test_a_draft_left_in_the_tree_is_refused(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    box_commits(box, commit(box, "two\n"))
    (box.project / "a.txt").write_text("draft\n", encoding="utf-8")
    result = release.release(box, note="yes")
    assert result.status == "refused"
    assert "a.txt" in result.reason


def test_the_owner_rule_needs_a_note_and_the_verdict_rule_does_not(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    box_commits(box, commit(box, "two\n"))
    assert release.release(box, note=None).status == "refused"
    (box.root / release.CONFIG_FILE).write_text(
        'argv = ["true"]\nrule = "verdict"\n', encoding="utf-8"
    )
    assert release.release(box, note=None).status == "released"


def test_the_check_restarts_nothing_and_writes_no_release(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    box_commits(box, commit(box, "two\n"))
    result = release.release(box, note=None, check_only=True)
    assert result.status == "checked"
    assert result.tail == ("checked",)
    assert not (tmp_path / "released").exists()
    assert release._last_release(box) is None


def test_the_door_stamps_a_written_note_and_adds_none(tmp_path: Path) -> None:
    assert remote._stamped("release", ["release", "docflow"]) == ["release", "docflow"]
    stamped = remote._stamped("release", ["release", "docflow", "--note", "да"])
    assert stamped[-1] == f"да — {remote.STAMP}"
