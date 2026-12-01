"""Score the replay pilot: path comparison only, no model judging, no new calls.

The exact comparison rule, which is the only thing this file knows how to do:

* normalise a path by trimming it, turning ``\\`` into ``/``, collapsing ``//`` and dropping a
  leading ``./``;
* a predicted path covers an actual one when they are equal, when the predicted path is a glob
  (``*``, ``?``, ``[``) that ``fnmatch`` matches, when it ends in ``/`` or ``/**`` and the actual
  path is that directory or below it, or when it has no dot in its last segment and the actual
  path is below it (a directory named without a trailing slash);
* recall counts distinct actual ``touched`` paths covered by at least one prediction;
* an *extra* is a distinct predicted path that covers no actual path and is outside the
  declared scope (scope is checked with the same cover rule, in both directions);
* ``files`` is the number of distinct predicted paths, ``unknowns`` the length of that list.

The threshold is printed, not applied to the data: it was fixed in README.md before the first
call, and this script only says whether the numbers meet it.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ARMS = ("a", "b")


@dataclass(frozen=True, slots=True)
class Stats:
    """One case and one arm as the comparison sees it."""

    files: int = 0
    hits: int = 0
    actual: int = 0
    extra: int = 0
    unknowns: int = 0
    cost: float | None = None
    seconds: float | None = None
    missing: bool = False
    predicted: tuple[str, ...] = ()
    hit_paths: tuple[str, ...] = ()


def normalise(path: str) -> str:
    """A path as the comparison sees it: no padding, no backslashes, no ``./``."""
    text = path.strip().replace("\\", "/")
    text = re.sub(r"/+", "/", text)
    while text.startswith("./"):
        text = text[2:]
    return text


def covers(pattern: str, path: str) -> bool:
    """Whether a named path (a file, a directory or a glob) covers an actual touched path."""
    pattern = normalise(pattern)
    path = normalise(path)
    if not pattern:
        return False
    if pattern == path:
        return True
    if pattern.endswith("/**"):
        base = pattern[:-3].rstrip("/")
        return path == base or path.startswith(base + "/")
    if pattern.endswith("/"):
        base = pattern.rstrip("/")
        return path == base or path.startswith(base + "/")
    if any(char in pattern for char in "*?["):
        return fnmatch.fnmatchcase(path, pattern)
    if "." not in pattern.rsplit("/", 1)[-1]:
        return path.startswith(pattern + "/")
    return False


def in_scope(predicted: str, declared: tuple[str, ...]) -> bool:
    """Whether a named path lies inside what the entry declared, in either direction."""
    return any(
        covers(pattern, predicted) or covers(predicted, pattern) for pattern in declared
    )


def measure(
    record: dict[str, Any] | None,
    touched: list[str],
    declared: tuple[str, ...],
) -> Stats:
    """Predicted files against actual touched paths; a missing call is not a zero."""
    if record is None:
        return Stats(missing=True)
    predicted = list(
        dict.fromkeys(
            normalise(item)
            for item in record.get("files") or []
            if isinstance(item, str) and normalise(item)
        )
    )
    actual = list(
        dict.fromkeys(normalise(item) for item in touched if isinstance(item, str))
    )
    hits = [path for path in actual if any(covers(item, path) for item in predicted)]
    extra = [
        item
        for item in predicted
        if not any(covers(item, path) for path in actual) and not in_scope(item, declared)
    ]
    unknowns = record.get("unknowns")
    cost = record.get("cost_cents")
    seconds = record.get("seconds")
    return Stats(
        files=len(predicted),
        hits=len(hits),
        actual=len(actual),
        extra=len(extra),
        unknowns=len(unknowns) if isinstance(unknowns, list) else 0,
        cost=cost if isinstance(cost, (int, float)) and not isinstance(cost, bool) else None,
        seconds=(
            seconds if isinstance(seconds, (int, float)) and not isinstance(seconds, bool) else None
        ),
        predicted=tuple(predicted),
        hit_paths=tuple(hits),
    )


def recall(stats: Stats) -> str:
    if stats.missing:
        return "—"
    if not stats.actual:
        return "—"
    return f"{stats.hits}/{stats.actual} ({100 * stats.hits / stats.actual:.0f}%)"


def money(value: float | None) -> str:
    return "—" if value is None else f"{value:.4f}"


def seconds(value: float | None) -> str:
    return "—" if value is None else f"{value:.1f}"


def load(directory: Path) -> tuple[dict[str, Any], dict[tuple[str, str], dict[str, Any]]]:
    """The manifest and the last call per (case, arm); a rerun's later line wins."""
    try:
        manifest: Any = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise SystemExit(f"{directory / 'manifest.json'} cannot be read: {error}") from error
    if not isinstance(manifest, dict) or not isinstance(manifest.get("cases"), list):
        raise SystemExit(f"{directory / 'manifest.json'} carries no cases")
    calls: dict[tuple[str, str], dict[str, Any]] = {}
    path = directory / "calls.jsonl"
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        raise SystemExit(f"{path} cannot be read: {error}") from error
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            record: Any = json.loads(line)
        except json.JSONDecodeError as error:
            raise SystemExit(f"{path}:{number} is not JSON: {error}") from error
        if not isinstance(record, dict):
            raise SystemExit(f"{path}:{number} is not a JSON object")
        case, arm = record.get("case"), record.get("arm")
        if isinstance(case, str) and isinstance(arm, str):
            calls[(case, arm)] = record
    return manifest, calls


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="the run directory written by make.py")
    args = parser.parse_args(argv)
    manifest, calls = load(args.directory)
    cases = [item for item in manifest["cases"] if isinstance(item, dict)]
    table: list[str] = [
        f"{'case':<24} {'arm':<3} {'files':>5} {'hits':>12} {'extra':>5} "
        f"{'unk':>3} {'cost¢':>9} {'sec':>6}"
    ]
    stats: dict[tuple[str, str], Stats] = {}
    for case in cases:
        identifier = str(case.get("id") or "")
        declared = tuple(
            str(item) for item in case.get("paths") or [] if isinstance(item, str)
        )
        touched = [str(item) for item in case.get("touched") or [] if isinstance(item, str)]
        for arm in ARMS:
            found = measure(calls.get((identifier, arm)), touched, declared)
            stats[(identifier, arm)] = found
            if found.missing:
                table.append(f"{identifier:<24} {arm:<3} {'missing':>5}")
                continue
            table.append(
                f"{identifier:<24} {arm:<3} {found.files:>5} {recall(found):>12} "
                f"{found.extra:>5} {found.unknowns:>3} {money(found.cost):>9} "
                f"{seconds(found.seconds):>6}"
            )
    print("\n".join(table))

    totals: dict[str, Stats] = {}
    for arm in ARMS:
        rows = [stats[(str(case.get("id") or ""), arm)] for case in cases]
        present = [row for row in rows if not row.missing]
        costs = [row.cost for row in present if row.cost is not None]
        times = [row.seconds for row in present if row.seconds is not None]
        totals[arm] = Stats(
            files=sum(row.files for row in present),
            hits=sum(row.hits for row in present),
            actual=sum(row.actual for row in present),
            extra=sum(row.extra for row in present),
            unknowns=sum(row.unknowns for row in present),
            cost=sum(costs) if costs and len(costs) == len(present) else None,
            seconds=sum(times) if times else None,
            missing=len(present) != len(rows),
        )
    for arm in ARMS:
        found = totals[arm]
        if found.missing:
            print(f"{'TOTAL':<24} {arm:<3} {'missing calls'}")
            continue
        print(
            f"{'TOTAL':<24} {arm:<3} {found.files:>5} {recall(found):>12} "
            f"{found.extra:>5} {found.unknowns:>3} {money(found.cost):>9} "
            f"{seconds(found.seconds):>6}"
        )

    print()
    print(threshold(cases, stats, totals))
    return 0


def threshold(
    cases: list[dict[str, Any]],
    stats: dict[tuple[str, str], Stats],
    totals: dict[str, Stats],
) -> str:
    """The declared decision rule, applied to the numbers and printed in words."""
    complete = all(
        not stats[(str(case.get("id") or ""), arm)].missing for case in cases for arm in ARMS
    )
    if not complete:
        return "threshold: cannot be checked — at least one arm has no call"
    new_hits = 0
    worst_extra = 0
    for case in cases:
        identifier = str(case.get("id") or "")
        # Counted by name, not just by number: a hit is a path, and the same two paths can
        # swap places without arm B adding anything.
        a_hits = set(stats[(identifier, "a")].hit_paths)
        b_hits = set(stats[(identifier, "b")].hit_paths)
        if b_hits - a_hits:
            new_hits += 1
        worst_extra = max(worst_extra, stats[(identifier, "b")].extra)
    cost_a, cost_b = totals["a"].cost, totals["b"].cost
    cost_ok: bool | None = None
    ratio = "—"
    if cost_a is not None and cost_b is not None:
        ratio = f"{cost_b / cost_a:.2f}×" if cost_a else ("0.00×" if not cost_b else "∞")
        cost_ok = cost_b <= 2 * cost_a
    met = new_hits >= 3 and worst_extra <= 2 and cost_ok is True
    lines = [
        f"threshold: B adds a hit on {new_hits}/12 cases (needs >= 3); "
        f"max extra B per case {worst_extra} (needs <= 2); "
        f"cost B/A {ratio} (needs <= 2×) -> {'MET' if met else 'NOT MET'}",
    ]
    if cost_ok is None:
        lines.append("cost: not checkable — a call did not report cents")
    lines.append(
        "recall and extra are computed by code from calls.jsonl and manifest.json; no model "
        "judges them."
    )
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
