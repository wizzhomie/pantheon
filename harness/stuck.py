"""Where the box's work gets stuck: every dispatch record, read for the stage it stopped at.

A task's record already says how far it went: whether a call was made, what the executor
answered, whether the gate applied the change, whether the reproduction and the verification
passed, whether the commit was made. Read one by one, those are stories; counted together they
answer the question a harness is tuned by: *at which stage, and for what reason, does the work
stop, and what did that cost*. Without that count a change to the harness (a brief for the
executor, a new check) cannot be told from noise.

The report reads only. It does not write a digest or a cache: two runs over the same records give
the same answer, and a record that cannot be read is counted, not skipped silently.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import box as boxes

STAGES = (
    "before the call",
    "executor",
    "honesty gate",
    "gate",
    "self-check",
    "verify",
    "commit",
    "other",
)
"""The order a dispatch goes through; a stop is placed at the first stage that did not pass."""
PASSED = {
    "executor": {"ok", "done"},
    "gate": {"applied"},
    "self-check": {"passed"},
    "verify": {"pass"},
    "commit": {"made"},
}
STAMP = re.compile(r"dispatch-(\d{8}T\d{6}Z)\.json$")
TOP_REASONS = 5
REPEATED = 3
"""A task that stopped this many times is named: the same wall hit again is the cheapest fix."""
REASON_WIDTH = 90
ENOUGH = 30
"""Below this many dispatches on a side, a difference in shares is not read as an effect."""
HANDED = "the route was declared, so this run does not close"
"""A step route returns on purpose: the next step answers it. That is the flow, not a stop."""
HONESTY = "the honesty gate refused the change: "
WRITE_GATE = "the write gate refused the change: "


@dataclass(frozen=True, slots=True)
class Stop:
    """One dispatch that did not close: where, why, and what it had cost."""

    task: str
    stamp: str
    stage: str
    reason: str
    cents: float


@dataclass(frozen=True, slots=True)
class Outcome:
    """One dispatch as the knowledge split counts it: was the graph's line in its context."""

    stamp: str
    told: bool
    result: str
    cents: float
    model: bool = True
    """False when the executor was a stub (a patch written in advance): it reads no context."""


@dataclass(frozen=True, slots=True)
class Side:
    """One side of the split: how many dispatches, how they ended, what they cost."""

    name: str
    dispatches: int
    closed: int
    stopped: int
    handed: int
    cents: float

    def json(self) -> dict[str, object]:
        return {
            "side": self.name,
            "dispatches": self.dispatches,
            "closed": self.closed,
            "stopped": self.stopped,
            "handed": self.handed,
            "cents": self.cents,
        }


@dataclass(slots=True)
class Report:
    """Every dispatch record of a box in a window, sorted into closed and stopped."""

    box: str
    since: str | None
    records: int = 0
    closed: int = 0
    handed: int = 0
    unreadable: list[str] = field(default_factory=list)
    stops: list[Stop] = field(default_factory=list)
    tasks: set[str] = field(default_factory=set)
    first: str | None = None
    last: str | None = None
    cents: float = 0.0
    outcomes: list[Outcome] = field(default_factory=list)

    @property
    def stopped_cents(self) -> float:
        return round(sum(stop.cents for stop in self.stops), 4)

    def by_stage(self) -> list[tuple[str, int, float]]:
        counts: Counter[str] = Counter(stop.stage for stop in self.stops)
        cents: dict[str, float] = {}
        for stop in self.stops:
            cents[stop.stage] = cents.get(stop.stage, 0.0) + stop.cents
        return [(stage, counts[stage], round(cents[stage], 4)) for stage in STAGES if counts[stage]]

    def reasons(self, stage: str) -> list[tuple[str, int]]:
        counts = Counter(key(stop.reason) for stop in self.stops if stop.stage == stage)
        return sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:TOP_REASONS]

    def distinct(self, stage: str) -> int:
        """How many different reasons a stage has: the shown top may be a small part of them."""
        return len({key(stop.reason) for stop in self.stops if stop.stage == stage})

    def knowledge_split(self) -> tuple[str | None, list[Side]]:
        """Dispatches told the graph's line against those not told, in the same period, and those
        before the line existed: the period matters, because the box and the tasks changed too."""
        asked = [outcome for outcome in self.outcomes if outcome.model]
        told = [outcome.stamp for outcome in asked if outcome.told]
        if not told:
            return None, []
        since = min(told)
        groups = {
            "with the line": [o for o in asked if o.told],
            "without, same period": [o for o in asked if not o.told and o.stamp >= since],
            "before the line": [o for o in asked if o.stamp < since],
        }
        sides = []
        for name, group in groups.items():
            if not group:
                continue
            sides.append(
                Side(
                    name,
                    len(group),
                    sum(1 for o in group if o.result == "closed"),
                    sum(1 for o in group if o.result == "stopped"),
                    sum(1 for o in group if o.result == "handed"),
                    round(sum(o.cents for o in group), 4),
                )
            )
        return since, sides

    @property
    def stubbed(self) -> int:
        return sum(1 for outcome in self.outcomes if not outcome.model)

    def repeated(self) -> list[tuple[str, int, str]]:
        counts = Counter(stop.task for stop in self.stops)
        out = []
        for task, count in counts.items():
            if count >= REPEATED:
                last = max((s for s in self.stops if s.task == task), key=lambda s: s.stamp)
                out.append((task, count, last.stage))
        return sorted(out, key=lambda item: (-item[1], item[0]))


def collect(box: boxes.Box, days: int | None = None, now: datetime | None = None) -> Report:
    """Read every dispatch record of the box, or those of the last ``days`` days."""
    since = None
    if days is not None:
        since = ((now or datetime.now(UTC)) - timedelta(days=days)).strftime("%Y%m%dT%H%M%SZ")
    report = Report(box=box.name, since=since)
    for path in sorted((box.root / "tabularium").glob("*/dispatch-*.json")):
        match = STAMP.search(path.name)
        if match is None:
            continue
        stamp = match.group(1)
        if since is not None and stamp < since:
            continue
        relative = str(path.relative_to(box.root))
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            report.unreadable.append(relative)
            continue
        if not isinstance(data, dict):
            report.unreadable.append(relative)
            continue
        report.records += 1
        task = str(data.get("task") or path.parent.name)
        report.tasks.add(task)
        report.first = stamp if report.first is None else min(report.first, stamp)
        report.last = stamp if report.last is None else max(report.last, stamp)
        cents = _cents(data)
        report.cents = round(report.cents + cents, 4)
        stop = stage_of(data, box.root)
        if stop is None:
            report.closed += 1
            result = "closed"
        elif stop[0] == "handed on":
            report.handed += 1
            result = "handed"
        else:
            report.stops.append(Stop(task, stamp, stop[0], stop[1], cents))
            result = "stopped"
        report.outcomes.append(Outcome(stamp, _told(data), result, cents, not _stub(data)))
    return report


def stage_of(data: dict[str, object], root: Path) -> tuple[str, str] | None:
    """The first stage this dispatch did not pass, with its reason; None if it closed."""
    if data.get("state") == "closed" and data.get("exit_code") in (0, None):
        return None
    note = _last_note(data)
    if HANDED in note:
        return "handed on", note
    executor = _part(data, "executor")
    if executor is None:
        reason = data.get("stop_reason") or note or str(data.get("state") or "")
        return "before the call", str(reason)
    if str(executor.get("status") or "") in PASSED["executor"] and note.startswith(HONESTY):
        return "honesty gate", note[len(HONESTY) :]
    for stage, name, field_name in (
        ("executor", "executor", "reason"),
        ("gate", "attempt", "reason"),
        ("self-check", "self_check", "tail"),
        ("verify", "verify", None),
        ("commit", "commit", "reason"),
    ):
        part = _part(data, name)
        if part is None:
            continue
        status = str(part.get("status") or "")
        if status in PASSED[stage]:
            continue
        if stage == "gate" and note.startswith(WRITE_GATE):
            return stage, note[len(WRITE_GATE) :]
        if stage == "verify":
            if data.get("failure_class"):
                return stage, note or _verdict_reason(part, root) or status
            return stage, _verdict_reason(part, root) or status
        text = str(part.get(field_name) or "") if field_name else ""
        if stage == "self-check":
            text = text.strip().splitlines()[-1] if text.strip() else ""
        return stage, text or status
    return "other", note or str(data.get("state") or "not closed")


def key(reason: str) -> str:
    """A reason as a group: the boilerplate prefix and the numbers that vary are taken out."""
    text = re.sub(r"^(failed: )?the executor failed: ", "", reason.strip())
    text = re.sub(r"\d+(?:\.\d+)?", "#", text)
    text = re.sub(r"\s+", " ", text)
    return text if len(text) <= REASON_WIDTH else text[: REASON_WIDTH - 1] + "…"


def render(report: Report) -> list[str]:
    """The report for a person: totals, then stages in order, then the walls hit again."""
    window = f"since {_day(report.since)}" if report.since else "all records"
    lines = [f"stuck {report.box}: {window}"]
    if report.records == 0:
        lines.append("  no dispatch records here")
        lines.extend(_unreadable(report))
        return lines
    stopped = len(report.stops)
    lines.append(
        f"  {report.records} dispatches of {len(report.tasks)} tasks, "
        f"{_day(report.first)} … {_day(report.last)}: {report.closed} closed, {stopped} stopped "
        f"({_share(stopped, report.records)})"
        + (f", {report.handed} handed to their next step" if report.handed else "")
    )
    lines.append(
        f"  spent {report.cents:.2f} cents in all, {report.stopped_cents:.2f} on work that stopped"
    )
    for stage, count, cents in report.by_stage():
        lines.append("")
        lines.append(f"  {stage}: {count} ({_share(count, stopped)} of stops), {cents:.2f} cents")
        shown = report.reasons(stage)
        for reason, times in shown:
            lines.append(f"    {times:>3} × {reason}")
        hidden = count - sum(times for _reason, times in shown)
        if hidden:
            lines.append(
                f"    … and {hidden} more, {report.distinct(stage) - len(shown)} different reasons "
                "(--json lists each)"
            )
    since, sides = report.knowledge_split()
    if since is None and report.stubbed and any(o.told for o in report.outcomes):
        lines.append("")
        lines.append(
            "  the graph's line: only stub executors were told it so far, and a stub reads "
            "nothing: no measure yet"
        )
    if since is not None:
        lines.append("")
        lines.append(f"  the graph's line in the executor's context, first on {_day(since)}:")
        for side in sides:
            lines.append(
                f"    {side.name:<21} {side.dispatches:>4} dispatches: {side.closed} closed, "
                f"{side.stopped} stopped ({_share(side.stopped, side.dispatches)}), "
                f"{side.cents / side.dispatches:.2f} cents each"
            )
        if report.stubbed:
            lines.append(
                f"    left out: {report.stubbed} dispatches by a stub executor, which reads nothing"
            )
        thin = [side for side in sides if side.dispatches < ENOUGH]
        if thin:
            lines.append(
                f"    too few to tell an effect: {', '.join(side.name for side in thin)} under "
                f"{ENOUGH} dispatches"
            )
    repeated = report.repeated()
    if repeated:
        lines.append("")
        lines.append(f"  stopped {REPEATED} times or more:")
        for task, count, stage in repeated:
            lines.append(f"    {count:>3} × {task} (last at {stage})")
    lines.extend(_unreadable(report))
    return lines


def as_json(report: Report) -> dict[str, object]:
    return {
        "box": report.box,
        "since": report.since,
        "records": report.records,
        "tasks": len(report.tasks),
        "first": report.first,
        "last": report.last,
        "closed": report.closed,
        "stopped": len(report.stops),
        "handed": report.handed,
        "cents": report.cents,
        "stopped_cents": report.stopped_cents,
        "stages": [
            {"stage": stage, "stops": count, "cents": cents, "reasons": report.reasons(stage)}
            for stage, count, cents in report.by_stage()
        ],
        "repeated": [
            {"task": task, "stops": count, "last_stage": stage}
            for task, count, stage in report.repeated()
        ],
        "stops": [
            {
                "task": s.task,
                "stamp": s.stamp,
                "stage": s.stage,
                "reason": s.reason,
                "cents": s.cents,
            }
            for s in report.stops
        ],
        "knowledge": {
            "since": report.knowledge_split()[0],
            "sides": [side.json() for side in report.knowledge_split()[1]],
            "enough": ENOUGH,
            "stubbed": report.stubbed,
        },
        "unreadable": report.unreadable,
    }


def _part(data: dict[str, object], name: str) -> dict[str, object] | None:
    value = data.get(name)
    return value if isinstance(value, dict) else None


def _stub(data: dict[str, object]) -> bool:
    """An executor that replays a patch written in advance: no model read the context."""
    executor = _part(data, "executor")
    return executor is not None and executor.get("model") == "stub"


def _told(data: dict[str, object]) -> bool:
    """Was the graph's line in what the executor was told (the context pack's ``knowledge``)."""
    context = _part(data, "context")
    known = context.get("knowledge") if context is not None else None
    return isinstance(known, dict) and bool(known.get("line"))


def _last_note(data: dict[str, object]) -> str:
    notes = data.get("notes")
    if isinstance(notes, list) and notes:
        return str(notes[-1])
    return ""


def _cents(data: dict[str, object]) -> float:
    spent = _part(data, "spent")
    if spent is None:
        return 0.0
    try:
        return float(spent.get("total_cents") or 0)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.0


def _verdict_reason(verify: dict[str, object], root: Path) -> str:
    """The verdict's own reasons, read from its report; the box path is resolved in this box."""
    report = str(verify.get("report") or "")
    if not report:
        return ""
    path = Path(report)
    if "tabularium/" in report:
        path = root / ("tabularium/" + report.split("tabularium/", 1)[1])
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return ""
    verdict = data.get("verdict") if isinstance(data, dict) else None
    reasons = verdict.get("reasons") if isinstance(verdict, dict) else None
    if not isinstance(reasons, list):
        return ""
    parts = [
        str(item.get("detail") or item.get("code") or "")
        for item in reasons
        if isinstance(item, dict)
    ]
    return "; ".join(part for part in parts if part)


def _unreadable(report: Report) -> list[str]:
    if not report.unreadable:
        return []
    return ["", f"  {len(report.unreadable)} record(s) could not be read:"] + [
        f"    {path}" for path in report.unreadable[:10]
    ]


def _day(stamp: str | None) -> str:
    if not stamp:
        return "?"
    return f"{stamp[0:4]}-{stamp[4:6]}-{stamp[6:8]}"


def _share(part: int, whole: int) -> str:
    return f"{round(100 * part / whole)}%" if whole else "0%"
