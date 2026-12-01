"""Build both requests for every replay case: same task, only the knowledge line differs.

Arm A is the context block with the knowledge line removed; arm B is the same block with the
line as of just before the change being replayed (``knowledge.build(..., history_until=at)``).
The two request files differ in exactly one line of the user message. Nothing here calls a
model: ``--dry-run`` prints the table and writes no run directory at all.
"""

from __future__ import annotations

import argparse
import json
import sys
import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from harness import archivum, knowledge  # noqa: E402
from harness import box as boxes  # noqa: E402
from harness import context as context_pack  # noqa: E402

HERE = Path(__file__).resolve().parent
CASES_FILE = HERE / "cases.toml"
BOXES_ROOT = ROOT / "castra"
BOX_NAME = "docflow"
PROJECT_CWD = Path("/home/ubuntu")
MODEL = "deepseek-flash"
MAX_TOKENS = 3000
SCHEMA_VERSION = 1

SYSTEM = (
    "You are planning a change inside a gated engineering box. You are not writing the change: "
    "name the files you would touch, the risks you see, and what you do not know. You have no "
    "tools and cannot read the repository; the task and the context block are all you get. "
    "Answer with exactly one JSON object and nothing else — no explanation, no markdown fences: "
    '{"files": ["path", ...], "risks": ["...", ...], "unknowns": ["...", ...]}. '
    "Paths are relative to the project root. Use whole file paths when you know them."
)


@dataclass(frozen=True, slots=True)
class Case:
    """One closed change to replay: its address, its declared scope, and why it is here."""

    id: str
    address: str
    paths: tuple[str, ...]
    why: str


@dataclass(frozen=True, slots=True)
class Built:
    """What one case produced before any call: its block, the line, and the requests."""

    case: Case
    entry: archivum.Entry
    excluded: tuple[str, ...]
    line: str
    block_a: tuple[str, ...]
    block_b: tuple[str, ...]
    request_a: dict[str, object]
    request_b: dict[str, object]

    @property
    def chars_a(self) -> int:
        return block_chars(self.block_a)

    @property
    def chars_b(self) -> int:
        return block_chars(self.block_b)


def read_cases(path: Path = CASES_FILE) -> tuple[Case, ...]:
    """Read the fixed case list; a missing key or a duplicate id is a refusal."""
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise SystemExit(f"{path} cannot be read: {error}") from error
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        raise SystemExit(f"{path}: schema_version must be {SCHEMA_VERSION}")
    raw = data.get("case")
    if not isinstance(raw, list) or not raw:
        raise SystemExit(f"{path}: no [[case]] entries")
    cases: list[Case] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            raise SystemExit(f"{path}: every case must be a table")
        unknown = set(item) - {"id", "address", "paths", "why"}
        if unknown:
            raise SystemExit(f"{path}: unknown case key(s) {', '.join(sorted(unknown))}")
        identifier = item.get("id")
        address = item.get("address")
        why = item.get("why")
        paths = item.get("paths")
        if not isinstance(identifier, str) or not identifier:
            raise SystemExit(f"{path}: every case needs a non-empty id")
        if not isinstance(address, str) or not address:
            raise SystemExit(f"{path}: case {identifier} needs an address")
        if not isinstance(why, str) or not why:
            raise SystemExit(f"{path}: case {identifier} needs a why")
        if not isinstance(paths, list) or not paths or not all(
            isinstance(value, str) and value for value in paths
        ):
            raise SystemExit(f"{path}: case {identifier}: paths must be a non-empty list")
        if identifier in seen:
            raise SystemExit(f"{path}: case {identifier} is declared twice")
        seen.add(identifier)
        cases.append(Case(identifier, address, tuple(paths), why))
    return tuple(cases)


def block_chars(lines: tuple[str, ...] | list[str]) -> int:
    """The pack's own count: every line plus its newline (``context._chars``)."""
    return sum(len(line) + 1 for line in lines)


def prompt(entry: archivum.Entry, block: list[str] | tuple[str, ...]) -> str:
    """The user message: the task as the executor saw it, then the block and nothing else."""
    return (
        f"TASK {entry.task}: {entry.goal}\n"
        f"kind: {entry.kind}\n"
        "role: executor\n"
        f"paths the change may touch: {', '.join(entry.scope)}\n"
        f"expected: {entry.expected}\n"
        "\n"
        + "\n".join(block)
        + "\n"
    )


def request(entry: archivum.Entry, block: tuple[str, ...]) -> dict[str, object]:
    """The DeepSeek chat payload, with the adapter's field names and a one-shot room."""
    return {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": prompt(entry, block)},
        ],
        "temperature": 0,
        "max_tokens": MAX_TOKENS,
    }


def build_case(
    box: boxes.Box,
    case: Case,
    when: datetime,
) -> Built:
    """One case: cut the graph at the change, build the pack, and split it into the two arms."""
    entry = archivum.find(box.root, case.address)
    if entry is None:
        raise SystemExit(f"{case.id}: the archive has no entry {case.address!r}")
    if tuple(entry.scope) != case.paths:
        raise SystemExit(
            f"{case.id}: cases.toml paths {list(case.paths)} do not match the entry's scope "
            f"{list(entry.scope)}"
        )
    at = _at(entry.at)
    family = _same_task(box, entry.goal)
    index, _ = knowledge.build(box, when, history_until=at, history_except=family)
    line = knowledge.one_line(index, case.paths)
    pack = context_pack.build(box, entry.task, case.paths, when=at)
    body = tuple(item for item in pack.lines if not item.startswith("knowledge: "))
    if len(body) < 2:
        raise SystemExit(f"{case.id}: the pack came back without its two header lines")
    block_b = (*body[:2], f"knowledge: {line}", *body[2:]) if line else body
    return Built(
        case=case,
        entry=entry,
        excluded=family,
        line=line,
        block_a=body,
        block_b=block_b,
        request_a=request(entry, body),
        request_b=request(entry, block_b),
    )


def _same_task(box: boxes.Box, goal: str) -> tuple[str, ...]:
    """The addresses of the same ask, worded differently.

    One task is often closed several times: the wording changes, the work does not. Those
    entries are not the project's past for this change, only its twins — reading them back is
    the measurement answering its own question.
    """
    words = " ".join(goal.split())
    return tuple(
        entry.address
        for entry in archivum.entries(box.root)
        if " ".join(entry.goal.split()) == words
    )


def _at(stamp: str) -> datetime:
    try:
        moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError as error:
        raise SystemExit(f"the archive has an unreadable timestamp {stamp!r}") from error
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def manifest(built: tuple[Built, ...], now: datetime, box: boxes.Box) -> dict[str, object]:
    """Everything score.py needs, with the two request paths and the actual touched paths."""
    return {
        "schema_version": SCHEMA_VERSION,
        "created": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "box": {"name": box.name, "root": str(box.root), "project": str(box.project)},
        "model": MODEL,
        "max_tokens": MAX_TOKENS,
        "cases": [
            {
                "id": item.case.id,
                "address": item.case.address,
                "task": item.entry.task,
                "at": item.entry.at,
                "why": item.case.why,
                "paths": list(item.case.paths),
                "touched": list(item.entry.touched),
                "knowledge": item.line or None,
                "excluded": list(item.excluded),
                "block_chars": {"a": item.chars_a, "b": item.chars_b},
                "requests": {
                    "a": f"requests/{item.case.id}-a.json",
                    "b": f"requests/{item.case.id}-b.json",
                },
            }
            for item in built
        ],
    }


def table(built: tuple[Built, ...]) -> str:
    """The dry-run table: id, block sizes, whether the graph spoke, and the line itself."""
    lines = [
        f"{'id':<26} {'A':>6} {'B':>6}  {'line':<4}  knowledge line (120 chars)"
    ]
    for item in built:
        shown = item.line[:120]
        lines.append(
            f"{item.case.id:<26} {item.chars_a:>6} {item.chars_b:>6}  "
            f"{'yes' if item.line else 'no':<4}  {shown}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run", action="store_true", help="print the table and write no run directory"
    )
    parser.add_argument(
        "--stamp",
        default=None,
        help="the run folder name (default: the current UTC second)",
    )
    args = parser.parse_args(argv)

    now = datetime.now(UTC).replace(microsecond=0)
    stamp = args.stamp or now.strftime("%Y%m%dT%H%M%SZ")
    box = boxes.find_box(BOXES_ROOT, BOX_NAME, PROJECT_CWD)
    cases = read_cases()
    built: list[Built] = []
    touched = False
    try:
        for case in cases:
            touched = True
            built.append(build_case(box, case, now))
    finally:
        if touched:
            # Every build above cut the box's index at a change. Leave the box describing the
            # project as it is now, not as it was before the oldest replay.
            knowledge.build(box, now)

    if args.dry_run:
        print(table(tuple(built)))
        return 0

    run = HERE / "runs" / stamp
    requests = run / "requests"
    requests.mkdir(parents=True, exist_ok=True)
    for item in built:
        _write(requests / f"{item.case.id}-a.json", item.request_a)
        _write(requests / f"{item.case.id}-b.json", item.request_b)
    _write(run / "manifest.json", manifest(tuple(built), now, box))
    print(f"wrote {len(built)} cases, {len(built) * 2} requests, to {run}")
    return 0


def _write(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
