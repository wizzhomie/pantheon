"""Augustus: a task goes through its contours, and the record says what actually ran.

The interesting cases are the ones where "nothing happened" must not look like "all good": a
task without a scope is refused before anything runs, a task without a change says so in the
outbox, and a broken architecture stops the change before the write gate.
"""

from __future__ import annotations

import dataclasses
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from harness import augustus, aurelius, contour, roles, spec
from harness import box as boxes
from harness.cli import main

PASSING = """\
name = "probe"

[[checks]]
id = "smoke"
argv = ["python", "-c", "print('ok')"]
purpose = "a check that always passes"
"""

TASK = """\
schema_version = 1
id = "t-1"
goal = "change the app value"
kind = "bugfix"
paths = ["src/**"]
expected = "the value is two"
"""


def git(project: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(project), *args], capture_output=True, text=True, check=True
    )
    return done.stdout


def make_project(tmp_path: Path, policy: str = PASSING) -> Path:
    project = tmp_path / "probe"
    (project / "src").mkdir(parents=True)
    (project / "src" / "app.py").write_text("value = 1\n", encoding="utf-8")
    (project / ".trajan").mkdir()
    (project / ".trajan" / "policy.toml").write_text(policy, encoding="utf-8")
    git(project, "init", "-q")
    git(project, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    git(project, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base")
    return project


def make_patch(tmp_path: Path, project: Path, content: str) -> Path:
    (project / "src" / "app.py").write_text(content, encoding="utf-8")
    git(project, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    patch = tmp_path / "change.diff"
    patch.write_text(git(project, "diff", "--cached"), encoding="utf-8")
    git(project, "reset", "-q")
    git(project, "checkout", "--", ".")
    return patch


SPEC_PACKAGE = """\
schema_version = 1
id = "pkg-t-1"
milestone = "M1"
source = "the test"
why = "the feature test needs a package the owner accepted"
spec = "spec.md"

[[task]]
id = "t-1"
kind = "feature"
goal = "change the app value"
paths = ["src/**"]
expected = "the value is two"
contract = { symptom = "the value is one", visible = "app says two", boundaries = "src/**" }
repro = ["python", "-c", "assert True"]
"""


def accept_spec(box: boxes.Box, tmp_path: Path) -> str:
    """A real imported and accepted package: the basis a feature task now needs to start."""
    source = tmp_path / "spec-source"
    source.mkdir()
    (source / "manifest.toml").write_text(SPEC_PACKAGE, encoding="utf-8")
    (source / "spec.md").write_text("# the intent\n", encoding="utf-8")
    package = spec.read_package(source)
    spec.import_package(box, package)
    spec.accept(box, package.id, note="the test accepts a real package")
    return package.id


CONTRACT = """
[contract]
symptom = "the value is one"
visible = "src/app.py says value = 2"
boundaries = "src/**"
missing = ""
"""


def write_task(tmp_path: Path, text: str = TASK, name: str = "t-1.toml") -> Path:
    """The task a dispatch accepts: the contract is appended unless the test is about it.

    The variants in this module are built by appending keys to ``TASK``; the contract has to be
    a table and goes last, after them, or the appended key would land inside it.
    """
    if "[contract]" not in text:
        text = text + CONTRACT
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path



def test_a_task_may_declare_a_shorter_subject_and_the_freeze_keeps_it(tmp_path: Path) -> None:
    text = TASK.replace('paths = ["src/**"]', 'subject = "keep the = prefix"\npaths = ["src/**"]')
    path = write_task(tmp_path, text)
    task = augustus.read_task(path)
    assert task.subject == "keep the = prefix"
    frozen = tmp_path / "frozen.toml"
    frozen.write_text(augustus.task_text(task), encoding="utf-8")
    assert augustus.read_task(frozen).subject == "keep the = prefix"


def make_box(tmp_path: Path) -> tuple[Path, boxes.Box]:
    project = make_project(tmp_path)
    return project, boxes.new_box(tmp_path / "castra", project)


def trajan_runnable() -> bool:
    try:
        root = contour.trajan_root()
    except boxes.HarnessError:
        return False
    python = contour.trajan_python(root)
    env = dict(os.environ)
    env["PYTHONPATH"] = str(root / "src")
    done = subprocess.run(
        [str(python), "-m", "trajan", "--help"], capture_output=True, check=False, env=env
    )
    return done.returncode == 0


requires_trajan = pytest.mark.skipif(not trajan_runnable(), reason="trajan cannot run here")


def test_a_task_is_read_strictly(tmp_path: Path) -> None:
    with pytest.raises(boxes.HarnessError, match="no task"):
        augustus.read_task(tmp_path / "none.toml")
    with pytest.raises(boxes.HarnessError, match="unknown key"):
        augustus.read_task(write_task(tmp_path, TASK + 'surprise = "x"\n'))
    with pytest.raises(boxes.HarnessError, match="budget"):
        augustus.read_task(write_task(tmp_path, TASK + "\n[budget]\nmax_hours = 1\n"))
    with pytest.raises(boxes.HarnessError, match="not a path"):
        augustus.read_task(write_task(tmp_path, TASK.replace('id = "t-1"', 'id = "../x"')))
    task = augustus.read_task(write_task(tmp_path, TASK + 'records = ["t-old/20261124T120000Z"]\n'))
    assert task.records == ("t-old/20261124T120000Z",)
    with pytest.raises(boxes.HarnessError, match="not a record address"):
        augustus.read_task(write_task(tmp_path, TASK + 'records = ["t-old"]\n'))


def test_a_task_contract_is_read_and_frozen_with_the_task(tmp_path: Path) -> None:
    text = TASK + (
        "\n[contract]\n"
        'symptom = "the table says 042, the file has 043"\n'
        'visible = "docs/README.md, the 05-adr row"\n'
        'boundaries = "do not edit 05-adr.md"\n'
        'missing = "none"\n'
    )
    task = augustus.read_task(write_task(tmp_path, text))
    assert task.contract is not None
    assert task.contract.symptom == "the table says 042, the file has 043"
    assert task.contract.boundaries == "do not edit 05-adr.md"
    frozen = augustus.task_text(task)
    again = augustus.read_task(write_task(tmp_path, frozen, name="frozen.toml"))
    assert again.contract == task.contract
    with pytest.raises(boxes.HarnessError, match="contract does not take"):
        augustus.read_task(
            write_task(tmp_path, TASK + '\n[contract]\nwrong = "x"\n', name="a.toml")
        )
    with pytest.raises(boxes.HarnessError, match="contract is empty"):
        augustus.read_task(write_task(tmp_path, TASK + "\n[contract]\n", name="b.toml"))
    with pytest.raises(boxes.HarnessError, match="must be a string"):
        augustus.read_task(
            write_task(tmp_path, TASK + "\n[contract]\nsymptom = 3\n", name="c.toml")
        )


def made_dispatch(
    *,
    state: str,
    verify: str | None = "fail",
    own: str | None = None,
    arch: str | None = None,
) -> augustus.Dispatch:
    task = augustus.Task(
        path=Path("t-1.toml"),
        id="t-1",
        goal=None,
        kind=None,
        paths=(),
        expected=None,
        change=None,
        forbidden=(),
        budget={},
    )
    outcome = (
        None
        if verify is None
        else contour.VerifyResult(
            run=Path("run"),
            report=Path("report"),
            run_id="r-1",
            status=verify,
            reasons=(),
            findings=0,
            blocking=0,
            checks=1,
            exit_code=0 if verify == "pass" else 1,
        )
    )
    return augustus.Dispatch(
        task=task,
        state=state,
        stages=(),
        verify=outcome,
        self_check=None if own is None else {"status": own},
        arch=None
        if arch is None
        else aurelius.Result(
            status=arch,
            kept=0,
            broken=1,
            tool="lint-imports",
            version="1",
            directory=Path("."),
            exit_code=1,
            digest="d",
        ),
    )


def test_the_failure_class_says_which_checks_disagreed() -> None:
    assert augustus.failure_class(made_dispatch(state="closed", verify="pass")) is None
    assert (
        augustus.failure_class(made_dispatch(state="returned", own="fail"))
        == augustus.FAILURE_INCOMPLETE
    )
    assert augustus.failure_class(made_dispatch(state="returned")) == augustus.FAILURE_INCOMPLETE
    assert (
        augustus.failure_class(made_dispatch(state="returned", own="pass"))
        == augustus.FAILURE_NARROWED
    )
    assert (
        augustus.failure_class(made_dispatch(state="returned", verify="pass", arch="broken"))
        == augustus.FAILURE_ARCHITECTURE
    )
    assert augustus.FAILURE_INCOMPLETE in augustus.RETRYABLE_FAILURES
    assert augustus.FAILURE_NARROWED in augustus.RETRYABLE_FAILURES
    assert augustus.FAILURE_ARCHITECTURE not in augustus.RETRYABLE_FAILURES


def test_the_routing_table_is_data_and_a_kind_without_a_route_is_a_refusal(
    tmp_path: Path,
) -> None:
    routes = augustus.read_routes(None)
    task = augustus.read_task(write_task(tmp_path))
    assert routes[task.kind or ""] == ("run", "verify")
    custom = write_task(tmp_path, '[route]\ndocs = ["verify"]\n', name="routes.toml")
    assert augustus.read_routes(custom) == {"docs": ("verify",)}
    unknown = dataclasses.replace(task, kind="refactoring")
    assert augustus.refusal(unknown, routes) is not None


def test_a_task_without_a_scope_is_refused_before_anything_runs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project, box = make_box(tmp_path)
    task = write_task(tmp_path, TASK.replace('paths = ["src/**"]\n', ""))
    assert main(["--castra", str(box.root.parent), "dispatch", "probe", "--task", str(task)]) == 1
    out = capsys.readouterr().out
    assert "state      refused" in out and "nothing is in scope" in out
    assert not list((box.root / "acta").glob("*.md"))
    events = (box.root / "fasti" / f"{_today()}.jsonl").read_text()
    assert "task.refused" in events
    assert (project / "src" / "app.py").read_text() == "value = 1\n"


def test_a_task_without_a_contract_is_refused_before_it_is_handed_on(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D45's first gate, in the dispatch itself: no contract, no call, no money."""
    project, box = make_box(tmp_path)
    path = tmp_path / "t-bare.toml"
    path.write_text(TASK, encoding="utf-8")
    assert main(
        ["--castra", str(box.root.parent), "dispatch", "probe", "--task", str(path), "--json"]
    ) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["state"] == "refused"
    assert any("not handed on" in note and "no contract" in note for note in payload["notes"])
    assert payload["attempt"] is None and payload["executor"] is None
    assert not list((box.root / "tabularium" / "t-1").glob("proposal-*"))
    events = (box.root / "fasti" / f"{_today()}.jsonl").read_text()
    assert "task.refused" in events
    assert (project / "src" / "app.py").read_text() == "value = 1\n"


@requires_trajan
def test_a_task_inside_its_scope_is_closed_with_a_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project, box = make_box(tmp_path)
    patch = make_patch(tmp_path, project, "value = 2\n")
    task = write_task(tmp_path, TASK + f'change = "{patch}"\n')
    assert main(["--castra", str(box.root.parent), "dispatch", "probe", "--task", str(task)]) == 0
    out = capsys.readouterr().out
    assert "state      closed" in out and "verify     pass" in out
    assert (project / "src" / "app.py").read_text() == "value = 2\n"
    outbox = next((box.root / "acta").glob("*.md"))
    text = outbox.read_text()
    assert text.splitlines()[0].endswith("closed")
    assert "## what ran" in text and "verification: pass" in text
    events = (box.root / "fasti" / f"{_today()}.jsonl").read_text()
    assert "task.finished" in events and "acta.written" in events
    assert (box.root / "mandata" / "t-1.contract.toml").is_file()


@requires_trajan
def test_a_change_outside_the_scope_returns_the_task_before_verification(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project, box = make_box(tmp_path)
    (project / "README.md").write_text("new\n", encoding="utf-8")
    git(project, "add", "-A")
    patch = tmp_path / "outside.diff"
    patch.write_text(git(project, "diff", "--cached"), encoding="utf-8")
    git(project, "reset", "-q")
    git(project, "checkout", "--", ".")
    task = write_task(tmp_path, TASK + f'change = "{patch}"\n')
    assert main(["--castra", str(box.root.parent), "dispatch", "probe", "--task", str(task)]) == 1
    out = capsys.readouterr().out
    assert "state      returned" in out and "outside-scope" in out
    assert not list((box.root / "tabularium" / "t-1").glob("verify-*"))


@requires_trajan
def test_a_docs_task_does_not_reach_the_write_gate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _project, box = make_box(tmp_path)
    task = write_task(
        tmp_path,
        TASK.replace('kind = "bugfix"', 'kind = "docs"').replace(
            'paths = ["src/**"]', 'paths = ["docs/**"]'
        ),
    )
    assert main(["--castra", str(box.root.parent), "dispatch", "probe", "--task", str(task)]) == 0
    out = capsys.readouterr().out
    assert "attempt    not run" in out
    outbox = next((box.root / "acta").glob("*.md"))
    assert "write gate: not run" in outbox.read_text()


@requires_trajan
def test_a_broken_architecture_stops_the_change(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    project, box = make_box(tmp_path)
    (project / ".pantheon").mkdir()
    (project / ".pantheon" / "architecture.toml").write_text(
        'schema_version = 1\n[project]\nroot_packages = ["probe"]\n\n'
        '[[layer]]\nname = "only"\nmodules = ["probe"]\n',
        encoding="utf-8",
    )
    tool = tmp_path / "lint-imports"
    tool.write_text(
        "#!/usr/bin/env python3\n"
        "import sys\n"
        "if '--version' in sys.argv:\n"
        "    print('fake 1')\n"
        "    sys.exit(0)\n"
        "print('Contracts: 0 kept, 1 broken.')\n"
        "sys.exit(1)\n",
        encoding="utf-8",
    )
    tool.chmod(0o755)
    monkeypatch.setenv(aurelius.TOOL_ENV, str(tool))
    package_id = accept_spec(box, tmp_path)
    task = write_task(
        tmp_path,
        TASK.replace(
            'kind = "bugfix"', f'kind = "feature"\nspec = "{package_id}"'
        ),
    )
    assert main(
        [
            "--castra",
            str(box.root.parent),
            "dispatch",
            "probe",
            "--task",
            str(task),
            "--tool",
            str(tool),
        ]
    ) == 1
    out = capsys.readouterr().out
    assert "arch       broken" in out and "state      returned" in out
    assert "attempt    not run" in out


@requires_trajan
def test_a_task_without_a_change_says_so_in_the_outbox(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _project, box = make_box(tmp_path)
    package_id = accept_spec(box, tmp_path)
    task = write_task(
        tmp_path,
        TASK.replace(
            'kind = "bugfix"', f'kind = "feature"\nspec = "{package_id}"'
        ),
    )
    code = main(["--castra", str(box.root.parent), "dispatch", "probe", "--task", str(task)])
    assert code == 0
    out = capsys.readouterr().out
    assert "attempt    not run" in out
    outbox = next((box.root / "acta").glob("*.md"))
    text = outbox.read_text()
    assert "the box declares no executor" in text
    assert "cost: unknown" not in text and "no executor was asked" in text


def test_the_cli_answers_a_task_in_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _project, box = make_box(tmp_path)
    task = write_task(tmp_path, TASK.replace('paths = ["src/**"]\n', ""))
    assert main(["--castra", str(box.root.parent), "dispatch", "probe", "--task", str(task),
                 "--json"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert (payload["state"], payload["exit_code"]) == ("refused", 1)
    assert payload["stages"] == []


def _today() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


@requires_trajan
def test_status_shows_the_tasks_newest_state(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _project, box = make_box(tmp_path)
    task = write_task(tmp_path, TASK.replace('kind = "bugfix"', 'kind = "docs"'))
    assert main(["--castra", str(box.root.parent), "dispatch", "probe", "--task", str(task)]) == 0
    capsys.readouterr()
    assert main(["--castra", str(box.root.parent), "status", "probe"]) == 0
    out = capsys.readouterr().out
    assert "task       t-1  closed" in out
    assert main(["--castra", str(box.root.parent), "status", "probe", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["tasks"][0]["id"] == "t-1"
    assert payload["tasks"][0]["state"] == "closed"


def test_no_dispatched_tasks_is_said_out_loud(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _project, box = make_box(tmp_path)
    assert main(["--castra", str(box.root.parent), "status", "probe"]) == 0
    assert "tasks      none dispatched yet" in capsys.readouterr().out


@requires_trajan
def test_a_declared_change_is_gated_even_when_the_route_has_no_write_stage(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A docs task carrying a patch must not close on a tree the patch never touched."""
    project, box = make_box(tmp_path)
    (project / "docs").mkdir()
    (project / "docs" / "note.md").write_text("one\n", encoding="utf-8")
    git(project, "add", "-A")
    git(project, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "docs")
    (project / "docs" / "note.md").write_text("two\n", encoding="utf-8")
    git(project, "add", "-A")
    patch = tmp_path / "docs.diff"
    patch.write_text(git(project, "diff", "--cached"), encoding="utf-8")
    git(project, "reset", "-q")
    git(project, "checkout", "--", ".")
    task = write_task(
        tmp_path,
        TASK.replace('kind = "bugfix"', 'kind = "docs"')
        .replace('paths = ["src/**"]', 'paths = ["docs/**"]')
        + f'change = "{patch}"\n',
    )
    assert main(["--castra", str(box.root.parent), "dispatch", "probe", "--task", str(task)]) == 0
    out = capsys.readouterr().out
    assert "stages     run -> verify" in out
    assert "attempt    applied" in out
    assert (project / "docs" / "note.md").read_text() == "two\n"


@requires_trajan
def test_a_gated_change_outside_the_docs_scope_returns_the_task(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project, box = make_box(tmp_path)
    (project / "docs").mkdir()
    (project / "docs" / "note.md").write_text("one\n", encoding="utf-8")
    git(project, "add", "-A")
    git(project, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "docs")
    (project / "outside.md").write_text("no\n", encoding="utf-8")
    git(project, "add", "-A")
    patch = tmp_path / "outside2.diff"
    patch.write_text(git(project, "diff", "--cached"), encoding="utf-8")
    git(project, "reset", "-q")
    git(project, "checkout", "--", ".")
    (project / "outside.md").unlink()
    task = write_task(
        tmp_path,
        TASK.replace('kind = "bugfix"', 'kind = "docs"')
        .replace('paths = ["src/**"]', 'paths = ["docs/**"]')
        + f'change = "{patch}"\n',
    )
    assert main(["--castra", str(box.root.parent), "dispatch", "probe", "--task", str(task)]) == 1
    out = capsys.readouterr().out
    assert "state      returned" in out and "outside-scope" in out
    assert not list((box.root / "tabularium" / "t-1").glob("verify-*"))


@requires_trajan
def test_a_declared_path_decides_whether_the_change_is_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project, box = make_box(tmp_path)
    (project / "docs").mkdir()
    (project / "docs" / "note.md").write_text("one\n", encoding="utf-8")
    git(project, "add", "-A")
    git(project, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "docs")
    (project / "docs" / "note.md").write_text("two\n", encoding="utf-8")
    git(project, "add", "-A")
    patch = tmp_path / "docs.diff"
    patch.write_text(git(project, "diff", "--cached"), encoding="utf-8")
    git(project, "reset", "-q")
    git(project, "checkout", "--", ".")
    (box.root / "persona").mkdir(parents=True, exist_ok=True)
    (box.root / "persona" / "reviewer.toml").write_text(
        "schema_version = 1\nenabled = true\nmax_cents = 1\nwhen_paths = [\"src/**\"]\n",
        encoding="utf-8",
    )
    task = write_task(
        tmp_path,
        TASK.replace('kind = "bugfix"', 'kind = "docs"')
        .replace('paths = ["src/**"]', 'paths = ["docs/**"]')
        + f'change = "{patch}"\n',
    )
    assert main(["--castra", str(box.root.parent), "dispatch", "probe", "--task", str(task)]) == 0
    out = capsys.readouterr().out
    assert "not read by declaration" in out
    assert "the change touches no path this box reads (declared: src/**)" in out

    record = json.loads(
        next((box.root / "tabularium" / "t-1").glob("dispatch-*.json")).read_text(
            encoding="utf-8"
        )
    )
    assert record["verify"]["review"] is None
    assert record["review_cap"] is None
    assert "src/**" in record["review_skipped"]
    outbox = next((box.root / "acta").glob("*.md")).read_text(encoding="utf-8")
    assert "not read by declaration" in outbox
    assert "not read by declaration" in "\n".join(
        line for line in outbox.splitlines() if line.startswith("- ")
    )


@requires_trajan
def test_a_dispatch_records_where_its_time_went(tmp_path: Path) -> None:
    project, box = make_box(tmp_path)
    patch = make_patch(tmp_path, project, "value = 2\n")
    task = write_task(tmp_path, TASK + f'change = "{patch}"\n')
    assert main(["--castra", str(box.root.parent), "dispatch", "probe", "--task", str(task)]) == 0
    record = json.loads(
        next((box.root / "tabularium" / "t-1").glob("dispatch-*.json")).read_text(
            encoding="utf-8"
        )
    )
    timings = record["timings"]
    assert timings["total"] >= 0.0 and "verify" in timings and "other" in timings
    assert timings["verify"] >= 0.0, "the checks report their own seconds"
    outbox = next((box.root / "acta").glob("*.md")).read_text(encoding="utf-8")
    assert "## time" in outbox and "total:" in outbox
    attempt = json.loads(
        (box.root / "tabularium" / "t-1" / "1" / "attempt.json").read_text(encoding="utf-8")
    )
    assert "seconds" in attempt, "the gate records what its own work took"


def test_a_hotfix_refuses_a_pattern_instead_of_exact_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _project, box = make_box(tmp_path)
    task = write_task(tmp_path, TASK.replace('kind = "bugfix"', 'kind = "hotfix"'))
    assert main(["--castra", str(box.root.parent), "dispatch", "probe", "--task", str(task)]) == 1
    out = capsys.readouterr().out
    assert "state      refused" in out and "exact files" in out


def test_a_hotfix_refuses_a_budget_that_belongs_to_a_bigger_lane(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _project, box = make_box(tmp_path)
    task = write_task(
        tmp_path,
        TASK.replace('kind = "bugfix"', 'kind = "hotfix"')
        .replace('paths = ["src/**"]', 'paths = ["src/app.py"]')
        + "[budget]\nmax_cents = 50\n",
    )
    assert main(["--castra", str(box.root.parent), "dispatch", "probe", "--task", str(task)]) == 1
    out = capsys.readouterr().out
    assert "state      refused" in out
    assert "not a hotfix" in out and "50" in out


def test_a_hotfix_inside_its_ceiling_is_not_refused_for_the_budget(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _project, box = make_box(tmp_path)
    task = write_task(
        tmp_path,
        TASK.replace('kind = "bugfix"', 'kind = "hotfix"')
        .replace('paths = ["src/**"]', 'paths = ["src/app.py"]')
        + "[budget]\nmax_cents = 3\nmax_seconds = 120\n",
    )
    main(["--castra", str(box.root.parent), "dispatch", "probe", "--task", str(task)])
    out = capsys.readouterr().out
    assert "a hotfix stays inside" not in out


@requires_trajan
def test_a_hotfix_with_exact_files_is_closed_like_any_task(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project, box = make_box(tmp_path)
    patch = make_patch(tmp_path, project, "value = 2\n")
    task = write_task(
        tmp_path,
        TASK.replace('kind = "bugfix"', 'kind = "hotfix"')
        .replace('paths = ["src/**"]', 'paths = ["src/app.py"]')
        + f'change = "{patch}"\n',
    )
    assert main(["--castra", str(box.root.parent), "dispatch", "probe", "--task", str(task)]) == 0
    out = capsys.readouterr().out
    assert "state      closed" in out and "time       " in out


def test_a_chain_names_only_the_steps_that_stand_around_the_repair(tmp_path: Path) -> None:
    """The orchestrator chooses the route; the reader refuses a step that is not one."""
    with pytest.raises(boxes.HarnessError, match="Artifex is the run itself"):
        augustus.read_task(write_task(tmp_path, TASK + 'chain = ["artifex"]\n'))
    with pytest.raises(boxes.HarnessError, match="twice"):
        augustus.read_task(write_task(tmp_path, TASK + 'chain = ["explorator", "explorator"]\n'))
    with pytest.raises(boxes.HarnessError, match="chain_why"):
        augustus.read_task(write_task(tmp_path, TASK + "chain = []\n"))
    with pytest.raises(boxes.HarnessError, match="declares no chain"):
        augustus.read_task(write_task(tmp_path, TASK + 'chain_why = "both ends"\n'))
    task = augustus.read_task(
        write_task(
            tmp_path,
            TASK + 'chain = ["explorator", "censor"]\nchain_why = "both ends"\n',
        )
    )
    assert task.chain == ("explorator", "censor") and task.chain_why == "both ends"
    frozen = tmp_path / "frozen.toml"
    frozen.write_text(augustus.task_text(task), encoding="utf-8")
    again = augustus.read_task(frozen)
    assert again.chain == task.chain and again.chain_why == task.chain_why
    empty = augustus.read_task(
        write_task(tmp_path, TASK + 'chain = []\nchain_why = "the check is the whole task"\n')
    )
    assert empty.chain == ()


def save_step(box: boxes.Box, role: str, step: int, text: str) -> roles.Report:
    """A step as ``role ask`` leaves it: the file the record reads instead of memory."""
    report = roles.Report(
        role=role,
        task="t-1",
        step=step,
        session=f"{role}-t-1-{step}",
        report=text,
        answer=text,
        tokens={"input": 900, "output": 40},
        seconds=1.5,
        brief_chars=300,
        notes=roles.notes(box, role, "t-1"),
        saved=roles.reports(box, role, "t-1") / f"{step}.json",
        cost_cents=0.5,
    )
    report.saved.parent.mkdir(parents=True, exist_ok=True)
    report.saved.write_text(json.dumps(report.json(), indent=2), encoding="utf-8")
    return report


@requires_trajan
def test_the_declared_chain_runs_in_its_order_and_the_record_names_every_step(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    project, box = make_box(tmp_path)
    patch = make_patch(tmp_path, project, "value = 2\n")
    task = write_task(
        tmp_path,
        TASK
        + f'change = "{patch}"\nchain = ["explorator", "censor"]\n'
        + 'chain_why = "the defect is new to this box"\n',
    )
    called: list[str] = []

    def asked(
        item: boxes.Box, role: str, task_id: str, text: str, **kwargs: object
    ) -> roles.Report:
        called.append(role)
        said = "воспроизвёл: значение одно" if role == "explorator" else "сходится: сверил диф"
        return save_step(item, role, len(called), said)

    monkeypatch.setattr(roles, "ask", asked)
    assert main(["--castra", str(box.root.parent), "dispatch", "probe", "--task", str(task)]) == 0
    out = capsys.readouterr().out
    assert called == ["explorator", "censor"]
    assert "chain      explorator → run → censor — the defect is new to this box" in out
    text = next((box.root / "acta").glob("*.md")).read_text()
    assert "- chain: explorator → run → censor — the defect is new to this box" in text
    assert "explorator step 1:" in text and "censor step 2:" in text
    assert "chain: 1.00 cents over 2 step(s)" in text


@requires_trajan
def test_readers_are_optional_when_the_task_carries_a_contract_and_a_hidden_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Explorator and censor stand around the repair; a contract and a hidden check already do
    their job, so skipping them is a decision the record has to name."""
    project, box = make_box(tmp_path)
    patch = make_patch(tmp_path, project, "value = 2\n")
    task = write_task(
        tmp_path,
        TASK
        + f'change = "{patch}"\n'
        + 'repro = ["python", "-c", "import sys; sys.exit(0)"]\n'
        + CONTRACT,
    )
    assert main(["--castra", str(box.root.parent), "dispatch", "probe", "--task", str(task)]) == 0
    out = capsys.readouterr().out
    assert "readers: none declared — the contract and the hidden check stand in" in out
    record = next((box.root / "tabularium" / "t-1").glob("dispatch-*.json"))
    assert any("readers: none declared" in note for note in json.loads(record.read_text())["notes"])


@requires_trajan
def test_the_readers_may_not_eat_the_change_s_quarter(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A task that declares 8 cents gives the readers 2: a 3-cent reading is recorded as an
    overrun, and the next reader is skipped — and because the route declared it, the run
    returns instead of closing without the reading it promised."""
    project, box = make_box(tmp_path)
    patch = make_patch(tmp_path, project, "value = 2\n")
    task = write_task(
        tmp_path,
        TASK
        + f'change = "{patch}"\nchain = ["explorator", "censor"]\nchain_why = "read it"\n'
        + "[budget]\nmax_cents = 8\n"
        + CONTRACT,
    )
    called: list[str] = []

    def asked(
        item: boxes.Box, role: str, task_id: str, text: str, **kwargs: object
    ) -> roles.Report:
        called.append(role)
        report = dataclasses.replace(
            save_step(item, role, len(called), "воспроизвёл: значение одно"), cost_cents=3.0
        )
        report.saved.write_text(json.dumps(report.json(), indent=2), encoding="utf-8")
        return report

    monkeypatch.setattr(roles, "ask", asked)
    monkeypatch.setattr(augustus, "_guard", lambda *a, **k: SimpleNamespace(stop=None))
    assert main(["--castra", str(box.root.parent), "dispatch", "probe", "--task", str(task)]) == 1
    out = capsys.readouterr().out
    assert called == ["explorator"]
    assert "the Explorator overran its quarter" in out
    assert "the censor is skipped: the readers have already spent 3.00 of their 2 cents" in out
    assert "state      returned" in out
    text = next((box.root / "acta").glob("*.md")).read_text()
    assert "the declared censor step left no report" in text


@requires_trajan
def test_a_declared_step_that_leaves_no_report_keeps_the_task_from_closing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The route is a promise: a step that answered nothing is not a step taken."""
    project, box = make_box(tmp_path)
    patch = make_patch(tmp_path, project, "value = 2\n")
    task = write_task(
        tmp_path, TASK + f'change = "{patch}"\nchain = ["explorator"]\n'
    )

    def missing(*args: object, **kwargs: object) -> roles.Report:
        raise boxes.HarnessError("the explorator answered nothing: no message")

    monkeypatch.setattr(roles, "ask", missing)
    assert main(["--castra", str(box.root.parent), "dispatch", "probe", "--task", str(task)]) == 1
    out = capsys.readouterr().out
    assert "state      returned" in out
    text = next((box.root / "acta").glob("*.md")).read_text()
    assert "the declared explorator step left no report" in text
    assert (project / "src" / "app.py").read_text() == "value = 1\n"


@requires_trajan
def test_an_undeclared_chain_is_named_in_the_record_instead_of_staying_silent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project, box = make_box(tmp_path)
    patch = make_patch(tmp_path, project, "value = 2\n")
    task = write_task(tmp_path, TASK + f'change = "{patch}"\n')
    assert main(["--castra", str(box.root.parent), "dispatch", "probe", "--task", str(task)]) == 0
    capsys.readouterr()
    text = next((box.root / "acta").glob("*.md")).read_text()
    assert "- chain: not declared" in text
    assert "the orchestrator declared no chain" in text


def test_a_chain_on_a_route_without_a_repair_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project, box = make_box(tmp_path)
    text = TASK.replace('kind = "bugfix"', 'kind = "docs"')
    task = write_task(tmp_path, text + 'chain = ["censor"]\n')
    assert main(["--castra", str(box.root.parent), "dispatch", "probe", "--task", str(task)]) == 1
    out = capsys.readouterr().out
    assert "state      refused" in out and "has no repair" in out
    assert (project / "src" / "app.py").read_text() == "value = 1\n"


def test_the_visible_check_records_which_environment_it_ran_in(tmp_path: Path) -> None:
    """A project's check is recorded with its interpreter, not only its exit code.

    A project without ``.venv`` still runs — on the interpreter that runs trajan — and the
    record says so: a fallback that is not written down would read as a fact about the change.
    """
    project = make_project(tmp_path)
    box = boxes.Box(root=tmp_path / "box", name="probe", project=project, created="now")
    task = augustus.Task(
        path=tmp_path / "t-1.toml",
        id="t-1",
        goal="change the app value",
        kind="bugfix",
        paths=("src/**",),
        expected="the value is two",
        change=None,
        forbidden=(),
        budget={"max_cents": 6},
        self_check=("python", "-c", "print('ok')"),
    )
    check = augustus._visible_check(box, task, Path(sys.prefix), Path(sys.executable))
    environment = check["environment"]
    assert isinstance(environment, dict)
    assert check["status"] == "passed"
    assert environment["project"] == str(project)
    assert environment["fell_back"] is True
    assert "was not found" in str(check["tail"])
