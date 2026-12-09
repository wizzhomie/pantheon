"""A draft left in the project's tree is saved into the records and HEAD is restored (ADR-106).

A task whose verdict failed, or whose commit failed, leaves its change in the tree: the steps
engine needs it there between steps, and a retry of the same task reverts it. A *new* task does
not: it starts from the tree as it is, its change is a diff against that tree, and the commit,
built on HEAD, cannot apply it. So a new task refuses to start on a dirty tree, and this command
is the way out that loses nothing: the draft becomes a file in the records, which a task may
carry as its ``change`` to go through the gates, and the tree goes back to HEAD.

Only tracked files are restored. A file git does not track is named and left alone: it may be
the owner's, and nothing here deletes what it did not write.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from . import box as boxes


@dataclass(frozen=True, slots=True)
class Cleaned:
    status: str
    """``cleaned`` or ``clean`` (nothing to do)."""
    files: tuple[str, ...] = ()
    draft: Path | None = None
    untracked: tuple[str, ...] = ()


def clean(box: boxes.Box, *, when: datetime | None = None) -> Cleaned:
    moment = (when or datetime.now(UTC)).replace(microsecond=0)
    project = box.project
    files = tuple(
        line[3:]
        for line in _git(project, "status", "--porcelain", "--untracked-files=no").splitlines()
        if line.strip()
    )
    untracked = tuple(
        line for line in _git(project, "ls-files", "--others", "--exclude-standard").splitlines()
        if line.strip()
    )
    if not files:
        return Cleaned("clean", untracked=untracked)
    diff = _git(project, "diff", "HEAD", "--binary", "--no-color", "--no-ext-diff")
    folder = box.root / "tabularium" / "drafts"
    folder.mkdir(parents=True, exist_ok=True)
    draft = folder / f"{moment:%Y%m%dT%H%M%SZ}.diff"
    draft.write_text(diff, encoding="utf-8")
    _git(project, "checkout", "HEAD", "--", *files)
    left = _git(project, "status", "--porcelain", "--untracked-files=no").strip()
    if left:
        raise boxes.HarnessError(
            f"the tree was saved to {draft}, but git did not restore every file: {left[:300]}"
        )
    _event(box, moment, files, draft)
    return Cleaned("cleaned", files, draft, untracked)


def _git(project: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(project), *args], capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        raise boxes.HarnessError(f"git {args[0]} failed: {done.stderr.strip()[:300]}")
    return done.stdout


def _event(box: boxes.Box, moment: datetime, files: tuple[str, ...], draft: Path) -> None:
    ledger = box.root / "fasti"
    ledger.mkdir(parents=True, exist_ok=True)
    path = ledger / f"{moment:%Y-%m-%d}.jsonl"
    existing = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    event = {
        "id": f"e-{moment:%Y-%m-%d}-{len(existing) + 1}",
        "type": "tree.cleaned",
        "at": moment.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "task": None,
        "actor": "caesar",
        "reason": f"{len(files)} file(s) restored to HEAD; the draft is kept",
        "links": [str(draft.relative_to(box.root))],
        "data": {"files": list(files)},
    }
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event) + "\n")


def render(result: Cleaned, root: Path) -> list[str]:
    if result.status == "clean":
        lines = ["the tree is clean: nothing to restore"]
    else:
        assert result.draft is not None
        lines = [
            f"restored to HEAD: {', '.join(result.files)}",
            f"the draft is kept as {result.draft.relative_to(root)}: a task may carry it as "
            "`change` to go through the gates",
        ]
    if result.untracked:
        lines.append(
            "untracked files left alone: " + ", ".join(result.untracked[:10])
            + (f" and {len(result.untracked) - 10} more" if len(result.untracked) > 10 else "")
        )
    return lines
