"""What a dispatch tells: the summary, the record as JSON, the explanation before a call, the
intake of a contract, and the bills behind the cost line. It reads results; it decides nothing.
"""

from __future__ import annotations

import json
import shlex
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from . import (
    aurelius,
    caesar,
    contour,
    contradiction,
    executor,
    frame,
    rails,
    runner_user,
    sensitivity,
    spec,
)
from . import box as boxes
from . import context as context_pack
from .budget import (
    _guard,
    _steps,
)
from .chain import (
    _chain_line,
    _chain_route_line,
    _chain_unknowns,
)
from .mandate import (
    FAILURE_ARCHITECTURE,
    FAILURE_INCOMPLETE,
    FAILURE_NARROWED,
    SNAPSHOT_FILE,
    Bill,
    Contract,
    Dispatch,
    Task,
    read_task,
    refusal,
    route,
)
from .parking import (
    _amendment,
    _amendments,
    _parked,
    change_line,
)


def _context_line(pack: context_pack.Pack | None) -> str:
    if pack is None:
        return "not built — no model was asked"
    return context_pack.line(pack)


def _frame_line(standing: frame.Standing | None) -> str:
    return "not read" if standing is None else standing.line()


def _rails_line(check: rails.Check | None) -> str:
    return "not recorded" if check is None else check.line()


def _commit_line(commit: caesar.Commit | None) -> str:
    if commit is None:
        return "not made"
    if commit.made:
        return f"{commit.sha[:12]}  {commit.subject}"
    return f"not made — {commit.reason}"


@dataclass(frozen=True, slots=True)
class TaskSummary:
    """The projection of one task: what its newest dispatch said, and when."""

    id: str
    state: str
    at: str
    verify: str | None
    record: Path
    unknowns: tuple[str, ...] = ()
    seconds: float | None = None
    """The dispatch's total wall time, when its record measured one."""

    parent: str | None = None
    """The task this one amends, when it is a successor."""
    why: str | None = None
    """Why it differs, as the amendment recorded."""
    replaced_by: str | None = None
    """The newest successor made from this task, when one was made."""
    parked: str | None = None
    """Why this task was set aside, when it was."""


def _when_value(value: str) -> float:
    """A record's time as a number, whichever of the two stamps the box wrote."""
    text = value.strip()
    if not text:
        return -1.0
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    except ValueError:
        pass
    try:
        return datetime.strptime(text, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC).timestamp()
    except ValueError:
        return -1.0


def recent_tasks(box_root: Path, limit: int = 10) -> tuple[TaskSummary, ...]:
    """The newest dispatch record per task, oldest first: what ``status`` may say.

    A task that was amended but not run yet is still a task the owner made: it is shown as
    "not run" with its parent, because a successor that silently waited would make the status
    look like the amendment never happened.
    """
    base = box_root / "tabularium"
    if not base.is_dir():
        return ()
    found: list[TaskSummary] = []
    for task_dir in sorted(base.iterdir()):
        if not task_dir.is_dir():
            continue
        records = sorted(task_dir.glob("dispatch-*.json"))
        amendment = _amendment(task_dir)
        parked = _parked(box_root, task_dir.name)
        snapshot = task_dir / SNAPSHOT_FILE
        parent: str | None = None
        why: str | None = None
        if amendment is not None:
            parent = str(amendment.get("parent")) if amendment.get("parent") else None
            why = str(amendment.get("why")) if amendment.get("why") else None
        elif snapshot.is_file():
            try:
                frozen = read_task(snapshot)
            except boxes.HarnessError:
                frozen = None
            if frozen is not None:
                parent, why = frozen.parent, frozen.why
        if records:
            try:
                data = json.loads(records[-1].read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            verify = data.get("verify")
            unknowns = data.get("unknowns")
            timings = data.get("timings")
            seconds = timings.get("total") if isinstance(timings, dict) else None
            state = str(data.get("state", "unknown"))
            at = str(data.get("at", "")) or records[-1].stem.removeprefix("dispatch-")
            record = records[-1]
            known = tuple(str(item) for item in unknowns) if isinstance(unknowns, list) else ()
            measured = float(seconds) if isinstance(seconds, (int, float)) else None
        else:
            if amendment is None and parked is None and not snapshot.is_file():
                continue
            verify = None
            known = ()
            measured = None
            state = "not run"
            at = str((amendment or {}).get("at") or (parked or {}).get("at") or "")
            record = snapshot
        if parked is not None:
            state = "parked"
        chain = _amendments(box_root, task_dir.name)
        children = chain.get("children") if isinstance(chain, dict) else None
        replaced_by = None
        if isinstance(children, list) and children:
            last = children[-1]
            if isinstance(last, dict) and last.get("id"):
                replaced_by = str(last["id"])
        found.append(
            TaskSummary(
                id=str(task_dir.name),
                state=state,
                at=at,
                verify=str(verify.get("status")) if isinstance(verify, dict) else None,
                record=record,
                unknowns=known,
                seconds=measured,
                parent=parent,
                why=why,
                replaced_by=replaced_by,
                parked=str(parked.get("why") or "") if parked is not None else None,
            )
        )
    found.sort(key=lambda summary: (_when_value(summary.at), summary.id))
    return tuple(found[-limit:])


def render_dispatch(result: Dispatch) -> list[str]:
    """The dispatch as a person reads it."""
    lines = [
        f"task       {result.task.id}  ({result.task.path})",
        f"kind       {result.task.kind or 'not declared'}",
        f"role       {result.task.role}",
        f"scope      {', '.join(result.task.paths) or 'nothing declared'}",
    ]
    if result.task.parent is not None:
        lines.append(f"parent     {result.task.parent} — {result.task.why or 'no reason recorded'}")
    lines += [
        f"stages     {' -> '.join(result.stages) or 'none'}",
        f"engine     {_engine_line(result)}",
        f"level      {result.level if result.level is not None else 'legacy'} — "
        f"{result.route_reason or 'no execution policy'}",
        f"frame      {_frame_line(result.frame)}",
        f"rails      {_rails_line(result.rails)}",
        f"contracts  {_contracts_line(result.compared)}",
        f"arch       {_arch_line(result.arch)}",
        f"chain      {_chain_route_line(result)}",
        f"executor   {_executor_line(result.proposal)}",
        f"reading    {_reading_line(result.proposal)}",
        f"context    {_context_line(result.context)}",
        f"attempt    {_attempt_line(result.attempt)}",
        f"verify     {_verify_line(result.verify, result.review_skipped)}",
        f"own check  {_own_check_line(result.self_check, result.task.self_check)}",
        f"sensitivity {_sensitivity_line(result.sensitivity)}",
        f"shape      {_shape_line(result.shape)}",
        f"commit     {_commit_line(result.commit)}",
        f"time       {_time_line(result)}",
        f"state      {result.state}",
    ]
    failed = failure_class(result)
    if failed is not None:
        lines.append(f"class      {failed}")
    if result.resumed_from is not None:
        lines.append(f"resumed    from {result.resumed_from}")
    if result.stop_reason is not None:
        lines.append(f"stopped    {result.stop_reason}")
    for note in result.notes:
        lines.append(f"note       {note}")
    if result.outbox is not None:
        lines.append(f"outbox     {result.outbox}")
    return lines


def _contracts_line(compared: contradiction.Comparison | None) -> str:
    """The contract against the archive as one line: the citation, the gap, or the absence."""
    if compared is None:
        return "not compared — the task declares no paths to look up"
    if compared.citation is not None:
        return (
            f"contradiction at {compared.citation.address}: «{compared.citation.old}» against "
            f"«{compared.citation.new}»"
        )
    if compared.error:
        return f"nothing usable — {compared.error}"
    if compared.skipped:
        return f"not compared — {compared.skipped}"
    addresses = ", ".join(item.address for item in compared.history)
    money = "" if compared.cost_cents is None else f", {compared.cost_cents:g} cents"
    return f"no contradiction — compared with {addresses}{money}"


def _sensitivity_line(report: sensitivity.Report | None) -> str:
    """One line beside the verdict: what the reversal saw, and no promise beyond it."""
    if report is None:
        return "not run — no check of the task's own, or it could not be measured"
    tested = len(report.noticed) + len(report.blind)
    if not tested:
        return f"nothing to reverse ({len(report.skipped)} piece(s) named as not tested)"
    return (
        f"{tested} piece(s) tested, {len(report.noticed)} noticed, "
        f"{len(report.blind)} blind, {len(report.skipped)} skipped, {report.seconds:.2f} s"
    )


def dispatch_json(result: Dispatch) -> dict[str, object]:
    """The same answer for a machine."""
    return {
        "task": result.task.id,
        "kind": result.task.kind,
        "spec": result.task.spec,
        "role": result.task.role,
        "paths": list(result.task.paths),
        "parent": result.task.parent,
        "contract": _contract_json(result.task.contract),
        "why": result.task.why,
        "stages": list(result.stages),
        "engine": result.engine,
        "level": result.level,
        "route": result.route_reason,
        "steps": list(result.steps),
        "chain": [
            {
                "role": step.role,
                "step": step.step,
                "report": step.report,
                "tokens": dict(step.tokens),
                "cost_cents": step.cost_cents,
                "seconds": step.seconds,
                "saved": str(step.saved),
            }
            for step in result.chain
        ],
        "arch": None
        if result.arch is None
        else {"status": result.arch.status, "kept": result.arch.kept, "broken": result.arch.broken},
        "attempt": None if result.attempt is None else caesar.attempt_json(result.attempt),
        "budget": dict(result.task.budget),
        "spent": _spent_json(result),
        "executor": None if result.proposal is None else executor.proposal_json(result.proposal),
        "context": None if result.context is None else result.context.json(),
        "reading": None if result.proposal is None else result.proposal.reading,
        "repeated": result.repeated,
        "stop_reason": result.stop_reason,
        "failure_class": failure_class(result),
        "contract_comparison": None
        if result.compared is None
        else contradiction.payload(result.compared),
        "self_check": result.self_check,
        "sensitivity": None
        if result.sensitivity is None
        else sensitivity.payload(result.sensitivity),
        "shape": result.shape,
        "verify": None
        if result.verify is None
        else {
            "status": result.verify.status,
            "report": str(result.verify.report),
            "reviewed": result.verify.reviewed,
            "review": None
            if result.verify.review is None
            else {
                "model": result.verify.review.model,
                "status": result.verify.review.status,
                "proposed": result.verify.review.proposed,
                "confirmed": result.verify.review.confirmed,
                "prompt_tokens": result.verify.review.prompt_tokens,
                "completion_tokens": result.verify.review.completion_tokens,
                "calls": result.verify.review.calls,
                "cost_cents": result.verify.review.cost_cents,
                "cached": result.verify.review.cached,
                "error": result.verify.review.error,
            },
            "exit_code": result.verify.exit_code,
        },
        "commit": None if result.commit is None else caesar.commit_json(result.commit),
        "frame": None if result.frame is None else result.frame.json(),
        "rails": None if result.rails is None else result.rails.json(),
        "state": result.state,
        "resumed_from": None if result.resumed_from is None else str(result.resumed_from),
        "review_cap": result.review_cap,
        "review_skipped": result.review_skipped,
        "runner": _runner_line(),
        "unknowns": _unknowns(result),
        "timings": dict(result.timings),
        "notes": list(result.notes),
        "acta": None if result.outbox is None else str(result.outbox),
        "exit_code": result.exit_code,
    }


@dataclass(frozen=True, slots=True)
class Explanation:
    """What a dispatch would decide, before it pays for a call.

    Every field is read through the same function the dispatch uses: the route and its write
    gate, the engine and model tables, the limits, the guard and the room. The test that keeps
    this honest is "the explanation equals the record" on one task, because a resolver that
    grows its own copy of a rule is how the two answers start to differ.
    """

    task: Task
    stages: tuple[str, ...]
    write_gate_added: bool
    frame: frame.Standing
    rails: rails.Check
    engine: str
    engine_reason: str
    model: str | None
    model_reason: str | None
    seconds: int
    cents: float | None
    calls: int | None
    room: int | None
    room_note: str
    policy: str | None
    checks: tuple[str, ...]
    repro: tuple[str, ...]
    self_check: tuple[str, ...]
    reader: bool
    refusal: str | None
    parked: str | None
    gaps: tuple[str, ...]
    level: int | None = None
    route_reason: str = ""


def explain(
    box: boxes.Box,
    task: Task,
    *,
    routes: dict[str, tuple[str, ...]],
    config: executor.ExecutorConfig,
    review: contour.Reviewer | None = None,
) -> Explanation:
    """Resolve the task's envelope, route, limits, checks and gaps without writing anything.

    Reading is the whole point: the box is not frozen, the contract is not written, no event is
    made. A task that would be refused says so here, with the same words the dispatch uses.
    """
    directory = box.root / "tabularium" / task.id
    rail = rails.check(box, milestone=task.milestone, outside=task.outside_plan)
    parked_record = _parked(box.root, task.id)
    parked = (
        str(parked_record.get("why") or "no reason recorded")
        if parked_record is not None
        else None
    )
    execution = executor.route_for(config, task)
    blocked = refusal(task, routes)
    if blocked is None and execution.refusal is not None:
        blocked = execution.refusal
    if blocked is None:
        blocked = spec.check(box, task)
    if blocked is None and rail.refusal is not None:
        blocked = rail.refusal
    if parked is not None:
        blocked = f"the task is parked ({parked}): it does not run; amend writes a successor"
    base, extended = _with_write_gate(route(task, routes), task)
    engine, engine_reason = execution.engine, execution.reason
    config = executor.for_task(config, task)
    model, model_reason = executor.model_for(config, task.kind)
    seconds, cents = executor.limits(config, task.budget)
    calls = _steps(task, config)
    guard = _guard(box, task, config, directory)
    if guard.stop is not None:
        room, room_note = None, guard.stop
    else:
        room, room_note = executor.room_for(
            config,
            guard.cents,
            model,
            steps=engine == "steps",
            directory=directory,
        )
    project = boxes.read_project(box.project)
    gaps: list[str] = []
    for gap in (
        frame.standing(box).gap(),
        rail.gap(),
    ):
        if gap is not None:
            gaps.append(gap)
    if "verify" not in base:
        gaps.append("no verification stage: nothing will be checked")
    if review is None:
        gaps.append(
            "no reader is declared: the verdict will be about the checks, not about what the "
            "change does"
        )
    if not task.repro:
        gaps.append(
            "no reproduction: 'done' will rest on the suite, which proves only what it covers"
        )
    if not task.self_check:
        gaps.append("no visible check: the model will not see what its change did")
    if execution.level is None:
        gaps.append(
            "no execution policy: one-shot may run a task above level 1; declare [execution] "
            "to enforce the one-shot/steps/agent boundary"
        )
    declared_cents = task.budget.get("max_cents")
    if declared_cents is None:
        gaps.append("no money budget: the call's cost is not bounded before it is made")
    elif config.max_cents is not None and float(declared_cents) > float(config.max_cents):
        gaps.append(
            f"the task asks {declared_cents:g} cents and the box allows {config.max_cents:g}: "
            "the box's ceiling is what binds"
        )
    if calls is None:
        gaps.append("no call ceiling: only money, no progress or an answer can stop the loop")
    if config.command is None and task.change is None:
        gaps.append("no executor and no change: the run would have nothing to apply")
    return Explanation(
        task=task,
        stages=base,
        write_gate_added=extended,
        frame=frame.standing(box),
        rails=rail,
        engine=engine,
        engine_reason=engine_reason,
        model=model.model if model is not None else None,
        model_reason=model_reason,
        seconds=seconds,
        cents=cents,
        calls=calls,
        room=room,
        room_note=room_note,
        policy=project.policy_name,
        checks=project.checks,
        repro=task.repro,
        self_check=task.self_check,
        reader=review is not None,
        refusal=blocked,
        parked=parked,
        gaps=tuple(gaps),
        level=execution.level,
        route_reason=execution.reason,
    )


def _command_words(command: tuple[str, ...]) -> str:
    """One readable line for a command: the full argv stays in the JSON and the record."""
    if not command:
        return "not declared"
    parts: list[str] = []
    for part in command:
        flat = " ".join(part.split())
        if len(flat) > 72:
            flat = flat[:69] + "..."
        parts.append(shlex.quote(flat))
    return " ".join(parts)


@dataclass(frozen=True, slots=True)
class Intake:
    """Whether a task may be handed on: the contract filled, nothing left to ask."""

    task: Task
    refusals: tuple[str, ...] = ()
    gaps: tuple[str, ...] = ()

    @property
    def ready(self) -> bool:
        return not self.refusals


def intake(task: Task) -> Intake:
    """Check the task's contract before any work: five points, no open questions.

    ``dispatch`` asks the same question before it runs anything and refuses a task that is not
    ready: the contract is the first gate, not a formality, and a task whose criterion is missing
    must not spend a call. This reading answers whether the task is ready to be *handed on* — the
    owner's words are complete, and nothing is left for the owner to answer — and writes nothing.
    """
    refusals: list[str] = []
    gaps: list[str] = []
    contract = task.contract
    if contract is None:
        refusals.append(
            "no contract: the task is not handed on before the criterion is in the owner's words"
        )
    else:
        omitted = [
            name
            for name in ("symptom", "visible", "boundaries")
            if getattr(contract, name) is None
        ]
        if omitted:
            refusals.append(
                "the contract does not name " + ", ".join(omitted) + ": the criterion is incomplete"
            )
        if contract.missing is not None:
            refusals.append(
                "the report leaves facts unknown (" + contract.missing + "): escalate to the owner"
            )
    if task.expected is None:
        refusals.append("no expected behaviour: what will be seen after the fix is not stated")
    if not task.paths:
        gaps.append("no scope: dispatch will refuse a task with no declared paths")
    if not task.repro:
        gaps.append(
            "no reproduction: 'done' will rest on the suite, which proves only what it covers"
        )
    return Intake(task=task, refusals=tuple(refusals), gaps=tuple(gaps))


def render_intake(result: Intake) -> list[str]:
    """The intake answer as a person reads it."""
    lines = [
        f"task       {result.task.id}  ({result.task.path})",
        f"contract   {_contract_words(result.task.contract)}",
        f"expected   {result.task.expected or 'not declared'}",
        f"verdict    {'ready' if result.ready else 'refused'}",
    ]
    if result.refusals:
        lines.append("refusals")
        lines.extend(f"- {item}" for item in result.refusals)
    lines.append("gaps")
    if result.gaps:
        lines.extend(f"- {item}" for item in result.gaps)
    else:
        lines.append("- none")
    return lines


def intake_payload(result: Intake) -> dict[str, object]:
    """The same answer for a machine."""
    return {
        "task": result.task.id,
        "ready": result.ready,
        "refusals": list(result.refusals),
        "gaps": list(result.gaps),
        "contract": _contract_json(result.task.contract),
        "expected": result.task.expected,
    }


def _contract_words(contract: Contract | None) -> str:
    """The contract as one line: each point named, the absent ones left out, absence named."""
    if contract is None:
        return "not declared — the criterion is not in the owner's words"
    parts = [
        f"{key}: {value}"
        for key, value in (
            ("symptom", contract.symptom),
            ("visible", contract.visible),
            ("boundaries", contract.boundaries),
            ("missing", contract.missing),
        )
        if value is not None
    ]
    return "; ".join(parts)


def _contract_json(contract: Contract | None) -> dict[str, str] | None:
    if contract is None:
        return None
    return {
        key: value
        for key, value in (
            ("symptom", contract.symptom),
            ("visible", contract.visible),
            ("boundaries", contract.boundaries),
            ("missing", contract.missing),
        )
        if value is not None
    }


def render_explanation(result: Explanation) -> list[str]:
    """The explanation as a person reads it, with the record's own field names."""
    lines = [
        f"task       {result.task.id}  ({result.task.path})",
        f"kind       {result.task.kind or 'not declared'}",
        f"goal       {result.task.goal or 'not declared'}",
        f"contract   {_contract_words(result.task.contract)}",
    ]
    if result.task.parent is not None:
        lines.append(
            f"parent     {result.task.parent} — {result.task.why or 'no reason recorded'}"
        )
    limits = f"{result.seconds} s, "
    limits += "no cent ceiling" if result.cents is None else f"{result.cents:g} cents"
    limits += f", {result.calls} call(s)" if result.calls is not None else ", no call ceiling"
    room = "none" if result.room is None else f"{result.room} tokens"
    lines += [
        f"frame      {result.frame.line()}",
        f"rails      {result.rails.line()}",
        f"route      {' -> '.join(result.stages) or 'none'}"
        + (" (write gate added)" if result.write_gate_added else ""),
        f"engine     {result.engine} — {result.engine_reason}",
        f"level      {result.level if result.level is not None else 'legacy'} — "
        f"{result.route_reason or 'no execution policy'}",
        f"model      {result.model or 'not declared'}"
        + (f" — {result.model_reason}" if result.model_reason else ""),
        f"limits     {limits}",
        f"room       {room} — {result.room_note}",
        f"checks     {result.policy or 'no policy'}: "
        f"{', '.join(result.checks) or 'none'} (narrowed by the changed paths)",
        f"repro      {_command_words(result.repro)} (decides the verdict)",
        f"self check {_command_words(result.self_check)} "
        "(shown to the model, does not decide)",
        f"reader     {'declared' if result.reader else 'none declared'}",
    ]
    if result.refusal is not None:
        lines.append(f"refused    {result.refusal}")
    lines.append("gaps")
    lines.extend(f"- {gap}" for gap in result.gaps) if result.gaps else lines.append("- none")
    return lines


def explanation_json(result: Explanation) -> dict[str, object]:
    """The same facts for a machine."""
    return {
        "task": result.task.id,
        "kind": result.task.kind,
        "goal": result.task.goal,
        "parent": result.task.parent,
        "why": result.task.why,
        "stages": list(result.stages),
        "write_gate_added": result.write_gate_added,
        "frame": result.frame.json(),
        "rails": result.rails.json(),
        "engine": result.engine,
        "engine_reason": result.engine_reason,
        "level": result.level,
        "route": result.route_reason,
        "model": result.model,
        "model_reason": result.model_reason,
        "limits": {
            "seconds": result.seconds,
            "cents": result.cents,
            "calls": result.calls,
            "room": result.room,
            "room_note": result.room_note,
        },
        "checks": {
            "policy": result.policy,
            "ids": list(result.checks),
            "repro": list(result.repro),
            "self_check": list(result.self_check),
        },
        "reader": result.reader,
        "refusal": result.refusal,
        "parked": result.parked,
        "gaps": list(result.gaps),
    }


def _with_write_gate(stages: tuple[str, ...], task: Task) -> tuple[tuple[str, ...], bool]:
    """A declared change always passes the write gate, whatever the routing table says.

    The table decides which contours a kind needs; it cannot decide that a write needs no
    gate. Without this, a docs task carrying a patch would skip the gate and verify a tree the
    change never touched — a green answer about the wrong question.
    """
    if task.change is None or "run" in stages:
        return stages, False
    ordered = tuple(stage for stage in ("arch", "run", "verify") if stage in {*stages, "run"})
    return ordered, True


def _state(verify: contour.VerifyResult | None, arch: aurelius.Result | None) -> str:
    """Augustus's projection of the contours' answers — never a verdict of its own."""
    if verify is None:
        return "unverified"
    if not verify.passed:
        return "returned"
    if arch is not None and arch.status == "broken":
        return "returned"
    return "closed"


def failure_class(result: Dispatch) -> str | None:
    """Which checks disagreed, as one deterministic fact — the retry policy rests on it.

    The class is read from what the record already says: the verdict, the visible check, the
    architecture. No model is asked, so the same run always gets the same class. ``None`` is a
    run that has no failed verdict — closed, refused, stopped before its checks.
    """
    if result.state != "returned":
        return None
    if result.arch is not None and result.arch.status == "broken":
        return FAILURE_ARCHITECTURE
    if result.verify is None or result.verify.passed:
        return None
    own = result.self_check or {}
    if str(own.get("status")) == "pass":
        return FAILURE_NARROWED
    return FAILURE_INCOMPLETE


def _timings(result: Dispatch, began: float) -> dict[str, float]:
    """Where the wall time went, measured around each stage and leaving the rest named.

    The executor, the gate, the checks and the commit report their own seconds; ``other`` is
    the box's work around them (contract, context, records), computed from the difference. A
    stage that did not run is absent, not zero: "not asked" and "asked and took no time" are
    different facts, and only one of them belongs in a budget conversation.
    """
    total = round(time.monotonic() - began, 2)
    timings: dict[str, float] = {}
    proposal = result.proposal
    if result.steps:
        # A steps run's timings are sums: the last call's seconds would name one step as if it
        # were the work, and the acta would understate what the loop cost in wall time.
        calls = sum(_seconds(step.get("seconds")) for step in result.steps)
        gates = sum(_seconds(step.get("gate_seconds")) for step in result.steps)
        if calls:
            timings["executor"] = round(calls, 2)
        if gates:
            timings["gate"] = round(gates, 2)
    elif proposal is not None and proposal.usage is not None and proposal.usage.seconds:
        timings["executor"] = round(proposal.usage.seconds, 2)
    if not result.steps and result.attempt is not None and result.attempt.seconds:
        timings["gate"] = round(result.attempt.seconds, 2)
    if result.verify is not None:
        timings["verify"] = round(result.verify.seconds, 2)
    if result.commit is not None and result.commit.seconds:
        timings["commit"] = round(result.commit.seconds, 2)
    timings["total"] = total
    known = sum(value for key, value in timings.items() if key != "total")
    timings["other"] = round(max(0.0, total - known), 2)
    return timings


def _seconds(value: object) -> float:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


def _time_line(result: Dispatch) -> str:
    """The timing as one line for a person: the total first, the parts after it."""
    if not result.timings:
        return "not measured"
    total = result.timings.get("total", 0.0)
    parts = [
        f"{key} {value:.2f} s"
        for key, value in result.timings.items()
        if key != "total" and value
    ]
    return f"{total:.2f} s" + (f" ({', '.join(parts)})" if parts else "")


def _summary(result: Dispatch, when: datetime) -> str:
    task = result.task
    lines = [
        f"# {task.id} — {task.kind} — {task.role} — {result.state}",
        "",
        f"at: {when.isoformat().replace('+00:00', 'Z')}",
        f"goal: {task.goal or 'not declared'}",
        f"scope: {', '.join(task.paths) or 'nothing declared'}",
        f"expected: {task.expected or 'not declared'}",
        f"resumed: {result.resumed_from or 'no — this dispatch started the task'}",
    ]
    if task.contract is not None:
        for key in ("symptom", "visible", "boundaries", "missing"):
            value = getattr(task.contract, key)
            if value is not None:
                lines.append(f"contract {key}: {value}")
    if result.compared is not None:
        lines.append(f"contracts: {_contracts_line(result.compared)}")
    if task.parent is not None:
        lines.append(f"parent: {task.parent} — {task.why or 'no reason recorded'}")
    if result.stop_reason is not None:
        lines.append(f"stopped: {result.stop_reason}")
    failed = failure_class(result)
    if failed is not None:
        lines.append(f"class: {failed}")
    amendment = _amendment(result.directory)
    if amendment is not None:
        lines += ["", "## what changed from the parent"]
        changes = amendment.get("changes")
        if isinstance(changes, list) and changes:
            for change in changes:
                if isinstance(change, dict):
                    lines.append(f"- {change_line(change)}")
        else:
            lines.append("- the amendment record names no difference")
    lines += [
        "",
        "## what ran",
        f"- frame: {_frame_line(result.frame)}",
        f"- rails: {_rails_line(result.rails)}",
        f"- architecture: {_arch_line(result.arch)}",
        f"- chain: {_chain_route_line(result)}",
    ]
    lines += [f"- {_chain_line(step)}" for step in result.chain]
    lines += [
        f"- level: {_level_line(result)}",
        f"- engine: {_engine_line(result)}",
        f"- executor: {_executor_line(result.proposal)}",
        f"- context: {_context_line(result.context)}",
        f"- write gate: {_attempt_line(result.attempt)}",
        f"- verification: {_verify_line(result.verify, result.review_skipped)}",
        f"- commit: {_commit_line(result.commit)}",
        "",
        "## what we did not check",
    ]
    unknowns = _unknowns(result)
    lines.extend(f"- {unknown}" for unknown in unknowns) if unknowns else lines.append("- none")
    lines += [
        "",
        "## open questions",
    ]
    questions = _questions(result)
    lines.extend(f"- {question}" for question in questions) if questions else lines.append("- none")
    lines += [
        "",
        "## cost",
    ]
    lines.extend(_cost_lines(result))
    lines += ["", "## time", f"- total: {result.timings.get('total', 0.0):.2f} s"]
    for key, value in result.timings.items():
        if key != "total" and value:
            lines.append(f"- {key}: {value:.2f} s")
    lines += ["", f"record: {result.directory}"]
    return "\n".join(lines) + "\n"


def _runner_line() -> str:
    """Who ran the change's code in this command: the declared runner, or the box's own user."""
    runner = runner_user.current()
    if runner is None:
        return "the box's own user (no runner declared)"
    return f"{runner.user}, in its own copy of the tree"


def _unknowns(result: Dispatch) -> list[str]:
    """What this dispatch did not establish, said before anyone reads the word "closed".

    A verdict is only as wide as what it looked at: a checks-only run says nothing about the
    change, a reused run says nothing new at all, and an unchecked architecture is not a
    passing one. These lines exist so "closed" cannot be read as "everything was seen".
    """
    unknown: list[str] = []
    task = result.task
    if result.frame is not None:
        gap = result.frame.gap()
        if gap is not None:
            unknown.append(gap)
    if result.rails is not None:
        gap = result.rails.gap()
        if gap is not None:
            unknown.append(gap)
    if result.arch is not None and result.arch.status != "ok":
        unknown.append(f"the architecture was not confirmed ({result.arch.status})")
    if result.verify is None:
        if "verify" in result.stages:
            unknown.append("verification was routed but left no result")
        else:
            unknown.append("verification was not routed: nothing was checked")
    else:
        if result.verify.reused_from is not None:
            unknown.append(
                "the checks did not run in this dispatch: the verdict is the one computed "
                "earlier for the same tree, policy, checker and change "
                f"({result.verify.reused_from})"
            )
        review = result.verify.review
        if result.review_skipped is not None:
            unknown.append(
                f"the change was not read by declaration: {result.review_skipped}"
            )
        elif review is None:
            unknown.append(
                "no reviewer read the change: the verdict is about the checks, not about what "
                "the change does"
            )
        elif not review.read:
            unknown.append(
                "the reviewer was asked and failed: the change was not read "
                f"({review.error or 'no reason recorded'})"
            )
        else:
            # What the reading did not cover, and what it cost: two different gaps. One must
            # not hide the other — a cut reading whose bill crossed the ceiling is both.
            if review.truncated:
                unknown.append(
                    "the change was cut before the reviewer saw it: the reading covers a part "
                    "of the change, not all of it, and the count of files says nothing about "
                    "the rest"
                )
            elif (
                review.files_reviewed is not None
                and result.attempt is not None
                and result.attempt.paths
                and review.files_reviewed < len(result.attempt.paths)
            ):
                unknown.append(
                    f"the reviewer was shown {review.files_reviewed} of the "
                    f"{len(result.attempt.paths)} changed files: the rest did not fit the "
                    "reading budget, so a finding about them could not have been confirmed"
                )
            if review.cost_cents is None and not review.cached:
                unknown.append(
                    "the reviewer did not report what it cost: the reading is not accounted "
                    "for in any budget"
                )
            elif (
                review.cost_cents is not None
                and result.review_cap is not None
                and review.cost_cents > result.review_cap
            ):
                unknown.append(
                    f"the reading cost {review.cost_cents:.2f} cents, more than the "
                    f"{result.review_cap:g} the box declared: the call had already happened, "
                    "so it is recorded as a gap rather than refused"
                )
        if result.verify.status != "pass":
            unknown.append(f"the verdict is {result.verify.status}, not pass")
    if result.attempt is not None and result.attempt.applied and "verify" not in result.stages:
        unknown.append("the change is in the tree and was never verified")
    if result.commit is not None and not result.commit.made:
        unknown.append(
            f"the change is in the tree and not in git: {result.commit.reason}"
        )
    usage = result.proposal.usage if result.proposal is not None else None
    if usage is not None and usage.cost_cents is None:
        if usage.prompt_tokens is not None and usage.completion_tokens is not None:
            unknown.append(
                "the executor reported tokens and no money: on a subscription that is the whole "
                "bill, and the budget is its tokens (ADR-102); on an API it is a missing price"
            )
        else:
            unknown.append("the executor reported no cost: the budget could not be checked")
    if not task.budget:
        unknown.append("the task declared no budget: nothing limited this run")
    if result.verify is not None and runner_user.current() is None:
        unknown.append(
            "the checks ran as the box's own user, not as a runner: the change's code had that "
            "user's rights (the box declares no persona/runner.toml, ADR-100)"
        )
    if task.skip_checks:
        unknown.append(
            f"the orchestrator left out the check(s) {', '.join(task.skip_checks)}: "
            f"{task.skip_why} — the verdict says nothing about what they cover"
        )
    if task.kind == "feature" and task.spec is None and task.spec_why is not None:
        unknown.append(
            f"the feature ran without an accepted spec: {task.spec_why} — nobody agreed on what "
            "it should do before it was built"
        )
    unknown.extend(_chain_unknowns(result))
    return unknown


def _questions(result: Dispatch) -> list[str]:
    questions: list[str] = []
    if result.attempt is None and "run" in result.stages:
        questions.append(
            "the task declares no change and the box declares no executor: who produces the patch?"
        )
    if result.proposal is not None and not result.proposal.usable:
        questions.append(f"the executor did not deliver: {result.proposal.reason}")
    if result.arch is not None and result.arch.status == "unchecked":
        questions.extend(result.arch.notes)
    if result.verify is None:
        questions.append("nothing was verified for this task: is that intended?")
    elif not result.verify.passed:
        questions.extend(result.verify.reasons or ["the verification did not pass"])
    return questions


def _shape_problem(shape: executor.Shape, patch: Path) -> str | None:
    """Is the answer the size the task said it would be? A fact, not a rewrite of the answer.

    The shape is the box's control on the answer's scheme (D37): a patch that restates the file
    is not a patch, however good its lines are, and applying it would teach the box to accept
    the wrong shape. The refusal names both numbers, so a retry knows what to shrink.
    """
    try:
        text = patch.read_text(encoding="utf-8")
    except OSError as error:
        return f"the proposed change cannot be read, so its shape cannot be checked: {error}"
    files, hunks, changed = caesar.diff_size(text)
    over: list[str] = []
    if shape.max_files is not None and files > shape.max_files:
        over.append(f"{files} file(s) for at most {shape.max_files}")
    if shape.max_changed_lines is not None and changed > shape.max_changed_lines:
        over.append(f"{changed} changed line(s) for at most {shape.max_changed_lines}")
    if not over:
        return None
    return (
        f"the answer is out of shape: {shape.name}, and it carries "
        + " and ".join(over)
        + f" ({hunks} hunk(s)): the change was not applied"
    )


def _shape_line(shape: dict[str, object] | None) -> str:
    if shape is None:
        return "not declared — the change's size is its own declaration"
    bits: list[str] = []
    lines = shape.get("max_changed_lines")
    if isinstance(lines, int):
        bits.append(f"at most {lines} changed line(s)")
    files = shape.get("max_files")
    if isinstance(files, int):
        bits.append(f"at most {files} file(s)")
    return f"{shape.get('name')} — " + (", ".join(bits) if bits else "no size limit declared")


def _own_check_line(check: dict[str, object] | None, declared: tuple[str, ...]) -> str:
    if check is None:
        return "declared, not run: no change was applied" if declared else "the task names none"
    return f"{check.get('status')} — {check.get('tail')}"


def _executor_line(result: executor.Proposal | None) -> str:
    if result is None:
        return "not run"
    return result.line


def _reading_line(result: executor.Proposal | None) -> str:
    """What the call read, or the fact that nobody counted: never a silent blank."""
    if result is None:
        return "not run"
    reading = result.reading
    if reading is None:
        return "not reported — the executor did not say what it read"
    files = reading.get("files")
    chars = reading.get("chars")
    tokens = reading.get("tokens_estimate")
    text = f"{files} file(s), {chars} chars (~{tokens} tokens)"
    declared = reading.get("declared_chars")
    if declared is not None:
        text += f", budget {declared} chars"
    left = reading.get("left_out")
    if isinstance(left, list) and left:
        text += "; left out: " + "; ".join(str(item) for item in left)
    return text


def _cost_lines(result: Dispatch) -> list[str]:
    """What the dispatch spent, in the outbox: every paid call, the total, and the budget.

    The total is the point. The record used to name only the last executor answer, so a run
    with a refused step or a second step read as cheaper than it was. Every call the box paid
    for — each executor attempt, each chain step, the reading, the contract comparison — is a
    bill here, and an unpriced call is named rather than counted as free.
    """
    proposal = result.proposal
    review = result.verify.review if result.verify is not None else None
    bills = _bills(result)
    lines: list[str] = []
    if not bills:
        lines.append(
            "0 — no executor was asked in this dispatch: the change came from the task itself."
        )
    else:
        priced = [bill for bill in bills if bill.cents is not None]
        unpriced = len(bills) - len(priced)
        total = sum(bill.cents or 0.0 for bill in priced)
        tokens_in = sum(bill.prompt_tokens or 0 for bill in bills)
        tokens_out = sum(bill.completion_tokens or 0 for bill in bills)
        total_line = (
            f"total: {total:.2f} cents, {tokens_in} in / {tokens_out} out tokens "
            f"over {len(bills)} paid call(s)"
        )
        if unpriced:
            total_line += (
                f" + {unpriced} call(s) that did not report a price — an unpriced call is not free"
            )
        lines.append(total_line)
        lines.extend("- " + bill.line() for bill in bills)
    if proposal is not None and proposal.reading is not None:
        lines.append("reading: " + _reading_line(proposal))
    if review is not None:
        lines.append(f"review: {review.line()}")
    elif result.verify is not None and not result.verify.reviewed:
        lines.append("review: none — the change was not read.")
    if proposal is not None:
        outcome = proposal.status + (f" — {proposal.reason}" if proposal.reason else "")
        lines.append(f"outcome: {outcome}")
    if result.chain:
        spent_yet = sum(step.cost_cents or 0.0 for step in result.chain)
        unpriced = sum(1 for step in result.chain if step.cost_cents is None)
        money = (
            f"{spent_yet:.2f} cents"
            if not unpriced
            else f"{spent_yet:.2f} cents + {unpriced} unpriced"
        )
        lines.append(
            f"chain: {money} over {len(result.chain)} step(s)"
            + ("" if not unpriced else " — a step that did not report its price is not free")
        )
    if result.task.budget:
        lines.append("budget declared in the task: " + ", ".join(_budget_bits(result.task.budget)))
    return lines


def _bills(result: Dispatch) -> list[Bill]:
    """Every call the dispatch paid for, in the order it was answered.

    Executor attempts are read from the outbox they wrote (``proposal-*/proposal.json``): the
    record keeps them all, and the run's own directory is the one place that does not lose the
    earlier ones. When the outbox has none (a dispatch built in a test, or one whose change came
    with the task), the single proposal, if any, is the bill.
    """
    bills = _executor_bills(result)
    if result.compared is not None and result.compared.checked:
        bills.append(Bill("contract comparison", result.compared.cost_cents))
    review = result.verify.review if result.verify is not None else None
    if review is not None and not review.cached:
        bills.append(Bill("reading the change", review.cost_cents))
    bills.extend(
        Bill(
            f"{step.role} step {step.step}",
            step.cost_cents,
            seconds=step.seconds,
        )
        for step in result.chain
    )
    return bills


def _executor_bills(result: Dispatch) -> list[Bill]:
    bills: list[Bill] = []
    for directory in _proposal_directories(result.directory):
        bills.append(_one_bill(directory, len(bills) + 1))
    if bills:
        return bills
    if result.proposal is None:
        return []
    usage = result.proposal.usage
    if usage is None:
        return [Bill("executor step 1", None)]
    return [
        Bill(
            "executor step 1",
            usage.cost_cents,
            usage.seconds,
            usage.prompt_tokens,
            usage.completion_tokens,
            usage.model,
        )
    ]


def _proposal_directories(directory: Path) -> list[Path]:
    """The attempt folders in their call order: ``proposal-2`` is the second call, not the tenth."""
    found: list[tuple[int, Path]] = []
    try:
        entries = list(directory.glob("proposal-*"))
    except OSError:
        return []
    for entry in entries:
        suffix = entry.name.removeprefix("proposal-")
        if suffix.isdigit():
            found.append((int(suffix), entry))
    return [entry for _, entry in sorted(found)]


def _one_bill(directory: Path, fallback: int) -> Bill:
    """One executor call as it stands in its own folder, and what it said it cost."""
    number = directory.name.removeprefix("proposal-")
    label = f"executor step {number}" if number.isdigit() else f"executor step {fallback}"
    path = directory / "proposal.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Bill(label, None)
    if not isinstance(raw, dict):
        return Bill(label, None)
    usage = raw.get("usage")
    if not isinstance(usage, dict):
        return Bill(label, None)
    return Bill(
        label,
        _number(usage.get("cost_cents")),
        _number(usage.get("seconds")),
        _count(usage.get("prompt_tokens")),
        _count(usage.get("completion_tokens")),
        usage.get("model") if isinstance(usage.get("model"), str) else None,
    )


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _count(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _spent_json(result: Dispatch) -> dict[str, object]:
    """The same bills for a machine: the total, and each call it is made of."""
    bills = _bills(result)
    priced = [bill for bill in bills if bill.cents is not None]
    return {
        "total_cents": round(sum(bill.cents or 0.0 for bill in priced), 4),
        "calls": [
            {
                "what": bill.label,
                "cost_cents": bill.cents,
                "seconds": bill.seconds,
            }
            for bill in bills
        ],
        "unpriced_calls": len(bills) - len(priced),
    }


def _budget_bits(budget: dict[str, int]) -> list[str]:
    bits: list[str] = []
    if "max_cents" in budget:
        bits.append(f"{budget['max_cents']} cents")
    if "max_seconds" in budget:
        bits.append(f"{budget['max_seconds']} s")
    if "max_read_chars" in budget:
        bits.append(f"{budget['max_read_chars']} chars read")
    return bits


def _arch_line(result: aurelius.Result | None) -> str:
    if result is None:
        return "not run"
    return f"{result.status} ({result.kept} kept, {result.broken} broken)"


def _level_line(result: Dispatch) -> str:
    """The one-shot/steps/agent level, when the box declares a policy that fixes it."""
    if result.level is None:
        return "not declared: the box has no execution policy, so the level is not enforced"
    return f"level {result.level} — {result.route_reason}"


def _engine_line(result: Dispatch) -> str:
    """The engine, and for a steps run what the steps came to: counts, not a story."""
    if not result.steps:
        return result.engine
    applied = sum(1 for step in result.steps if step.get("status") == "applied")
    refused = sum(1 for step in result.steps if step.get("status") == "refused")
    bits = [f"{len(result.steps)} step(s)", f"{applied} applied"]
    if refused:
        bits.append(f"{refused} refused")
    last = result.steps[-1]
    check = last.get("check")
    if isinstance(check, dict):
        bits.append(f"last visible check {check.get('status')}")
    box_check = last.get("box_check")
    if isinstance(box_check, dict):
        bits.append(f"the box's own checks {box_check.get('status')}")
    return f"{result.engine} ({', '.join(bits)})"


def _attempt_line(result: caesar.Attempt | None) -> str:
    if result is None:
        return "not run"
    suffix = f" — {result.reason}" if result.reason else ""
    return f"{result.status} (attempt {result.number}, {len(result.paths)} path(s)){suffix}"


def _verify_line(
    result: contour.VerifyResult | None, skipped: str | None = None
) -> str:
    if result is None:
        return "not run"
    ran = result.checks - len(result.skipped)
    line = f"{result.status} ({ran} of {result.checks} checks ran, report {result.report})"
    if result.skipped:
        line += f"; not selected: {', '.join(result.skipped)}"
    if result.reused_from is not None:
        line += f", reused from {result.reused_from}"
    if result.review is not None:
        line += f"; read by {result.review.line()}"
    elif skipped:
        line += f"; not read by declaration ({skipped})"
    elif not result.reviewed:
        line += "; the change was not read"
    return line
