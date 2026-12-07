"""Augustus: the task goes through the box, and the box's record says what happened.

A task is a file a person (or, later, an agent) writes: a goal, a declared scope, a kind, a
criterion, and the change it expects. Augustus does not invent work and does not judge the
answer — it validates the task, picks contours by the declared fields through a table, calls
them in order (architecture, the write gate, verification), and writes the projection: one
record per dispatch, one summary per finished task in ``acta/``, events in the ledger.

What is missing is named, not hidden: there is no executor yet, so a task either carries the
patch it wants applied (``change = "..."``) or explicitly says the change is not the subject
of this dispatch. The outbox says which of the two happened, because "nothing was run" and
"everything passed" must never look the same in the record.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import (
    archivum,
    atomic,
    aurelius,
    caesar,
    contour,
    contradiction,
    debt,
    executor,
    frame,
    honesty,
    rails,
    records,
    roles,
    sensitivity,
    spec,
)
from . import box as boxes
from . import context as context_pack
from .budget import (
    _guard as _guard,
)
from .budget import (
    spent as spent,
)
from .chain import (
    _censure,
    _chain_brief,
    _chain_config,
    _chain_line,
    _chain_step,
    _check_architecture,
    _contract_points,
    _kept_steps,
    _preparation_overrun,
    _reader_allowed,
    _with_exploration,
)
from .mandate import (
    _NO_CLOSE,
    BOX_CHECK_BASE_FILE,
    BOX_CHECK_FILE,
    HONESTY_ATTEMPTS,
    REPAIR_ATTEMPTS,
    SCHEMA_VERSION,
    SELF_CHECK_FILE,
    SENSITIVITY_PIECES,
    SENSITIVITY_SECONDS,
    SENSITIVITY_TOTAL_SECONDS,
    STEP_FILE,
    ChainStep,
    StepsRun,
    _event,
    _read_json,
    _relative,
    _visible_texts,
    route,
)
from .mandate import (
    DEFAULT_ROUTES as DEFAULT_ROUTES,
)
from .mandate import (
    FAILURE_ARCHITECTURE as FAILURE_ARCHITECTURE,
)
from .mandate import (
    FAILURE_INCOMPLETE as FAILURE_INCOMPLETE,
)
from .mandate import (
    FAILURE_NARROWED as FAILURE_NARROWED,
)
from .mandate import (
    MODES as MODES,
)
from .mandate import (
    RETRYABLE_FAILURES as RETRYABLE_FAILURES,
)
from .mandate import (
    ROLES as ROLES,
)
from .mandate import (
    ROUTES_ENV as ROUTES_ENV,
)
from .mandate import (
    SNAPSHOT_FILE as SNAPSHOT_FILE,
)
from .mandate import (
    Contract as Contract,
)
from .mandate import (
    Dispatch as Dispatch,
)
from .mandate import (
    Task as Task,
)
from .mandate import (
    _contract as _contract,
)
from .mandate import (
    _quote as _quote,
)
from .mandate import (
    _visible_check as _visible_check,
)
from .mandate import (
    event as event,
)
from .mandate import (
    read_routes as read_routes,
)
from .mandate import (
    read_task as read_task,
)
from .mandate import (
    record_addresses as record_addresses,
)
from .mandate import (
    refusal as refusal,
)
from .mandate import (
    routes_for as routes_for,
)
from .mandate import (
    task_text as task_text,
)
from .parking import (
    AMENDMENT_FILE as AMENDMENT_FILE,
)
from .parking import (
    AMENDMENTS_FILE as AMENDMENTS_FILE,
)
from .parking import (
    _parked,
)
from .parking import (
    amend as amend,
)
from .parking import (
    change_line as change_line,
)
from .parking import (
    park as park,
)
from .report import (
    _shape_problem,
    _state,
    _summary,
    _timings,
    _with_write_gate,
)
from .report import (
    _unknowns as _unknowns,
)
from .report import (
    dispatch_json as dispatch_json,
)
from .report import (
    explain as explain,
)
from .report import (
    explanation_json as explanation_json,
)
from .report import (
    failure_class as failure_class,
)
from .report import (
    intake as intake,
)
from .report import (
    intake_payload as intake_payload,
)
from .report import (
    recent_tasks as recent_tasks,
)
from .report import (
    render_dispatch as render_dispatch,
)
from .report import (
    render_explanation as render_explanation,
)
from .report import (
    render_intake as render_intake,
)

"""How a step closes: a person after the verdict, or the campaign itself. Only manual runs."""
"""Who is asked for the change: the builder, or the advisor that writes the frame and no code."""
"""The steps a task may declare around the repair: the Explorer before it, the Censor after it.

Artifex is not in this list because the repair is not a step beside the run: the run is where
the repairer works. A declared step is the orchestrator's decision, recorded and enforced — the
box runs exactly the steps the task names, and a step that leaves no report keeps the task from
closing (D78).
"""
"""Why a declared step without a report is a stop, not a gap: a named step is a promise."""
"""The failures a second attempt may address: the others are not about the change."""
"""How many times one task is asked: the second is paid only for a retryable class."""
"""How many shortcuts in a row the loop pays for: the second refusal ends it, not a third call."""
"""Inside a dispatch the reversal is the smaller run: the verdict belongs to the checks."""
"""One check run of the rehearsal: a check slower than this says more about its cost."""
"""The clock for the whole rehearsal, so a dispatch cannot outlive the verdict it informs."""
"""The four points of a task contract besides the expected behaviour, which stays `expected`."""
"""The task as dispatched, frozen beside its artifacts: a resume reads this, not the file."""
"""The visible check's result, written beside the attempt it judged: two of them are compared."""
"""One call of a steps run, written beside its proposal: the gate's answer and the check's words.

The step file is how a resumed loop knows what happened before it: the facts are read from the
records each time instead of carried in memory, so a run that died mid-loop continues from the
same history it would have had.
"""
"""Scope kind to contours. A table, not a model call: the same task must route the same way."""
"""What a hotfix may spend, per key of its budget: the lane exists to be cheap and unread.

The numbers are a ceiling, not a target. A change that needs more money, more time or a look at
the tree is not a hotfix — it is a bugfix or a feature, and it goes through its own contract
(ADR-071)."""


def _step_history(directory: Path) -> tuple[dict[str, object], ...]:
    """The calls already made, as the box recorded them: the history a loop starts from.

    Rebuilt from the proposal directories on every run rather than carried in memory, so a
    loop that died and came back sees the same steps it would have seen. A proposal with no
    step file is a call whose answer was never gated: it is named as unsettled, not as a step.
    """
    if not directory.is_dir():
        return ()
    after = _retry_after(directory)
    found: list[tuple[int, dict[str, object]]] = []
    for child in directory.iterdir():
        if not child.is_dir() or not child.name.startswith("proposal-"):
            continue
        number = child.name.removeprefix("proposal-")
        if not number.isdigit():
            continue
        if after is not None and int(number) <= after:
            continue
        step = child / STEP_FILE
        if step.is_file():
            found.append((int(number), _read_json(step)))
            continue
        record = child / "proposal.json"
        if not record.is_file():
            continue
        data = _read_json(record)
        found.append(
            (
                int(number),
                {
                    "turn": int(number),
                    "status": "unsettled",
                    "reason": (
                        "the call was recorded and its answer never reached the gate "
                        f"({data.get('status') or 'no status'})"
                    ),
                },
            )
        )
    found.sort(key=lambda pair: pair[0])
    return tuple(item for _, item in found)


def _write_step(directory: Path, proposal: executor.Proposal, step: dict[str, object]) -> None:
    """One step beside the call that made it: the record the next step and the acta read."""
    (directory / f"proposal-{proposal.number}" / STEP_FILE).write_text(
        json.dumps(step, indent=2) + "\n", encoding="utf-8"
    )


def _last_applied_digest(directory: Path) -> str | None:
    """The digest of the change already in the tree, when the gate applied one."""
    if not directory.is_dir():
        return None
    after = _retry_after(directory)
    numbers = sorted(
        (
            child
            for child in directory.iterdir()
            if child.is_dir()
            and child.name.isdigit()
            and (after is None or int(child.name) > after)
        ),
        key=lambda child: int(child.name),
        reverse=True,
    )
    for child in numbers:
        record = child / "attempt.json"
        if not record.is_file():
            continue
        data = _read_json(record)
        if data.get("status") != "applied":
            return None
        patch = data.get("patch")
        digest = patch.get("digest") if isinstance(patch, dict) else None
        return digest.removeprefix("sha256:") if isinstance(digest, str) else None
    return None


def _retry_after(directory: Path) -> int | None:
    """The number after which attempts belong to the current run, not to a reverted draft."""
    record = directory / "reverted.json"
    if not record.is_file():
        return None
    data = _read_json(record)
    numbers = data.get("attempts")
    if not isinstance(numbers, list):
        return None
    counted = [item for item in numbers if isinstance(item, int) and not isinstance(item, bool)]
    return max(counted) if counted else None


def _applied_attempts(directory: Path) -> tuple[caesar.Attempt, ...]:
    """The applied changes still in the tree, in the order the gate made them.

    A retry reverts the draft and writes ``reverted.json``; attempts at or below that number
    are no longer in the tree and must not be committed or verified. Everything above it is
    what the current tree holds, whatever dispatch applied it.
    """
    if not directory.is_dir():
        return ()
    after = _retry_after(directory)
    found: list[caesar.Attempt] = []
    for child in sorted(
        (item for item in directory.iterdir() if item.is_dir() and item.name.isdigit()),
        key=lambda item: int(item.name),
    ):
        number = int(child.name)
        if after is not None and number <= after:
            continue
        record = child / "attempt.json"
        if not record.is_file():
            continue
        data = _read_json(record)
        if data.get("status") != "applied":
            continue
        paths = data.get("paths")
        patch = data.get("patch")
        found.append(
            caesar.Attempt(
                task=str(data.get("task") or ""),
                number=number,
                status="applied",
                reason=str(data.get("reason") or ""),
                paths=tuple(str(item) for item in paths) if isinstance(paths, list) else (),
                directory=child,
                patch_digest=(
                    str(patch.get("digest") or "").removeprefix("sha256:")
                    if isinstance(patch, dict)
                    else ""
                ),
            )
        )
    return tuple(found)


def _accumulated_change(directory: Path, attempts: tuple[caesar.Attempt, ...]) -> Path | None:
    """The change the verdict is about: every step's diff in the order they were applied.

    The reader reads one change, and in a steps run the change is the series. Concatenating
    the diffs in order is the same change git will build the commit from; one step needs no
    new file, the attempt's own diff is already the change.
    """
    if not attempts:
        return None
    if len(attempts) == 1:
        return attempts[0].directory / "change.diff"
    target = attempts[-1].directory / "change.accumulated.diff"
    parts = [(item.directory / "change.diff").read_text(encoding="utf-8") for item in attempts]
    target.write_text("".join(parts), encoding="utf-8")
    return target


def _run_steps(
    box: boxes.Box,
    task: Task,
    config: executor.ExecutorConfig,
    *,
    shape: executor.Shape | None,
    context: dict[str, object] | None,
    engine_reason: str,
    contract_path: Path,
    trajan_root: Path,
    trajan_python: Path,
    directory: Path,
    when: datetime,
    previous: dict[str, object] | None,
    notes: list[str],
) -> StepsRun:
    """Ask, gate, check, read the check, ask again — until a stop, a dead end, or a pass.

    Every answer goes through the same gate as a one-shot change: stepping is more rope, not a
    second writer. The visible check runs on the tree after each applied step, and its words go
    into the next request; the hidden check (``repro``) never does, and it is still the verdict.

    The loop ends on the facts in its own records: a call ceiling, the task's remaining money,
    two applied attempts that failed the visible check the same way, or an answer the box will
    not ask past (no change, the wrong shape, a direct write). None of them is a verdict.
    """
    steps = list(_step_history(directory))
    applied: list[caesar.Attempt] = []
    last: executor.Proposal | None = None
    last_check: dict[str, object] | None = None
    stop: str | None = None
    repeated: str | None = None
    terminal: str | None = None
    dishonest = 0
    while True:
        guard = _guard(box, task, config, directory)
        if guard.stop is not None:
            stop = guard.stop
            notes.append(guard.stop)
            break
        turn = executor.next_number(box.root, task.id)
        proposal = executor.propose(
            config,
            task,
            box,
            when=when,
            context=context,
            budget_cents=guard.cents,
            previous=previous,
            turn=turn,
            turns=tuple(steps),
            engine="steps",
            engine_choice=engine_reason,
        )
        last = proposal
        notes.extend(proposal.notes)
        _event(box.root, when, "task.executed", task, proposal.line, proposal.data())
        if proposal.done:
            step = {"turn": turn, "status": "done", "reason": proposal.reason}
            _write_step(directory, proposal, step)
            steps.append(step)
            notes.append(
                f"step {turn}: the executor declared the work done; the loop ended there and "
                "the box's own check still decides"
            )
            break
        if not proposal.usable:
            step = {"turn": turn, "status": proposal.status, "reason": proposal.reason}
            _write_step(directory, proposal, step)
            steps.append(step)
            terminal = f"step {turn} produced no usable change: {proposal.reason}"
            if proposal.truncated:
                notes.append(
                    "the room the task's money bought was spent to the last token: a larger "
                    "room is a budget decision (raise the task's max_cents), not a retry the box "
                    "can pay for out of the same budget"
                )
            notes.append(terminal)
            break
        if proposal.patch is not None:
            problem = None if shape is None else _shape_problem(shape, proposal.patch)
            if problem is not None:
                step = {"turn": turn, "status": "out-of-shape", "reason": problem}
                _write_step(directory, proposal, step)
                steps.append(step)
                terminal = f"step {turn}: {problem}"
                notes.append(terminal)
                break
            digest = _proposal_digest(box.project, proposal.patch)
            prior = _last_applied_digest(directory)
            if prior is not None and digest == prior:
                repeated = digest
                step = {
                    "turn": turn,
                    "status": "repeated",
                    "reason": "the change is already in the tree: it was not applied again",
                }
                _write_step(directory, proposal, step)
                steps.append(step)
                notes.append(
                    f"step {turn}: the executor proposed the change already applied: the loop "
                    "stopped, because the same answer cannot move the tree"
                )
                break
        assert proposal.patch is not None
        findings = honesty.audit(
            proposal.patch, visible=_visible_texts(box.project, task.self_check)
        )
        if findings:
            _event(
                box.root,
                when,
                "task.honesty",
                task,
                honesty.refusal(findings) or honesty.noted(findings) or "",
                {"findings": [item.as_dict() for item in findings]},
            )
        shortcut = honesty.refusal(findings)
        if shortcut is not None:
            dishonest += 1
            step = {
                "turn": turn,
                "status": "dishonest",
                "reason": shortcut,
                "honesty": [item.as_dict() for item in findings],
            }
            _write_step(directory, proposal, step)
            steps.append(step)
            notes.append(f"step {turn}: the honesty gate refused the change: {shortcut}")
            if dishonest >= HONESTY_ATTEMPTS:
                terminal = (
                    f"step {turn}: the same shortcut came back {dishonest} times; the loop "
                    "stopped instead of paying for it again"
                )
                notes.append(terminal)
                break
            continue
        attempt = caesar.run_attempt(
            box.root, box.project, caesar.read_contract(contract_path), proposal.patch, when=when
        )
        if not attempt.applied:
            detail = (
                "; ".join(f"{item.code}: {item.detail}" for item in attempt.violations)
                or attempt.reason
            )
            step = {
                "turn": turn,
                "status": "refused",
                "attempt": attempt.number,
                "reason": detail,
            }
            _write_step(directory, proposal, step)
            steps.append(step)
            notes.append(f"step {turn}: the write gate refused the change: {detail}")
            continue
        check: dict[str, object] | None = None
        if task.self_check:
            check = _visible_check(box, task, trajan_root, trajan_python)
            (attempt.directory / SELF_CHECK_FILE).write_text(
                json.dumps(check, indent=2) + "\n", encoding="utf-8"
            )
            notes.append(
                f"step {turn}: applied; the check the task shows the model: {check['status']} "
                f"({check['tail']})"
            )
        else:
            notes.append(f"step {turn}: applied; the task names no visible check")
        box_check: dict[str, object] | None = None
        if check is None or check.get("status") == "passed":
            box_check = _box_check(
                box,
                directory,
                when,
                trajan_root,
                trajan_python,
                paths=attempt.paths or None,
                label=f"step-{turn}",
            )
            (attempt.directory / BOX_CHECK_FILE).write_text(
                json.dumps(box_check, indent=2) + "\n", encoding="utf-8"
            )
            notes.append(_box_check_line(turn, box_check))
        step = {
            "turn": turn,
            "status": "applied",
            "attempt": attempt.number,
            "check": check,
            "box_check": box_check,
            "seconds": None if proposal.usage is None else proposal.usage.seconds,
            "gate_seconds": attempt.seconds,
        }
        _write_step(directory, proposal, step)
        steps.append(step)
        applied.append(attempt)
        last_check = check
        if (check is None or check["status"] == "passed") and (
            box_check is None or box_check.get("status") == "passed"
        ):
            if box_check is None:
                notes.append(
                    f"step {turn}: the visible check passed; the loop ends and the box's own "
                    "check decides"
                )
            else:
                notes.append(
                    f"step {turn}: the visible check and the box's own checks on the tree "
                    "passed; the loop ends and the verdict's own checks decide"
                )
            break
    return StepsRun(
        proposal=last,
        attempts=tuple(applied),
        self_check=last_check,
        steps=tuple(steps),
        stop=stop,
        repeated=repeated,
        terminal=terminal,
    )
"""The project's own checks on the tree after a step, beside the check the task showed."""
"""What the project's checks said before the first paid call: the step is not blamed for it."""

PYTEST_FAILURES = "=== FAILURES ==="
"""Where pytest puts the assertion text: above the summary the old tail kept."""

BOX_CHECK_LINES = 25
"""How many lines of one failing check's output travel to the next step: the end, where it says
why, not the whole transcript."""
BOX_CHECK_CHARS = 1800
"""The cap on one check's tail, so three failing checks stay a prompt and not a report."""


def _box_check(
    box: boxes.Box,
    directory: Path,
    when: datetime,
    trajan_root: Path,
    trajan_python: Path,
    *,
    paths: tuple[str, ...] | None,
    label: str,
) -> dict[str, object]:
    """The project's own checks on the tree as the gate has just left it.

    The box already promises to run the project's checks after an answer. Between steps it
    must do the same, or the model is blind between calls and the only thing it can see is the
    single check the task names — which is how a change that satisfies the sentence and breaks
    the suite reaches the verdict. This runs the same policy the verdict runs, on the tree as it
    is now, and keeps the failing checks' own words for the next request.

    The checks are not the verdict: they decide nothing here. They are the eyes the next step
    writes with, and the last word still belongs to the run behind the gates.
    """
    out = directory / "box-check" / label
    try:
        result = contour.run_verify(
            box.project,
            root=trajan_root,
            python=trajan_python,
            out=out,
            paths=paths,
            box_root=box.root,
        )
    except boxes.HarnessError as error:
        return {"status": "unavailable", "reason": str(error)[:300]}
    checks = contour.read_checks(result.report)
    selected = [item for item in checks if item.selected]
    failed = [item for item in selected if not item.passed]
    if failed:
        status = "failed"
    elif result.status == "pass":
        status = "passed"
    else:
        status = "not settled"
    return {
        "status": status,
        "verdict": result.status,
        "checks": [
            {
                "id": item.check_id,
                "status": item.status,
                "tail": _tail_of(_whole_output(item)),
            }
            for item in selected
        ],
        "failed": [item.check_id for item in failed],
        "seconds": result.seconds,
        "report": _relative(result.report, box.root),
    }


def _whole_output(item: contour.Check) -> str:
    """The check's own output: the whole file when the run kept it, its tail otherwise."""
    if item.stdout is None:
        return item.tail
    try:
        return item.stdout.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return item.tail


def _tail_of(text: str) -> str:
    """The part of a check's output that says what broke, capped for one prompt.

    For pytest the end of the output is the coverage table and the list of names: the old tail
    named the failing test but not its assertion. When the failures section is there, the tail
    starts at it, so the next step reads the words that failed and not only the count.
    """
    body = text.rstrip("\n")
    if not body:
        return ""
    start = body.find(PYTEST_FAILURES)
    if start >= 0:
        lines = body[start:].splitlines()[: BOX_CHECK_LINES * 3]
        tail = "\n".join(lines)
        return tail[:BOX_CHECK_CHARS]
    lines = body.splitlines()[-BOX_CHECK_LINES:]
    tail = "\n".join(lines)
    if len(tail) > BOX_CHECK_CHARS:
        tail = tail[-BOX_CHECK_CHARS:]
    return tail


def _box_check_line(turn: int, box_check: dict[str, object]) -> str:
    """One line for the record: what the box's checks said, not how they felt."""
    status = box_check.get("status")
    if status == "passed":
        checks = box_check.get("checks")
        count = len(checks) if isinstance(checks, list) else 0
        return f"step {turn}: the box's own checks on the tree passed ({count} check(s))"
    if status == "failed":
        failed = box_check.get("failed")
        names = ", ".join(str(item) for item in failed) if isinstance(failed, list) else "?"
        return (
            f"step {turn}: the box's own checks on the tree failed at {names}: "
            "the next step is told"
        )
    reason = str(box_check.get("reason") or box_check.get("verdict") or "no report")
    return f"step {turn}: the box's own checks could not settle ({reason})"


def _baseline(
    box: boxes.Box,
    directory: Path,
    when: datetime,
    trajan_root: Path,
    trajan_python: Path,
) -> dict[str, object]:
    """The project's checks before the first paid call of a steps run.

    A red tree before the task is not the step's doing, and a step cannot be asked to fix what it
    did not break: the box refuses to pay for an answer on a tree it cannot read as green. The
    result is kept beside the attempts so the record says what the tree was before the work.
    """
    base = _box_check(
        box, directory, when, trajan_root, trajan_python, paths=None, label="base"
    )
    (directory / BOX_CHECK_BASE_FILE).write_text(
        json.dumps(base, indent=2) + "\n", encoding="utf-8"
    )
    return base


def _refused_before_start(
    box_root: Path,
    stamp: datetime,
    task: Task,
    directory: Path,
    detail: str,
    *,
    rail: rails.Check | None = None,
) -> Dispatch:
    """A task turned away before any contour ran: one event, one note, nothing paid for."""
    _event(box_root, stamp, "task.refused", task, detail)
    return Dispatch(
        task=task,
        state="refused",
        stages=(),
        directory=directory,
        notes=[detail],
        exit_code=1,
        rails=rail,
    )


def dispatch(
    box: boxes.Box,
    task: Task,
    *,
    routes: dict[str, tuple[str, ...]],
    trajan_root: Path,
    trajan_python: Path,
    tool: str | None = None,
    when: datetime | None = None,
    executor_config: executor.ExecutorConfig | None = None,
    resumed_from: Path | None = None,
    review: contour.Reviewer | None = None,
    commit_requested: bool = True,
    no_repeat: str | None = None,
    driven: bool = False,
    previous: dict[str, object] | None = None,
    notes_prefix: tuple[str, ...] = (),
    continuing: bool = False,
) -> Dispatch:
    """Run the task through its contours, write the record and the outbox summary.

    ``resumed_from`` is set when this is a continuation of an earlier run from the same frozen
    snapshot: the route is then run again from the start, because a retry is a new run of the
    same task, not a second half of the old one.

    ``review`` is the reader for the change, when the run asked for one. Without it the
    verification is checks-only and the record says the change was not read — the honest
    answer, not an assumed one.

    ``no_repeat`` is the digest of the change the previous attempt tried: a retry that proposes
    exactly it again is recorded and not applied, because paying twice for the same answer is
    how a retry turns into a loop.

    ``continuing`` is a steps run that stopped before a verdict and is now allowed to go on: the
    tree already holds the steps it paid for, so the reproduction is not read as "no defect"
    when it passes, and the loop picks up from the records instead of starting over.
    """
    began = time.monotonic()
    stamp = (when or datetime.now(UTC)).replace(microsecond=0)
    directory = box.root / "tabularium" / task.id
    directory.mkdir(parents=True, exist_ok=True)
    parked = _parked(box.root, task.id)
    if parked is not None:
        reason = str(parked.get("why") or "no reason recorded")
        return _refused_before_start(
            box.root,
            stamp,
            task,
            directory,
            f"the task is parked ({reason}): it does not run. `pantheon amend` writes a "
            "successor that names it; parking is not a pause button",
        )
    readiness = intake(task)
    if not readiness.ready:
        return _refused_before_start(
            box.root,
            stamp,
            task,
            directory,
            "the task is not handed on: "
            + "; ".join(readiness.refusals)
            + ". The contract is read before the work — `pantheon intake` shows the same five "
            "points — so nothing was asked and nothing was paid for",
        )
    blocked = refusal(task, routes, driven=driven)
    if blocked is not None:
        return _refused_before_start(box.root, stamp, task, directory, blocked)
    gap = spec.check(box, task)
    if gap is not None:
        return _refused_before_start(box.root, stamp, task, directory, gap)
    rail = rails.check(box, milestone=task.milestone, outside=task.outside_plan)
    if rail.refusal is not None:
        return _refused_before_start(box.root, stamp, task, directory, rail.refusal, rail=rail)
    stages, extended = _with_write_gate(route(task, routes), task)
    notes: list[str] = list(notes_prefix)
    if resumed_from is not None:
        if continuing:
            notes.append(
                f"continued after {_relative(resumed_from, box.root)}: the steps already applied "
                "are kept, and the loop goes on from the records instead of starting over"
            )
        else:
            notes.append(
                f"continued after {_relative(resumed_from, box.root)}: the change was asked for "
                "again, from the frozen task, because the recorded attempt was not accepted"
            )
    task = _snapshot(box, task, stamp)
    if extended:
        notes.append(
            "the route for this kind does not include the write gate, but the task declares "
            "a change: the gate is not optional, so it was added"
        )
    arch: aurelius.Result | None = None
    attempt: caesar.Attempt | None = None
    verify: contour.VerifyResult | None = None
    reader: contour.Reviewer | None = None
    skipped = ""
    change: Path | None = task.change
    contract_path = _write_contract(box.root, task)
    _event(
        box.root,
        stamp,
        "task.resumed" if resumed_from is not None else "task.dispatched",
        task,
        "retry" if resumed_from is not None else " -> ".join(stages),
    )

    compared = _compare_with_archive(box, task, notes)
    if compared is not None and compared.escalated:
        escalated = contradiction.reason(compared)
        assert escalated is not None
        _event(box.root, stamp, "contract.contradiction", task, escalated)
        return _finish(
            box,
            task,
            Dispatch(
                task=task,
                state="refused",
                stages=stages,
                directory=directory,
                notes=notes,
                exit_code=1,
                resumed_from=resumed_from,
                compared=compared,
            ),
            stamp,
            began,
            rail=rail,
        )

    if "arch" in stages:
        arch = _check_architecture(box, tool)
        notes.extend(arch.notes)
        if arch.status == "broken":
            notes.append("the architecture is broken: the change does not start")
            return _finish(
                box,
                task,
                Dispatch(
                    task=task,
                    state="returned",
                    stages=stages,
                    arch=arch,
                    directory=directory,
                    notes=notes,
                    exit_code=1,
                    resumed_from=resumed_from,
                ),
                stamp,
                began,
                rail=rail,
            )

    explained: ChainStep | None = None
    chain = task.chain or ()
    if not chain and task.contract is not None and task.repro:
        # The readers are optional by design: a contract that names the symptom, the visible
        # check and the boundaries, plus a hidden check to judge the result, is the evidence a
        # reader would otherwise supply. Skipping them is a decision, so it is written down.
        notes.append(
            "readers: none declared — the contract and the hidden check stand in for explorator "
            "and censor (their steps are optional when the task carries both)"
        )
    if chain and "run" not in stages:
        notes.append(
            f"the task declares a chain ({', '.join(chain)}), but its route has no repair: a "
            "chain stands around the run, so there is nothing for its steps to surround"
        )
        return _finish(
            box,
            task,
            Dispatch(
                task=task,
                state="refused",
                stages=stages,
                arch=arch,
                directory=directory,
                notes=notes,
                exit_code=1,
                resumed_from=resumed_from,
            ),
            stamp,
            began,
            rail=rail,
        )
    if "run" in stages and "explorator" in chain:
        if not _reader_allowed(box, task, "explorator", notes):
            # The route promised a reading the budget did not pay for. A step the route
            # declares is not optional: without its report the run has not answered the
            # question it was asked, so it returns instead of closing on the repair alone.
            notes.append(_NO_CLOSE)
            return _finish(
                box,
                task,
                Dispatch(
                    task=task,
                    state="returned",
                    stages=stages,
                    arch=arch,
                    directory=directory,
                    notes=notes,
                    exit_code=1,
                    resumed_from=resumed_from,
                ),
                stamp,
                began,
                rail=rail,
            )
        chain_guard = _guard(box, task, _chain_config(executor_config, box), directory)
        if chain_guard.stop is not None:
            notes.append(chain_guard.stop)
            return _finish(
                box,
                task,
                Dispatch(
                    task=task,
                    state="stopped",
                    stages=stages,
                    arch=arch,
                    directory=directory,
                    notes=notes,
                    exit_code=2,
                    resumed_from=resumed_from,
                    stop_reason=chain_guard.stop,
                ),
                stamp,
                began,
                rail=rail,
            )
        try:
            answer = roles.ask(box, "explorator", task.id, _chain_brief(box, task, "explorator"))
        except boxes.HarnessError as error:
            notes.append(f"the declared Explorator step left no report: {error}")
            notes.append(_NO_CLOSE)
            return _finish(
                box,
                task,
                Dispatch(
                    task=task,
                    state="returned",
                    stages=stages,
                    arch=arch,
                    directory=directory,
                    notes=notes,
                    exit_code=1,
                    resumed_from=resumed_from,
                ),
                stamp,
                began,
                rail=rail,
            )
        explained = _chain_step(answer)
        notes.append(f"chain: {_chain_line(explained)}")
        notes.extend(_preparation_overrun(box, task, "Explorator"))

    proposal: executor.Proposal | None = None
    pack: context_pack.Pack | None = None
    own_check: dict[str, object] | None = None
    shape: executor.Shape | None = None
    shape_record: dict[str, object] | None = None
    engine_name = "one-shot"
    execution = executor.ExecutionRoute(
        None, "one-shot", "the task carries its own patch: no executor route was taken"
    )
    changed_paths: tuple[str, ...] | None = None
    steps: tuple[dict[str, object], ...] = ()
    applied: tuple[caesar.Attempt, ...] = ()
    loop_stop: str | None = None
    repeated: str | None = None
    if "run" in stages:
        patch = task.change
        if patch is None:
            config = executor_config or executor.read_config(box.root / executor.PROFILE_FILE)
            if config.command is None:
                notes.append(
                    "the task declares no change and the box declares no executor: nothing "
                    "was written, and the write gate had nothing to gate"
                )
            else:
                shape, shape_reason = executor.shape_for(config, task.shape)
                if task.shape is not None and shape is None:
                    notes.append(shape_reason)
                    return _finish(
                        box,
                        task,
                        Dispatch(
                            task=task,
                            state="refused",
                            stages=stages,
                            arch=arch,
                            directory=directory,
                            notes=notes,
                            exit_code=1,
                            resumed_from=resumed_from,
                        ),
                        stamp,
                        began,
                        rail=rail,
                    )
                shape_record = (
                    None
                    if shape is None
                    else {
                        "name": shape.name,
                        "max_changed_lines": shape.max_changed_lines,
                        "max_files": shape.max_files,
                    }
                )
                notes.append(f"shape: {shape_reason}")
                execution = executor.route_for(config, task)
                notes.append(f"level: {execution.reason}")
                if execution.refusal is not None:
                    notes.append(execution.refusal)
                    return _finish(
                        box,
                        task,
                        Dispatch(
                            task=task,
                            state="refused",
                            stages=stages,
                            arch=arch,
                            directory=directory,
                            notes=notes,
                            exit_code=1,
                            resumed_from=resumed_from,
                            engine=execution.engine,
                            level=execution.level,
                            route_reason=execution.reason,
                        ),
                        stamp,
                        began,
                        rail=rail,
                    )
                engine_name, engine_reason = execution.engine, execution.reason
                notes.append(f"engine: {engine_reason}")
                if engine_name == "steps" and executor.step_ceiling(task, config) is None:
                    notes.append(
                        "the box routes this kind through steps, and no call ceiling is declared "
                        "(max_steps in the task or the profile): a loop without a cap is not "
                        "allowed, so nothing was asked"
                    )
                    return _finish(
                        box,
                        task,
                        Dispatch(
                            task=task,
                            state="refused",
                            stages=stages,
                            arch=arch,
                            directory=directory,
                            notes=notes,
                            exit_code=1,
                            resumed_from=resumed_from,
                            engine=engine_name,
                            level=execution.level,
                            route_reason=execution.reason,
                        ),
                        stamp,
                        began,
                        rail=rail,
                    )
                if engine_name == "steps" and not continuing:
                    base = _baseline(box, directory, stamp, trajan_root, trajan_python)
                    base_status = base.get("status")
                    if base_status == "passed":
                        base_checks = base.get("checks")
                        count = len(base_checks) if isinstance(base_checks, list) else 0
                        notes.append(
                            "baseline: the project's checks passed before the task "
                            f"({count} check(s)) — redness after a step belongs to that step"
                        )
                    elif base_status == "failed":
                        base_failed = base.get("failed")
                        names = (
                            ", ".join(str(item) for item in base_failed)
                            if isinstance(base_failed, list)
                            else "?"
                        )
                        reason = (
                            f"the tree was red before the task at {names}: a step would be "
                            "blamed for redness it did not cause, so nothing was paid for an "
                            "answer"
                        )
                        notes.append(reason)
                        return _finish(
                            box,
                            task,
                            Dispatch(
                                task=task,
                                state="stopped",
                                stages=stages,
                                arch=arch,
                                directory=directory,
                                notes=notes,
                                exit_code=2,
                                resumed_from=resumed_from,
                                stop_reason=reason,
                                engine=engine_name,
                                level=execution.level,
                                route_reason=execution.reason,
                            ),
                            stamp,
                            began,
                            rail=rail,
                        )
                    else:
                        detail = str(base.get("reason") or base.get("verdict") or "no report")
                        notes.append(
                            "baseline: the project's checks could not be read before the task "
                            f"({detail[:200]}): the run goes on without it"
                        )
                if task.repro:
                    code, tail = contour.run_repro(
                        box.project,
                        task.repro,
                        root=trajan_root,
                        python=trajan_python,
                        environment=box.project,
                    )
                    if code == 0:
                        if continuing:
                            notes.append(
                                "the reproduction passes before this call: the tree already "
                                "holds the steps the task paid for, so it is not a task without "
                                "a defect"
                            )
                        else:
                            notes.append(
                                "the reproduction already passes before any change: the task does "
                                "not describe a live defect, so nothing was written"
                            )
                            return _finish(
                                box,
                                task,
                                Dispatch(
                                    task=task,
                                    state="returned",
                                    stages=stages,
                                    arch=arch,
                                    directory=directory,
                                    notes=notes,
                                    exit_code=1,
                                    resumed_from=resumed_from,
                                ),
                                stamp,
                                began,
                                rail=rail,
                            )
                    else:
                        notes.append(
                            f"the reproduction failed before the change as it should: {tail}"
                        )
                pack = context_pack.build(
                    box, task.id, task.paths, when=stamp, named=task.records
                )
                context_pack.write(pack)
                notes.append(f"context: {context_pack.line(pack)}")
                run_context = _with_exploration(context_pack.payload(pack), explained)
                if engine_name == "steps":
                    run = _run_steps(
                        box,
                        task,
                        config,
                        shape=shape,
                        context=run_context,
                        engine_reason=engine_reason,
                        contract_path=contract_path,
                        trajan_root=trajan_root,
                        trajan_python=trajan_python,
                        directory=directory,
                        when=stamp,
                        previous=previous,
                        notes=notes,
                    )
                    proposal = run.proposal
                    steps = run.steps
                    loop_stop = run.stop
                    repeated = run.repeated
                    applied = _applied_attempts(directory)
                    if run.proposal is not None and run.proposal.status == "unapproved-write":
                        return _finish(
                            box,
                            task,
                            Dispatch(
                                task=task,
                                state="returned",
                                stages=stages,
                                arch=arch,
                                directory=directory,
                                notes=notes,
                                exit_code=1,
                                proposal=run.proposal,
                                resumed_from=resumed_from,
                                context=pack,
                                engine=engine_name,
                                level=execution.level,
                                route_reason=execution.reason,
                                steps=steps,
                            ),
                            stamp,
                            began,
                            rail=rail,
                        )
                    if not applied:
                        if loop_stop is not None:
                            return _finish(
                                box,
                                task,
                                Dispatch(
                                    task=task,
                                    state="stopped",
                                    stages=stages,
                                    arch=arch,
                                    directory=directory,
                                    notes=notes,
                                    exit_code=2,
                                    proposal=run.proposal,
                                    resumed_from=resumed_from,
                                    context=pack,
                                    stop_reason=loop_stop,
                                    engine=engine_name,
                                    level=execution.level,
                                    route_reason=execution.reason,
                                    steps=steps,
                                    shape=shape_record,
                                ),
                                stamp,
                                began,
                                rail=rail,
                            )
                        return _finish(
                            box,
                            task,
                            Dispatch(
                                task=task,
                                state="returned",
                                stages=stages,
                                arch=arch,
                                directory=directory,
                                notes=notes,
                                exit_code=1,
                                proposal=run.proposal,
                                resumed_from=resumed_from,
                                context=pack,
                                engine=engine_name,
                                level=execution.level,
                                route_reason=execution.reason,
                                steps=steps,
                                shape=shape_record,
                            ),
                            stamp,
                            began,
                            rail=rail,
                        )
                    attempt = applied[-1]
                    own_check = run.self_check
                    change = _accumulated_change(directory, applied) or (
                        attempt.directory / "change.diff"
                    )
                else:
                    guard = _guard(box, task, config, directory)
                    if guard.stop is not None:
                        notes.append(guard.stop)
                        return _finish(
                            box,
                            task,
                            Dispatch(
                                task=task,
                                state="stopped",
                                stages=stages,
                                arch=arch,
                                directory=directory,
                                notes=notes,
                                exit_code=2,
                                resumed_from=resumed_from,
                                stop_reason=guard.stop,
                                engine=engine_name,
                                level=execution.level,
                                route_reason=execution.reason,
                            ),
                            stamp,
                            began,
                            rail=rail,
                        )
                    proposal = executor.propose(
                        config,
                        task,
                        box,
                        when=stamp,
                        context=run_context,
                        previous=previous,
                        budget_cents=guard.cents,
                        engine=engine_name,
                        engine_choice=engine_reason,
                    )
                    notes.extend(proposal.notes)
                    _event(box.root, stamp, "task.executed", task, proposal.line, proposal.data())
                    if proposal.truncated and not proposal.usable:
                        notes.append(
                            "the room the task's money bought was spent to the last token: a "
                            "larger room is a budget decision (raise max_cents), not a retry the "
                            "box can pay for out of the same budget"
                        )
                    if not proposal.usable:
                        notes.append(
                            f"the executor did not produce a usable change: {proposal.reason}"
                        )
                        return _finish(
                            box,
                            task,
                            Dispatch(
                                task=task,
                                state="returned",
                                stages=stages,
                                arch=arch,
                                directory=directory,
                                notes=notes,
                                exit_code=1,
                                proposal=proposal,
                                resumed_from=resumed_from,
                                context=pack,
                                shape=shape_record,
                                engine=engine_name,
                                level=execution.level,
                                route_reason=execution.reason,
                            ),
                            stamp,
                            began,
                            rail=rail,
                        )
                    if shape is not None and proposal.patch is not None:
                        problem = _shape_problem(shape, proposal.patch)
                        if problem is not None:
                            notes.append(problem)
                            return _finish(
                                box,
                                task,
                                Dispatch(
                                    task=task,
                                    state="returned",
                                    stages=stages,
                                    arch=arch,
                                    directory=directory,
                                    notes=notes,
                                    exit_code=1,
                                    proposal=proposal,
                                    resumed_from=resumed_from,
                                    context=pack,
                                    shape=shape_record,
                                    engine=engine_name,
                                    level=execution.level,
                                    route_reason=execution.reason,
                                ),
                                stamp,
                                began,
                                rail=rail,
                            )
                    if no_repeat is not None and proposal.patch is not None:
                        digest = _proposal_digest(box.project, proposal.patch)
                        if digest == no_repeat:
                            notes.append(
                                "the executor proposed the change that was already tried: it was "
                                "not applied, because the same answer cannot become a different "
                                "verdict"
                            )
                            return _finish(
                                box,
                                task,
                                Dispatch(
                                    task=task,
                                    state="returned",
                                    stages=stages,
                                    arch=arch,
                                    directory=directory,
                                    notes=notes,
                                    exit_code=1,
                                    proposal=proposal,
                                    resumed_from=resumed_from,
                                    context=pack,
                                    repeated=digest,
                                    shape=shape_record,
                                    engine=engine_name,
                                    level=execution.level,
                                    route_reason=execution.reason,
                                ),
                                stamp,
                                began,
                                rail=rail,
                            )
                    patch = proposal.patch
        if patch is not None and not applied:
            findings = honesty.audit(patch, visible=_visible_texts(box.project, task.self_check))
            shortcut = honesty.refusal(findings)
            if shortcut is not None:
                notes.append(f"the honesty gate refused the change: {shortcut}")
                _event(
                    box.root,
                    stamp,
                    "task.honesty",
                    task,
                    shortcut,
                    {"findings": [item.as_dict() for item in findings]},
                )
                return _finish(
                    box,
                    task,
                    Dispatch(
                        task=task,
                        state="returned",
                        stages=stages,
                        arch=arch,
                        directory=directory,
                        notes=notes,
                        exit_code=1,
                        proposal=proposal,
                        resumed_from=resumed_from,
                        context=pack,
                        engine=engine_name,
                        level=execution.level,
                        route_reason=execution.reason,
                    ),
                    stamp,
                    began,
                    rail=rail,
                )
            contract = caesar.read_contract(contract_path)
            attempt = caesar.run_attempt(box.root, box.project, contract, patch, when=stamp)
            if not attempt.applied:
                detail = (
                    "; ".join(f"{item.code}: {item.detail}" for item in attempt.violations)
                    or attempt.reason
                )
                notes.append(f"the write gate refused the change: {detail}")
                return _finish(
                    box,
                    task,
                    Dispatch(
                        task=task,
                        state="returned",
                        stages=stages,
                        attempt=attempt,
                        arch=arch,
                        directory=directory,
                        notes=notes,
                        exit_code=1,
                        proposal=proposal,
                        resumed_from=resumed_from,
                        context=pack,
                        engine=engine_name,
                        level=execution.level,
                        route_reason=execution.reason,
                    ),
                    stamp,
                    began,
                    rail=rail,
                )
            # The change the gate applied is the change a reader must read: a task that
            # carried its patch and a task whose executor proposed one are the same fact here.
            change = attempt.directory / "change.diff"
            if task.self_check:
                own_check = _visible_check(box, task, trajan_root, trajan_python)
                (attempt.directory / SELF_CHECK_FILE).write_text(
                    json.dumps(own_check, indent=2) + "\n", encoding="utf-8"
                )
                notes.append(
                    f"the check the task shows the model: {own_check['status']} "
                    f"({own_check['tail']})"
                )
        if applied:
            changed_paths = tuple(sorted({name for item in applied for name in item.paths})) or None
        else:
            changed_paths = attempt.paths if attempt is not None else None

    if "run" in stages and "censor" in chain:
        if not _reader_allowed(box, task, "censor", notes):
            # Same rule as the Explorator: a declared Censor that never read the change
            # leaves the run unanswered, and the record must say so instead of closing.
            notes.append(_NO_CLOSE)
            return _finish(
                box,
                task,
                Dispatch(
                    task=task,
                    state="returned",
                    stages=stages,
                    arch=arch,
                    attempt=attempt,
                    directory=directory,
                    notes=notes,
                    exit_code=1,
                    proposal=proposal,
                    resumed_from=resumed_from,
                    engine=engine_name,
                    level=execution.level,
                    route_reason=execution.reason,
                    steps=steps,
                ),
                stamp,
                began,
                rail=rail,
            )
        notes.extend(_preparation_overrun(box, task, "Censor"))
        outcome = _censure(box, task, change, explained, directory, executor_config, notes)
        if outcome.stop is not None:
            notes.append(outcome.stop)
            return _finish(
                box,
                task,
                Dispatch(
                    task=task,
                    state="stopped",
                    stages=stages,
                    arch=arch,
                    attempt=attempt,
                    directory=directory,
                    notes=notes,
                    exit_code=2,
                    proposal=proposal,
                    resumed_from=resumed_from,
                    stop_reason=outcome.stop,
                    engine=engine_name,
                    level=execution.level,
                    route_reason=execution.reason,
                    steps=steps,
                ),
                stamp,
                began,
                rail=rail,
            )
        if outcome.refusal is not None:
            notes.append(_NO_CLOSE)
            return _finish(
                box,
                task,
                Dispatch(
                    task=task,
                    state="returned",
                    stages=stages,
                    arch=arch,
                    attempt=attempt,
                    directory=directory,
                    notes=notes,
                    exit_code=1,
                    proposal=proposal,
                    resumed_from=resumed_from,
                    engine=engine_name,
                    level=execution.level,
                    route_reason=execution.reason,
                    steps=steps,
                ),
                stamp,
                began,
                rail=rail,
            )

    sensitivity_report: sensitivity.Report | None = None
    if "run" in stages and ((attempt is not None and attempt.applied) or applied):
        sensitivity_report = _rehearse(box, task, change, trajan_root, trajan_python, notes)

    if "verify" in stages:
        reader, skipped = _reader_for(review, change, notes)
        if review is not None and reader is None and not skipped:
            notes.append(
                "--review asked for a reader, but this task produced no change to read: the "
                "checks ran alone"
            )
        verify = _verify(
            box,
            directory,
            stamp,
            trajan_root,
            trajan_python,
            reader,
            change,
            paths=_verification_paths(box, changed_paths, notes),
            repro=task.repro,
        )
        notes.extend(verify.reasons)
    else:
        notes.append("verification was not routed for this task: nothing was checked")

    state = _state(verify, arch)
    if (
        own_check is not None
        and own_check["status"] == "passed"
        and verify is not None
        and verify.status == "hold"
    ):
        notes.append(
            "the change satisfied the check the task shows the model, and failed the box's own: "
            "the answer was fitted to what it could see, not changed where the verdict looks"
        )
    made = _commit_after_verdict(
        box,
        attempt,
        verify,
        state,
        contract_path,
        commit_requested,
        stamp,
        attempts=applied or None,
    )
    if made is not None:
        notes.append(_commit_note(made))
    return _finish(
        box,
        task,
        Dispatch(
            task=task,
            state=state,
            stages=stages,
            attempt=attempt,
            verify=verify,
            arch=arch,
            commit=made,
            directory=directory,
            notes=notes,
            exit_code=0 if state == "closed" else 1,
            proposal=proposal,
            resumed_from=resumed_from,
            review_cap=None if reader is None else reader.max_cents,
            review_skipped=skipped or None,
            context=pack,
            self_check=own_check,
            shape=shape_record,
            engine=engine_name,
            level=execution.level,
            route_reason=execution.reason,
            steps=steps,
            stop_reason=loop_stop,
            repeated=repeated,
            compared=compared,
            sensitivity=sensitivity_report,
        ),
        stamp,
        began,
        rail=rail,
    )


def _rehearse(
    box: boxes.Box,
    task: Task,
    change: Path | None,
    trajan_root: Path,
    trajan_python: Path,
    notes: list[str],
) -> sensitivity.Report | None:
    """Does the task's own check notice the change? Recorded, never turned into a verdict.

    Deterministic and free, and still the smaller run: three pieces and ninety seconds, because
    the dispatch has already spent its money on the change and the checks. A check that cannot be
    run twice (too slow, already red) is named as not measured — the verdict does not move.
    """
    if not task.repro:
        notes.append(
            "sensitivity: the task declares no check of its own, so nothing was reversed: the "
            "project's checks say nothing about whether this task's criterion could fail"
        )
        return None
    if change is None or not change.is_file():
        notes.append("sensitivity: no applied change on disk, so nothing was reversed")
        return None
    try:
        report = sensitivity.check(
            box.project,
            task=task.id,
            patch=change,
            repro=task.repro,
            root=trajan_root,
            python=trajan_python,
            limit=SENSITIVITY_PIECES,
            seconds=SENSITIVITY_SECONDS,
            total_seconds=SENSITIVITY_TOTAL_SECONDS,
        )
    except boxes.HarnessError as error:
        notes.append(f"sensitivity: not measured — {error}")
        return None
    for item in report.blind:
        notes.append(
            f"sensitivity: the check does not notice {item.piece.where} ({item.piece.kind}): it "
            "can be green whatever that piece says"
        )
    if report.stopped:
        notes.append(f"sensitivity: {report.stopped}")
    return report


def _snapshot(box: boxes.Box, task: Task, when: datetime) -> Task:
    """Freeze the task beside its artifacts, so a dispatch can be continued later.

    The change file is copied too: the record must not depend on a file outside the box, and
    editing the original task afterwards must not rewrite what already ran.
    """
    directory = box.root / "tabularium" / task.id
    directory.mkdir(parents=True, exist_ok=True)
    change: Path | None = None
    if task.change is not None:
        try:
            data = task.change.read_bytes()
        except OSError as error:
            raise boxes.HarnessError(f"cannot read the patch {task.change}: {error}") from error
        change = directory / "change.diff"
        change.write_bytes(data)
    header = [
        "# Frozen by `pantheon dispatch`: the task these artifacts belong to.",
        "# `pantheon resume` reads this file, not the original: editing the task must not",
        "# rewrite what already ran.",
    ]
    (directory / SNAPSHOT_FILE).write_text(
        "\n".join(header) + "\n" + task_text(task, change=change), encoding="utf-8"
    )
    return replace(task, path=directory / SNAPSHOT_FILE, change=change)
"""A task set aside with a reason: it stays readable, and no dispatch may run it."""
"""The successor's difference from its parent, written once when ``amend`` made it."""
"""On the parent: every successor made from it, so ``status`` can name the replacement."""


def resume(
    box: boxes.Box,
    task_id: str,
    *,
    routes: dict[str, tuple[str, ...]],
    trajan_root: Path,
    trajan_python: Path,
    tool: str | None = None,
    when: datetime | None = None,
    executor_config: executor.ExecutorConfig | None = None,
    budget: dict[str, int] | None = None,
    retry: bool = False,
    review: contour.Reviewer | None = None,
    commit_requested: bool = True,
    notes_prefix: tuple[str, ...] = (),
) -> Dispatch:
    """Continue a dispatch that stopped before its verdict, from the artifacts it left.

    Three ways to stop are covered, and the record says which one it was:

    * the executor never answered (killed, timed out, crashed): nothing usable was recorded,
      so continuing means asking again with ``retry``, with a new budget if the limits were
      the reason;
    * the gate applied the change and the run died before verification: the change is in the
      tree, so the tree is what gets checked, not produced again;
    * the call cost more than the budget allowed, and the change was recorded but not applied:
      a raised ``--max-cents`` lets the tree take an already-paid change without paying twice.

    What a continuation never does: ask the model again for a change already on disk, verify a
    tree the applied change is no longer in, or close a task whose verification already ran.
    """
    began = time.monotonic()
    stamp = (when or datetime.now(UTC)).replace(microsecond=0)
    directory = box.root / "tabularium" / task_id
    snapshot = directory / SNAPSHOT_FILE
    if not snapshot.is_file():
        raise boxes.HarnessError(
            f"{task_id}: no {SNAPSHOT_FILE} in {directory}: there is nothing to continue from. "
            "`pantheon dispatch` freezes the task when it runs it; a dispatch from before that "
            "file existed cannot be continued — run the task again."
        )
    task = read_task(snapshot)
    parked = _parked(box.root, task.id)
    if parked is not None:
        reason = str(parked.get("why") or "no reason recorded")
        detail = (
            f"the task is parked ({reason}): it does not continue. `pantheon amend` writes a "
            "successor that names it; parking is not a pause button"
        )
        _event(box.root, stamp, "task.refused", task, detail)
        return Dispatch(
            task=task,
            state="refused",
            stages=(),
            directory=directory,
            notes=[detail],
            exit_code=1,
        )
    rail = rails.check(box, milestone=task.milestone, outside=task.outside_plan)
    if rail.refusal is not None:
        _event(box.root, stamp, "task.refused", task, rail.refusal)
        return Dispatch(
            task=task,
            state="refused",
            stages=(),
            directory=directory,
            notes=[rail.refusal],
            exit_code=1,
            rails=rail,
        )
    if budget:
        task = replace(task, budget={**task.budget, **budget})
    config = executor_config or executor.read_config(box.root / executor.PROFILE_FILE)
    notes: list[str] = []
    stages: tuple[str, ...] = ()
    patch: Path | None = None
    attempt: caesar.Attempt | None = None
    proposal: executor.Proposal | None = None
    source: Path | None = None

    record = _last_record(directory)
    if record is not None and not retry:
        record_path, record_data = record
        state = str(record_data.get("state"))
        if state == "closed":
            return Dispatch(
                task=task,
                state="closed",
                stages=_stages(record_data),
                directory=directory,
                notes=[
                    f"nothing to continue: the task is closed ({_relative(record_path, box.root)})"
                ],
                exit_code=0,
            )
        if record_data.get("verify") is not None:
            return Dispatch(
                task=task,
                state=state,
                stages=_stages(record_data),
                directory=directory,
                notes=[
                    f"nothing to continue: verification ran and the verdict is {state} "
                    f"({_relative(record_path, box.root)}); a re-run would repeat it"
                ],
                exit_code=0,
            )

    engine, _ = executor.engine_for(config, task.kind)
    if not retry and engine == "steps" and _steps_unfinished(directory, record):
        if config.command is None:
            raise boxes.HarnessError(
                f"{task_id}: the box declares no executor, so there is nothing to ask again"
            )
        return dispatch(
            box,
            task,
            routes=routes,
            trajan_root=trajan_root,
            trajan_python=trajan_python,
            tool=tool,
            when=stamp,
            executor_config=config,
            resumed_from=record[0] if record is not None else None,
            notes_prefix=(*notes_prefix, *notes),
            review=review,
            commit_requested=commit_requested,
            continuing=True,
        )

    if retry:
        if config.command is None:
            raise boxes.HarnessError(
                f"{task_id}: the box declares no executor, so there is nothing to ask again"
            )
        if record is not None:
            _revert_draft(box, record[1], notes)
        return dispatch(
            box,
            task,
            routes=routes,
            trajan_root=trajan_root,
            trajan_python=trajan_python,
            tool=tool,
            when=stamp,
            executor_config=config,
            resumed_from=record[0] if record is not None else None,
            previous=previous_failure(
                record[1], attempts=len(list(directory.glob("dispatch-*.json")))
            )
            if record is not None
            else None,
            notes_prefix=(*notes_prefix, *notes),
            review=review,
            commit_requested=commit_requested,
        )

    contract_path = _write_contract(box.root, task)
    _event(box.root, stamp, "task.resumed", task, "continue")

    last_attempt = _last_attempt(directory)
    if last_attempt is not None:
        attempt_path, attempt_data = last_attempt
        status = str(attempt_data.get("status"))
        if status == "applied":
            note = _check_tree_still_holds(box, attempt_path)
            if note is not None:
                notes.append(note)
            stages = ("verify",)
            source = attempt_path
            notes.append(
                f"continued from {_relative(attempt_path, box.root)}: the gate applied the "
                "change, and verification is the step that did not run"
            )
        elif status == "refused":
            raise boxes.HarnessError(
                f"{task_id}: the gate refused the recorded change "
                f"({attempt_data.get('reason') or 'no reason recorded'}); continuing means a "
                "new proposal: `pantheon resume ... --retry`"
            )
        else:
            raise boxes.HarnessError(
                f"{task_id}: the last attempt has status {status!r}, which cannot be continued"
            )
    else:
        found = _last_proposal(directory)
        if found is not None:
            proposal_path, proposal_data = found
            status = str(proposal_data.get("status"))
            candidate = proposal_path / "change.diff"
            if status in {"ok", "over-budget"} and candidate.is_file():
                if status == "over-budget":
                    _check_over_budget(task, proposal_data, config)
                patch = candidate
                source = proposal_path
                stages = ("run", "verify")
                notes.append(
                    f"continued from {_relative(proposal_path, box.root)}: the proposal was "
                    "recorded, and the gate is what it has not gone through"
                )
        if patch is None:
            raise boxes.HarnessError(
                f"{task_id}: the last dispatch left no usable change{_because(record)}; ask "
                "again with `pantheon resume ... --retry`"
            )

    if "run" in stages:
        assert patch is not None
        attempt = caesar.run_attempt(
            box.root, box.project, caesar.read_contract(contract_path), patch, when=stamp
        )
        if not attempt.applied:
            detail = (
                "; ".join(f"{item.code}: {item.detail}" for item in attempt.violations)
                or attempt.reason
            )
            notes.append(f"the write gate refused the change: {detail}")
            return _finish(
                box,
                task,
                Dispatch(
                    task=task,
                    state="returned",
                    stages=stages,
                    attempt=attempt,
                    directory=directory,
                    notes=notes,
                    exit_code=1,
                    proposal=proposal,
                    resumed_from=source,
                ),
                stamp,
                began,
                rail=rail,
            )

    reader, skipped = _reader_for(review, patch, notes)
    if review is not None and reader is None and not skipped:
        notes.append(
            "--review asked for a reader, but the recorded change is gone: the checks ran alone"
        )
    verify = _verify(
        box,
        directory,
        stamp,
        trajan_root,
        trajan_python,
        reader,
        patch,
        paths=_verification_paths(
            box, attempt.paths if attempt is not None else _attempt_paths(last_attempt), notes
        ),
    )
    notes.extend(verify.reasons)
    state = _state(verify, None)
    made = _commit_after_verdict(
        box,
        attempt,
        verify,
        state,
        contract_path,
        commit_requested,
        stamp,
        attempts=_applied_attempts(directory) or None,
    )
    if made is not None:
        notes.append(_commit_note(made))
    return _finish(
        box,
        task,
        Dispatch(
            task=task,
            state=state,
            stages=stages,
            attempt=attempt,
            verify=verify,
            commit=made,
            directory=directory,
            notes=notes,
            exit_code=0 if state == "closed" else 1,
            proposal=proposal,
            resumed_from=source,
            review_cap=None if reader is None else reader.max_cents,
            review_skipped=skipped or None,
        ),
        stamp,
        began,
        rail=rail,
    )


def dispatch_with_attempts(
    box: boxes.Box,
    task: Task,
    *,
    routes: dict[str, tuple[str, ...]],
    trajan_root: Path,
    trajan_python: Path,
    tool: str | None = None,
    when: datetime | None = None,
    executor_config: executor.ExecutorConfig | None = None,
    review: contour.Reviewer | None = None,
    commit_requested: bool = True,
    attempts: int = REPAIR_ATTEMPTS,
) -> Dispatch:
    """Ask for the change, and ask once more when the class says a repair can work.

    The first attempt is the ordinary dispatch; a second one is paid only when the checks
    disagreed in a way the change can address (``RETRYABLE_FAILURES``). A broken architecture or
    a refused task is not a bad answer — asking again would buy the same refusal.

    The same class twice in a row stops earlier than the ceiling: a repair that failed the same
    way is not learning, and the next paid call would be a guess (D47).

    The stop is written as a box event, not as a note: an attempt's record is written when it
    finishes, and a note added afterwards would make the record and the run disagree.
    """
    if attempts < 1:
        raise boxes.HarnessError(
            f"a task is asked at least once: attempts is {attempts}, and the box will not run a "
            "task zero times"
        )
    seen: list[str] = []
    config = executor_config or executor.read_config(box.root / executor.PROFILE_FILE)
    result = dispatch(
        box,
        task,
        routes=routes,
        trajan_root=trajan_root,
        trajan_python=trajan_python,
        tool=tool,
        when=when,
        executor_config=executor_config,
        review=review,
        commit_requested=commit_requested,
    )
    while True:
        reached = failure_class(result)
        if result.state != "returned" or reached not in RETRYABLE_FAILURES:
            return result
        assert reached is not None
        if result.engine != "one-shot":
            _retry_stopped(
                box,
                result,
                f"the {result.engine or 'declared'} engine has its own loop and its own fuses: a "
                "second attempt would start it over, so the box does not add one",
            )
            return result
        if not config.declared:
            _retry_stopped(
                box,
                result,
                "the box declares no executor: there is nothing to ask again, and the verdict "
                "stands as it is",
            )
            return result
        if len(seen) + 1 >= attempts:
            _retry_stopped(
                box,
                result,
                f"the attempts are spent ({attempts} of {attempts}) and the class is still "
                f"{reached}",
            )
            return result
        if seen and seen[-1] == reached:
            _retry_stopped(
                box,
                result,
                f"the same class twice ({reached}): a third attempt would repeat the second",
            )
            return result
        seen.append(reached)
        result = resume(
            box,
            result.task.id,
            routes=routes,
            trajan_root=trajan_root,
            trajan_python=trajan_python,
            tool=tool,
            executor_config=executor_config,
            retry=True,
            review=review,
            commit_requested=commit_requested,
            notes_prefix=(
                f"attempt {len(seen) + 1} of {attempts}: the previous one ended {reached}, "
                "and the box asks again",
            ),
        )


def _retry_stopped(box: boxes.Box, result: Dispatch, why: str) -> None:
    """The box decided not to pay for another call: the fact goes where stops are kept."""
    _event(box.root, datetime.now(UTC).replace(microsecond=0), "retry.stopped", result.task, why)


def _steps_unfinished(
    directory: Path, record: tuple[Path, dict[str, object]] | None
) -> bool:
    """Whether a steps run stopped with work left, so continuing means going on, not verifying.

    A recorded stop (state ``stopped``) is the box refusing to pay for another call: the tree
    has no applied step to judge, and continuing is only meaningful after the budget or the
    call ceiling was raised. Without a record the artifacts speak: a last step whose visible
    check failed, or one the gate refused, is a loop that had not finished; a passed check, a
    "done", or an answer the box would not gate means the next thing is the verdict. An
    unsettled proposal is deliberately not continued: its change is on disk, and applying it
    is cheaper than asking for it again.
    """
    if record is not None:
        return str(record[1].get("state")) == "stopped"
    history = _step_history(directory)
    if not history:
        return False
    last = history[-1]
    status = last.get("status")
    if status == "refused":
        return True
    if status != "applied":
        return False
    check = last.get("check")
    box_check = last.get("box_check")
    visible = not isinstance(check, dict) or check.get("status") == "passed"
    own = not isinstance(box_check, dict) or box_check.get("status") == "passed"
    return not (visible and own)


def _reader_for(
    review: contour.Reviewer | None, change: Path | None, notes: list[str]
) -> tuple[contour.Reviewer | None, str]:
    """The reader, or the reason this change is not read by the box's own declaration.

    The decision is made on the paths the change actually touches, read from the change file
    the gate wrote. A delegated choice ("read only src/**") is recorded with its reason: a
    saving that looked like a reading would be the quietest kind of gap.
    """
    if review is None or change is None or not review.when_paths:
        return review, ""
    try:
        touched = caesar.touched_paths(change.read_text(encoding="utf-8"))
    except OSError as error:
        notes.append(f"the change could not be read to decide what to read: {error}")
        return review, ""
    reason = review.declines(touched)
    if reason is None:
        return review, ""
    notes.append(f"the change was not read: {reason}")
    return None, reason


def _attempt_paths(found: tuple[Path, dict[str, object]] | None) -> tuple[str, ...] | None:
    """The paths a recorded attempt touched: what the plan of a later verify narrows by."""
    if found is None:
        return None
    raw = found[1].get("paths")
    if not isinstance(raw, list):
        return None
    return tuple(str(item) for item in raw)


def _verification_paths(
    box: boxes.Box, narrowed: tuple[str, ...] | None, notes: list[str]
) -> tuple[str, ...] | None:
    """The paths that narrow a plan; a debt at the limit is repaid with one full run.

    The debt is the box's, not the task's: a quick verdict is a decision taken earlier, and the
    run that repays it checks everything the policy declares instead of what the change touches.
    """
    if narrowed is None:
        return None
    owed = debt.tally(box)
    if not owed.due():
        return narrowed
    notes.append(
        f"the check debt reached {owed.count} narrowed verdicts: this run verified the full "
        "policy instead of the set its paths touch, and the debt is repaid"
    )
    return None


def _verify(
    box: boxes.Box,
    directory: Path,
    stamp: datetime,
    trajan_root: Path,
    trajan_python: Path,
    review: contour.Reviewer | None = None,
    change: Path | None = None,
    paths: tuple[str, ...] | None = None,
    repro: tuple[str, ...] = (),
) -> contour.VerifyResult:
    """Run the checks, and the reader too when both a reviewer and a change exist.

    A reviewer without a change would be a request trajan refuses ("a change needs a reader"),
    so the change is passed exactly when there is one and someone was asked to read it.

    ``repro`` is the task's own input, added to the policy as one more check: the defect the
    task names must go from failing to passing, or the green suite proved nothing about it.
    """
    out = contour.run_directory(directory, stamp)
    if review is None or change is None:
        review = None
        change = None
    policy = _policy_with_repro(box.project, repro, out) if repro else None
    return contour.run_verify(
        box.project,
        root=trajan_root,
        python=trajan_python,
        out=out,
        policy=policy,
        diff=change,
        paths=paths,
        reviewer=None if review is None else review.spec,
        reviewer_env=None if review is None else review.env,
        box_root=box.root,
    )


REPRO_CHECK = """\

[[checks]]
id = "repro"
name = "the reproduction the task names"
argv = [{argv}]
purpose = "the input the task names: it must fail before the change and pass after it"
timeout_s = 120
"""


def _policy_with_repro(project: Path, repro: tuple[str, ...], out: Path) -> Path:
    """The project's policy plus one check: the task's own reproduction, run as evidence.

    Written by appending a ``[[checks]]`` table, so the policy stays data and the box does not
    re-serialise a file it only reads. The check has no ``when_paths``: the input is the point,
    not the paths the change touches.
    """
    source = project / ".trajan" / "policy.toml"
    text = source.read_text(encoding="utf-8") if source.is_file() else ""
    out.mkdir(parents=True, exist_ok=True)
    argv = ", ".join(json.dumps(item) for item in repro)
    target = out / "policy-repro.toml"
    target.write_text(
        text.rstrip("\n") + "\n" + REPRO_CHECK.format(argv=argv), encoding="utf-8"
    )
    return target


def _commit_after_verdict(
    box: boxes.Box,
    attempt: caesar.Attempt | None,
    verify: contour.VerifyResult | None,
    state: str,
    contract_path: Path,
    requested: bool,
    when: datetime,
    attempts: tuple[caesar.Attempt, ...] | None = None,
) -> caesar.Commit | None:
    """Only a settled green verdict turns the change into a commit; nothing else does.

    A task that changed nothing has nothing to commit, and a verdict that did not pass leaves
    the change in the tree as a draft: the commit is what says "this is the project now", so
    it is made one verdict later than the write, never instead of it. ``--no-commit`` is
    recorded rather than obeyed silently, because "green but not in git" is a fact a person
    reads later and must be able to find.
    """
    if attempt is None or not attempt.applied:
        return None
    if not requested:
        return caesar.Commit(
            "skipped", reason="not committed: this run asked for the tree alone (--no-commit)"
        )
    if state != "closed" or verify is None:
        return None
    return caesar.commit_change(
        box.project,
        caesar.read_contract(contract_path),
        attempt,
        verdict=verify.status,
        report=_relative(verify.report, box.root),
        box_root=box.root,
        when=when,
        attempts=attempts,
    )


def _commit_note(commit: caesar.Commit) -> str:
    if commit.made:
        return f"the change is committed as {commit.sha[:12]}: {commit.subject}"
    if commit.status == "skipped":
        return f"no commit: {commit.reason}"
    return f"the commit failed: {commit.reason}"


def _proposal_digest(project: Path, patch: Path) -> str:
    """The proposed change in project coordinates, or an empty string if it cannot be read."""
    try:
        return caesar.patch_digest(project, patch.read_text(encoding="utf-8"))
    except OSError:
        return ""


def _check_tree_still_holds(box: boxes.Box, attempt_path: Path) -> str | None:
    """The tree the gate changed must still be the tree verification would judge.

    The applied change has to be in it: a green verdict about a tree that does not contain the
    change is the quietest pass there is. A moved HEAD is not a refusal by itself — the change
    is still there — but it is worth saying out loud.
    """
    patch = attempt_path / "change.diff"
    if not patch.is_file():
        raise boxes.HarnessError(
            f"the applied change is missing from {attempt_path}: there is nothing to verify"
        )
    base: object = None
    change_file = attempt_path / "change.json"
    if change_file.is_file():
        try:
            change = json.loads(change_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            change = {}
        if isinstance(change, dict):
            base = change.get("base")
    if not caesar.contains(box.project, patch):
        raise boxes.HarnessError(
            "the change the gate applied is no longer in the tree: a verification would pass a "
            "tree that does not hold it. Dispatch the task again."
        )
    current = caesar.head(box.project)
    if isinstance(base, str) and base and current is not None and base != current:
        return (
            f"the project moved from {base[:12]} to {current[:12]} since the gate; the change is "
            "still in the tree, so verification judges it on top of the new base"
        )
    return None


def _check_over_budget(
    task: Task, data: dict[str, object], config: executor.ExecutorConfig
) -> None:
    """A recorded change that broke the budget is applied only when the limit is raised."""
    usage = data.get("usage")
    spent = usage.get("cost_cents") if isinstance(usage, dict) else None
    _seconds, cents = executor.limits(config, task.budget)
    if cents is None or not isinstance(spent, (int, float)) or isinstance(spent, bool):
        return
    if float(spent) > cents:
        raise boxes.HarnessError(
            f"the recorded call cost {float(spent):.2f} cents, above the {cents:g} allowed, and "
            "nothing was applied. Raise the limit without paying twice with "
            f"`--max-cents {float(spent):g}`, or ask the model again with `--retry --max-cents N`."
        )


def _stages(data: dict[str, object]) -> tuple[str, ...]:
    raw = data.get("stages")
    if not isinstance(raw, list):
        return ()
    return tuple(str(item) for item in raw)


def _last_record(directory: Path) -> tuple[Path, dict[str, object]] | None:
    records = sorted(directory.glob("dispatch-*.json"))
    if not records:
        return None
    newest = records[-1]
    try:
        data = json.loads(newest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise boxes.HarnessError(
            f"the newest dispatch record {newest} does not parse: {error}"
        ) from error
    if not isinstance(data, dict):
        raise boxes.HarnessError(f"the newest dispatch record {newest} is not a JSON object")
    return newest, {str(key): value for key, value in data.items()}


CHECK_HINT_LINES = 4
"""A retry needs the sentence that failed, not the whole log it sat in."""
CHECK_HINT_CHARS = 400
_CHECK_HINT = re.compile(r"(?i)error|invalid|failed|failure|expected|assert|--> ")
"""Lines that name what went wrong; a check's whole output would bury the reason in noise."""


def check_tail(report: dict[str, object], item: dict[str, object]) -> str:
    """The failing check's own words, from the report the box already wrote.

    ``detail`` says only "exit 1, expected 0", which tells a retry that something is wrong but
    not what: it would answer the counter instead of the failure. The check's output is in the
    same report, so the retry is given the line that broke — never a summary invented here.
    """
    evidence = item.get("evidence")
    name = evidence[0] if isinstance(evidence, list) and evidence else None
    run = report.get("run")
    checks = run.get("checks") if isinstance(run, dict) else None
    if not isinstance(name, str) or not isinstance(checks, list):
        return ""
    for check in checks:
        if not isinstance(check, dict) or check.get("check_id") != name:
            continue
        tail = check.get("output_tail")
        if not isinstance(tail, str):
            return ""
        lines = [line.strip() for line in tail.splitlines() if line.strip()]
        picked = [line for line in lines if _CHECK_HINT.search(line)][:CHECK_HINT_LINES]
        text = " / ".join(picked or lines[:CHECK_HINT_LINES])
        return text if len(text) <= CHECK_HINT_CHARS else text[: CHECK_HINT_CHARS - 1] + "…"
    return ""


def _report_at(value: object) -> dict[str, object] | None:
    """A verify report by the path the record holds, or ``None``: a lost report is a gap."""
    if not isinstance(value, str) or not value:
        return None
    try:
        data = json.loads(Path(value).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def previous_failure(
    record: dict[str, object], *, attempts: int | None = None
) -> dict[str, object] | None:
    """Why the last dispatch was not accepted, as facts for the next attempt.

    A retry that repeats the same words without the verdict that refused them is blind: it can
    only change something at random. The lines come from the box's own record — the verdict,
    the failed checks with the line that broke, the findings — so the executor is told what
    needs answering, not what someone thinks of it. A campaign step and a single task retry
    answer to the same question, so they read the same record through this function.
    """
    checks: list[str] = []
    findings: list[str] = []
    verify = record.get("verify")
    report = _report_at(verify.get("report")) if isinstance(verify, dict) else None
    if report is not None:
        items = report.get("findings")
        if isinstance(items, list):
            for item in items:
                if not isinstance(item, dict) or item.get("status") == "false-positive":
                    continue
                title = str(item.get("title", ""))
                if item.get("kind") == "check-failure":
                    detail = check_tail(report, item) or str(item.get("detail", ""))
                    checks.append(f"{title} ({detail})" if detail else title)
                else:
                    location = item.get("location")
                    name = location.get("file") if isinstance(location, dict) else ""
                    findings.append(f"{name}: {title}" if name else title)
    own = record.get("self_check")
    if isinstance(own, dict):
        # The model sees one check and is judged by another: handing it the verdict's own words
        # would turn the second check into the first, and the answer could be fitted to it.
        checks = []
        status = str(own.get("status"))
        tail = str(own.get("tail") or "")
        if status == "failed":
            checks.append(f"the check the task shows you failed ({tail})")
        else:
            checks.append(
                "the check the task shows you passed, and the box's own check still failed: "
                "the behaviour is wrong somewhere the visible check does not look"
            )
    reason = ""
    executor_record = record.get("executor")
    if isinstance(executor_record, dict) and executor_record.get("status") == "failed":
        reason = str(executor_record.get("reason") or "")
    if not reason:
        recorded_notes = record.get("notes")
        if isinstance(recorded_notes, list) and recorded_notes:
            reason = str(recorded_notes[-1])
    verdict = "no verdict"
    if isinstance(verify, dict) and isinstance(verify.get("status"), str):
        verdict = str(verify["status"])
    elif record.get("state") == "closed":
        verdict = "closed"
    count = attempts if attempts is not None else record.get("attempts", "?")
    return {
        "verdict": verdict,
        "attempts": count,
        "reason": reason,
        "checks": checks,
        "findings": findings,
    }


def _revert_draft(box: boxes.Box, record: dict[str, object], notes: list[str]) -> None:
    """Undo the draft a failed run left in the tree before the retry starts.

    A retry must begin on the tree the box accepted, not on top of the change it refused: the
    executor reads the files from disk, so the draft would be read as if it were the project.
    A steps run has several drafts, and they are reverted last-first — the order they were
    applied in, so each patch meets the tree it was made against. The numbers are written to
    ``reverted.json``: a later commit or verification must not resurrect a draft that is gone.
    """
    attempt = record.get("attempt")
    if not isinstance(attempt, dict) or attempt.get("status") != "applied":
        return
    directory = attempt.get("directory")
    base = Path(directory).parent if isinstance(directory, str) and directory else None
    applied = _applied_attempts(base) if base is not None else ()
    if base is None or not applied:
        return
    reverted: list[int] = []
    for item in reversed(applied):
        patch = item.directory / "change.diff"
        if not patch.is_file():
            raise boxes.HarnessError(
                f"the draft of attempt {item.number} is gone ({patch}): a retry would judge a "
                "tree that still holds part of the old run"
            )
        if not caesar.contains(box.project, patch):
            raise boxes.HarnessError(
                f"the draft of attempt {item.number} ({patch}) is no longer in the tree: a "
                "retry would judge a tree that holds a mix of two runs"
            )
        done, detail = caesar.revert(box.project, patch)
        if not done:
            raise boxes.HarnessError(
                f"the draft of attempt {item.number} ({patch}) cannot be reverted: {detail}; a "
                "retry would judge a tree that holds two changes"
            )
        reverted.append(item.number)
    if reverted:
        turns = [
            int(child.name.removeprefix("proposal-"))
            for child in base.iterdir()
            if child.is_dir()
            and child.name.startswith("proposal-")
            and child.name.removeprefix("proposal-").isdigit()
        ]
        (base / "reverted.json").write_text(
            json.dumps({"attempts": reverted, "after_turn": max(turns, default=0)}, indent=2)
            + "\n",
            encoding="utf-8",
        )
    if len(reverted) == 1:
        patch = applied[-1].directory / "change.diff"
        notes.append(
            f"the draft of the last attempt was reverted before the retry: "
            f"{_relative(patch, box.root)}"
        )
    else:
        notes.append(
            f"the draft of the last run was reverted before the retry: {len(reverted)} applied "
            f"step(s), last first ({', '.join(str(item) for item in reverted)})"
        )


def _last_attempt(directory: Path) -> tuple[Path, dict[str, object]] | None:
    numbers = sorted(
        (child for child in directory.iterdir() if child.is_dir() and child.name.isdigit()),
        key=lambda child: int(child.name),
    )
    if not numbers:
        return None
    newest = numbers[-1]
    record = newest / "attempt.json"
    if not record.is_file():
        return None
    return newest, _read_json(record)


def _last_proposal(directory: Path) -> tuple[Path, dict[str, object]] | None:
    candidates = [
        child
        for child in directory.iterdir()
        if child.is_dir() and child.name.startswith("proposal-") and child.name[9:].isdigit()
    ]
    if not candidates:
        return None
    newest = max(candidates, key=lambda child: int(child.name[9:]))
    record = newest / "proposal.json"
    if not record.is_file():
        return None
    return newest, _read_json(record)


def _because(record: tuple[Path, dict[str, object]] | None) -> str:
    if record is None:
        return ""
    notes = record[1].get("notes")
    if not isinstance(notes, list) or not notes:
        return ""
    return "; the last record says: " + "; ".join(str(note) for note in notes[:3])


def _compare_with_archive(
    box: boxes.Box, task: Task, notes: list[str]
) -> contradiction.Comparison | None:
    """The new contract against the decisions kept on its paths, before anything is paid.

    Nothing to compare costs nothing: a task whose paths no closed change touched is not sent to
    a reader at all. When there is history and no validator is declared, the record says the
    contracts were not compared — a gap named, not a gap that looks like a pass.
    """
    if not task.paths:
        return None
    config = contradiction.read_config(box.root / contradiction.PROFILE_FILE)
    ask = None
    if config.declared and config.enabled:
        ask = contradiction.command_ask(
            config.command or contradiction.default_command(),
            box_root=box.root,
            model=config.model,
            seconds=config.seconds,
        )
    contract = {key: value for key, value in _contract_points(task)}
    compared = contradiction.compare(
        box.root,
        task.paths,
        lambda history: contradiction.prompt(
            task.goal or "", task.expected or "", contract, history
        ),
        ask=ask,
        cap_cents=config.max_cents,
    )
    if compared.history:
        notes.append(contradiction.note(compared))
    return compared
"""How the contract's four points are shown to a declared step: the owner's words, titled."""
"""Characters of a step's report the record keeps beside its bill: enough to see what it found."""
"""The heading the Explorator's report arrives under: evidence for the repair, not a task."""


def _write_contract(box_root: Path, task: Task) -> Path:
    """Augustus states the requirements; Caesar owns the file that gates the write."""
    lines = [
        "# Written by `pantheon dispatch` from the task: Caesar reads this, not the task.",
        f"schema_version = {SCHEMA_VERSION}",
        f'task = "{task.id}"',
    ]
    for key, value in (
        ("kind", task.kind),
        ("goal", task.goal),
        ("subject", task.subject),
        ("expected", task.expected),
    ):
        if value:
            lines.append(f"{key} = {_quote(value)}")
    lines.append("allowed_paths = [" + ", ".join(_quote(item) for item in task.paths) + "]")
    if task.forbidden:
        lines.append("forbidden = [" + ", ".join(_quote(item) for item in task.forbidden) + "]")
    if task.budget:
        lines += ["", "[budget]"] + [f"{key} = {value}" for key, value in task.budget.items()]
    path = box_root / "mandata" / f"{task.id}.contract.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _finish(
    box: boxes.Box,
    task: Task,
    result: Dispatch,
    when: datetime,
    began: float,
    rail: rails.Check | None = None,
) -> Dispatch:
    record = result.directory / f"dispatch-{when:%Y%m%dT%H%M%SZ}.json"
    outbox = box.root / "acta" / f"{when:%Y-%m-%d}-{task.id}.md"
    outbox.parent.mkdir(parents=True, exist_ok=True)
    notes = list(result.notes)
    if record.exists():
        # Two attempts can finish inside one second; the record is named by the second, so the
        # second attempt would overwrite the first and the box would keep one of the two. The
        # stamp moves to the next free second and the record says it moved: a name that hides
        # the collision is the quiet loss this box refuses.
        began_stamp = when
        while record.exists():
            when += timedelta(seconds=1)
            record = result.directory / f"dispatch-{when:%Y%m%dT%H%M%SZ}.json"
        moved = int((when - began_stamp).total_seconds())
        notes.append(
            f"the record stamp moved by {moved} s: another attempt finished in the second this "
            "run ended in, and both records must stay"
        )
    if outbox.exists():
        # The day's summary is one file per task, and a second attempt in the same day would
        # overwrite the first attempt's summary — the acta a person reads. The later one takes
        # the time in its name instead, so both remain and the name says which is which.
        outbox = box.root / "acta" / f"{when:%Y-%m-%d}-{task.id}-{when:%H%M%SZ}.md"
    finished = Dispatch(
        task=result.task,
        state=result.state,
        stages=result.stages,
        attempt=result.attempt,
        verify=result.verify,
        arch=result.arch,
        commit=result.commit,
        frame=frame.standing(box),
        rails=rail
        if rail is not None
        else rails.check(box, milestone=task.milestone, outside=task.outside_plan),
        outbox=outbox,
        directory=result.directory,
        notes=notes,
        exit_code=result.exit_code,
        proposal=result.proposal,
        resumed_from=result.resumed_from,
        review_cap=result.review_cap,
        review_skipped=result.review_skipped,
        context=result.context,
        repeated=result.repeated,
        stop_reason=result.stop_reason,
        self_check=result.self_check,
        compared=result.compared,
        sensitivity=result.sensitivity,
        shape=result.shape,
        engine=result.engine,
        level=result.level,
        route_reason=result.route_reason,
        steps=result.steps,
        chain=_kept_steps(roles.kept(box, task.id)),
        timings=_timings(result, began),
    )
    # The summary is written from the finished record, not from the one handed in: the frame is
    # read here, and a summary that omitted it would be the quietest gap of all.
    atomic.write_text(outbox, _summary(finished, when))
    payload = dispatch_json(finished)
    atomic.write_text(record, json.dumps(payload, indent=2) + "\n")
    _event(box.root, when, "task.finished", task, f"{result.state}")
    _event(box.root, when, "acta.written", task, str(outbox.relative_to(box.root)))
    _archive(box, payload, when)
    # The digest is written after the record, so the task that just ran is in it: a memory that
    # is one run behind would make every dispatch leave a stale index behind it.
    records.write(box)
    return finished


def _archive(box: boxes.Box, payload: dict[str, object], when: datetime) -> None:
    """Project a closed change into the box's archive, and say so either way.

    The verdict is already written; a failure here cannot change it, and swallowing the failure
    would hide a change whose reason was never kept. So the loss is an event with the reason.
    """
    try:
        folder = archivum.write(box.root, payload, when)
    except (OSError, ValueError) as error:
        _event(
            box.root,
            when,
            "archive.failed",
            _payload_task(box, payload),
            f"the change was closed but not archived: {error}",
        )
        return
    if folder is None:
        return
    _event(
        box.root,
        when,
        "archive.written",
        _payload_task(box, payload),
        str(folder.relative_to(box.root)),
    )


def _payload_task(box: boxes.Box, payload: dict[str, object]) -> Task:
    """A task stand-in for an event about the record: the id is all the event needs."""
    name = str(payload.get("task") or "?")
    return Task(
        path=box.root / "tabularium" / name / SNAPSHOT_FILE,
        id=name,
        goal=None,
        kind=None,
        paths=(),
        expected=None,
        change=None,
        forbidden=(),
        budget={},
    )


def accept(
    box: boxes.Box,
    address: str,
    *,
    decision: str = archivum.ACCEPTED,
    by: str = "owner",
    note: str = "",
    when: datetime | None = None,
) -> archivum.Decision:
    """The owner's mark on a closed change: the third acceptance mark, written as a record.

    The first two marks are the box's: the check passed (code) and the reason is confirmed (the
    validator's counterexample, when there is a reader). This one cannot be computed — it says
    the requirement is the one the owner wanted, and a person says it. The mark names the diff
    it is about, so an address reused for another change cannot inherit it.
    """
    entry = archivum.find(box.root, address)
    if entry is None:
        raise boxes.HarnessError(
            f"no archived change at {address}: the archive keeps closed changes, and an attempt "
            "that never closed has nothing to accept"
        )
    stamp = (when or datetime.now(UTC)).replace(microsecond=0)
    before = len(archivum.decisions(box.root, address))
    made = archivum.record(
        box.root, address, entry, decision=decision, by=by, note=note, when=stamp
    )
    if len(archivum.decisions(box.root, address)) == before:
        return made
    event(
        box.root,
        stamp,
        "task.accepted" if made.decision == archivum.ACCEPTED else "task.rejected",
        task=entry.task,
        detail=(
            f"the owner {made.decision} the change at {address}"
            + (f": {made.note}" if made.note else "")
        ),
        actor=made.by,
        links=(f"archivum/{address}/acceptance.json",),
        data={"address": address, "decision": made.decision, "diff_hash": made.diff_hash},
    )
    return made
