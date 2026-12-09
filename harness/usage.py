"""The guests' own meter: how many tokens each agent on a subscription spent (ADR-102).

The orchestrator and the architect are Claude sessions on the owner's subscription. Their
calls are the box's biggest spend, and no money is charged for them, so a counter in cents
shows nothing. Claude Code writes every answer's usage into the session's transcript in the
agent's home, which nobody but the agent can read (ADR-097). So a small meter, run as root
every minute, reads the transcripts of each declared guest and writes only the numbers —
never a word of the conversation — to ``/srv/pantheon/usage/<box>/<role>.jsonl``. The agent
cannot write there, so it cannot correct its own meter; ``pantheon spend`` reads it.

One row per model answer, by its message id: a transcript repeats an answer's usage on every
content block, and the last copy holds the final count.

    python -m harness.usage <box>:<role>:<working directory> ...
"""

from __future__ import annotations

import json
import os
import pwd
import sys
import tempfile
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from pathlib import Path

USAGE_ENV = "PANTHEON_USAGE"
USAGE = Path("/srv/pantheon/usage")
COUNTERS = {
    "input_tokens": "input",
    "output_tokens": "output",
    "cache_read_input_tokens": "cache_read",
    "cache_creation_input_tokens": "cache_write",
}


@dataclass(frozen=True, slots=True)
class Answer:
    """One model answer's usage: when, which model, which session, and the four counters."""

    id: str
    at: str
    model: str
    session: str
    input: int = 0
    output: int = 0
    cache_read: int = 0
    cache_write: int = 0


def usage_root() -> Path:
    return Path(os.environ.get(USAGE_ENV) or USAGE)


def transcripts(workdir: Path, home: Path) -> Path:
    """Where Claude Code keeps the transcripts of sessions started in ``workdir``."""
    name = "".join(char if char.isalnum() or char == "-" else "-" for char in str(workdir))
    return home / ".claude" / "projects" / name


def answers(directory: Path) -> list[Answer]:
    """Every answer in every transcript under ``directory``, once each, oldest first."""
    found: dict[str, Answer] = {}
    for path in sorted(directory.glob("**/*.jsonl")):
        for event in _events(path):
            answer = _answer(event)
            if answer is not None:
                found[answer.id] = answer
    return sorted(found.values(), key=lambda answer: answer.at)


def _events(path: Path) -> Iterator[dict[str, object]]:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return
    for line in lines:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            yield event


def _answer(event: dict[str, object]) -> Answer | None:
    message = event.get("message")
    if event.get("type") != "assistant" or not isinstance(message, dict):
        return None
    usage = message.get("usage")
    ident = message.get("id")
    if not isinstance(usage, dict) or not isinstance(ident, str):
        return None
    counts = {
        short: int(usage[long])
        for long, short in COUNTERS.items()
        if isinstance(usage.get(long), int) and not isinstance(usage.get(long), bool)
    }
    return Answer(
        id=ident,
        at=str(event.get("timestamp") or ""),
        model=str(message.get("model") or ""),
        session=str(event.get("sessionId") or ""),
        **counts,
    )


def write(target: Path, found: list[Answer]) -> None:
    """Replace the meter file in one move, so a reader never sees half of it."""
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=target.parent, prefix=".usage-")
    with os.fdopen(handle, "w", encoding="utf-8") as stream:
        for answer in found:
            stream.write(json.dumps(asdict(answer)) + "\n")
    os.chmod(temporary, 0o644)
    os.replace(temporary, target)


def read(path: Path) -> list[Answer]:
    """The rows a meter file holds; a line that is not one is skipped, not guessed."""
    rows: list[Answer] = []
    for event in _events(path):
        try:
            rows.append(Answer(**event))  # type: ignore[arg-type]
        except TypeError:
            continue
    return rows


def main(argv: list[str]) -> int:
    for spec in argv:
        box, role, workdir = spec.split(":", 2)
        directory = Path(workdir)
        home = Path(pwd.getpwuid(directory.stat().st_uid).pw_dir)
        write(usage_root() / box / f"{role}.jsonl", answers(transcripts(directory, home)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
