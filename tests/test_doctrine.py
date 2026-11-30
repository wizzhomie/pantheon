"""The rules of orchestration are a file in the box, and every record names its hash."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from harness import augustus, container, doctrine
from harness import box as boxes


def make_box(tmp_path: Path) -> boxes.Box:
    project = tmp_path / "project"
    project.mkdir()
    (project / "README.md").write_text("проект\n", encoding="utf-8")
    return boxes.new_box(tmp_path / "castra", project, "probe")


def test_a_new_box_carries_the_rules(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    rules = box.root / "persona" / "RULES.md"
    assert rules.is_file()
    text = rules.read_text(encoding="utf-8")
    for name in ("Explorator", "Artifex", "Censor"):
        assert name in text, name
    assert "a path, not the only scheme" in text.lower()
    assert "fixed" in text.lower()


def test_the_hash_is_the_file_and_changes_with_it(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    first = doctrine.digest(box.root)
    assert first is not None and len(first) == 64
    assert doctrine.digest(box.root) == first
    rules = box.root / "persona" / "RULES.md"
    rules.write_text(rules.read_text(encoding="utf-8") + "\nещё строка\n", encoding="utf-8")
    assert doctrine.digest(box.root) != first


def test_a_box_without_rules_says_so_instead_of_inventing_one(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    (box.root / "persona" / "RULES.md").unlink()
    assert doctrine.digest(box.root) is None
    assert doctrine.mirror(box.root) is False


def test_the_agent_reads_the_rules_from_its_own_home(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    assert doctrine.mirror(box.root) is True
    mirror = box.root / "cella" / "AGENTS.md"
    assert mirror.is_file()
    assert mirror.read_text(encoding="utf-8") == (box.root / "persona" / "RULES.md").read_text(
        encoding="utf-8"
    )
    # The owner edits the box's copy; the mirror follows on the next `up`, it does not lag behind.
    (box.root / "persona" / "RULES.md").write_text("новые правила\n", encoding="utf-8")
    doctrine.mirror(box.root)
    assert mirror.read_text(encoding="utf-8") == "новые правила\n"


def test_every_record_names_the_rules_it_was_judged_by(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    when = datetime(2026, 11, 28, 8, 0, tzinfo=UTC)
    augustus.event(
        box.root, when, "task.refused", task="t-1", detail="нет контракта", actor="augustus"
    )
    journal = (box.root / "fasti" / "2026-11-28.jsonl").read_text(encoding="utf-8")
    assert f'"rules": "{doctrine.digest(box.root)}"' in journal
    (box.root / "persona" / "RULES.md").unlink()
    augustus.event(box.root, when, "task.refused", task="t-2", detail="снова")
    journal = (box.root / "fasti" / "2026-11-28.jsonl").read_text(encoding="utf-8")
    assert journal.count('"rules"') == 1


def test_up_puts_the_rules_where_the_agent_reads_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_DOCKER_RUNNING", "1")
    monkeypatch.setenv("FAKE_DOCKER_AGENT", "  Gateway:      ✓ running\n")
    box = make_box(tmp_path)
    container.up(box, "nousresearch/hermes-agent@sha256:" + "a" * 64)
    mirror = box.root / "cella" / "AGENTS.md"
    assert mirror.is_file()
    assert "Explorator" in mirror.read_text(encoding="utf-8")
