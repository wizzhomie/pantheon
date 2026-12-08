"""The way out: the project's own release, started by the box, only for what the box passed.

An agent cannot release: it is its own user, without ``sudo`` and without the owner's home
(ADR-097), and that stays. The door can: it runs as the owner. So releasing is a harness
command like any other, and its refusals are the point (ADR-101):

* the tree is clean — a draft the gate left behind (a verdict that did not pass leaves the
  change in the tree) would otherwise go out with it;
* every commit since the last release is one the box made, and the box commits only after a
  green verdict — a commit that came another way goes out only after it came through the box;
* the box declares how its project releases (``persona/release.toml``); the harness knows
  nothing about any project, and the project's own script keeps its own gate and rollback.

Who may say "release" is the box's rule: ``owner`` (the default) needs the owner's word as the
note, ``verdict`` lets the orchestrator release what the box passed. Either way the journal
gets a ``release.made`` or ``release.failed`` event with the commit and the note.
"""

from __future__ import annotations

import json
import subprocess
import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from . import box as boxes

CONFIG_FILE = Path("persona") / "release.toml"
OWNER = "owner"
VERDICT = "verdict"
RULES = (OWNER, VERDICT)
TAIL_LINES = 30


@dataclass(frozen=True, slots=True)
class Config:
    """How the box's project releases: declared once by the box."""

    argv: tuple[str, ...]
    check: tuple[str, ...] = ()
    rule: str = OWNER
    timeout: int = 1800


@dataclass(frozen=True, slots=True)
class Release:
    status: str
    """``released``, ``checked``, ``refused`` or ``failed``."""
    reason: str
    commit: str | None = None
    tail: tuple[str, ...] = ()


def read(box: boxes.Box) -> Config:
    path = box.root / CONFIG_FILE
    if not path.is_file():
        raise boxes.HarnessError(
            f"{CONFIG_FILE} is missing: the box has not declared how its project releases"
        )
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise boxes.HarnessError(f"{CONFIG_FILE} cannot be read: {error}") from error
    argv = _argv(data.get("argv"), "argv")
    if not argv:
        raise boxes.HarnessError(f"{CONFIG_FILE}: argv must name the release command")
    check = _argv(data.get("check", []), "check")
    rule = data.get("rule", OWNER)
    if rule not in RULES:
        raise boxes.HarnessError(f"{CONFIG_FILE}: rule must be one of {', '.join(RULES)}")
    timeout = data.get("timeout", 1800)
    if not isinstance(timeout, int) or isinstance(timeout, bool) or timeout <= 0:
        raise boxes.HarnessError(f"{CONFIG_FILE}: timeout must be a positive number of seconds")
    return Config(argv=argv, check=check, rule=rule, timeout=timeout)


def release(
    box: boxes.Box, *, note: str | None, check_only: bool = False, when: datetime | None = None
) -> Release:
    """Release the project's ``HEAD`` if the box passed every commit since the last release."""
    config = read(box)
    when = when or datetime.now(UTC)
    head = _git(box.project, "rev-parse", "HEAD")
    refusal = _refusal(box, config, head, note, check_only)
    if refusal is not None:
        return Release("refused", refusal, head)
    argv = config.check if check_only else config.argv
    try:
        done = subprocess.run(
            list(argv),
            cwd=box.project,
            capture_output=True,
            text=True,
            timeout=config.timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        result = Release("failed", f"the release ran past {config.timeout} s and was stopped", head)
    except OSError as error:
        result = Release("failed", f"the release could not start: {error}", head)
    else:
        tail = tuple((done.stdout + done.stderr).strip().splitlines()[-TAIL_LINES:])
        if done.returncode == 0:
            status = "checked" if check_only else "released"
            result = Release(status, "the project's release passed", head, tail)
        else:
            reason = f"the project's release exited {done.returncode}"
            result = Release("failed", reason, head, tail)
    if not check_only:
        _append_event(box, result, note or "", when)
    return result


def _refusal(
    box: boxes.Box, config: Config, head: str, note: str | None, check_only: bool
) -> str | None:
    if check_only and not config.check:
        return f"{CONFIG_FILE} declares no check command"
    if not check_only and config.rule == OWNER and not (note or "").strip():
        return (
            "this box releases at the owner's word: --note carries it, in the owner's own words "
            f"({CONFIG_FILE} rule = \"{OWNER}\")"
        )
    dirty = _git(box.project, "status", "--porcelain", "--untracked-files=no")
    if dirty:
        files = ", ".join(line.split(maxsplit=1)[-1] for line in dirty.splitlines()[:5])
        return (
            f"the project's tree holds changes no verdict passed ({files}): they would go out "
            "with the release; the box takes or drops them first"
        )
    made = _box_commits(box)
    last = _last_release(box)
    pending = (
        _git(box.project, "rev-list", f"{last}..{head}").split()
        if last is not None and _is_ancestor(box.project, last, head)
        else [head]
    )
    foreign = [sha for sha in pending if sha not in made]
    if foreign:
        shown = ", ".join(sha[:12] for sha in foreign[:5])
        return (
            f"commit(s) {shown} did not come through the box, so no verdict passed them: "
            "bring the change in as a task, then release"
        )
    return None


def _box_commits(box: boxes.Box) -> set[str]:
    return {
        str(event.get("reason"))
        for event in _events(box)
        if event.get("type") == "commit.made" and event.get("actor") == "caesar"
    }


def _last_release(box: boxes.Box) -> str | None:
    last = None
    for event in _events(box):
        if event.get("type") == "release.made":
            data = event.get("data")
            if isinstance(data, dict) and isinstance(data.get("commit"), str):
                last = data["commit"]
    return last


def _events(box: boxes.Box) -> list[dict[str, object]]:
    events: list[dict[str, object]] = []
    for path in sorted((box.root / "fasti").glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(event, dict):
                events.append(event)
    return events


def _is_ancestor(project: Path, older: str, newer: str) -> bool:
    done = subprocess.run(
        ["git", "-C", str(project), "merge-base", "--is-ancestor", older, newer],
        capture_output=True,
        check=False,
    )
    return done.returncode == 0


def _git(project: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(project), *args], capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        raise boxes.HarnessError(f"git {args[0]} failed in {project}: {done.stderr.strip()}")
    return done.stdout.strip()


def _argv(value: object, key: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
        raise boxes.HarnessError(f"{CONFIG_FILE}: {key} must be a list of words")
    return tuple(value)


def _append_event(box: boxes.Box, result: Release, note: str, when: datetime) -> None:
    ledger = box.root / "fasti"
    ledger.mkdir(parents=True, exist_ok=True)
    path = ledger / f"{when:%Y-%m-%d}.jsonl"
    existing = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    kind = {"released": "release.made", "refused": "release.refused"}.get(
        result.status, "release.failed"
    )
    event: dict[str, object] = {
        "id": f"e-{when:%Y-%m-%d}-{len(existing) + 1}",
        "type": kind,
        "at": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "task": None,
        "actor": "release",
        "reason": f"{result.reason}; {note}" if note else result.reason,
        "links": [],
        "data": {"commit": result.commit},
    }
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event) + "\n")


def render(result: Release) -> list[str]:
    commit = (result.commit or "")[:12]
    lines = [f"release {result.status} at {commit}: {result.reason}"]
    lines.extend(f"  {line}" for line in result.tail)
    return lines


def as_json(result: Release) -> dict[str, object]:
    return {
        "status": result.status,
        "reason": result.reason,
        "commit": result.commit,
        "tail": list(result.tail),
    }
