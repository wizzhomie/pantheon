"""What the box committed goes to the project's GitHub through the box, and only that (ADR-107).

The orchestrator has the owner's GitHub on its own account and may use it freely: the
repository's settings, issues, pull requests, releases, other repositories. One corridor stays:
the project's code. It changes only through the gates, and it reaches GitHub only through this
command, which pushes the commits the project's tree already holds.

The push never rewrites history: a branch the remote has moved past is refused, so a commit
made elsewhere is never overwritten. The tree must be clean, so what goes out is exactly what
the gates let in. Each push is an event in the records.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from . import box as boxes

PREFERRED_REMOTES = ("github", "origin")


@dataclass(frozen=True, slots=True)
class Pushed:
    status: str
    """``pushed`` or ``current`` (the remote already has it)."""
    remote: str
    branch: str
    before: str
    after: str
    commits: int


def push(box: boxes.Box, branch: str | None = None, *, when: datetime | None = None) -> Pushed:
    project = box.project
    remote = _remote(project)
    if branch is None:
        branch = _git(project, "rev-parse", "--abbrev-ref", "HEAD").strip()
        if branch == "HEAD":
            raise boxes.HarnessError("the tree is on no branch: name one with --branch")
    head = _git(project, "rev-parse", "--verify", f"refs/heads/{branch}^{{commit}}").strip()
    if branch == _current(project):
        dirty = _git(project, "status", "--porcelain", "--untracked-files=no").splitlines()
        if dirty:
            files = ", ".join(line[3:] for line in dirty[:5])
            raise boxes.HarnessError(
                f"the tree has changes no gate let in ({files}): a task commits them, or "
                "`pantheon clean` saves them as a draft; only commits go out"
            )
    _git(project, "fetch", "--quiet", remote, branch, allow_missing=True)
    before = _git(
        project,
        "rev-parse",
        "--verify",
        "--quiet",
        f"refs/remotes/{remote}/{branch}",
        allow_missing=True,
    ).strip()
    if before == head:
        return Pushed("current", remote, branch, before, head, 0)
    if before:
        ahead = subprocess.run(
            ["git", "-C", str(project), "merge-base", "--is-ancestor", before, head],
            check=False,
        )
        if ahead.returncode != 0:
            raise boxes.HarnessError(
                f"{remote}/{branch} has commits this tree does not: the box never overwrites "
                "them; bring them in through a task first"
            )
        commits = int(_git(project, "rev-list", "--count", f"{before}..{head}").strip())
    else:
        commits = int(_git(project, "rev-list", "--count", head).strip())
    _git(project, "push", "--quiet", remote, f"{head}:refs/heads/{branch}")
    result = Pushed("pushed", remote, branch, before, head, commits)
    _event(box, (when or datetime.now(UTC)).replace(microsecond=0), result)
    return result


def _remote(project: Path) -> str:
    names = _git(project, "remote").split()
    for name in PREFERRED_REMOTES:
        if name in names:
            url = _git(project, "config", "--get", f"remote.{name}.url").strip()
            if "github.com" in url:
                return name
    raise boxes.HarnessError("the project has no GitHub remote named github or origin")


def _current(project: Path) -> str:
    return _git(project, "rev-parse", "--abbrev-ref", "HEAD").strip()


def _git(project: Path, *args: str, allow_missing: bool = False) -> str:
    done = subprocess.run(
        ["git", "-C", str(project), *args], capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        if allow_missing:
            return ""
        raise boxes.HarnessError(f"git {args[0]} failed: {done.stderr.strip()[:300]}")
    return done.stdout


def _event(box: boxes.Box, moment: datetime, result: Pushed) -> None:
    ledger = box.root / "fasti"
    ledger.mkdir(parents=True, exist_ok=True)
    path = ledger / f"{moment:%Y-%m-%d}.jsonl"
    existing = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    event: dict[str, object] = {
        "id": f"e-{moment:%Y-%m-%d}-{len(existing) + 1}",
        "type": "git.pushed",
        "at": moment.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "task": None,
        "actor": "caesar",
        "reason": f"{result.commits} commit(s) to {result.remote}/{result.branch}",
        "links": [],
        "data": {
            "remote": result.remote,
            "branch": result.branch,
            "before": result.before or None,
            "after": result.after,
        },
    }
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event) + "\n")


def render(result: Pushed) -> list[str]:
    where = f"{result.remote}/{result.branch}"
    if result.status == "current":
        return [f"{where} already has {result.after[:7]}: nothing to push"]
    since = result.before[:7] if result.before else "a new branch"
    return [f"pushed {result.commits} commit(s) to {where}: {since} -> {result.after[:7]}"]
