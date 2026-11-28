"""The box's rules of orchestration: one text, frozen by a hash that every record names.

The owner's own agent and the architect both describe how work is done. Their knowledge is the files
they read, so a path that lives only in a conversation does not exist for them — the box described the
gates it could see and knew nothing of the reproducer, the repairer or the validator (ADR-068).

Two things make this a mechanism instead of another promise:

* the text sits in the box (``persona/RULES.md``), is mirrored into the agent's home as ``AGENTS.md``
  — which Hermes injects into every turn — and the owner edits it in the box, not in this repository;
* its sha256 goes into every journal event, so a record says which rules judged it, and a record
  written without rules says that too instead of staying silent.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

RULES = Path("persona") / "RULES.md"
"""Where the owner's copy lives: inside the box, edited there, never overwritten by ``up``."""

MIRROR = Path("cella") / "AGENTS.md"
"""Where the agent reads it: Hermes injects the home's ``AGENTS.md`` into every turn."""


def source(box_root: Path) -> Path:
    """The box's rules file, whether or not it exists yet."""
    return box_root / RULES


def digest(box_root: Path) -> str | None:
    """The rules in force, as a hash: ``None`` when the box has no rules file at all."""
    path = source(box_root)
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def text(box_root: Path) -> str | None:
    """The current rules verbatim, or ``None`` when the box has none."""
    try:
        return source(box_root).read_text(encoding="utf-8")
    except OSError:
        return None


def mirror(box_root: Path) -> bool:
    """Copy the rules where the agent reads them; ``False`` when there is nothing to copy.

    The copy is refreshed on every ``up``: the owner edits ``persona/RULES.md``, and a stale mirror
    would be a rule the box stopped following without saying so.
    """
    current = text(box_root)
    if current is None:
        return False
    target = box_root / MIRROR
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(current, encoding="utf-8")
    return True
