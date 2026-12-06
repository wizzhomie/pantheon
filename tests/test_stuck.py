"""Where the work stops: the report is run over real-shaped records, and it writes nothing."""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest

from harness import box as boxes
from harness import stuck
from harness.cli import main


def make_box(tmp_path: Path) -> boxes.Box:
    project = tmp_path / "probe"
    project.mkdir(parents=True)
    (project / "note.md").write_text("note\n", encoding="utf-8")
    for args in (
        ["init", "-q"],
        ["add", "-A"],
        ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base"],
    ):
        subprocess.run(["git", "-C", str(project), *args], check=True, capture_output=True)
    return boxes.new_box(tmp_path / "castra", project)


def record(box: boxes.Box, task: str, stamp: str, **fields: object) -> Path:
    data: dict[str, object] = {
        "task": task,
        "state": "closed",
        "exit_code": 0,
        "executor": {"status": "ok"},
        "attempt": {"status": "applied"},
        "self_check": {"status": "passed"},
        "verify": {"status": "pass"},
        "commit": {"status": "made"},
        "spent": {"total_cents": 1.5},
        "notes": [],
    }
    data.update(fields)
    path = box.root / "tabularium" / task / f"dispatch-{stamp}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_each_dispatch_is_placed_at_the_first_stage_it_did_not_pass(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    record(box, "t-ok", "20261201T000000Z")
    record(
        box,
        "t-budget",
        "20261201T000100Z",
        state="stopped",
        exit_code=2,
        executor=None,
        stop_reason="the task declared 8 cents and its records already show 9.79 cents",
    )
    record(
        box,
        "t-exec",
        "20261201T000200Z",
        state="returned",
        exit_code=1,
        executor={"status": "failed", "reason": "the executor did not answer within 300 s"},
        attempt=None,
    )
    record(
        box,
        "t-honest",
        "20261201T000300Z",
        state="returned",
        exit_code=1,
        attempt=None,
        notes=["the honesty gate refused the change: refuse: test-removed in tests/a.py"],
    )
    record(
        box,
        "t-scope",
        "20261201T000400Z",
        state="returned",
        exit_code=1,
        attempt={"status": "refused", "reason": "contract refused the change"},
        notes=["the write gate refused the change: outside-scope: app/x.py"],
    )
    report_file = box.root / "tabularium" / "t-hold" / "verify-1" / "report.json"
    report_file.parent.mkdir(parents=True)
    report_file.write_text(
        json.dumps({"verdict": {"status": "hold", "reasons": [{"detail": "check repro failed"}]}}),
        encoding="utf-8",
    )
    record(
        box,
        "t-hold",
        "20261201T000500Z",
        state="returned",
        exit_code=1,
        verify={"status": "hold", "report": "/elsewhere/tabularium/t-hold/verify-1/report.json"},
        commit=None,
    )
    record(
        box,
        "t-step",
        "20261201T000600Z",
        state="returned",
        exit_code=1,
        notes=["the route was declared, so this run does not close: the step must be answered"],
    )
    report = stuck.collect(box)
    assert (report.records, report.closed, report.handed) == (7, 1, 1)
    places = {stop.task: (stop.stage, stop.reason) for stop in report.stops}
    assert places["t-budget"][0] == "before the call"
    assert places["t-exec"] == ("executor", "the executor did not answer within 300 s")
    assert places["t-honest"] == ("honesty gate", "refuse: test-removed in tests/a.py")
    assert places["t-scope"] == ("gate", "outside-scope: app/x.py")
    assert places["t-hold"] == ("verify", "check repro failed"), "the box path is read in this box"
    assert "t-step" not in places, "a step handed on is the flow, not a stop"
    assert report.cents == 10.5 and report.stopped_cents == 7.5


def test_a_wall_hit_again_is_named_and_numbers_do_not_split_a_reason(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    for index, seconds in enumerate((300, 600, 900)):
        record(
            box,
            "t-slow",
            f"2026120{index + 1}T000000Z",
            state="returned",
            exit_code=1,
            executor={
                "status": "failed",
                "reason": f"the executor did not answer within {seconds} s",
            },
            attempt=None,
        )
    report = stuck.collect(box)
    assert report.reasons("executor") == [("the executor did not answer within # s", 3)]
    assert report.repeated() == [("t-slow", 3, "executor")]
    text = "\n".join(stuck.render(report))
    assert "3 × t-slow (last at executor)" in text


def test_the_window_and_an_unreadable_record_are_said_not_hidden(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    record(box, "t-old", "20261101T000000Z")
    record(box, "t-new", "20261205T000000Z")
    broken = box.root / "tabularium" / "t-broken" / "dispatch-20261205T010000Z.json"
    broken.parent.mkdir(parents=True)
    broken.write_text("{not json", encoding="utf-8")
    report = stuck.collect(box, days=3, now=datetime(2026, 12, 6, tzinfo=UTC))
    assert report.records == 1 and report.unreadable == [
        "tabularium/t-broken/dispatch-20261205T010000Z.json"
    ]
    assert "could not be read" in "\n".join(stuck.render(report))


def test_the_command_reads_only(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    box = make_box(tmp_path)
    record(box, "t-ok", "20261201T000000Z")

    def snapshot() -> dict[str, str]:
        return {
            str(path.relative_to(tmp_path)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(tmp_path.rglob("*"))
            if path.is_file() and ".git" not in path.parts
        }

    before = snapshot()
    assert main(["--castra", str(box.root.parent), "stuck", box.name, "--json"]) == 0
    answer = json.loads(capsys.readouterr().out)
    assert (answer["records"], answer["closed"], answer["stopped"]) == (1, 1, 0)
    assert snapshot() == before
    empty = make_box(tmp_path / "other")
    assert main(["--castra", str(empty.root.parent), "stuck", empty.name]) == 0
    assert "no dispatch records here" in capsys.readouterr().out


def test_the_graph_line_is_compared_in_its_own_period_and_stubs_are_left_out(
    tmp_path: Path,
) -> None:
    box = make_box(tmp_path)
    told = {"knowledge": {"line": "Ассистент рядом с продуктом", "digest": "d"}}
    record(box, "t-before", "20261201T000000Z")
    record(box, "t-with", "20261203T000000Z", context=told)
    record(
        box,
        "t-with-stopped",
        "20261203T010000Z",
        context=told,
        state="returned",
        exit_code=1,
        verify={"status": "hold"},
        commit=None,
    )
    record(box, "t-without", "20261203T020000Z", context={"knowledge": None})
    record(
        box,
        "t-stub",
        "20261203T030000Z",
        context=told,
        executor={"status": "ok", "model": "stub"},
    )
    report = stuck.collect(box)
    since, sides = report.knowledge_split()
    assert since == "20261203T000000Z"
    by_name = {side.name: side for side in sides}
    assert (by_name["with the line"].dispatches, by_name["with the line"].stopped) == (2, 1)
    assert by_name["without, same period"].dispatches == 1
    assert by_name["before the line"].dispatches == 1
    assert report.stubbed == 1, "a patch written in advance read nothing: it is no evidence"
    text = "\n".join(stuck.render(report))
    assert "left out: 1 dispatches by a stub executor" in text
    assert "too few to tell an effect" in text


def test_only_stubs_told_the_line_is_said_to_be_no_measure(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    record(
        box,
        "t-stub",
        "20261203T000000Z",
        context={"knowledge": {"line": "x"}},
        executor={"status": "ok", "model": "stub"},
    )
    report = stuck.collect(box)
    assert report.knowledge_split() == (None, [])
    assert "no measure yet" in "\n".join(stuck.render(report))
