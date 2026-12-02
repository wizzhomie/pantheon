"""The one door a box may use: a whitelist of harness commands, run on the host.

A box mounts the harness read-only and cannot reach the Docker daemon, so it cannot start a
role by itself. The door is opened in ``authorized_keys``: an ssh key whose ``command=`` is
this program. The shell a box gets is therefore not a shell — it is this list. Anything that
is not on the list is refused, including reading a file outside the box.

Why not the docker socket: the socket is root on the host, and the host is where the evidence
is written — ``tabularium``, ``archivum``, the digest of the accepted frame. A box that can
reach it can write its own verdicts, and a verdict written by the judged is not a verdict.
The door exists so that a box can ask, not so that it can grade.

What it costs: a role step is a model call, so the door keeps a day's ceiling of its own
(``PANTHEON_REMOTE_DAILY_CENTS``, 50 by default) read from the role reports the box already
keeps. Above it, the answer is a refusal and a line saying who can raise it: the owner.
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

ROLES = ("aurelius", "explorator", "censor")
CAP_ENV = "PANTHEON_REMOTE_DAILY_CENTS"
DEFAULT_CAP_CENTS = 50.0
CASTRA_ENV = "PANTHEON_CASTRA"
REPO = Path(__file__).resolve().parent.parent
TASK_CHARS = 60
TEXT_CHARS = 40_000
NAME_CHARS = 40


class Refused(Exception):
    """The box asked for something the door does not open, and is told so in one line."""


def castra_root() -> Path:
    """The fort the door opens on: the harness's own default unless the host says otherwise."""
    declared = os.environ.get(CASTRA_ENV)
    return Path(declared) if declared else Path.home() / "pantheon" / "castra"


def parse(words: list[str], castra: Path) -> list[str]:
    """The harness command a box may run, or a refusal that says what is allowed."""
    if not words:
        raise Refused(_usage())
    head = words[0]
    if head == "status":
        name = _box_name(words, castra, 1)
        rest = words[2:]
        if rest and rest != ["--json"]:
            raise Refused("status takes a box name and, at most, --json")
        return ["status", name, *rest]
    if head == "know" and len(words) >= 3 and words[1] == "brief":
        name = _box_name(words, castra, 2)
        paths: list[str] = []
        rest = words[3:]
        while rest:
            item = rest.pop(0)
            if item == "--json":
                continue
            if item.startswith("-"):
                raise Refused(f"know brief does not take {item}")
            paths.append(item)
        if not paths:
            raise Refused("know brief needs at least one path")
        if len(paths) > 10:
            raise Refused("know brief takes at most 10 paths")
        return ["know", "brief", name, *paths]
    if head == "role" and len(words) >= 2 and words[1] == "ask":
        return _role_ask(words, castra)
    if head == "spec" and len(words) == 3 and not words[2].startswith("-"):
        name = _box_name(words, castra, 1)
        package = words[2]
        if not _clean(package, TASK_CHARS):
            raise Refused("a spec package id is letters, digits, dot, dash or underscore")
        return ["spec", name, package]
    if head == "desk":
        name = _box_name(words, castra, 1)
        rest = words[2:]
        if rest and rest != ["--json"]:
            raise Refused("desk takes a box name and, at most, --json")
        return ["desk", name, *rest]
    if head == "run":
        return _run(words, castra)
    if head == "verify":
        return _verify(words, castra)
    if head == "dispatch":
        return _dispatch(words, castra)
    if head == "spec" and len(words) >= 3 and words[2] == "--from":
        return _spec_import(words, castra)
    if head == "spec" and len(words) >= 4 and words[3] == "--accept":
        return _spec_accept(words, castra)
    raise Refused(_usage())


def _role_ask(words: list[str], castra: Path) -> list[str]:
    """One step of a named role: the only thing the door runs that costs money."""
    if len(words) < 3:
        raise Refused("role ask needs a box name")
    name = words[2]
    if not _clean(name, NAME_CHARS):
        raise Refused("a box name is letters, digits, dot, dash or underscore")
    box = _box(name, castra)
    rest = words[3:]
    role = task = None
    brief: list[str] = []
    paths = None
    as_json = False
    while rest:
        item = rest.pop(0)
        if item == "--role":
            role = _value(rest, "--role")
            if role not in ROLES:
                raise Refused(f"role is one of {', '.join(ROLES)}")
        elif item == "--task":
            task = _value(rest, "--task")
            if not _clean(task, TASK_CHARS):
                raise Refused("a task id is letters, digits, dot, dash or underscore")
        elif item == "--file":
            brief.append(_file(_value(rest, "--file"), box))
        elif item == "--text":
            text = _value(rest, "--text")
            if not text.strip():
                raise Refused("--text is empty")
            if len(text) > TEXT_CHARS:
                raise Refused(f"--text is longer than {TEXT_CHARS} characters")
            brief.append(text)
        elif item == "--paths":
            paths = _value(rest, "--paths")
        elif item == "--json":
            as_json = True
        else:
            raise Refused(f"role ask does not take {item}")
    if role is None or task is None:
        raise Refused("role ask needs --role and --task")
    if len(brief) != 1:
        raise Refused("role ask needs exactly one brief: --file or --text")
    _ceiling(box)
    argv = ["role", "ask", name, "--role", role, "--task", task]
    argv += (["--paths", paths] if paths else [])
    source = brief[0]
    argv += (["--file", source] if Path(source).is_absolute() else ["--text", source])
    argv += (["--json"] if as_json else [])
    return argv


def _dispatch(words: list[str], castra: Path) -> list[str]:
    """The whole task: the executor proposes, the gates judge, the host commits and records."""
    name = _box_name(words, castra, 1)
    box = _box(name, castra)
    rest = words[2:]
    task = None
    as_json = False
    while rest:
        item = rest.pop(0)
        if item == "--task":
            task = _value(rest, "--task")
            if not _clean(task, TASK_CHARS):
                raise Refused("a task id is letters, digits, dot, dash or underscore")
        elif item == "--json":
            as_json = True
        else:
            raise Refused(f"dispatch does not take {item}")
    if task is None:
        raise Refused("dispatch needs --task, the id of a contract in mandata")
    if not (box.root / "mandata" / f"{task}.toml").is_file():
        raise Refused(f"no task {task!r} in mandata: a contract comes first")
    _ceiling(box)
    run = ["dispatch", name, "--task", task]
    return run + (["--json"] if as_json else [])


def _verify(words: list[str], castra: Path) -> list[str]:
    """Judge the change: Trajan reads it and the verdict is written by the host, not the box."""
    name = _box_name(words, castra, 1)
    box = _box(name, castra)
    rest = words[2:]
    since = diff = None
    out = None
    as_json = False
    while rest:
        item = rest.pop(0)
        if item == "--since":
            since = _value(rest, "--since")
            if not _clean_rev(since):
                raise Refused("--since takes a revision, not something that looks like a flag")
        elif item == "--diff":
            diff = _file(_value(rest, "--diff"), box)
        elif item == "--out":
            out = _directory(_value(rest, "--out"), box)
        elif item == "--json":
            as_json = True
        else:
            raise Refused(f"verify does not take {item}")
    if since is None and diff is None:
        raise Refused("verify needs a change: --since <rev> or --diff <file>")
    if since is not None and diff is not None:
        raise Refused("verify takes one change: --since or --diff")
    run = ["verify", name]
    run += ["--since", since] if since else ["--diff", str(diff)]
    run += ["--out", str(out)] if out else []
    return run + (["--json"] if as_json else [])


def _clean_rev(text: str) -> bool:
    """A git revision, and never an option: `--since=--output=/x` would write a file."""
    if not text or text.startswith("-") or len(text) > 80:
        return False
    return all(char.isalnum() or char in "._~^@/{}:-" for char in text)


def _run(words: list[str], castra: Path) -> list[str]:
    """Gate a patch by its contract: the box proposes, the host judges and applies."""
    name = _box_name(words, castra, 1)
    box = _box(name, castra)
    rest = words[2:]
    contract = patch = None
    as_json = False
    while rest:
        item = rest.pop(0)
        if item == "--contract":
            contract = _file(_value(rest, "--contract"), box)
        elif item == "--patch":
            patch = _file(_value(rest, "--patch"), box)
        elif item == "--json":
            as_json = True
        else:
            raise Refused(f"run does not take {item}")
    if contract is None or patch is None:
        raise Refused("run needs --contract and --patch, both files in the box")
    _ceiling(box)
    run = ["run", name, "--contract", contract, "--patch", patch]
    return run + (["--json"] if as_json else [])


def _ceiling(box: boxes.Box) -> None:
    """The day's money, as the box's own reports and archive records count it."""
    spent = _spent_today(box.root)
    cap = _cap()
    if spent >= cap:
        raise Refused(
            f"the day's ceiling is spent: {spent:.2f} of {cap:.0f} cents; "
            f"the owner raises {CAP_ENV}"
        )


def _spec_import(words: list[str], castra: Path) -> list[str]:
    """A package built in the box is imported from where the box wrote it."""
    name = _box_name(words, castra, 1)
    box = _box(name, castra)
    rest = words[2:]
    source = None
    as_json = False
    while rest:
        item = rest.pop(0)
        if item == "--from":
            source = _directory(_value(rest, "--from"), box)
        elif item == "--json":
            as_json = True
        else:
            raise Refused(f"spec --from does not take {item}")
    if source is None:
        raise Refused("spec --from needs a directory")
    return ["spec", name, "--from", str(source), *(["--json"] if as_json else [])]


def _spec_accept(words: list[str], castra: Path) -> list[str]:
    """The owner's act, run by the box at his word: the record says how it came in."""
    name = _box_name(words, castra, 1)
    package = words[2]
    if not _clean(package, TASK_CHARS):
        raise Refused("a spec package id is letters, digits, dot, dash or underscore")
    rest = words[4:]
    note = ""
    brought = "owner"
    while rest:
        item = rest.pop(0)
        if item == "--note":
            note = _value(rest, "--note")
        elif item == "--by":
            brought = _value(rest, "--by")
        elif item == "--json":
            continue
        else:
            raise Refused(f"spec --accept does not take {item}")
    stamped = f"{note.strip()} — at the owner's word, through the box door".strip(" —")
    return ["spec", name, package, "--accept", "--by", brought, "--note", stamped]


def _box_name(words: list[str], castra: Path, at: int) -> str:
    if len(words) <= at:
        raise Refused("a box name is the first argument")
    name = words[at]
    if not _clean(name, NAME_CHARS):
        raise Refused("a box name is letters, digits, dot, dash or underscore")
    _box(name, castra)
    return name


def _box(name: str, castra: Path) -> boxes.Box:
    try:
        return boxes.find_box(castra, name, Path.cwd())
    except boxes.HarnessError as error:
        raise Refused(str(error)) from error


def _file(value: str, box: boxes.Box) -> str:
    """A brief may come from a file, and only from the two trees the box already reads.

    The box names the file the way it sees it (``/opt/data/...`` for its own home,
    ``/work/project/...`` for the project); the host reads it where the mount points.
    """
    path = _translated(value, box)
    if not path.is_absolute():
        path = box.root / path
    path = path.resolve()
    for root in (box.root, box.project):
        try:
            path.relative_to(root.resolve())
        except ValueError:
            continue
        if path.is_file():
            return str(path)
    raise Refused(f"the file must exist inside {box.root} or {box.project}")


def _directory(value: str, box: boxes.Box) -> Path:
    """A package directory, the same rule as a brief: inside the trees the box owns."""
    path = _translated(value, box)
    if not path.is_absolute():
        path = box.root / path
    path = path.resolve()
    if path.is_dir() and _inside(path, box):
        return path
    raise Refused(f"the package must be a directory inside {box.root} or {box.project}")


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
        prefix = mount.rstrip("/") + "/"
        if value.startswith(prefix):
            return root / value[len(prefix) :]
    return Path(value)


def _value(rest: list[str], flag: str) -> str:
    if not rest:
        raise Refused(f"{flag} needs a value")
    return rest.pop(0)


def _clean(text: str, limit: int) -> bool:
    if not text or len(text) > limit:
        return False
    return all(char.isalnum() or char in "._-" for char in text)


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


def _usage() -> str:
    return (
        "the door runs: status <box> [--json]; know brief <box> <path> [--json]; "
        "role ask <box> --role aurelius|explorator|censor --task <id> "
        "(--file <path inside the box> | --text <brief>) [--paths a,b] [--json]; "
        "spec <box> --from <dir>; spec <box> <package> [--accept --note <text>]; "
        "desk <box> [--json]; run <box> --contract <path> --patch <path> [--json]; "
        "verify <box> (--since <rev> | --diff <file>) [--out <dir>] [--json]; "
        "dispatch <box> --task <id> [--json]"
    )


def main(argv: list[str] | None = None) -> int:
    """The ssh entry: ``SSH_ORIGINAL_COMMAND`` in, one harness command out, or a refusal."""
    text = os.environ.get("SSH_ORIGINAL_COMMAND", "").strip()
    try:
        words = shlex.split(text)
        run = parse(words, castra_root())
    except ValueError as error:
        print(f"pantheon-remote: the command cannot be read: {error}", file=sys.stderr)
        return 2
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
