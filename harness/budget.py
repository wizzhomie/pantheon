"""What a task has spent and when it must stop: the bill across a task's dispatches, the guard
that stops a run past its ceiling, and the stop when steps make no progress.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import box as boxes
from . import (
    executor,
    roles,
)
from .mandate import (
    BOX_CHECK_FILE,
    SELF_CHECK_FILE,
    Task,
    _read_json,
)


@dataclass(frozen=True, slots=True)
class Spend:
    """What a task has already paid, read from its records: there is no counter to drift."""

    cents: float
    calls: int
    unpriced: int
    tokens: int = 0
    """Tokens in and out over every call the records show, cache reads left out (ADR-102)."""


def spent(box_root: Path, task_id: str, *, ceiling: float | None = None) -> Spend:
    """The money a task's records already show, and the billable calls that made it.

    A call that was certainly never sent (no key, a local refusal) is not spend and not a call:
    charging it at the ceiling would let one infrastructure mistake eat the task's budget. A
    call whose fate is unknown is still not free: it is counted at the box's ceiling when one
    is declared, because the only honest number for "unknown" is the most it could have been.
    """
    directory = box_root / "tabularium" / task_id
    cents = 0.0
    calls = 0
    unpriced = 0
    tokens = 0
    for record in sorted(directory.glob("proposal-*/proposal.json")):
        data = _read_json(record)
        billing = data.get("billing_status")
        if billing == "not_billed":
            continue
        calls += 1
        usage = data.get("usage")
        tokens += _counted(usage, ("prompt_tokens", "completion_tokens"))
        cost = usage.get("cost_cents") if isinstance(usage, dict) else None
        if isinstance(cost, (int, float)) and not isinstance(cost, bool):
            cents += float(cost)
        else:
            unpriced += 1
    for step in roles.kept_root(box_root, task_id):
        tokens += _counted(step.get("tokens"), ("input", "output", "cache_write"))
        cost = step.get("cost_cents")
        if isinstance(cost, (int, float)) and not isinstance(cost, bool):
            cents += float(cost)
            continue
        unpriced += 1
    for record in sorted(directory.glob("dispatch-*.json")):
        data = _read_json(record)
        verify = data.get("verify")
        review = verify.get("review") if isinstance(verify, dict) else None
        if not isinstance(review, dict):
            continue
        tokens += _counted(review, ("prompt_tokens", "completion_tokens"))
        cost = review.get("cost_cents")
        if isinstance(cost, (int, float)) and not isinstance(cost, bool):
            cents += float(cost)
            continue
        cap = data.get("review_cap")
        if isinstance(cap, (int, float)) and not isinstance(cap, bool):
            cents += float(cap)
        elif ceiling is not None:
            cents += ceiling
    if unpriced and ceiling is not None:
        # Last, so a step's unknown price is charged with the rest: an unknown is not free.
        cents += unpriced * ceiling
    return Spend(cents=round(cents, 4), calls=calls, unpriced=unpriced, tokens=tokens)


def _counted(record: object, names: tuple[str, ...]) -> int:
    """The named counters of one record, added; a counter it does not carry adds nothing."""
    if not isinstance(record, dict):
        return 0
    return sum(
        int(value)
        for name in names
        if isinstance(value := record.get(name), int) and not isinstance(value, bool)
    )


def _steps(task: Task, config: executor.ExecutorConfig) -> int | None:
    """How many calls this task may make: the lower of the task's ceiling and the box's."""
    declared = [value for value in (task.max_steps, config.max_steps) if value is not None]
    return min(declared) if declared else None


@dataclass(frozen=True, slots=True)
class Guard:
    """What is left for the next call, or why there must not be one."""

    cents: float | None
    stop: str | None = None


def _guard(box: boxes.Box, task: Task, config: executor.ExecutorConfig, directory: Path) -> Guard:
    """The questions asked before paying for another call, and the answer that stops it.

    Three facts, all read from the box's own records: how many calls were made, how much they
    cost, and whether the last two attempts failed the same visible check in the same words.
    The order is deliberate: the budget and the call count are counts, while "no progress" is
    a judgement about two runs — the counts are cheaper to be sure about.
    """
    config = executor.for_task(config, task)
    ceiling = executor.limits(config, {})[1]
    if config.billing == "subscription":
        # No money is charged, so a call without a price is not a price nobody knows.
        ceiling = None
    record = spent(box.root, task.id, ceiling=ceiling)
    steps = _steps(task, config)
    if steps is not None and record.calls >= steps:
        return Guard(
            None,
            f"the task allows {steps} call(s) and has already made {record.calls}: nothing was "
            "asked again",
        )
    tokens_stop = _token_stop(task, config, record)
    if tokens_stop is not None:
        return Guard(None, tokens_stop)
    declared = task.budget.get("max_cents")
    box_cap = config.max_cents
    limit: float | None = None
    if declared is not None:
        limit = float(declared)
    if box_cap is not None:
        limit = float(box_cap) if limit is None else min(limit, float(box_cap))
    cents: float | None = None
    if limit is not None:
        left = limit - record.cents
        if left <= 0:
            if declared is not None and (box_cap is None or float(declared) <= float(box_cap)):
                source = f"the task declared {declared:g} cents"
            elif declared is not None:
                source = f"the box allows {box_cap:g} cents (the task asked {declared:g})"
            else:
                source = f"the box declares {box_cap:g} cents"
            if record.unpriced:
                at = f" at {ceiling:g} cents" if ceiling is not None else ""
                unknown = f"; {record.unpriced} call(s) reported no price and were charged{at}"
            else:
                unknown = ""
            return Guard(
                None,
                f"{source} and its records already show "
                f"{record.cents:.2f} cents over {record.calls} call(s){unknown}: nothing was "
                "asked again — raise the limit if this is a deliberate decision",
            )
        cents = left
    progress = _no_progress(directory)
    if progress is not None:
        return Guard(None, progress)
    return Guard(cents)


def _token_stop(task: Task, config: executor.ExecutorConfig, record: Spend) -> str | None:
    """The token budget, the same way as the money: the lower of the task's and the box's."""
    declared = task.budget.get("max_tokens")
    limits = [value for value in (declared, config.max_tokens) if value is not None]
    if not limits:
        return None
    limit = min(limits)
    if record.tokens < limit:
        return None
    source = (
        f"the task declared {limit} tokens"
        if declared is not None and declared == limit
        else f"the box allows {limit} tokens"
    )
    return (
        f"{source} and its records already show {record.tokens} tokens over {record.calls} "
        "call(s): nothing was asked again — raise the limit if this is a deliberate decision"
    )


def _no_progress(directory: Path) -> str | None:
    """Whether the last two applied attempts failed the same check in the same words.

    The signal is deterministic and narrow: the same exit code and the same tail twice, read
    from the attempts themselves rather than from the dispatch records, because an attempt has
    its own number and cannot be overwritten by a second dispatch in the same second. A visible
    check that passes is not this: the model saw it pass, so it is not stuck against the thing
    it can see, and the verdict is still the hidden check's to decide.

    The box's own checks count the same way, because they are now part of what a step is shown:
    two answers that leave the same project checks red are two answers that did not move the
    tree, whatever the sentence the task names says.
    """
    if not directory.is_dir():
        return None
    attempts = [child for child in directory.iterdir() if child.is_dir() and child.name.isdigit()]
    attempts.sort(key=lambda child: int(child.name))
    if len(attempts) < 2:
        return None
    last_two = attempts[-2:]
    checks: list[dict[str, object]] = []
    for attempt in last_two:
        path = attempt / SELF_CHECK_FILE
        if not path.is_file():
            checks = []
            break
        check = _read_json(path)
        if check.get("status") != "failed":
            checks = []
            break
        checks.append(check)
    if checks:
        first, second = checks
        codes = (first.get("exit_code"), second.get("exit_code"))
        tails = (first.get("tail"), second.get("tail"))
        if (
            isinstance(codes[0], int)
            and codes[0] == codes[1]
            and isinstance(tails[0], str)
            and tails[0] == tails[1]
        ):
            return (
                "the last two attempts failed the visible check with the same exit code and the "
                "same words: another call would pay for an answer that is not moving"
            )
    box_checks: list[dict[str, object]] = []
    for attempt in last_two:
        path = attempt / BOX_CHECK_FILE
        if not path.is_file():
            return None
        record = _read_json(path)
        if record.get("status") != "failed":
            return None
        box_checks.append(record)
    failed = [record.get("failed") for record in box_checks]
    if (
        isinstance(failed[0], list)
        and failed[0]
        and failed[0] == failed[1]
    ):
        return (
            "the last two attempts left the box's own checks failing at the same check(s) "
            f"({', '.join(str(item) for item in failed[0])}): another call would pay for an "
            "answer that is not moving"
        )
    return None
