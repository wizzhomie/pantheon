"""ADR-099: the orchestrator decides per task which declared checks a task runs, out loud."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from harness import augustus, contour
from harness import box as boxes

POLICY = """\
# the project's own words, kept in the copy
name = "probe"

[budget]
max_checks = 4

[[checks]]
id = "tests"
argv = ["python", "-m", "pytest"]

[[checks]]
id = "assistant"
argv = ["bash", "-c", "cd assistant && ./ci.sh"]

[checks.env]
X = "1"

[[checks]]
id = "lint"
argv = ["ruff", "check"]
"""


def _project(tmp_path: Path) -> Path:
    project = tmp_path / "proj"
    (project / ".trajan").mkdir(parents=True)
    (project / ".trajan" / "policy.toml").write_text(POLICY, encoding="utf-8")
    return project


def _task(tmp_path: Path, extra: str) -> Path:
    path = tmp_path / "t-1.toml"
    path.write_text(
        'schema_version = 1\nid = "t-1"\ngoal = "a button"\nkind = "feature"\n'
        'paths = ["templates/index.html"]\n' + extra,
        encoding="utf-8",
    )
    return path


def test_a_skipped_check_and_its_sub_table_leave_the_copy_alone(tmp_path: Path) -> None:
    text = contour.without_checks(POLICY, ("assistant",))
    data = tomllib.loads(text)
    assert [check["id"] for check in data["checks"]] == ["tests", "lint"]
    assert "env" not in data["checks"][0]
    assert data["budget"]["max_checks"] == 4
    assert "# the project's own words" in text
    assert contour.without_checks(POLICY, ()) == POLICY


def test_the_task_policy_skips_and_still_appends_the_reproduction(tmp_path: Path) -> None:
    project = _project(tmp_path)
    policy = augustus._task_policy(
        project, tmp_path / "out", repro=("python", "-c", "1"), skip=("assistant",)
    )
    assert policy is not None
    ids = [check["id"] for check in tomllib.loads(policy.read_text(encoding="utf-8"))["checks"]]
    assert ids == ["tests", "lint", "repro"]
    assert (project / ".trajan" / "policy.toml").read_text(encoding="utf-8") == POLICY
    assert augustus._task_policy(project, tmp_path / "out") is None


def test_a_skip_is_read_frozen_and_needs_a_reason(tmp_path: Path) -> None:
    task = augustus.read_task(
        _task(tmp_path, 'skip_checks = ["assistant"]\nskip_why = "templates only"\n')
    )
    assert task.skip_checks == ("assistant",)
    assert task.skip_why == "templates only"
    with pytest.raises(boxes.HarnessError, match="skip_why must say why"):
        augustus.read_task(_task(tmp_path, 'skip_checks = ["assistant"]\n'))
    with pytest.raises(boxes.HarnessError, match="skip_checks is empty"):
        augustus.read_task(_task(tmp_path, 'skip_why = "nothing"\n'))
    with pytest.raises(boxes.HarnessError, match="twice"):
        augustus.read_task(
            _task(tmp_path, 'skip_checks = ["lint", "lint"]\nskip_why = "x"\n')
        )


def test_the_box_refuses_a_skip_the_policy_cannot_honour(tmp_path: Path) -> None:
    project = _project(tmp_path)
    box = boxes.new_box(tmp_path / "castra", project, "probe")
    unknown = augustus.read_task(_task(tmp_path, 'skip_checks = ["e2e"]\nskip_why = "x"\n'))
    refusal = augustus._skip_refusal(box, unknown)
    assert refusal is not None and "e2e" in refusal and "tests, assistant, lint" in refusal
    everything = augustus.read_task(
        _task(tmp_path, 'skip_checks = ["tests", "assistant", "lint"]\nskip_why = "x"\n')
    )
    refusal = augustus._skip_refusal(box, everything)
    assert refusal is not None and "not a verdict" in refusal
    fine = augustus.read_task(_task(tmp_path, 'skip_checks = ["assistant"]\nskip_why = "x"\n'))
    assert augustus._skip_refusal(box, fine) is None


DOCS_TASK = """\
schema_version = 1
id = "t-skip"
kind = "docs"
paths = ["docs/**"]
expected = "the page says it"
skip_checks = ["{skip}"]
skip_why = "a docs change cannot touch the assistant"

[contract]
symptom = "the page does not say it"
visible = "the page says it"
boundaries = "docs/**"
missing = ""
"""


def test_a_dispatch_with_an_unknown_skip_is_refused_before_anything_is_paid(
    tmp_path: Path,
) -> None:
    project = _project(tmp_path)
    box = boxes.new_box(tmp_path / "castra", project, "probe")
    path = tmp_path / "t-skip.toml"
    path.write_text(DOCS_TASK.format(skip="e2e"), encoding="utf-8")
    result = augustus.dispatch(
        box,
        augustus.read_task(path),
        routes=augustus.DEFAULT_ROUTES,
        trajan_root=Path("."),
        trajan_python=Path("."),
    )
    assert result.state == "refused" and result.stages == ()
    assert any("e2e" in note for note in result.notes)


def test_the_verdict_runs_the_narrowed_policy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _project(tmp_path)
    box = boxes.new_box(tmp_path / "castra", project, "probe")
    seen: dict[str, object] = {}

    def fake_run_verify(project: Path, **kwargs: object) -> object:
        seen.update(kwargs)
        raise boxes.HarnessError("stop here")

    monkeypatch.setattr(contour, "run_verify", fake_run_verify)
    from datetime import UTC, datetime

    with pytest.raises(boxes.HarnessError, match="stop here"):
        augustus._verify(
            box, tmp_path / "run", datetime.now(UTC), Path("."), Path("."), skip=("assistant",)
        )
    policy = seen["policy"]
    assert isinstance(policy, Path)
    ids = [c["id"] for c in tomllib.loads(policy.read_text(encoding="utf-8"))["checks"]]
    assert ids == ["tests", "lint"]
