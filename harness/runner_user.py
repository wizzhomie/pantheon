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
from . import globs, secrets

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
    keys: dict[str, tuple[str, ...]] = field(default_factory=dict)
    """Check id → the key names that check gets (ADR-105), from the box's ``key_target``."""
    key_target: Path | None = None
    """The env file the keys are read from: a target of ``persona/secrets.toml``."""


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
    keys, key_target = _keys(box, path, data.get("keys"))
    return Runner(
        box=box.name,
        keys=keys,
        key_target=key_target,
        user=os.environ.get(USER_ENV, str(data.get("user", USER))),
        home=Path(os.environ.get(HOME_ENV, str(HOME))),
        path=tuple(run_path),
        links=dict(links),
        env=dict(env),
    )


def _keys(
    box: boxes.Box, path: Path, raw: object
) -> tuple[dict[str, tuple[str, ...]], Path | None]:
    """``[keys]``: a target of secrets.toml and, per check id, the key names it gets."""
    if raw is None:
        return {}, None
    if not isinstance(raw, dict) or not isinstance(raw.get("target"), str):
        raise boxes.HarnessError(f"{path}: [keys] needs target = a target of secrets.toml")
    checks = raw.get("checks", {})
    if not isinstance(checks, dict) or not all(
        isinstance(names, list) and all(isinstance(n, str) and secrets.NAME.match(n) for n in names)
        for names in checks.values()
    ):
        raise boxes.HarnessError(f"{path}: [keys.checks] maps a check id to a list of env names")
    _url, targets = secrets.read_config(box.root)
    target = targets.get(raw["target"])
    if target is None:
        raise boxes.HarnessError(f"{path}: keys.target {raw['target']!r} is not declared")
    return {str(k): tuple(v) for k, v in checks.items()}, target


def key_file(runner: Runner, check: str) -> Path:
    """Where the runner keeps one check's keys: under its own home, readable by it alone."""
    slug = "".join(c if c.isalnum() or c in "-_." else "-" for c in check)
    return runner.home / "keys" / runner.box / f"{slug}.env"


def write_keys(runner: Runner) -> None:
    """Hand each declared check its keys, as files only the runner reads; never on a command line.

    Rewritten at every prepare, so a rotated key reaches the next check run. A name the target
    does not hold is a refusal that says where to get it, not a check that fails mysteriously.
    """
    if not runner.keys or runner.key_target is None:
        return
    wanted = tuple(sorted({name for names in runner.keys.values() for name in names}))
    values = secrets.env_values(runner.key_target, wanted)
    missing = [name for name in wanted if name not in values]
    if missing:
        raise boxes.HarnessError(
            f"the checks need {', '.join(missing)}, not set in {runner.key_target}: ask the "
            "owner for it with secret_ask"
        )
    for check, names in sorted(runner.keys.items()):
        content = "".join(f"{name}='{values[name]}'\n" for name in names)
        place = key_file(runner, check)
        as_runner(
            runner,
            ["sh", "-c", 'umask 077; mkdir -p -- "$1"; cat > "$2"', "sh", str(place.parent),
             str(place)],
            data=content.encode("utf-8"),
        )


KEYED = (
    'f="$0"; m="$1"; shift; set -a; . "$f"; set +a; set -o pipefail; '
    '"$@" 2>&1 | /usr/bin/python3 -c "$m" "$f"'
)
"""How a check with keys runs: the keys sourced from the runner's file, the output masked."""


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
    write_keys(runner)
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
            argv = [str(item) for item in check["argv"]]
            if str(check.get("id")) in runner.keys:
                place = key_file(runner, str(check.get("id")))
                argv = ["/bin/bash", "-c", KEYED, str(place), secrets.MASKER, *argv]
            check["argv"] = command(
                runner, target, argv, {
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
