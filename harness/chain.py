"""The preparation before the executor: the explorer reads, the censor checks the reading, and
what they found is handed to the executor as a brief, inside the task's money.
"""

from __future__ import annotations

from pathlib import Path

from . import (
    aurelius,
    container,
    executor,
    roles,
)
from . import box as boxes
from .budget import (
    _guard,
)
from .mandate import (
    ChainOutcome,
    ChainStep,
    Dispatch,
    Task,
)


def _contract_points(task: Task) -> tuple[tuple[str, str], ...]:
    """The four contract points as words; a point left out is absent, not empty."""
    contract = task.contract
    if contract is None:
        return ()
    points: list[tuple[str, str]] = []
    for key in ("symptom", "visible", "boundaries", "missing"):
        value = getattr(contract, key)
        if value:
            points.append((key, value))
    return tuple(points)


CHAIN_POINT_TITLES = {
    "symptom": "Симптом: что болит сейчас",
    "visible": "Что видно, когда готово",
    "boundaries": "Границы: что не меняется",
    "missing": "Чего мы не знаем",
}


CHAIN_SAID_LIMIT = 160

CHAIN_CONTEXT_HEAD = "## Разведка: отчёт Explorator'а до правки"


def _with_exploration(payload: dict[str, object], step: ChainStep | None) -> dict[str, object]:
    """The pack the executor gets, plus the Explorator's report when the orchestrator asked one."""
    if step is None:
        return payload
    lines = payload.get("lines")
    kept = [str(item) for item in lines] if isinstance(lines, list) else []
    return {**payload, "lines": [*kept, "", CHAIN_CONTEXT_HEAD, step.report]}


def _chain_brief(box: boxes.Box, task: Task, role: str) -> str:
    """What a declared step is told: the contract's words and the paths, nothing else.

    No repro and no self-check: the model never sees the box's own check (ADR-040), and a step
    that knew it would report what the check wants instead of what the defect is.
    """
    lines = [
        f"Коробка {box.name}, задача {task.id} ({task.kind or 'вид не назван'}).",
        f"Твоя роль в этой цепочке: {role}.",
        "",
        "## Цель задачи",
        task.goal or "не названа",
    ]
    points = dict(_contract_points(task))
    if task.expected and "visible" not in points:
        points["visible"] = task.expected
    for key, title in CHAIN_POINT_TITLES.items():
        value = points.get(key)
        if value:
            lines += ["", f"## {title}", value]
    if task.paths:
        lines += ["", "## Границы по путям", ", ".join(task.paths)]
    return "\n".join(lines)





def _preparation_overrun(box: boxes.Box, task: Task, role: str) -> list[str]:
    """The reader's bill against its quarter: a soft limit that is named when it is crossed."""
    room = _preparation_cap(task)
    if room is None:
        return []
    spent = _preparation_spent(box, task)
    if spent <= room:
        return []
    return [
        f"the {role} overran its quarter: the readers spent {spent:.2f} of {room} cents; the "
        "repair keeps only what is left"
    ]


def _reader_allowed(box: boxes.Box, task: Task, role: str, notes: list[str]) -> bool:
    """Whether the reader may take another paid call: yes while the quarter is not spent.

    A declared reader that is refused here is not optional, only unaffordable: the caller
    returns the run instead of closing it without the report the route promised.
    """
    room = _preparation_cap(task)
    if room is None:
        return True
    spent = _preparation_spent(box, task)
    if spent < room:
        return True
    notes.append(
        f"the {role} is skipped: the readers have already spent {spent:.2f} of their {room} "
        f"cents (a quarter of the task's {task.budget.get('max_cents')}), so the change keeps "
        "the rest"
    )
    return False


def _preparation_cap(task: Task) -> int | None:
    """A quarter of the task's money: the most the readers may take before the repair gets it.

    The readers are useful and optional; the change is neither. A task that declares
    ``max_cents = 8`` and lets the Explorator spend 4.46 of it has bought a reading and no
    repair — that is the arithmetic this floor exists to stop. The limit is soft: a reader that
    crosses it in one call is recorded, not refused, because the money is already spent.
    """
    declared = task.budget.get("max_cents")
    return None if declared is None else max(1, declared // 4)


def _preparation_spent(box: boxes.Box, task: Task) -> float:
    """What the readers have already cost: the kept steps' own bills, summed."""
    total = 0.0
    for report in roles.kept(box, task.id):
        cents = report.get("cost_cents")
        if isinstance(cents, (int, float)) and not isinstance(cents, bool):
            total += float(cents)
    return total


def _chain_config(
    executor_config: executor.ExecutorConfig | None, box: boxes.Box
) -> executor.ExecutorConfig:
    """The box's executor as the steps around the repair read it: the same declaration."""
    return executor_config or executor.read_config(box.root / executor.PROFILE_FILE)


def _chain_files(box: boxes.Box, change: Path) -> tuple[str, ...]:
    """The paths a step reads itself, named the way the container sees them."""
    try:
        inside = change.relative_to(box.root / "tabularium")
    except ValueError:
        return ()
    return (f"{container.TABULARIUM_MOUNT}/{inside.as_posix()}",)


def _censor_reading(box: boxes.Box, change: Path) -> str:
    """Where the Censor finds the change, and what he is asked to say about it."""
    files = _chain_files(box, change)
    where = files[0] if files else "нет файла дифа: сверяй по проекту"
    return "\n".join(
        [
            "",
            "## Что ты читаешь",
            f"Диф применённой правки: {where}",
            f"Проект (только чтение): {container.PROJECT_MOUNT}",
            "",
            "## Что от тебя нужно",
            "Одна фраза: «сходится» или «не сходится», и с чем именно ты сверял — контракт, "
            "отчёт Explorator'а, диф. «Не сходится» останавливает прогон до проверок.",
        ]
    )


def _censure(
    box: boxes.Box,
    task: Task,
    change: Path | None,
    explained: ChainStep | None,
    directory: Path,
    executor_config: executor.ExecutorConfig | None,
    notes: list[str],
) -> ChainOutcome:
    """The Censor reads the applied change: his word stops the run, or the record shows he agreed.

    The step stands between the write gate and the checks: reading a change that already passed
    is a review nobody can act on.
    """
    if change is None:
        notes.append(
            "the Censor was declared, but this run applied no change for him to read: the step "
            "was not asked, and nothing around the repair stands"
        )
        return ChainOutcome(None)
    guard = _guard(box, task, _chain_config(executor_config, box), directory)
    if guard.stop is not None:
        return ChainOutcome(None, stop=guard.stop)
    try:
        answer = roles.ask(
            box,
            "censor",
            task.id,
            _chain_brief(box, task, "censor") + _censor_reading(box, change),
            previous=None if explained is None else explained.report,
            files=_chain_files(box, change),
        )
    except boxes.HarnessError as error:
        notes.append(f"the declared Censor step left no report: {error}")
        return ChainOutcome(None, refusal=f"no report: {error}")
    step = _chain_step(answer)
    notes.append(f"chain: {_chain_line(step)}")
    if _censored_refusal(step.report):
        notes.append(f"the Censor says the change does not add up to the contract: {step.report}")
        return ChainOutcome(step, refusal="does not add up")
    return ChainOutcome(step)


def _chain_step(report: roles.Report) -> ChainStep:
    """One answer as the record keeps it: the role, the words, the money, the time."""
    return ChainStep(
        role=report.role,
        step=report.step,
        report=report.report,
        tokens=report.tokens,
        cost_cents=report.cost_cents,
        seconds=report.seconds,
        saved=report.saved,
    )


def _chain_money(step: ChainStep) -> str:
    return "price not reported" if step.cost_cents is None else f"{step.cost_cents:.2f} cents"


def _kept_steps(kept: tuple[dict[str, object], ...]) -> tuple[ChainStep, ...]:
    """The saved steps as the record keeps them: read from files, so a missing step is visible."""
    steps: list[ChainStep] = []
    for item in kept:
        tokens_raw = item.get("tokens")
        tokens = (
            {
                str(key): int(value)
                for key, value in tokens_raw.items()
                if isinstance(value, int) and not isinstance(value, bool)
            }
            if isinstance(tokens_raw, dict)
            else {}
        )
        cost_raw = item.get("cost_cents")
        seconds_raw = item.get("seconds")
        step_raw = item.get("step")
        steps.append(
            ChainStep(
                role=str(item.get("role") or ""),
                step=int(step_raw)
                if isinstance(step_raw, int) and not isinstance(step_raw, bool)
                else 0,
                report=str(item.get("report") or ""),
                tokens=tokens,
                cost_cents=float(cost_raw)
                if isinstance(cost_raw, (int, float)) and not isinstance(cost_raw, bool)
                else None,
                seconds=float(seconds_raw)
                if isinstance(seconds_raw, (int, float)) and not isinstance(seconds_raw, bool)
                else 0.0,
                saved=Path(str(item.get("saved") or "")),
            )
        )
    return tuple(steps)


def _chain_line(step: ChainStep) -> str:
    """One step as one line: who, what it cost, what it said, and where the whole answer is kept."""
    tokens = (
        " ".join(f"{key} {value}" for key, value in sorted(step.tokens.items()))
        if step.tokens
        else "tokens not reported"
    )
    said = " ".join(step.report.split())
    excerpt = said if len(said) <= CHAIN_SAID_LIMIT else said[: CHAIN_SAID_LIMIT - 1] + "…"
    return (
        f"{step.role} step {step.step}: {_chain_money(step)}, {tokens}, {step.seconds:.1f} s — "
        f"{excerpt or 'nothing said'} (report {step.saved.name})"
    )


def _chain_route_line(result: Dispatch) -> str:
    """The declared route as one line: the orchestrator's decision, or the absence of one."""
    task = result.task
    chain = task.chain
    if chain is None:
        return "not declared — the repair alone, and the record says what that left unasked"
    if not chain:
        return f"empty — {task.chain_why or 'no reason recorded'}"
    steps = [name for name in ("explorator",) if name in chain]
    steps.append("run")
    steps += [name for name in ("censor",) if name in chain]
    why = f" — {task.chain_why}" if task.chain_why else ""
    return " → ".join(steps) + why


def _chain_unknowns(result: Dispatch) -> list[str]:
    """What the declared route left unsaid: a step with no report is not a step taken."""
    if "run" not in result.stages:
        return []
    task = result.task
    if task.chain is None:
        return [
            "the orchestrator declared no chain: which steps the repair needed was not said, so "
            "only the repair was asked"
        ]
    ran = {step.role for step in result.chain}
    return [
        f"the declared {role} step left no report: the route says it ran, the files do not"
        for role in task.chain
        if role not in ran
    ]


def _censored_refusal(report: str) -> bool:
    """Whether the Censor said the change does not add up to the contract it was given."""
    return "не сходится" in report.casefold()


def _check_architecture(box: boxes.Box, tool: str | None) -> aurelius.Result:
    model = box.project / aurelius.MODEL_FILE
    if not model.is_file():
        return aurelius.Result(
            status="unchecked",
            kept=0,
            broken=0,
            tool="",
            version="",
            directory=box.root / "tabularium" / "aurelius",
            exit_code=2,
            digest="",
            notes=[f"no {aurelius.MODEL_FILE} in the project: the architecture was not checked"],
        )
    return aurelius.check(box.root, box.project, aurelius.read_model(model), tool=tool)
