"""A role starts empty: a brief in, a bounded report out, notes as the only state between calls."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from harness import box as boxes
from harness import container, roles


def make_box(tmp_path: Path) -> boxes.Box:
    project = tmp_path / "project"
    project.mkdir()
    (project / "README.md").write_text("проект\n", encoding="utf-8")
    return boxes.new_box(tmp_path / "castra", project, "probe")


def test_the_brief_is_short_and_points_at_files_instead_of_pasting_them(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    text = roles.brief(
        box,
        "explorator",
        "t-1",
        "воспроизведи падение",
        files=("/opt/data/work/project/app.py",),
        previous="прошлый отчёт",
        step=2,
    )
    assert "Ты — explorator" in text and "шаг 2" in text
    assert "/opt/data/profiles/explorator/work/t-1/notes.md" in text
    assert "```report" in text
    assert "/opt/data/work/project/app.py" in text
    assert len(text) <= roles.BRIEF_LIMIT


def test_a_brief_that_does_not_fit_is_cut_not_grown(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    text = roles.brief(box, "censor", "t-1", "слово " * 4000, step=1)
    assert len(text) <= roles.BRIEF_LIMIT
    assert "бриф обрезан" in text


def test_each_step_gets_its_own_free_number(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    assert roles.next_step(box, "explorator", "t-1") == 1
    directory = roles.reports(box, "explorator", "t-1")
    directory.mkdir(parents=True)
    (directory / "1.json").write_text("{}", encoding="utf-8")
    assert roles.next_step(box, "explorator", "t-1") == 2


def test_the_report_is_the_fenced_block_or_a_capped_answer() -> None:
    answer = "болтовня\n```report\nвоспроизвёл\n```\nещё болтовня"
    assert roles.parse_report(answer) == "воспроизвёл"
    long = "я" * (roles.REPORT_LIMIT + 50)
    assert len(roles.parse_report(long)) == roles.REPORT_LIMIT


def test_notes_are_carried_between_calls_and_capped(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    path = roles.notes(box, "censor", "t-1")
    path.parent.mkdir(parents=True)
    path.write_text("я" * (roles.NOTES_LIMIT + 100), encoding="utf-8")
    assert len(roles.read_notes(box, "censor", "t-1")) == roles.NOTES_LIMIT
    assert roles.read_notes(box, "censor", "t-2") == ""


def test_one_call_is_one_new_session_with_the_brief(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each call is a fresh turn with its own ledger: the session is the turn, not a dialogue."""
    box = make_box(tmp_path)
    seen: dict[str, Any] = {}

    def fake_run(argv: list[str], **kwargs: Any) -> Any:
        seen["argv"] = argv
        seen["prompt"] = argv[argv.index("-z") + 1]
        ledger = Path(
            argv[argv.index("--usage-file") + 1].replace(
                "/opt/data", str(box.root / "cella"), 1
            )
        )
        seen["ledger"] = ledger
        ledger.parent.mkdir(parents=True, exist_ok=True)
        ledger.write_text(
            json.dumps(
                {
                    "estimated_cost_usd": 0.0025,
                    "input_tokens": 900,
                    "output_tokens": 120,
                    "cache_read_tokens": 8000,
                    "session_id": "local-1",
                }
            ),
            encoding="utf-8",
        )
        return subprocess.CompletedProcess(
            argv, 0, stdout="```report\nвоспроизвёл: строка 12\n```", stderr=""
        )

    monkeypatch.setattr(container, "docker_prefix", lambda: ("docker",))
    monkeypatch.setattr(subprocess, "run", fake_run)
    report = roles.ask(box, "explorator", "t-7", "воспроизведи падение", files=("/a.py",))
    joined = " ".join(seen["argv"])
    assert "--profile explorator" in joined and "-m deepseek-flash" in joined
    assert report.session == "local-1"
    assert report.report == "воспроизвёл: строка 12"
    assert report.brief_chars == len(seen["prompt"]) <= roles.BRIEF_LIMIT
    assert report.tokens == {"input_tokens": 900, "output_tokens": 120, "cache_read_tokens": 8000}
    assert report.cost_cents == 0.25
    assert report.saved.is_file()
    saved = json.loads(report.saved.read_text(encoding="utf-8"))
    assert saved["report"] == report.report and saved["brief_chars"] == report.brief_chars
    # The next call of the same task is its own turn with its own bill, not a continuation.
    second = roles.ask(box, "explorator", "t-7", "ещё раз", previous=report.report)
    assert second.saved.name == "2.json"
    assert seen["ledger"].name == "explorator-t-7-2.json"


def test_an_unknown_role_is_refused_by_name(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    with pytest.raises(boxes.HarnessError, match="no such role"):
        roles.ask(box, "orchestrator", "t-1", "привет")


def test_a_silent_role_is_not_a_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = make_box(tmp_path)
    monkeypatch.setattr(container, "docker_prefix", lambda: ("docker",))
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda argv, **kwargs: subprocess.CompletedProcess(argv, 0, stdout="", stderr="ошибка"),
    )
    with pytest.raises(boxes.HarnessError, match="answered nothing"):
        roles.ask(box, "censor", "t-1", "сверь диф")
