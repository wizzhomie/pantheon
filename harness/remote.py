"""The one door a box may use: any harness command, inside one frame.

A box mounts the harness read-only and cannot reach the Docker daemon, so it cannot start a
role by itself. The door is opened in ``authorized_keys``: an ssh key whose ``command=`` is
this program. The shell a box gets is therefore not a shell — but it is not a list of phrases
either. The orchestrator decides the route (dispatch or a gated run, a reader or not, one
level or another); the door only holds the frame around that decision.

The frame has four edges:

* **Files.** The box names a file the way it sees it (``/opt/data/...`` for its own home,
  ``/work/project/...`` for the project) and the door translates that to the host. Whatever
  it names must land inside the box's two trees: a path outside them is the host's own, not
  a file the box may read.
* **One answer.** ``ui`` and ``connector`` serve pages, ``--watch`` keeps reading, and ``new``
  makes another box: none of them returns, so none of them is run here.
* **The owner's marks.** ``accept``, ``approve``, ``spec --accept`` and ``rails --approve``
  are written with a note saying the word came through the door — the recorded act is still
  the owner's, and the record says how it arrived.
* **The day's money.** A role step is a model call, so the door keeps one ceiling for the
  day (``PANTHEON_REMOTE_DAILY_CENTS``, 50 by default), read from the reports the box
  already keeps. Above it the answer is a refusal and a line saying who can raise it.

Why not the docker socket: the socket is root on the host, and the host is where the evidence
is written — ``tabularium``, ``archivum``, the digest of the accepted frame. A box that can
reach it can write its own verdicts, and a verdict written by the judged is not a verdict.
The door exists so that a box can ask, not so that it can grade. The contour is not in the
door at all: ``run``, ``verify``, ``dispatch``, ``step`` and ``advance`` judge on the host and
commit there, and no flag this door passes can turn the write gate off.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

from . import box as boxes
from . import container, roles

CAP_ENV = "PANTHEON_REMOTE_DAILY_CENTS"
DEFAULT_CAP_CENTS = 50.0
TOKEN_CAP_ENV = "PANTHEON_REMOTE_DAILY_TOKENS"
"""The day's ceiling in tokens (ADR-102), for a box whose runs are paid by subscription: unset,
there is none; set, a spending command is refused once the box's runs today reached it."""
CASTRA_ENV = "PANTHEON_CASTRA"
REPO = Path(__file__).resolve().parent.parent

SERVERS = ("ui", "connector")
MAKES_BOX = ("new",)
# Values the harness passes on without opening them: prose, and comma-separated lists the
# box's own side resolves.
PROSE = ("--text", "--note", "--why", "--reason", "--brief", "--paths", "--upstream")
# Values the harness opens as files: they may be named roughly, and are resolved in the box.
OPENED = (
    "--file",
    "--patch",
    "--contract",
    "--diff",
    "--from",
    "--out",
    "--model",
    "--fix",
    "--draft",
)
OPENED_BY: dict[str, tuple[str, ...]] = {"dispatch": ("--task", "--routes")}
"""Flags that name a file for one command only (elsewhere ``--task`` is a task id): resolved in
the box like the rest, so a guest on the socket points at its desk, e.g.
``--task claude/mcp/orchestrator/t-1.toml``."""
ACCEPTANCE = ("accept", "approve")
NOTED = ("release",)
"""Acts relayed at the owner's word only when the caller wrote it: a release without a note is
refused by the box's own rule, so the door never supplies one."""
ACCEPTANCE_FLAGS = ("--accept", "--approve")
SPENDING = ("role", "run", "dispatch", "step", "advance", "resume")
STAMP = "at the owner's word, through the box door"
WATCH = "--watch"
NOTE = "--note"
NOTE_INLINE = "--note="


READS = ("help", "status", "records", "arch", "history", "spend", "list", "explain", "stuck")
"""The commands that only read the box."""
READS_ONLY: dict[str, dict[str, str | None] | None] = {
    **dict.fromkeys(READS),
    "know": {"status": None, "brief": None, "impact": None, "build": "--draft"},
}
"""The door of a role that only reads (the architect, owner's decision of 2026-12-06): a command
maps to None (any action) or to its allowed actions, each with the flag it must carry; a plain
`know build` writes and is not his, `know build --draft` writes nothing."""
READS_ONLY_FLAG = "--reads-only"
"""Set in ``authorized_keys`` (``command="pantheon-remote --reads-only"``) on the key of a role
that only reads. The door's far end holds the rule, so an agent free on the host (ADR-097) that
calls ssh itself, past any script on its side, meets the same refusal."""


class Refused(Exception):
    """The box asked for something outside the frame, and is told so in one line."""


def castra_root() -> Path:
    """The fort the door opens on: the harness's own default unless the host says otherwise."""
    declared = os.environ.get(CASTRA_ENV)
    return Path(declared) if declared else Path.home() / "pantheon" / "castra"


def admit_reads(words: list[str]) -> None:
    """Refuse a command a reads-only door does not open."""
    head = words[0]
    if head not in READS_ONLY:
        raise Refused(f"this door only reads: {', '.join(sorted(READS_ONLY))}")
    actions = READS_ONLY[head]
    if actions is None:
        return
    action = words[1] if len(words) > 1 else ""
    if action not in actions:
        raise Refused(f"{head} here takes only: {', '.join(sorted(actions))}")
    flag = actions[action]
    if flag and not any(word == flag or word.startswith(flag + "=") for word in words[2:]):
        raise Refused(f"{head} {action} here only with {flag}: it writes nothing")


def parse(words: list[str], castra: Path) -> list[str]:
    """The harness command a box may run: its own words, its own flags, one frame."""
    if not words:
        raise Refused(_frame())
    head = words[0]
    if head.startswith("-"):
        raise Refused("the command comes first, then its flags")
    if head in SERVERS:
        raise Refused(f"{head} serves a page and never returns: ask once, read once")
    if head in MAKES_BOX:
        raise Refused("a box is made at the owner's word; this door works inside one")
    box = _find(words, castra)
    run = _walk(words[1:], box, OPENED + OPENED_BY.get(head, ()))
    if box is not None and head in SPENDING:
        _ceiling(box)
    run = _stamped(head, run)
    return [head, *run]


def _find(words: list[str], castra: Path) -> boxes.Box | None:
    """The box the command names: the first word that is one under the fort."""
    for word in words[1:]:
        if word.startswith("-") or "/" in word or ".." in word:
            continue
        try:
            return _box(word, castra)
        except Refused:
            continue
    return None


def _walk(words: list[str], box: boxes.Box | None, opened: tuple[str, ...]) -> list[str]:
    """Every word as the box wrote it, with the files it names moved to the host's side."""
    run: list[str] = []
    index = 0
    while index < len(words):
        word = words[index]
        if word in PROSE:
            run.append(word)
            index += 1
            if index < len(words):
                run.append(words[index])
                index += 1
            continue
        if word.split("=", 1)[0] in PROSE:
            run.append(word)
            index += 1
            continue
        if word == WATCH:
            raise Refused(f"{WATCH} never returns: ask once, read once")
        flag, _, inline = word.partition("=")
        if flag in opened:
            if inline:
                run.append(f"{flag}={_path(inline, box)}")
                index += 1
                continue
            run.append(word)
            index += 1
            if index >= len(words):
                raise Refused(f"{word} needs a value")
            run.append(_path(words[index], box))
            index += 1
            continue
        if _mount(word):
            run.append(_path(word, box))
            index += 1
            continue
        if word.startswith("/"):
            raise Refused(
                "a path outside the box: name files as you see them, under /opt/data "
                "or /work/project"
            )
        if ".." in word.split("/"):
            raise Refused("a path climbing out of the box")
        run.append(word)
        index += 1
    return run


def _path(value: str, box: boxes.Box | None) -> str:
    """One file the box named, on the host side, and never outside the box's trees."""
    if box is None:
        raise Refused("name the box first: its files live under its root")
    path = _translated(value, box) if _mount(value) else Path(value)
    if not path.is_absolute():
        path = box.root / path
    path = path.resolve()
    if not _inside(path, box):
        raise Refused(f"a path outside the box: {value}")
    return str(path)


def _mount(value: str) -> bool:
    for mount in (roles.CONTAINER_WORKDIR, container.PROJECT_MOUNT):
        if value == mount or value.startswith(mount.rstrip("/") + "/"):
            return True
    return False


def _stamped(head: str, run: list[str]) -> list[str]:
    """The owner's act, relayed: the note says so, and the record keeps the by-line."""
    if head not in ACCEPTANCE + NOTED and not (
        head in ("spec", "rails") and any(word in ACCEPTANCE_FLAGS for word in run)
    ):
        return run
    stamped: list[str] = []
    seen = False
    index = 0
    while index < len(run):
        word = run[index]
        if word == NOTE:
            seen = True
            stamped.append(word)
            note = run[index + 1] if index + 1 < len(run) else ""
            stamped.append(_with_stamp(note))
            index += 2
            continue
        if word.startswith(NOTE_INLINE):
            seen = True
            stamped.append(NOTE_INLINE + _with_stamp(word[len(NOTE_INLINE) :]))
            index += 1
            continue
        stamped.append(word)
        index += 1
    if not seen and head not in NOTED:
        stamped += [NOTE, STAMP]
    return stamped


def _with_stamp(note: str) -> str:
    note = note.strip()
    return f"{note} — {STAMP}" if note else STAMP


def _ceiling(box: boxes.Box) -> None:
    """The day's money, as the box's own reports and archive records count it."""
    spent = _spent_today(box.root)
    cap = _cap()
    if spent >= cap:
        raise Refused(
            f"the day's ceiling is spent: {spent:.2f} of {cap:.0f} cents; "
            f"the owner raises {CAP_ENV}"
        )
    raw = os.environ.get(TOKEN_CAP_ENV)
    if not raw:
        return
    try:
        token_cap = int(raw)
    except ValueError:
        return
    used = _tokens_today(box.root)
    if used >= token_cap:
        raise Refused(
            f"the day's ceiling is spent: {used} of {token_cap} tokens; "
            f"the owner raises {TOKEN_CAP_ENV}"
        )


def _tokens_today(box_root: Path) -> int:
    """Tokens in and out of the box's runs today, from the proposals the runs recorded."""
    today = date.today()
    total = 0
    for path in box_root.glob("tabularium/*/proposal-*/proposal.json"):
        try:
            if datetime.fromtimestamp(path.stat().st_mtime).date() != today:
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        usage = data.get("usage") if isinstance(data, dict) else None
        if not isinstance(usage, dict):
            continue
        for name in ("prompt_tokens", "completion_tokens"):
            value = usage.get(name)
            if isinstance(value, int) and not isinstance(value, bool):
                total += value
    return total


def _box(name: str, castra: Path) -> boxes.Box:
    try:
        return boxes.find_box(castra, name, Path.cwd())
    except boxes.HarnessError as error:
        raise Refused(str(error)) from error


def _inside(path: Path, box: boxes.Box) -> bool:
    for root in (box.root, box.project):
        try:
            path.relative_to(root.resolve())
        except ValueError:
            continue
        return True
    return False


def _translated(value: str, box: boxes.Box) -> Path:
    """The same file, named from the other side of the mount."""
    for mount, root in (
        (roles.CONTAINER_WORKDIR, box.root),
        (container.PROJECT_MOUNT, box.project),
    ):
        if value == mount:
            return root
        prefix = mount.rstrip("/") + "/"
        if value.startswith(prefix):
            return root / value[len(prefix) :]
    return Path(value)


def _cap() -> float:
    raw = os.environ.get(CAP_ENV)
    if not raw:
        return DEFAULT_CAP_CENTS
    try:
        return max(0.0, float(raw))
    except ValueError:
        return DEFAULT_CAP_CENTS


def _spent_today(box_root: Path) -> float:
    """What the box's roles cost today, from the reports the harness already wrote."""
    today = date.today()
    total = 0.0
    paths = list(box_root.glob("cella/profiles/*/work/*/*.json"))
    paths += list(box_root.glob("archivum/*/*/entry.json"))
    for path in paths:
        try:
            if datetime.fromtimestamp(path.stat().st_mtime).date() != today:
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        cents = data.get("cost_cents") if isinstance(data, dict) else None
        if isinstance(cents, (int, float)):
            total += float(cents)
    return round(total, 4)


def _frame() -> str:
    return (
        "the door runs any `pantheon` command, inside one frame:\n"
        "  files    name them as you see them (/opt/data/..., /work/project/...); "
        "anything outside the box is refused;\n"
        "  one call ui, connector, `new` and --watch never return: ask once, read once;\n"
        "  marks    accept, approve, `spec --accept` and `rails --approve` are written with "
        f'the note "{STAMP}";\n'
        "  money    the day's ceiling counts role steps and archive records; the owner raises it.\n"
        "example: dispatch docflow --task t-... --review"
    )


def main(argv: list[str] | None = None) -> int:
    """The ssh entry: ``SSH_ORIGINAL_COMMAND`` in, one harness command out, or a refusal."""
    text = os.environ.get("SSH_ORIGINAL_COMMAND", "").strip()
    try:
        words = shlex.split(text)
    except ValueError as error:
        print(f"pantheon-remote: the command cannot be read: {error}", file=sys.stderr)
        return 2
    if not words:
        print(_frame(), file=sys.stderr)
        return 2
    if words[0] in ("help", "-h", "--help"):
        print(_frame())
        return 0
    flags = sys.argv[1:] if argv is None else argv
    reads_only = READS_ONLY_FLAG in flags
    if words == ["mcp"]:
        # The socket (ADR-098): the same frame, spoken as MCP on this ssh channel's stdio.
        from . import mcp

        role = flags[flags.index("--role") + 1] if "--role" in flags[:-1] else None
        socket = mcp.Socket(
            castra_root(), role or ("architect" if reads_only else "orchestrator"), reads_only
        )
        mcp.serve(socket, sys.stdin, sys.stdout)
        return 0
    try:
        if reads_only:
            admit_reads(words)
        run = parse(words, castra_root())
    except Refused as error:
        print(f"pantheon-remote: {error}", file=sys.stderr)
        return 2
    done = subprocess.run(
        [sys.executable, str(REPO / "bin" / "pantheon"), *run],
        cwd=str(REPO),
        check=False,
    )
    return done.returncode


if __name__ == "__main__":  # pragma: no cover - the door is a process, tested through parse()
    sys.exit(main())
