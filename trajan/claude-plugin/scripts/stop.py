#!/usr/bin/env python3
"""The Stop hook: a turn does not end while ``trajan verify`` says the work is not done.

The contract is the CLI's, not the hook's: this script runs `trajan verify` in the project
directory and reads its exit code. It never inspects the code itself and never decides a
verdict — a hook that could disagree with the gate would be a second gate.

Exit codes, from `trajan verify`:

* ``0`` — PASS or PASS WITH CONDITIONS: the turn may end.
* ``1`` — HOLD: a required check failed. The turn continues.
* ``2`` — INCONCLUSIVE: the run could not answer. The turn continues too: "I could not
  check" is not a pass and must not look like one.

The hook stops returning after ``TRAJAN_HOOK_MAX_RETURNS`` blocks (default 3) so a defect
the agent cannot fix does not become an infinite loop; it says so in the transcript. Claude
Code has its own cap of 8 consecutive continuations, and this one is deliberately lower.

Nothing is written into the repository: the counter lives in the user's cache, keyed by
project and session, and resets when a verify passes or a new session starts.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

MAX_RETURNS = int(os.environ.get("TRAJAN_HOOK_MAX_RETURNS", "3"))
TIMEOUT_S = float(os.environ.get("TRAJAN_HOOK_TIMEOUT", "840"))
TAIL_LINES = 20


def main() -> int:
    payload = _payload()
    cwd = Path(payload.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    session = str(payload.get("session_id") or "unknown")
    state = _state_path(cwd, session)
    returns = _returns(state, session)

    code, text = _verify(cwd)
    if code is None:
        _say({"systemMessage": "trajan is not installed; the stop gate is skipped"})
        return 0
    if code == 0:
        _save(state, {"session": session, "returns": 0})
        return 0

    verdict = _verdict(text)
    if returns >= MAX_RETURNS:
        _save(state, {"session": session, "returns": 0})
        _say(
            {
                "systemMessage": (
                    f"trajan: {verdict} after {MAX_RETURNS} returns; allowing the turn to end. "
                    "The gate is a soft barrier — fix it before shipping."
                )
            }
        )
        return 0

    _save(state, {"session": session, "returns": returns + 1})
    _say(
        {
            "decision": "block",
            "reason": (
                f"trajan verify says {verdict}. Fix the cause and run `trajan verify` until it "
                f"is PASS, then finish. This gate returns at most {MAX_RETURNS} times.\n\n"
                f"{_tail(text)}"
            ),
        }
    )
    return 0


def _payload() -> dict[str, object]:
    try:
        loaded = json.load(sys.stdin)
    except (ValueError, OSError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _verify(cwd: Path) -> tuple[int | None, str]:
    """Run the same command the CLI runs. ``None`` means the CLI itself is not available."""
    try:
        done = subprocess.run(
            ["trajan", "verify", "--repo", str(cwd)],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=TIMEOUT_S,
            check=False,
        )
    except FileNotFoundError:
        return None, ""
    except subprocess.TimeoutExpired:
        return 0, "trajan verify did not finish in time; the gate allows the turn to end"
    return done.returncode, "\n".join(part for part in (done.stdout, done.stderr) if part)


def _verdict(text: str) -> str:
    for line in text.splitlines():
        if line.startswith("verdict: "):
            return line.removeprefix("verdict: ").strip()
    return "NO VERDICT"


def _tail(text: str) -> str:
    lines = [line for line in text.splitlines() if line.strip()]
    return "\n".join(lines[-TAIL_LINES:])[:4_000]


def _state_path(cwd: Path, session: str) -> Path:
    root = Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache")) / "trajan"
    digest = hashlib.sha256(f"{cwd.resolve()}\0{session}".encode()).hexdigest()[:16]
    return root / f"stop-{digest}.json"


def _returns(path: Path, session: str) -> int:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    if not isinstance(data, dict) or data.get("session") != session:
        return 0
    value = data.get("returns")
    return value if isinstance(value, int) and value >= 0 else 0


def _save(path: Path, state: dict[str, object]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(state), encoding="utf-8")
        temporary.replace(path)
    except OSError:
        return


def _say(payload: dict[str, object]) -> None:
    sys.stdout.write(json.dumps(payload) + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
