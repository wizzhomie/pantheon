"""The runner user: where a box runs code that a change brought in (ADR-100).

A check, a reproduction, a rehearsal — each executes the project's code as the change left it,
and the change may be anyone's. The box that declares ``persona/runner.toml`` runs all of them
as a user that owns nothing (``pantheon-run``): on its own copy of the tree under test, with the
tools and environment the box declares, and with nothing of the owner's in reach.

A box that declares nothing runs its checks as before, as the user that runs the box, and the
verdict says so: an undeclared runner is a known gap, not a silent default.

The runner in force is a context, set once where a command finds its box, so every place that
runs a check reads the same answer without each caller passing it down.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tomllib
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path

from . import box as boxes
from . import globs

CONFIG_FILE = Path("persona") / "runner.toml"
USER_ENV = "PANTHEON_RUNNER"
USER = "pantheon-run"
HOME_ENV = "PANTHEON_RUNNER_HOME"
HOME = Path("/srv/pantheon/run")
SECRET_NAMES = (".env", ".env.*", "*.pem", "*.key", "id_rsa*", "id_ed25519*")
"""Never carried into a copy, whatever the tree: a harness-made copy has none, and if one ever
does, the runner still does not get it."""

_ACTIVE: ContextVar[Runner | None] = ContextVar("pantheon_runner", default=None)


@dataclass(frozen=True, slots=True)
class Runner:
    """Who runs a box's checks, and with what: declared by the box, read once per command."""

    box: str
    user: str
    home: Path
    path: tuple[str, ...] = ()
    links: dict[str, str] = field(default_factory=dict)
    env: dict[str, str] = field(default_factory=dict)


def read(box: boxes.Box) -> Runner | None:
    """The box's runner, or None when it declares none."""
    path = box.root / CONFIG_FILE
    if not path.is_file():
        return None
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise boxes.HarnessError(f"{path} does not parse: {error}") from error
    run_path = data.get("path", [])
    if not isinstance(run_path, list) or not all(isinstance(p, str) for p in run_path):
        raise boxes.HarnessError(f"{path}: path must be a list of directories")
    links = data.get("links", {})
    env = data.get("env", {})
    for key, table in (("links", links), ("env", env)):
        if not isinstance(table, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in table.items()
        ):
            raise boxes.HarnessError(f"{path}: {key} must be a table of strings")
    for inside in links:
        if inside.startswith("/") or ".." in Path(inside).parts:
            raise boxes.HarnessError(f"{path}: link {inside!r} must stay inside the copy")
    return Runner(
        box=box.name,
        user=os.environ.get(USER_ENV, str(data.get("user", USER))),
        home=Path(os.environ.get(HOME_ENV, str(HOME))),
        path=tuple(run_path),
        links=dict(links),
        env=dict(env),
    )


@contextmanager
def active(runner: Runner | None) -> Iterator[None]:
    token = _ACTIVE.set(runner)
    try:
        yield
    finally:
        _ACTIVE.reset(token)


def current() -> Runner | None:
    return _ACTIVE.get()


def copy_of(runner: Runner, tree: Path) -> Path:
    """Where the runner keeps its copy of one tree: stable for the same tree, apart per box."""
    key = hashlib.sha256(str(tree.resolve()).encode("utf-8")).hexdigest()[:12]
    return runner.home / "checks" / runner.box / key


def prepare(runner: Runner, tree: Path) -> Path:
    """The tree as it is now, copied for the runner: the files git would show, nothing more.

    For a git tree that is every tracked and untracked file git does not ignore — the change
    included, ``.env`` and the data directory not; a harness-made copy without git goes whole.
    Either way the secret names are left behind, and the declared links are made afterwards.
    """
    target = copy_of(runner, tree)
    files = _files(tree)
    listing = b"\0".join(item.encode("utf-8") for item in files)
    packed = subprocess.run(
        ["tar", "-c", "-C", str(tree), "--null", "--no-recursion", "-T", "-"],
        input=listing,
        capture_output=True,
        check=False,
    )
    if packed.returncode != 0:
        raise boxes.HarnessError(
            "the tree could not be packed for the runner: "
            + packed.stderr.decode("utf-8", "replace").strip()[:300]
        )
    as_runner(runner, ["rm", "-rf", "--", str(target)])
    as_runner(runner, ["mkdir", "-p", "--", str(target)])
    as_runner(runner, ["tar", "-x", "-C", str(target)], data=packed.stdout)
    for inside, outside in sorted(runner.links.items()):
        place = target / inside
        as_runner(runner, ["mkdir", "-p", "--", str(place.parent)])
        as_runner(runner, ["ln", "-sfn", "--", outside, str(place)])
    return target


def command(
    runner: Runner,
    target: Path,
    argv: list[str] | tuple[str, ...],
    env: dict[str, str] | None = None,
) -> list[str]:
    """``argv`` as the runner runs it: in its copy, with a clean environment the box declared."""
    path = ":".join([*runner.path, "/usr/local/bin", "/usr/bin", "/bin"])
    pairs = {
        "PATH": path,
        "HOME": str(runner.home),
        "LANG": "C.UTF-8",
        **runner.env,
        **(env or {}),
    }
    return [
        "sudo",
        "-n",
        "-u",
        runner.user,
        "--",
        "env",
        "-i",
        "-C",
        str(target),
        *(f"{key}={value}" for key, value in pairs.items()),
        *argv,
    ]


def wrap_policy(runner: Runner, target: Path, text: str) -> str:
    """A trajan policy whose every check runs as the runner in its copy; the rest as written."""
    data = tomllib.loads(text) if text.strip() else {}
    checks = data.get("checks")
    if isinstance(checks, list):
        for check in checks:
            if not isinstance(check, dict) or not isinstance(check.get("argv"), list):
                continue
            env = check.get("env") if isinstance(check.get("env"), dict) else None
            check["argv"] = command(
                runner, target, [str(item) for item in check["argv"]], {
                    str(k): str(v) for k, v in (env or {}).items()
                }
            )
    return dump_toml(data)


def as_runner(
    runner: Runner, argv: list[str], *, data: bytes | None = None, check: bool = True
) -> subprocess.CompletedProcess[bytes]:
    done = subprocess.run(
        ["sudo", "-n", "-u", runner.user, "--", *argv],
        input=data,
        capture_output=True,
        check=False,
        cwd="/",
    )
    if check and done.returncode != 0:
        raise boxes.HarnessError(
            f"as {runner.user}: {argv[0]} failed: "
            + done.stderr.decode("utf-8", "replace").strip()[:400]
        )
    return done


def _files(tree: Path) -> list[str]:
    inside = subprocess.run(
        ["git", "-C", str(tree), "rev-parse", "--is-inside-work-tree"],
        capture_output=True,
        text=True,
        check=False,
    )
    if inside.returncode == 0 and inside.stdout.strip() == "true":
        listed = subprocess.run(
            ["git", "-C", str(tree), "ls-files", "-z", "-co", "--exclude-standard"],
            capture_output=True,
            check=False,
        )
        names = [n for n in listed.stdout.decode("utf-8", "replace").split("\0") if n]
        names = [n for n in names if (tree / n).exists() or (tree / n).is_symlink()]
    else:
        names = [
            str(path.relative_to(tree))
            for path in sorted(tree.rglob("*"))
            if not path.is_dir() and ".git" not in path.relative_to(tree).parts
        ]
    return [
        name
        for name in names
        if not any(globs.matches(pattern, Path(name).name) for pattern in SECRET_NAMES)
    ]


def dump_toml(data: dict[str, object]) -> str:
    """A small TOML writer for a policy: scalars, lists, tables and arrays of tables."""
    lines: list[str] = []
    _table(lines, [], data)
    return "\n".join(lines).strip() + "\n"


def _table(lines: list[str], prefix: list[str], data: dict[str, object]) -> None:
    tables = {k: v for k, v in data.items() if isinstance(v, dict)}
    arrays = {
        k: v
        for k, v in data.items()
        if isinstance(v, list) and v and all(isinstance(item, dict) for item in v)
    }
    for key, value in data.items():
        if key in tables or key in arrays:
            continue
        lines.append(f"{_key(key)} = {_value(value)}")
    for key, value in tables.items():
        lines.append("")
        lines.append("[" + ".".join(_key(part) for part in [*prefix, key]) + "]")
        _table(lines, [*prefix, key], value)
    for key, items in arrays.items():
        for item in items:
            lines.append("")
            lines.append("[[" + ".".join(_key(part) for part in [*prefix, key]) + "]]")
            flat = {k: v for k, v in item.items() if not isinstance(v, dict)}
            for sub_key, sub_value in flat.items():
                lines.append(f"{_key(sub_key)} = {_value(sub_value)}")
            for sub_key, sub_value in item.items():
                if isinstance(sub_value, dict):
                    lines.append(f"{_key(sub_key)} = {_value(sub_value)}")


def _key(key: str) -> str:
    plain = key.replace("_", "").replace("-", "").isalnum()
    return key if plain else json.dumps(key)


def _value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return "[" + ", ".join(_value(item) for item in value) + "]"
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{_key(k)} = {_value(v)}" for k, v in value.items()) + " }"
    raise boxes.HarnessError(f"a policy value of type {type(value).__name__} cannot be written")
