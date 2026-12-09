"""The task as a file: what a mandate may say, how it is read and checked, the routes its
kind takes, and the lines a dispatch writes to the ledger. Augustus reads tasks through here;
nothing here runs a contour.
"""

from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import (
    aurelius,
    caesar,
    contour,
    contradiction,
    doctrine,
    executor,
    frame,
    rails,
    records,
    sensitivity,
)
from . import box as boxes
from . import context as context_pack

SCHEMA_VERSION = 1
TASK_KEYS = frozenset(
    {
        "schema_version",
        "id",
        "goal",
        "kind",
        "subject",
        "paths",
        "expected",
        "contract",
        "change",
        "forbidden",
        "budget",
        "mode",
        "role",
        "records",
        "milestone",
        "outside_plan",
        "repro",
        "self_check",
        "spec",
        "spec_task",
        "shape",
        "max_steps",
        "parent",
        "why",
        "chain",
        "chain_why",
        "skip_checks",
        "skip_why",
        "spec_why",
        "route",
    }
)
MODES = ("manual", "auto")
ROLES = ("executor", "architect")
CHAIN_STEPS = ("explorator", "censor")
_NO_CLOSE = (
    "the route was declared, so this run does not close: the step must be answered, or the "
    "route rewritten by the orchestrator who chose it"
)
BUDGET_KEYS = frozenset({"max_seconds", "max_cents", "max_tokens", "max_read_chars"})
FAILURE_INCOMPLETE = "incomplete"
FAILURE_NARROWED = "narrowed"
FAILURE_ARCHITECTURE = "architecture"
RETRYABLE_FAILURES = frozenset({FAILURE_INCOMPLETE, FAILURE_NARROWED})
REPAIR_ATTEMPTS = 2
HONESTY_ATTEMPTS = 2
SENSITIVITY_PIECES = 3
SENSITIVITY_SECONDS = 60
SENSITIVITY_TOTAL_SECONDS = 90
CONTRACT_KEYS = frozenset({"symptom", "visible", "boundaries", "missing"})
ROUTES_ENV = "PANTHEON_ROUTES"
SNAPSHOT_FILE = "task.json"

SELF_CHECK_FILE = "self-check.json"


def _visible_check(
    box: boxes.Box, task: Task, trajan_root: Path, trajan_python: Path
) -> dict[str, object]:
    """The check the task shows the model, with the environment it actually ran in.

    This is a check of the project, so it reads the project's tree and must resolve ``python``
    from the project's own ``.venv``. The interpreter's home is named separately from the tree:
    a check that reads a copy still runs the project's packages, which the copy does not carry.
    When there is no ``.venv`` the check still runs, and the answer says it fell back — a red
    that is the environment's fault must not read as the change's.
    """
    run = contour.run_check(
        box.project,
        task.self_check,
        root=trajan_root,
        python=trajan_python,
        environment=box.project,
    )
    return {
        "status": "passed" if run.code == 0 else "failed",
        "exit_code": run.code,
        "tail": run.line(),
        "environment": run.record(),
    }


STEP_FILE = "step.json"

DEFAULT_ROUTES: dict[str, tuple[str, ...]] = {
    "docs": ("verify",),
    "hotfix": ("run", "verify"),
    "bugfix": ("run", "verify"),
    "feature": ("arch", "run", "verify"),
    "architecture": ("arch", "run", "verify"),
    "security": ("arch", "run", "verify"),
}
KIND_HINT = ", ".join(sorted(DEFAULT_ROUTES))


@dataclass(frozen=True, slots=True)
class Contract:
    """The owner's words around the expected behaviour: symptom, visibility, boundaries, gaps.

    The expected behaviour stays the task's own ``expected``: the contract repeats nothing. These
    four points are the frame the criterion must fit into, and ``missing`` is the material an
    escalation is written from — a contract that names what it does not know is honest, not
    incomplete.
    """

    symptom: str | None = None
    visible: str | None = None
    boundaries: str | None = None
    missing: str | None = None


@dataclass(frozen=True, slots=True)
class Task:
    """One declared piece of work: what it is, how far it may reach, what done means."""

    path: Path
    id: str
    goal: str | None
    kind: str | None
    paths: tuple[str, ...]
    expected: str | None
    change: Path | None
    forbidden: tuple[str, ...]
    budget: dict[str, int]
    mode: str = "manual"
    subject: str | None = None
    """One line a person reads in the log, when the goal is longer than a commit subject."""
    role: str = "executor"
    records: tuple[str, ...] = ()
    """Digest addresses the task names itself: history its paths would not have found."""

    milestone: str | None = None
    """The milestone the work serves; a change either names one or says why it stands out."""

    outside_plan: str | None = None
    """Why this task is outside the plan, when the owner decided it is."""

    spec: str | None = None
    """The spec package a feature task rests on; `pantheon spec` imports and accepts it."""

    spec_task: str | None = None
    """The id this task has inside its package, when the box names it differently.

    A campaign step is dispatched as ``<campaign>-<step>`` so two plans cannot collide in the
    box's records, while the package names the step itself. The spec gate compares this id,
    so the criterion a step rests on is the one the owner accepted, not a derived name.
    """

    repro: tuple[str, ...] = ()
    """The input the task names, as a command: it must fail before the change and pass after it.

    A defect task without this is a task whose "done" nobody can check: a green suite only
    proves what the suite covers, and the defect lives where no test looks (c-d3).

    The model never sees this command: the verdict is the box's, and an answer fitted to the
    words of the check is not a change. What the model sees is ``self_check``.
    """

    shape: str | None = None
    """How big the change is, declared by the task: patch, file, or multi.

    The shape sizes the answer (a patch gets a patch's room) and says which scheme the box
    asks for; a change that does not fit it is a wrong estimate, recorded, not a lost attempt.
    """

    self_check: tuple[str, ...] = ()
    """The check the model is shown, and the box runs beside the verdict — never as the verdict.

    A blind executor answers the task it imagines; a sighted one still cannot fit the answer to
    a check it does not know. The two run the same behaviour over different data: the visible
    one is what the model reads, the hidden one (``repro``) is what decides, and a change that
    satisfies only the visible one is recorded as exactly that.
    """

    chain: tuple[str, ...] | None = None
    """The steps the orchestrator declared around the repair, or ``None`` when it declared none.

    A decision of the orchestrator's, not a fixed contour of the box's: he names the route and
    the box follows it. ``()`` is the declared short route — the repair alone — and it needs a
    reason, because taking the short way is also a choice and silence is not one.
    """

    chain_why: str | None = None
    """Why the route is the one it is: required when the orchestrator declares an empty chain."""

    skip_checks: tuple[str, ...] = ()
    """Checks of the project's policy this task does not run (ADR-099): the orchestrator's call.

    The project declares its checks once; which of them a task needs is decided per task, by
    the orchestrator, and never silently: the verdict names every check left out and why, so a
    green verdict is read as exactly as wide as what ran.
    """

    skip_why: str | None = None
    """Why the skipped checks cannot be touched by this change: required with ``skip_checks``."""

    spec_why: str | None = None
    """Why this feature starts without an accepted spec package (ADR-101): the orchestrator's call.

    A big feature still wants a package the owner accepted; a small one need not wait for it.
    The verdict names every feature that ran without one, so the call is never silent.
    """

    route: str | None = None
    """Which of the box's executor routes runs this task (ADR-103): the orchestrator's choice.

    Unset, the box's default route. The name is checked against the box's routes when the task
    runs, so a route the box does not declare is a refusal, not a silent default.
    """

    max_steps: int | None = None
    """How many calls this task may make: the task's ceiling, lowered by the box's.

    The budget of a task is a total (``budget.max_cents``) and the calls are what spend it;
    a task that has used its calls is stopped before another model call, with the reason in
    the record, instead of being asked again into the same wall.
    """

    parent: str | None = None
    """The task this one succeeds, when the plan changed instead of being rewritten.

    A task is frozen beside its record: widening its scope or budget means a new task that
    names the old one, so "why did this get bigger" never depends on memory. The parent is an
    id, not a copy: the old task keeps its own record and verdict.
    """

    why: str | None = None
    """Why the successor differs: written by ``pantheon amend`` with the diff it recorded."""

    contract: Contract | None = None
    """The owner's words about the defect, beyond the expected behaviour.

    In the file it is a ``[contract]`` table; it freezes with the task, so a dispatch and its
    resumption read the same words even after the original is edited.
    """


@dataclass(frozen=True, slots=True)
class ChainStep:
    """One step the orchestrator declared around the repair: his answer, and what it cost.

    A step is kept as the box read it, not as the orchestrator remembered it: the record says
    which role answered, how long it took, what it said and how much it cost (D78).
    """

    role: str
    step: int
    report: str
    tokens: dict[str, int]
    cost_cents: float | None
    seconds: float
    saved: Path


@dataclass(frozen=True, slots=True)
class ChainOutcome:
    """What a declared step did to the run: stopped it for money, refused it, or agreed."""

    step: ChainStep | None
    stop: str | None = None
    """Why the box would not pay for the step: the run is stopped, not closed."""

    refusal: str | None = None
    """Why the step keeps the run from closing: no report, or a word against the change."""


@dataclass(frozen=True, slots=True)
class Dispatch:
    """The projection: what each contour said, and what the task's state is."""

    task: Task
    state: str
    stages: tuple[str, ...]
    attempt: caesar.Attempt | None = None
    verify: contour.VerifyResult | None = None
    arch: aurelius.Result | None = None
    outbox: Path | None = None
    directory: Path = Path()
    notes: list[str] = field(default_factory=list)
    exit_code: int = 0
    proposal: executor.Proposal | None = None
    resumed_from: Path | None = None
    review_cap: float | None = None
    """The ceiling the box declared for one reading, when it declared one."""

    review_skipped: str | None = None
    """Why the change was not read by declaration, when the box reads only some paths."""

    commit: caesar.Commit | None = None
    """What became of the commit after the verdict: made, skipped with a reason, or failed."""

    frame: frame.Standing | None = None
    """The architecture basis this dispatch rested on: approved, changed, never, or empty."""

    rails: rails.Check | None = None
    """The milestone this change serves, or why it stands outside the plan."""

    context: context_pack.Pack | None = None
    """What the model was told about the box before it was asked for a change."""

    repeated: str | None = None
    """The digest of a change already tried, when the retry proposed exactly it again."""

    stop_reason: str | None = None
    """Why the task was not allowed to make another call: its budget, its calls, no progress.

    A stop is not a verdict: it says the box refused to pay for another answer, and names the
    fact it rested on. ``state`` is ``stopped`` in that case, and the exit code is 2.
    """

    shape: dict[str, object] | None = None
    """What the task declared the change to be, and the room the box gave the answer."""

    self_check: dict[str, object] | None = None
    """What the check the task shows the model said, when the task names one.

    It is information, never the verdict: the box's own check (``repro``) decides, and the two
    disagreeing is the finding — a model that satisfies only what it can see has fitted its
    answer to the words it was given.
    """

    compared: contradiction.Comparison | None = None
    """The new contract against the archived decisions on its paths, when the box compared them.

    A citation that holds is a refusal (the owner decides), and the record keeps what the reader
    said; an unusable answer is a named gap, not a pass. The comparison costs one call, and its
    bill is in the record beside it.
    """

    sensitivity: sensitivity.Report | None = None
    """Whether the task's own check notices the change, reversed piece by piece.

    Information, not a verdict (ADR-047): a blind piece says the check can be green whatever that
    piece says, and the record shows it. Returning the task on a blind piece is a separate
    decision, and this field does not make it.
    """

    engine: str = "one-shot"
    """Which engine ran the task: the box's table decided, and the record must name it."""

    chain: tuple[ChainStep, ...] = ()
    """The steps the orchestrator declared and the box ran, read from the box's files."""

    steps: tuple[dict[str, object], ...] = ()
    """The calls of a steps run: what each answer was and what the box did with it.

    A one-shot run has no steps: its single call is already the proposal and the attempt. A
    steps run keeps the short history here so the acta can say "three steps, two applied, one
    refused" without opening every attempt.
    """

    timings: dict[str, float] = field(default_factory=dict)
    """Wall time in seconds per stage and in total, measured around the work, not guessed."""

    level: int | None = None
    """The execution level the route put the task in, when the box declares a policy."""

    route_reason: str = ""
    """Why that level: the shape, the paths, the visible check, or the missing agent."""


@dataclass(frozen=True, slots=True)
class Bill:
    """One paid call of a dispatch: who was asked, what it cost, and what it counted.

    The acta sums these; before it existed the record named only the last executor answer, so
    a run with a refused step or a second step read as cheaper than it was.
    """

    label: str
    cents: float | None
    seconds: float | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    model: str | None = None

    def line(self) -> str:
        money = "cost not reported" if self.cents is None else f"{self.cents:.2f} cents"
        detail: list[str] = []
        if self.prompt_tokens is not None and self.completion_tokens is not None:
            detail.append(f"{self.prompt_tokens} in / {self.completion_tokens} out tokens")
        if self.model:
            detail.append(f"model {self.model}")
        if self.seconds is not None:
            detail.append(f"{self.seconds:.1f} s")
        return f"{self.label}: {money}" + (f" ({', '.join(detail)})" if detail else "")


@dataclass(frozen=True, slots=True)
class StepsRun:
    """What a loop of calls produced: the steps, the last answer, and why the loop ended.

    ``stop`` is a refusal to pay for another call (budget, calls, no progress); ``terminal`` is
    an answer the loop will not ask past (an unapproved write, a failed call, a wrong shape).
    They are different facts: a stop is the box's decision about money, a terminal is the
    executor's own dead end.
    """

    proposal: executor.Proposal | None = None
    attempts: tuple[caesar.Attempt, ...] = ()
    self_check: dict[str, object] | None = None
    steps: tuple[dict[str, object], ...] = ()
    stop: str | None = None
    repeated: str | None = None
    terminal: str | None = None


def record_addresses(raw: object, where: str) -> tuple[str, ...]:
    """The record addresses a task or step names, checked by shape; the box resolves them.

    The shape is checked here because a typo should cost nothing — the address is resolved
    against the digest before the model is called, and an address the digest does not have is
    a refusal, not a quiet gap in the pack.
    """
    if not isinstance(raw, list):
        raise boxes.HarnessError(
            f"{where}: records must be a list of addresses written as <task>/<stamp>, "
            "as `pantheon records` prints them"
        )
    addresses: list[str] = []
    for item in raw:
        if not isinstance(item, str) or records.parse_address(item) is None:
            raise boxes.HarnessError(
                f"{where}: {item!r} is not a record address; write it as <task>/<stamp>, "
                "as `pantheon records` prints them"
            )
        addresses.append(item)
    return tuple(addresses)


def _command(raw: object, key: str, path: Path) -> list[str]:
    """A check the task names: a command as a list, at least the executable and its argument."""
    if not isinstance(raw, list) or not all(isinstance(item, str) and item.strip() for item in raw):
        raise boxes.HarnessError(f"{path}: {key} must be a list of non-empty strings")
    if raw and len(raw) < 2:
        raise boxes.HarnessError(
            f"{path}: {key} must be a command as a list, at least the executable and its "
            "first argument"
        )
    return [item.strip() for item in raw]


def read_task(path: Path) -> Task:
    """Load a task file; unknown keys are an error, a missing scope is a refusal later."""
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise boxes.HarnessError(f"no task at {path}") from error
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise boxes.HarnessError(f"task {path} does not parse: {error}") from error
    unknown = set(data) - TASK_KEYS
    if unknown:
        raise boxes.HarnessError(f"{path}: unknown key(s) {', '.join(sorted(unknown))}")
    if data.get("schema_version") != SCHEMA_VERSION:
        raise boxes.HarnessError(
            f"{path}: schema_version {data.get('schema_version')!r} is not {SCHEMA_VERSION}"
        )
    identifier = _identifier(data.get("id"), path)
    paths = data.get("paths", [])
    if not isinstance(paths, list) or not all(isinstance(item, str) for item in paths):
        raise boxes.HarnessError(f"{path}: paths must be a list of glob strings")
    forbidden = data.get("forbidden", [])
    if not isinstance(forbidden, list) or not all(isinstance(item, str) for item in forbidden):
        raise boxes.HarnessError(f"{path}: forbidden must be a list of strings")
    budget = data.get("budget", {})
    if not isinstance(budget, dict) or set(budget) - BUDGET_KEYS:
        raise boxes.HarnessError(f"{path}: budget takes only {', '.join(sorted(BUDGET_KEYS))}")
    for key, value in budget.items():
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise boxes.HarnessError(f"{path}: budget.{key} must be a positive whole number")
    change = data.get("change")
    if change is not None and not isinstance(change, str):
        raise boxes.HarnessError(f"{path}: change must be a path to a patch file")
    role = data.get("role", "executor")
    if role not in ROLES:
        raise boxes.HarnessError(
            f"{path}: role {role!r} is not one of {', '.join(ROLES)}: the role decides who is "
            "asked, and a made-up one would ask nobody"
        )
    mode = data.get("mode", "manual")
    if mode not in MODES:
        raise boxes.HarnessError(
            f"{path}: mode {mode!r} is not one of {', '.join(MODES)}: an unknown mode would be "
            "a rule nothing obeys"
        )
    milestone = data.get("milestone")
    outside_plan = data.get("outside_plan")
    for key, value in (("milestone", milestone), ("outside_plan", outside_plan)):
        if value is not None and not isinstance(value, str):
            raise boxes.HarnessError(f"{path}: {key} must be a string")
    if _text(milestone) is not None and _text(outside_plan) is not None:
        raise boxes.HarnessError(
            f"{path}: a task either names a milestone or says why it stands outside the plan, "
            "not both"
        )
    spec_name = data.get("spec")
    if spec_name is not None and not isinstance(spec_name, str):
        raise boxes.HarnessError(f"{path}: spec must be the id of a spec package")
    spec_task = data.get("spec_task")
    if spec_task is not None and not isinstance(spec_task, str):
        raise boxes.HarnessError(
            f"{path}: spec_task must be the id of a task inside the spec package"
        )
    if _text(spec_task) is not None and _text(spec_name) is None:
        raise boxes.HarnessError(
            f"{path}: spec_task names a task inside a package, but the task names no spec"
        )
    shape = data.get("shape")
    if shape is not None and shape not in executor.SHAPES:
        raise boxes.HarnessError(
            f"{path}: shape {shape!r} is not one of {', '.join(executor.SHAPES)}: the shape "
            "sizes the answer, and a made-up one would size it by nothing"
        )
    repro_raw = _command(data.get("repro", []), "repro", path)
    self_check_raw = _command(data.get("self_check", []), "self_check", path)
    steps_raw = data.get("max_steps")
    max_steps: int | None = None
    if steps_raw is not None:
        if isinstance(steps_raw, bool) or not isinstance(steps_raw, int) or steps_raw <= 0:
            raise boxes.HarnessError(f"{path}: max_steps must be a positive whole number")
        max_steps = steps_raw
    chain_raw = data.get("chain")
    chain: tuple[str, ...] | None = None
    if chain_raw is not None:
        if not isinstance(chain_raw, list) or not all(
            isinstance(item, str) and item.strip() for item in chain_raw
        ):
            raise boxes.HarnessError(
                f"{path}: chain must be a list of step names, one of {', '.join(CHAIN_STEPS)}"
            )
        steps = tuple(item.strip() for item in chain_raw)
        made_up = [step for step in steps if step not in CHAIN_STEPS]
        if made_up:
            raise boxes.HarnessError(
                f"{path}: chain step {made_up[0]!r} is not one of {', '.join(CHAIN_STEPS)}: "
                "Artifex is the run itself, not a step beside it"
            )
        twice = [step for step in CHAIN_STEPS if steps.count(step) > 1]
        if twice:
            raise boxes.HarnessError(
                f"{path}: chain names {twice[0]!r} twice: one step, one report"
            )
        chain = steps
    chain_why_raw = data.get("chain_why")
    if chain_why_raw is not None and not isinstance(chain_why_raw, str):
        raise boxes.HarnessError(f"{path}: chain_why must be a string")
    chain_why = _text(chain_why_raw)
    if chain is None and chain_why is not None:
        raise boxes.HarnessError(
            f"{path}: chain_why explains a route, but the task declares no chain: name the "
            "steps or say nothing about them"
        )
    if chain == () and chain_why is None:
        raise boxes.HarnessError(
            f"{path}: chain is declared empty: taking the repair alone is a choice too, and "
            "chain_why must say why it is the right one for this task"
        )
    skip_raw = data.get("skip_checks", [])
    if not isinstance(skip_raw, list) or not all(
        isinstance(item, str) and item.strip() for item in skip_raw
    ):
        raise boxes.HarnessError(f"{path}: skip_checks must be a list of check ids")
    skip_checks = tuple(item.strip() for item in skip_raw)
    if len(set(skip_checks)) != len(skip_checks):
        raise boxes.HarnessError(f"{path}: skip_checks names a check twice")
    skip_why_raw = data.get("skip_why")
    if skip_why_raw is not None and not isinstance(skip_why_raw, str):
        raise boxes.HarnessError(f"{path}: skip_why must be a string")
    skip_why = _text(skip_why_raw)
    if skip_checks and skip_why is None:
        raise boxes.HarnessError(
            f"{path}: skip_checks leaves checks out, and skip_why must say why this change "
            "cannot touch what they cover"
        )
    if not skip_checks and skip_why is not None:
        raise boxes.HarnessError(f"{path}: skip_why explains a skip, but skip_checks is empty")
    spec_why_raw = data.get("spec_why")
    if spec_why_raw is not None and not isinstance(spec_why_raw, str):
        raise boxes.HarnessError(f"{path}: spec_why must be a string")
    spec_why = _text(spec_why_raw)
    if spec_why is not None and _text(spec_name) is not None:
        raise boxes.HarnessError(
            f"{path}: spec_why says the task needs no spec, but it names spec {spec_name!r}"
        )
    route_raw = data.get("route")
    if route_raw is not None and (not isinstance(route_raw, str) or not route_raw.strip()):
        raise boxes.HarnessError(f"{path}: route must be the name of one of the box's routes")
    route = _text(route_raw)
    contract = _contract(data.get("contract"), path)
    parent = _text(data.get("parent"))
    why = _text(data.get("why"))
    for key, value in (("parent", data.get("parent")), ("why", data.get("why"))):
        if value is not None and not isinstance(value, str):
            raise boxes.HarnessError(f"{path}: {key} must be a string")
    if parent is None and why is not None:
        raise boxes.HarnessError(
            f"{path}: why names the reason for a successor, but no parent is declared: "
            "a task that stands alone does not need to say what it replaces"
        )
    if parent is not None and why is None:
        raise boxes.HarnessError(
            f"{path}: parent is declared without why: an amendment that does not say what "
            "changed and why is an unrecorded rewrite"
        )
    if parent == identifier:
        raise boxes.HarnessError(f"{path}: a task cannot be its own parent")
    subject = data.get("subject")
    if subject is not None and (
        not isinstance(subject, str) or not subject.strip() or "\n" in subject
    ):
        raise boxes.HarnessError(f"{path}: subject must be one non-empty line")
    return Task(
        path=path,
        id=identifier,
        goal=_text(data.get("goal")),
        kind=_text(data.get("kind")),
        subject=_text(subject),
        paths=tuple(item.strip() for item in paths),
        expected=_text(data.get("expected")),
        contract=contract,
        change=Path(change).expanduser() if isinstance(change, str) else None,
        forbidden=tuple(forbidden),
        budget={key: int(value) for key, value in budget.items()},
        mode=str(mode),
        role=str(role),
        records=record_addresses(data.get("records", []), str(path)),
        milestone=_text(milestone),
        outside_plan=_text(outside_plan),
        spec=_text(spec_name),
        spec_task=_text(spec_task),
        repro=tuple(item.strip() for item in repro_raw),
        self_check=tuple(item.strip() for item in self_check_raw),
        shape=shape if isinstance(shape, str) else None,
        max_steps=max_steps,
        parent=parent,
        why=why,
        chain=chain,
        chain_why=chain_why,
        skip_checks=skip_checks,
        skip_why=skip_why,
        spec_why=spec_why,
        route=route,
    )


def _contract(raw: object, path: Path) -> Contract | None:
    """Read the ``[contract]`` table: the four points the expected behaviour is framed by."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise boxes.HarnessError(
            f"{path}: contract must be a table with {', '.join(sorted(CONTRACT_KEYS))}"
        )
    unknown = set(raw) - CONTRACT_KEYS
    if unknown:
        raise boxes.HarnessError(f"{path}: contract does not take {', '.join(sorted(unknown))}")
    for key, value in raw.items():
        if value is not None and not isinstance(value, str):
            raise boxes.HarnessError(f"{path}: contract.{key} must be a string")
    points = {key: _text(raw.get(key)) for key in CONTRACT_KEYS}
    if all(value is None for value in points.values()):
        raise boxes.HarnessError(
            f"{path}: contract is empty: name at least one of {', '.join(sorted(CONTRACT_KEYS))}"
        )
    return Contract(**points)


def _visible_texts(project: Path, command: tuple[str, ...]) -> tuple[str, ...]:
    """The files the task's visible check names, read for the values a change could copy.

    The check the model is shown is the only place a value can be copied from: the hidden check
    (``repro``) is never read by the model, so it cannot be the source (ADR-040, ADR-083).
    """
    texts: list[str] = []
    for item in command:
        candidate = Path(item)
        if not candidate.is_absolute():
            candidate = project / candidate
        try:
            if candidate.is_file():
                texts.append(candidate.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
    return tuple(texts)


def read_routes(path: Path | None) -> dict[str, tuple[str, ...]]:
    """The routing table: declared kind to contours. Absent means the default table."""
    if path is None:
        return dict(DEFAULT_ROUTES)
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise boxes.HarnessError(f"no routing table at {path}") from error
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise boxes.HarnessError(f"routing table {path} does not parse: {error}") from error
    routes: dict[str, tuple[str, ...]] = {}
    for kind, stages in data.get("route", {}).items():
        if not isinstance(stages, list) or not all(isinstance(item, str) for item in stages):
            raise boxes.HarnessError(f"{path}: route {kind!r} must be a list of contour names")
        routes[kind] = tuple(stages)
    if not routes:
        raise boxes.HarnessError(f"{path}: no [[route]] entries: an empty table routes nothing")
    return routes


def route(task: Task, routes: dict[str, tuple[str, ...]]) -> tuple[str, ...]:
    """Which contours this task needs; a scope kind without a route is a refusal, not a guess."""
    if task.kind is None:
        return ()
    return routes.get(task.kind, ())


def routes_for(
    table: dict[str, tuple[str, ...]], task: Task, config: executor.ExecutorConfig
) -> dict[str, tuple[str, ...]]:
    """A declared executor means the task is work: a checks-only route would close a tree
    nobody touched. The write gate is not optional for a kind whose route forgot it."""
    if not config.declared or task.change is not None or task.kind not in table:
        return table
    if "run" in table[task.kind]:
        return table
    return {**table, task.kind: ("run", *table[task.kind])}


HOTFIX_CEILING = {"max_cents": 5, "max_seconds": 300, "max_read_chars": 60_000}


def _hotfix_ceiling_breach(task: Task) -> str | None:
    """The first budget key a hotfix asks past its ceiling, or ``None``."""
    for key in ("max_cents", "max_seconds", "max_read_chars"):
        declared = task.budget.get(key)
        ceiling = HOTFIX_CEILING[key]
        if declared is not None and declared > ceiling:
            return (
                f"a hotfix stays inside {ceiling} {key.removeprefix('max_')}, but this one asks "
                f"for {declared}: that is a bugfix or a feature, not a hotfix — it needs its own "
                "contract and its own lane"
            )
    return None


def _is_pattern(path: str) -> bool:
    """Whether a declared path is a pattern; the hotfix lane names exact files instead."""
    return any(char in path for char in "*?[")


def refusal(
    task: Task, routes: dict[str, tuple[str, ...]], *, driven: bool = False
) -> str | None:
    """Why this task may not start, or ``None``. Scope and kind are not optional.

    ``driven`` marks the one honest way an automatic task exists: a campaign runner asked for
    it. A standalone task that asks for the automatic mode is refused, because nothing would
    run it a second time — the declaration would be a promise nobody keeps.
    """
    if not task.kind:
        return "the task declares no kind: a change without a type does not start"
    if not task.paths:
        return "the task declares no paths: nothing is in scope, so nothing may be done"
    if task.kind == "hotfix":
        pattern = next((path for path in task.paths if _is_pattern(path)), None)
        if pattern is not None:
            return (
                f"a hotfix names exact files, not patterns ({pattern!r}): a pattern reads the "
                "whole tree, which is the cost the hotfix lane exists to avoid"
            )
    if task.kind == "hotfix":
        breach = _hotfix_ceiling_breach(task)
        if breach is not None:
            return breach
    if not route(task, routes):
        return f"no route for kind {task.kind!r}; known kinds: {', '.join(sorted(routes))}"
    if task.role == "architect" and task.kind != "architecture":
        return (
            f"the architect writes the frame, not a {task.kind!r} change: an architect task is "
            'kind = "architecture"'
        )
    if task.kind == "architecture" and task.role != "architect":
        return (
            "an architecture task belongs to the architect: declare role = \"architect\" so the "
            "box asks for documents and a model, not for code"
        )
    if task.mode == "auto" and not driven:
        return (
            "the task asks for the automatic mode, and automation belongs to a campaign: "
            "`pantheon advance` runs one, while a single dispatch would only look automatic. "
            "Dispatch it as manual, or run its campaign"
        )
    return None


BOX_CHECK_FILE = "box-check.json"
BOX_CHECK_BASE_FILE = "box-check-base.json"


def task_text(task: Task, *, change: Path | None = None) -> str:
    """The task as the TOML a dispatch freezes: the same fields, the change named as it is."""
    lines = [
        f"schema_version = {SCHEMA_VERSION}",
        f"id = {_quote(task.id)}",
    ]
    if task.parent is not None:
        lines.append(f"parent = {_quote(task.parent)}")
    if task.why is not None:
        lines.append(f"why = {_quote(task.why)}")
    for key, value in (("goal", task.goal), ("kind", task.kind), ("expected", task.expected)):
        if value is not None:
            lines.append(f"{key} = {_quote(value)}")
    if task.subject is not None:
        lines.append(f"subject = {_quote(task.subject)}")
    lines.append("paths = [" + ", ".join(_quote(item) for item in task.paths) + "]")
    if task.shape is not None:
        lines.append(f"shape = {_quote(task.shape)}")
    if task.max_steps is not None:
        lines.append(f"max_steps = {task.max_steps}")
    if task.chain is not None:
        lines.append("chain = [" + ", ".join(_quote(item) for item in task.chain) + "]")
    if task.chain_why is not None:
        lines.append(f"chain_why = {_quote(task.chain_why)}")
    if task.skip_checks:
        lines.append("skip_checks = [" + ", ".join(_quote(item) for item in task.skip_checks) + "]")
    if task.skip_why is not None:
        lines.append(f"skip_why = {_quote(task.skip_why)}")
    if task.spec_why is not None:
        lines.append(f"spec_why = {_quote(task.spec_why)}")
    if task.route is not None:
        lines.append(f"route = {_quote(task.route)}")
    if task.mode != "manual":
        lines.append(f"mode = {_quote(task.mode)}")
    if task.role != "executor":
        lines.append(f"role = {_quote(task.role)}")
    if task.milestone is not None:
        lines.append(f"milestone = {_quote(task.milestone)}")
    if task.outside_plan is not None:
        lines.append(f"outside_plan = {_quote(task.outside_plan)}")
    if task.spec is not None:
        lines.append(f"spec = {_quote(task.spec)}")
    if task.spec_task is not None:
        lines.append(f"spec_task = {_quote(task.spec_task)}")
    if change is not None:
        lines.append(f"change = {_quote(str(change))}")
    if task.forbidden:
        lines.append("forbidden = [" + ", ".join(_quote(item) for item in task.forbidden) + "]")
    if task.records:
        lines.append("records = [" + ", ".join(_quote(item) for item in task.records) + "]")
    if task.self_check:
        lines.append("self_check = [" + ", ".join(_quote(item) for item in task.self_check) + "]")
    if task.repro:
        lines.append("repro = [" + ", ".join(_quote(item) for item in task.repro) + "]")
    if task.budget:
        lines += ["", "[budget]"] + [f"{key} = {value}" for key, value in task.budget.items()]
    if task.contract is not None:
        lines += ["", "[contract]"]
        for key in ("symptom", "visible", "boundaries", "missing"):
            value = getattr(task.contract, key)
            if value is not None:
                lines.append(f"{key} = {_quote(value)}")
    return "\n".join(lines) + "\n"


def _read_json(path: Path) -> dict[str, object]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise boxes.HarnessError(
            f"{path} does not parse, so what ran cannot be read: {error}"
        ) from error
    if not isinstance(data, dict):
        raise boxes.HarnessError(f"{path} is not a JSON object, so what ran cannot be read")
    return {str(key): value for key, value in data.items()}


def _relative(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def _quote(value: str) -> str:
    """A TOML basic string: a frozen task is read back by the parser that wrote it.

    A command may carry a newline (the pilot's reproduction is a small script), and a raw one
    inside a basic string makes the file unparsable — the snapshot then cannot be continued.
    """
    escaped = (
        value.replace(chr(92), chr(92) * 2)
        .replace('"', chr(92) + '"')
        .replace(chr(10), chr(92) + "n")
        .replace(chr(13), chr(92) + "r")
        .replace(chr(9), chr(92) + "t")
    )
    return '"' + escaped + '"'


def event(
    box_root: Path,
    when: datetime,
    kind: str,
    *,
    task: str,
    detail: str,
    actor: str = "augustus",
    links: tuple[str, ...] = (),
    data: dict[str, object] | None = None,
) -> None:
    """One line in the box's journal: the box does not act silently.

    A person's decision is an event too, and its actor is the person: the journal says who did
    what, so "the owner accepted it" is a fact with a name and a time, like every other.
    """
    ledger = box_root / "fasti"
    ledger.mkdir(parents=True, exist_ok=True)
    path = ledger / f"{when:%Y-%m-%d}.jsonl"
    existing = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    entry: dict[str, object] = {
        "id": f"e-{when:%Y-%m-%d}-{len(existing) + 1}",
        "type": kind,
        "at": when.isoformat().replace("+00:00", "Z"),
        "task": task,
        "actor": actor,
        "reason": detail,
        "links": list(links),
    }
    rules = doctrine.digest(box_root)
    if rules is not None:
        entry["rules"] = rules
    if data is not None:
        entry["data"] = data
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\n")


def _event(
    box_root: Path,
    when: datetime,
    kind: str,
    task: Task,
    detail: str,
    data: dict[str, object] | None = None,
) -> None:
    event(
        box_root,
        when,
        kind,
        task=task.id,
        detail=detail,
        links=(f"tasks/{task.id}.contract.toml",),
        data=data,
    )


def _identifier(value: object, path: Path) -> str:
    if isinstance(value, str) and value.strip():
        identifier = value.strip()
        if "/" not in identifier and identifier not in {".", ".."}:
            return identifier
        raise boxes.HarnessError(f"{path}: id {identifier!r} is a name, not a path")
    return path.stem


def _text(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None
