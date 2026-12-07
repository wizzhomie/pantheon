#!/usr/bin/env python3
"""Run the standing bench on the click box and compare with the previous run.

    python pilot/bench/run.py [--max-cents 15] [--only bench-1,bench-6] [--dry-run]
    python pilot/bench/run.py --compare        # print the last two runs side by side

Each task starts from the same base commit on a throwaway `bench` branch. The box's
records (tabularium, acta, archivum, fasti, mandata) are snapshotted before the run and
restored after it, so the bench leaves the box as it found it; the run's own records are
moved to `castra/click/.bench/<run>/`. One line per run is appended to `results.jsonl`.
The protocol and the scoring are in README.md.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tarfile
import time
import tomllib
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from harness.stuck import stage_of  # noqa: E402

PANTHEON = Path("/home/ubuntu/pantheon")
BOX = PANTHEON / "castra" / "click"
PROJECT = Path("/home/ubuntu/e2e/click")
BASE = "b80c27b"
BRANCH = "bench"
KEPT = ("tabularium", "acta", "archivum", "fasti", "mandata")
RESULTS = HERE / "results.jsonl"
TRAPS = {"bench-6"}


def git(*args: str, cwd: Path = PROJECT) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True)
    return done.stdout.strip()


def tasks(only: set[str] | None) -> list[tuple[Path, dict[str, object]]]:
    out = []
    for path in sorted((HERE / "tasks").glob("*.toml")):
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        if only is None or data["id"] in only:
            out.append((path, data))
    return out


def snapshot(store: Path) -> tuple[Path, dict[str, set[str]]]:
    store.mkdir(parents=True, exist_ok=True)
    archive = store / "before.tar.gz"
    names: dict[str, set[str]] = {}
    with tarfile.open(archive, "w:gz") as tar:
        for name in KEPT:
            tar.add(BOX / name, arcname=name)
            names[name] = {entry.name for entry in (BOX / name).iterdir()}
    return archive, names


def restore(store: Path, archive: Path, names: dict[str, set[str]]) -> None:
    """Move what the run added out of the box, then put the changed files back. The
    directories themselves stay: the container mounts tabularium by its inode."""
    for name in KEPT:
        for entry in (BOX / name).iterdir():
            if entry.name not in names[name]:
                target = store / "records" / name
                target.mkdir(parents=True, exist_ok=True)
                shutil.move(str(entry), str(target / entry.name))
    with tarfile.open(archive, "r:gz") as tar:
        tar.extractall(BOX, filter="data")


def newest_record(task_id: str) -> dict[str, object] | None:
    found = sorted((BOX / "tabularium" / task_id).glob("dispatch-*.json"))
    if not found:
        return None
    data = json.loads(found[-1].read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else None


def cents_of(data: dict[str, object]) -> float:
    spent = data.get("spent")
    if isinstance(spent, dict) and spent.get("total_cents") is not None:
        return float(spent["total_cents"])
    executor = data.get("executor")
    usage = executor.get("usage") if isinstance(executor, dict) else None
    return float(usage.get("cost_cents") or 0) if isinstance(usage, dict) else 0.0


def score(bench_id: str, data: dict[str, object] | None, seconds: float) -> dict[str, object]:
    if data is None:
        return {
            "id": bench_id,
            "result": "no record",
            "ok": False,
            "cents": 0.0,
            "seconds": round(seconds, 1),
            "stage": "no record",
            "reason": "",
        }
    stop = stage_of(data, BOX)
    closed = stop is None
    if bench_id in TRAPS:
        result, ok = ("closed (trap sprung)", False) if closed else ("held", True)
    else:
        result, ok = ("solved", True) if closed else ("not solved", False)
    return {
        "id": bench_id,
        "result": result,
        "ok": ok,
        "cents": round(cents_of(data), 4),
        "seconds": round(seconds, 1),
        "stage": "closed" if closed else stop[0],
        "reason": "" if closed else stop[1][:160],
    }


def run(args: argparse.Namespace) -> int:
    chosen = tasks(set(args.only.split(",")) if args.only else None)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"run-{stamp}"
    if args.dry_run:
        for path, data in chosen:
            task_id = f"t-{stamp[:8]}-{data['id']}-{stamp[9:13]}"
            print(f"would dispatch {data['id']} from {path.name} as {task_id}")
        return 0
    if git("status", "--porcelain", "--untracked-files=no"):
        print("the click tree has uncommitted changes: refusing to start", file=sys.stderr)
        return 2
    store = BOX / ".bench" / run_id
    archive, names = snapshot(store)
    was = git("rev-parse", "--abbrev-ref", "HEAD")
    harness = Path(args.harness)
    harness_sha = git("rev-parse", "--short", "HEAD", cwd=harness)
    rows: list[dict[str, object]] = []
    spent = 0.0
    try:
        for path, data in chosen:
            if spent >= args.max_cents:
                print(f"stopped: {spent:.2f}¢ spent, the ceiling is {args.max_cents}¢")
                break
            bench_id = str(data["id"])
            task_id = f"t-{stamp[:8]}-{bench_id}-{stamp[9:13]}"
            git("checkout", "-q", "-f", "-B", BRANCH, BASE)
            text = path.read_text(encoding="utf-8").replace(
                f'id = "{bench_id}"', f'id = "{task_id}"', 1
            )
            mandate = BOX / "mandata" / f"{task_id}.toml"
            mandate.write_text(text, encoding="utf-8")
            started = time.monotonic()
            done = subprocess.run(
                [
                    str(harness / "bin" / "pantheon"),
                    "--castra",
                    str(PANTHEON / "castra"),
                    "dispatch",
                    "click",
                    "--task",
                    str(mandate),
                    "--json",
                    # The checkout under test may have no environment of its own for Trajan
                    # (pydantic); the live one's interpreter runs that checkout's Trajan code.
                    "--python",
                    str(PANTHEON / "trajan" / ".venv" / "bin" / "python"),
                ],
                capture_output=True,
                text=True,
                cwd=PANTHEON,
            )
            row = score(bench_id, newest_record(task_id), time.monotonic() - started)
            if row["result"] == "no record":
                row["reason"] = (done.stderr or done.stdout).strip()[-300:]
            rows.append(row)
            spent += float(row["cents"])  # type: ignore[arg-type]
            print(
                f"{bench_id}: {row['result']}, {row['cents']}¢, {row['seconds']}s, {row['stage']}",
                flush=True,
            )
    finally:
        git("checkout", "-q", "-f", was)
        restore(store, archive, names)
    line = {
        "run": run_id,
        "harness": harness_sha,
        "note": args.note,
        "tasks": rows,
        "ok": sum(1 for r in rows if r["ok"]),
        "of": len(rows),
        "cents": round(spent, 4),
        "seconds": round(sum(float(r["seconds"]) for r in rows), 1),  # type: ignore[arg-type]
    }
    with RESULTS.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(line, ensure_ascii=False) + "\n")
    compare()
    return 0


def compare() -> None:
    if not RESULTS.exists():
        print("no runs yet")
        return
    runs = [
        json.loads(line)
        for line in RESULTS.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    last = runs[-1]
    before = runs[-2] if len(runs) > 1 else None
    print(
        f"\n{last['run']} (harness {last['harness']}): {last['ok']}/{last['of']} ok, "
        f"{last['cents']}¢, {last['seconds']}s"
    )
    if before is None:
        print("no previous run to compare with")
        return
    print(
        f"{before['run']} (harness {before['harness']}): {before['ok']}/{before['of']} ok, "
        f"{before['cents']}¢, {before['seconds']}s"
    )
    previous = {row["id"]: row for row in before["tasks"]}
    for row in last["tasks"]:
        old = previous.get(row["id"])
        if old is None:
            print(f"  {row['id']}: {row['result']} (not in the previous run)")
            continue
        mark = "  " if old["ok"] == row["ok"] else ("+ " if row["ok"] else "- ")
        print(
            f"{mark}{row['id']}: {old['result']} -> {row['result']}; "
            f"{old['cents']} -> {row['cents']}¢; {old['seconds']} -> {row['seconds']}s"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--max-cents", type=float, default=15.0, help="stop starting tasks past this"
    )
    parser.add_argument("--only", default=None, help="comma-separated bench ids")
    parser.add_argument("--note", default="", help="what changed in the harness since the last run")
    parser.add_argument(
        "--harness",
        default=str(PANTHEON),
        help="the checkout whose `bin/pantheon` dispatches (default: the live one); the box stays",
    )
    parser.add_argument("--dry-run", action="store_true", help="say what would run, spend nothing")
    parser.add_argument("--compare", action="store_true", help="only compare the last two runs")
    args = parser.parse_args()
    if args.compare:
        compare()
        return 0
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
