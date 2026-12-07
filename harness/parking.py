"""A task set aside and changed: parking, amendments and the successor a changed task gets.
Resuming a parked task is a dispatch, and stays in Augustus.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from . import box as boxes
from .mandate import (
    BUDGET_KEYS,
    SNAPSHOT_FILE,
    Task,
    _event,
    read_task,
    task_text,
)

PARKED_FILE = "parked.json"
AMENDMENT_FILE = "amendment.json"
AMENDMENTS_FILE = "amendments.json"


@dataclass(frozen=True, slots=True)
class Amendment:
    """A successor task and the difference the box recorded between it and its parent."""

    parent: Task
    child: Task
    changes: tuple[dict[str, object], ...]
    record: Path


def _iso(when: datetime) -> str:
    return when.isoformat().replace("+00:00", "Z")


def _parked(box_root: Path, task_id: str) -> dict[str, object] | None:
    """The park record, when the task was set aside: the box refuses to run it again."""
    path = box_root / "tabularium" / task_id / PARKED_FILE
    if not path.is_file():
        return None
    try:
        data: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"why": "the park record cannot be read"}
    return data if isinstance(data, dict) else {"why": "the park record is not an object"}


def _successor_id(box_root: Path, parent_id: str) -> str:
    """The next free ``<parent>-b`` name: a chain is readable without a registry."""
    base = f"{parent_id}-b"
    candidate = base
    number = 2
    while (box_root / "tabularium" / candidate).exists() or (
        box_root / "mandata" / f"{candidate}.toml"
    ).exists():
        candidate = f"{base}{number}"
        number += 1
    return candidate


def change_line(change: dict[str, object]) -> str:
    def show(value: object) -> str:
        if value is None:
            return "none"
        if isinstance(value, list):
            return ", ".join(str(item) for item in value) or "none"
        return str(value)

    return f"{change.get('field')}: {show(change.get('before'))} -> {show(change.get('after'))}"


def _task_changes(before: Task, after: Task) -> list[dict[str, object]]:
    """What an amendment changed, in the three things a task envelope can widen."""
    changes: list[dict[str, object]] = []
    if before.paths != after.paths:
        changes.append(
            {"field": "paths", "before": list(before.paths), "after": list(after.paths)}
        )
    for key in sorted(set(before.budget) | set(after.budget)):
        if before.budget.get(key) != after.budget.get(key):
            changes.append(
                {
                    "field": f"budget.{key}",
                    "before": before.budget.get(key),
                    "after": after.budget.get(key),
                }
            )
    if before.max_steps != after.max_steps:
        changes.append(
            {
                "field": "max_steps",
                "before": before.max_steps,
                "after": after.max_steps,
            }
        )
    if before.shape != after.shape:
        changes.append(
            {"field": "shape", "before": before.shape, "after": after.shape}
        )
    return changes


def _append_acta_line(box_root: Path, task_id: str, line: str) -> None:
    """Say it in the task's acta too, when that acta exists: the summary must not go stale."""
    acta = sorted((box_root / "acta").glob(f"*-{task_id}.md"))
    if not acta:
        return
    with acta[-1].open("a", encoding="utf-8") as handle:
        handle.write(f"\n{line}\n")


def _amendment(directory: Path) -> dict[str, object] | None:
    """The successor's own record: what it changed from its parent, if it amended anything."""
    path = directory / AMENDMENT_FILE
    if not path.is_file():
        return None
    try:
        data: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _amendments(box_root: Path, task_id: str) -> dict[str, object] | None:
    path = box_root / "tabularium" / task_id / AMENDMENTS_FILE
    if not path.is_file():
        return None
    try:
        data: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _reason(value: str | None, command: str) -> str:
    reason = (value or "").strip()
    if not reason:
        raise boxes.HarnessError(f"{command} needs --why: a change nobody explained is a rewrite")
    return reason


def amend(
    box: boxes.Box,
    task_id: str,
    *,
    why: str | None,
    add_paths: tuple[str, ...] = (),
    budget: dict[str, int] | None = None,
    max_steps: int | None = None,
    when: datetime | None = None,
) -> Amendment:
    """Write a successor task that names its parent, the reason and the difference.

    The parent is never edited: its record already says what ran and what it concluded. The
    successor gets its own id, its own frozen snapshot and one amendment record; the parent
    gets an event and a line in its acta. A call that changes nothing is refused, because an
    empty successor is a second name for the same task.
    """
    reason = _reason(why, "amend")
    stamp = (when or datetime.now(UTC)).replace(microsecond=0)
    directory = box.root / "tabularium" / task_id
    snapshot = directory / SNAPSHOT_FILE
    if not snapshot.is_file():
        raise boxes.HarnessError(
            f"{task_id}: no {SNAPSHOT_FILE} in {directory}: there is no frozen task to amend. "
            "`pantheon dispatch` freezes the task when it runs it; amend reads that record."
        )
    parent = read_task(snapshot)
    added = tuple(item.strip() for item in add_paths if item.strip())
    if len(added) != len(add_paths):
        raise boxes.HarnessError("amend: --add-path needs a path, not an empty string")
    paths = tuple(dict.fromkeys((*parent.paths, *added)))
    new_budget = dict(parent.budget)
    for key, value in (budget or {}).items():
        if key not in BUDGET_KEYS:
            raise boxes.HarnessError(
                f"amend: budget.{key} is not one of {', '.join(sorted(BUDGET_KEYS))}"
            )
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise boxes.HarnessError(f"amend: budget.{key} must be a positive whole number")
        new_budget[key] = value
    if max_steps is not None and max_steps <= 0:
        raise boxes.HarnessError("amend: --max-steps must be a positive whole number")
    steps = parent.max_steps if max_steps is None else max_steps
    candidate = replace(parent, paths=paths, budget=new_budget, max_steps=steps)
    changes = _task_changes(parent, candidate)
    if not changes:
        raise boxes.HarnessError(
            "nothing changes: add a path, a budget or a call ceiling, or amend nothing — an "
            "empty successor would be the same task under a second name"
        )
    child_id = _successor_id(box.root, parent.id)
    child_dir = box.root / "tabularium" / child_id
    child_dir.mkdir(parents=True, exist_ok=False)
    change: Path | None = None
    if parent.change is not None and parent.change.is_file():
        change = child_dir / "change.diff"
        change.write_bytes(parent.change.read_bytes())
    mandata = box.root / "mandata"
    mandata.mkdir(parents=True, exist_ok=True)
    child_path = mandata / f"{child_id}.toml"
    child = replace(
        candidate,
        path=child_path,
        id=child_id,
        parent=parent.id,
        why=reason,
        change=change,
    )
    header = [
        "# Frozen by `pantheon amend`: the successor task these artifacts belong to.",
        "# `pantheon resume` reads this file; the parent keeps its own frozen record.",
    ]
    (child_dir / SNAPSHOT_FILE).write_text(
        "\n".join(header) + "\n" + task_text(child, change=change), encoding="utf-8"
    )
    child_path.write_text(task_text(child, change=change), encoding="utf-8")
    amendment = {
        "parent": parent.id,
        "child": child_id,
        "why": reason,
        "at": _iso(stamp),
        "changes": changes,
    }
    record = child_dir / AMENDMENT_FILE
    record.write_text(json.dumps(amendment, indent=2) + "\n", encoding="utf-8")
    chain_path = directory / AMENDMENTS_FILE
    chain: dict[str, object] = _amendments(box.root, parent.id) or {"children": []}
    children = chain.get("children")
    if not isinstance(children, list):
        children = []
    children.append({"id": child_id, "why": reason, "at": _iso(stamp)})
    chain["children"] = children
    chain_path.write_text(json.dumps(chain, indent=2) + "\n", encoding="utf-8")
    _event(
        box.root,
        stamp,
        "task.amended",
        parent,
        f"replaced by {child_id}: {reason}",
        data={"child": child_id, "why": reason, "changes": changes},
    )
    _append_acta_line(box.root, parent.id, f"- replaced by {child_id}: {reason}")
    return Amendment(parent=parent, child=child, changes=tuple(changes), record=record)


def park(
    box: boxes.Box,
    task_id: str,
    *,
    why: str | None,
    when: datetime | None = None,
) -> dict[str, object]:
    """Set a task aside with a reason; it stays readable, and no dispatch may run it.

    Parking is not deletion: the record keeps the work and the reason it stopped, and the way
    back is a successor (``amend``), not a quiet un-park of the same task.
    """
    reason = _reason(why, "park")
    stamp = (when or datetime.now(UTC)).replace(microsecond=0)
    directory = box.root / "tabularium" / task_id
    snapshot = directory / SNAPSHOT_FILE
    if not snapshot.is_file():
        raise boxes.HarnessError(
            f"{task_id}: no {SNAPSHOT_FILE} in {directory}: there is no task to park. "
            "A task is known by its frozen record; park cannot invent one."
        )
    task = read_task(snapshot)
    record: dict[str, object] = {"task": task.id, "why": reason, "at": _iso(stamp)}
    (directory / PARKED_FILE).write_text(
        json.dumps(record, indent=2) + "\n", encoding="utf-8"
    )
    _event(box.root, stamp, "task.parked", task, reason)
    _append_acta_line(box.root, task.id, f"- parked: {reason}")
    return record
