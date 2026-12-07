"""The workbench: a draft of a change, running, before it goes through the gate.

Design work is a loop — change, look, change again — and a gate on every turn of it is the
wrong price. A preview is not the project: it is a throwaway copy of the project's committed
tree with a draft patch on top, started by the box's own command, so the owner looks at the
change running and the gate is passed once, when the draft is taken (``dispatch`` with the same
patch).

The copy runs someone else's code, so it never runs as the owner: everything here happens as
the runner user (``pantheon-run``), which owns nothing and can read no secret. The box declares
how its project starts in ``persona/preview.toml``; the harness knows nothing about any project.
"""

from __future__ import annotations

import os
import re
import subprocess
import time
import tomllib
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from . import box as boxes

CONFIG_FILE = Path("persona") / "preview.toml"
RUNNER_ENV = "PANTHEON_RUNNER"
RUNNER = "pantheon-run"
"""The user a draft runs as (ADR-100): no secrets, no box records, no owner's home."""
WORKSPACE_ENV = "PANTHEON_RUNNER_HOME"
WORKSPACE = Path("/srv/pantheon/run")
CHROMIUM_ENV = "PANTHEON_CHROMIUM"
CHROMIUM = Path("/srv/pantheon/tools/chromium/headless_shell")
SHOTS = Path("previews") / "shots"
"""Inside the box: the screenshots of the last preview, for the owner and the record."""
VIEWPORTS = {"desktop": "1440,900", "phone": "390,844"}
READY_SECONDS = 40.0
UNIT_PREFIX = "pantheon-preview-"


@dataclass(frozen=True, slots=True)
class Config:
    """How the box's project starts for a look: declared once by the box, read every time."""

    argv: tuple[str, ...]
    port: int
    host: str
    url: str
    env: dict[str, str] = field(default_factory=dict)
    ready: str = "/"
    pages: tuple[str, ...] = ("/",)
    memory: str = "1G"


@dataclass(frozen=True, slots=True)
class Preview:
    status: str
    url: str | None
    pages: tuple[str, ...] = ()
    shots: tuple[Path, ...] = ()
    notes: tuple[str, ...] = ()


def read_config(box: boxes.Box) -> Config:
    path = box.root / CONFIG_FILE
    if not path.is_file():
        raise boxes.HarnessError(
            f"{box.name} declares no preview: {CONFIG_FILE} says how its project starts "
            "(argv, port, host, url) — the box's word, not the harness's"
        )
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise boxes.HarnessError(f"{path} does not parse: {error}") from error
    argv = data.get("argv")
    if not isinstance(argv, list) or not argv or not all(isinstance(a, str) for a in argv):
        raise boxes.HarnessError(f"{path}: argv must be a non-empty list of strings")
    port = data.get("port")
    if not isinstance(port, int) or not 1024 <= port <= 65535:
        raise boxes.HarnessError(f"{path}: port must be a number between 1024 and 65535")
    host = str(data.get("host", "127.0.0.1"))
    env = data.get("env", {})
    if not isinstance(env, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in env.items()
    ):
        raise boxes.HarnessError(f"{path}: env must be a table of strings")
    pages = data.get("pages", ["/"])
    if not isinstance(pages, list) or not all(isinstance(p, str) for p in pages):
        raise boxes.HarnessError(f"{path}: pages must be a list of paths")
    fill = {"port": str(port), "host": host}
    return Config(
        argv=tuple(item.format(**fill) for item in argv),
        port=port,
        host=host,
        url=str(data.get("url", f"http://{host}:{port}")).rstrip("/"),
        env={key: value.format(**fill) for key, value in env.items()},
        ready=str(data.get("ready", "/")),
        pages=tuple(pages),
        memory=str(data.get("memory", "1G")),
    )


def runner() -> str:
    return os.environ.get(RUNNER_ENV, RUNNER)


def unit(box: boxes.Box) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", box.name):
        raise boxes.HarnessError(f"{box.name}: a preview needs a plain box name")
    return f"{UNIT_PREFIX}{box.name}"


def copy_dir(box: boxes.Box) -> Path:
    return Path(os.environ.get(WORKSPACE_ENV, str(WORKSPACE))) / "preview" / box.name


def stop(box: boxes.Box) -> Preview:
    """Stop the box's preview, if one runs; the copy stays until the next start replaces it."""
    _sudo(["systemctl", "stop", f"{unit(box)}.service"], check=False)
    return Preview("stopped", None)


def start(box: boxes.Box, patch: Path | None) -> Preview:
    """The project's committed tree, the draft on top, started as the runner; then a look."""
    config = read_config(box)
    name = unit(box)
    notes: list[str] = []
    stop(box)
    _sudo(["systemctl", "reset-failed", f"{name}.service"], check=False)
    target = copy_dir(box)
    _as_runner(["rm", "-rf", "--", str(target)])
    _as_runner(["mkdir", "-p", "--", str(target)])
    tree = subprocess.run(
        ["git", "-C", str(box.project), "archive", "--format=tar", "HEAD"],
        capture_output=True,
        check=False,
    )
    if tree.returncode != 0:
        raise boxes.HarnessError(
            "the project's committed tree could not be read: "
            + tree.stderr.decode("utf-8", "replace").strip()[:300]
        )
    _as_runner(["tar", "-x", "-C", str(target)], data=tree.stdout)
    head = _git(box.project, "rev-parse", "--short", "HEAD")
    notes.append(f"the copy is the project's committed tree at {head}, without its untracked files")
    if patch is not None:
        text = patch.read_bytes()
        applied = _as_runner(
            ["git", "apply", "--whitespace=nowarn", "-"], data=text, cwd=target, check=False
        )
        if applied.returncode != 0:
            return Preview(
                "refused",
                None,
                notes=(
                    *notes,
                    "the draft does not apply to the committed tree: "
                    + applied.stderr.decode("utf-8", "replace").strip()[:400],
                ),
            )
        notes.append(f"the draft {patch.name} is applied on top")
    else:
        notes.append("no draft: the preview shows the project as it is committed")
    command = [
        "systemd-run",
        f"--unit={name}",
        "--collect",
        f"--uid={runner()}",
        f"--gid={runner()}",
        f"--working-directory={target}",
        f"--property=MemoryMax={config.memory}",
        "--property=TasksMax=256",
        "--property=NoNewPrivileges=yes",
    ]
    command += [f"--setenv={key}={value}" for key, value in sorted(config.env.items())]
    command += ["--", *config.argv]
    _sudo(command)
    local = f"http://127.0.0.1:{config.port}" if config.host in ("0.0.0.0", "::") else (
        f"http://{config.host}:{config.port}"
    )
    if not _ready(local + config.ready):
        log = _sudo(
            ["journalctl", "-u", f"{name}.service", "-n", "15", "--no-pager", "-o", "cat"],
            check=False,
        )
        stop(box)
        return Preview(
            "failed",
            None,
            notes=(
                *notes,
                f"the project did not answer {config.ready} within {READY_SECONDS:.0f} s; its "
                "last lines: " + log.stdout.decode("utf-8", "replace").strip()[-600:],
            ),
        )
    shots, shot_note = _shoot(box, config, local)
    notes.append(shot_note)
    return Preview(
        "running",
        config.url,
        pages=tuple(config.url + page for page in config.pages),
        shots=shots,
        notes=tuple(notes),
    )


def _shoot(box: boxes.Box, config: Config, local: str) -> tuple[tuple[Path, ...], str]:
    """Screenshots of the declared pages, taken by the runner's browser and kept in the box."""
    chromium = Path(os.environ.get(CHROMIUM_ENV, str(CHROMIUM)))
    if not chromium.is_file():
        return (), f"no screenshots: no browser at {chromium}"
    out = box.root / SHOTS
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.png"):
        old.unlink()
    scratch = copy_dir(box).parent / f"{box.name}-shots"
    _as_runner(["mkdir", "-p", "--", str(scratch)])
    taken: list[Path] = []
    for page in config.pages:
        slug = re.sub(r"[^a-z0-9]+", "-", page.lower()).strip("-") or "root"
        for view, size in VIEWPORTS.items():
            inside = scratch / f"{slug}-{view}.png"
            done = _as_runner(
                [
                    str(chromium),
                    "--no-sandbox",
                    "--hide-scrollbars",
                    f"--window-size={size}",
                    "--virtual-time-budget=5000",
                    f"--screenshot={inside}",
                    local + page,
                ],
                check=False,
                cwd=scratch,
            )
            if done.returncode != 0:
                continue
            image = _as_runner(["cat", "--", str(inside)], check=False)
            if image.returncode == 0 and image.stdout:
                kept = out / inside.name
                kept.write_bytes(image.stdout)
                taken.append(kept)
    if not taken:
        return (), "no screenshots: the browser took none"
    return tuple(taken), f"{len(taken)} screenshots in {SHOTS}"


def _ready(url: str) -> bool:
    deadline = time.monotonic() + READY_SECONDS
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as answer:
                if answer.status < 500:
                    return True
        except (urllib.error.URLError, OSError, ValueError):
            pass
        time.sleep(0.5)
    return False


def _sudo(argv: list[str], *, check: bool = True) -> subprocess.CompletedProcess[bytes]:
    done = subprocess.run(["sudo", "-n", *argv], capture_output=True, check=False)
    if check and done.returncode != 0:
        raise boxes.HarnessError(
            f"{argv[0]} failed: " + done.stderr.decode("utf-8", "replace").strip()[:400]
        )
    return done


def _as_runner(
    argv: list[str], *, data: bytes | None = None, cwd: Path | None = None, check: bool = True
) -> subprocess.CompletedProcess[bytes]:
    """One command as the runner: the only way this module touches the copy."""
    command = ["sudo", "-n", "-u", runner(), "--"]
    if cwd is not None:
        command += ["env", "-C", str(cwd)]
    done = subprocess.run([*command, *argv], input=data, capture_output=True, check=False)
    if check and done.returncode != 0:
        raise boxes.HarnessError(
            f"as {runner()}: {argv[0]} failed: "
            + done.stderr.decode("utf-8", "replace").strip()[:400]
        )
    return done


def _git(project: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(project), *args], capture_output=True, text=True, check=False
    )
    return done.stdout.strip() or "?"


def render(result: Preview) -> list[str]:
    lines = [f"preview    {result.status}"]
    if result.url:
        lines.append(f"url        {result.url}")
    lines += [f"page       {page}" for page in result.pages]
    lines += [f"shot       {shot}" for shot in result.shots]
    lines += [f"note       {note}" for note in result.notes]
    return lines


def as_json(result: Preview) -> dict[str, object]:
    return {
        "status": result.status,
        "url": result.url,
        "pages": list(result.pages),
        "shots": [str(shot) for shot in result.shots],
        "notes": list(result.notes),
    }
