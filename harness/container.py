"""The box's container: the agent's own vessel, what ``up`` starts, what ``status`` proves.

The image is pinned by digest (``castrum.toml``): a tag can move, a digest cannot, and ADR-010
asks for a pin. The project is mounted **read-only** because the only writer in a box is
Caesar's gate, not the container; the box's ``cella/`` is the only writable mount, and
``tabularium/`` is mounted read-only so the evidence cannot be edited from inside.

The container runs the agent, not a sleep: ``gateway run`` under the image's own supervisor, so
a crash restarts instead of hiding behind a "running" status. ``status`` asks the agent about
itself (``hermes status``) and reports what it answered — a container that is up with a dead
gateway is not "the agent works".

The image refuses ``--user``: it starts as root and remaps the files it writes to
``HERMES_UID``/``HERMES_GID``, so the box's files belong to the host user. The boundary is the
read-only mount, not the process uid — and the model key arrives through the environment, never
through the compose file.

Docker needs the daemon socket, which this user does not have; the module tries plain
``docker`` and falls back to ``sudo -n docker``. Both failing is an error with the reason,
never a silent "started".
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import time
from dataclasses import dataclass, replace
from pathlib import Path

from . import box as boxes
from . import desk, doctrine

SERVICE = "augustus"
PROJECT_PREFIX = "pantheon-"
PROJECT_MOUNT = "/work/project"
STATE_MOUNT = "/opt/data"
TABULARIUM_MOUNT = "/work/tabularium"
DESK_MOUNT = "/work/desk"
HARNESS_MOUNT = "/work/harness"
DOCTRINE_MOUNT = "/work/docs"
TRAJAN_MOUNT = "/work/trajan"
REPO = Path(__file__).resolve().parent.parent
MEMORY_LIMIT = boxes.DEFAULT_MEM_LIMIT
"""The old name for the default cap: what a box that declares nothing gets."""
PIDS_LIMIT = 256
"""How many processes one box may have: s6, the gateway and the checks it runs fit easily.

A fork bomb inside the box would otherwise take the host's process table with it; the number
is a constant, not a field, because it is a safety rail rather than an appetite."""
BOX_PACKAGES = ("less",)
"""What the image does not carry and the project's checks do need.

The upstream image is pinned by digest, so it cannot be edited in place; the demo project's suite
shells out to `less` for its pager tests, and without it 24 tests are red whatever the change is.
`up` installs these by name and checks the name, so a recreated container is not a new environment.
"""
DOCKER_ENV = "PANTHEON_DOCKER"
HERMES = "/opt/hermes/.venv/bin/hermes"
AGENT_MODEL = "deepseek-flash"
AGENT_PROVIDER = "deepseek"
COMPRESSION = (
    ("compression.threshold", "0.30"),
    ("compression.threshold_tokens", "150000"),
    ("compression.target_ratio", "0.15"),
)
"""When Hermes compresses its own transcript, and how much it keeps afterwards.

The owner's rule for long work: compress near a third of the window occupied, not at half. A
threshold of 0.30 does that by ratio; ``threshold_tokens`` is the absolute cap, because a third of
a million-token window is still three hundred thousand tokens paid on every turn. ``target_ratio``
0.15 keeps a smaller verbatim tail, so the turn after compression costs less than the turn before
it. Hermes summaries the
middle itself with a cheap model and protects the first and last turns — the rules travel with the
prompt and survive."""
APPROVALS = (
    ("approvals.single_query_mode", "approve"),
    ("approvals.unattended_mode", "approve"),
)
"""What Hermes' own approval gate must allow, because nobody is at the other end.

The page talks to the agent through ``hermes chat -q``, and no person watches a prompt inside the
container: the image's default denies flagged actions there, which turned ``execute_code`` into a
tool that answers "blocked" instead of running. The owner's rule (ADR-062) is that the agent has no
ceilings except secrets, and a secret is still asked for by the agent itself, not by this gate.
``up`` sets both keys, so a recreated container is not a new, quieter agent."""
ARCHITECT_PROFILE = "aurelius"
"""The architect's own home inside the box: a second soul, second memory, second session store.

Hermes reads one ``SOUL.md`` per home, so two roles in one home both say "I am Augustus" — the
architect introduced himself as the orchestrator, which was correct for the files and wrong for the
box. A named profile carries its own soul, memory and sessions while using the launch profile's
model
and key (ADR-066)."""
ARCHITECT_DESCRIPTION = (
    "Архитектор коробки: читает всё, что нужно, — код, тесты, историю, доки и записи; "
    "не пишет и не меняет проект, вердикт считает код."
)
ARCHITECT_SOUL = "AURELIUS.md"
ARCHITECT_GUARD = "guard-write.py"
"""The architect's own lock, shipped with the harness and copied into his home on every ``up``.

Its role is read-only by text; this is the same rule as a mechanism. A ``pre_tool_call`` hook blocks
writes outside his home and any shell, and every refused attempt is appended to
``hooks/denied.jsonl`` — that journal is the metric the rehearsal reads."""
ARCHITECT_HOOK = """{lead}hooks_auto_accept: true
hooks:
  pre_tool_call:
    - matcher: "{matcher}"
      command: "{python} {guard}"
      timeout: 10
"""
ARCHITECT_MATCHER = (
    "write_file|patch|apply_patch|edit_file|str_replace|multi_edit|create_file"
    "|terminal|bash|shell|execute_code|run_command"
)
"""Tools the architect must not have. Reads, search, skills, memory and the web are not here: the
owner wants him looking things up while the architecture is discussed."""
ARCHITECT_TOOLSETS_OFF = ("delegation", "cronjob", "image_gen", "computer_use")
"""Toolsets no role has any use for: the lock must not depend on one hook being first.

The shell is deliberately not here: the owner's decision (2026-11-30) is that the architect reads
everything he needs — code, tests, history, docs, records, the database — and writes nothing. The
read-only mounts make the project unwritable, and the guard keeps the shell inside his own home."""
ARCHITECT_PYTHON = "/opt/hermes/.venv/bin/python3"
MODEL_KEY_ENV = "DEEPSEEK_API_KEY"
"""How Hermes names the key; ``PANTHEON_MODEL_KEY`` is mapped onto it when ``up`` runs."""
STARTUP_SECONDS = 45


@dataclass(frozen=True, slots=True)
class AgentStatus:
    """What the agent says about itself, read from its own status command."""

    gateway: str | None = None
    model: str | None = None
    provider: str | None = None
    platforms: str | None = None

    @property
    def running(self) -> bool:
        return bool(self.gateway and "running" in self.gateway.lower())

    @property
    def line(self) -> str:
        if not self.running:
            return f"gateway not running ({self.gateway or 'no answer'})"
        bits = []
        if self.model:
            bits.append(f"model {self.model}")
        if self.platforms:
            bits.append(f"platforms {self.platforms}")
        return "gateway up" + (", " + ", ".join(bits) if bits else "")


@dataclass(frozen=True, slots=True)
class Container:
    """What the box's container is doing right now, and what the agent inside says."""

    running: bool
    name: str
    image: str
    detail: str
    agent: AgentStatus | None = None

    @property
    def line(self) -> str:
        if not self.running:
            return f"not running — {self.detail}"
        agent = self.agent.line if self.agent is not None else "not asked"
        return f"running — {self.name} {self.detail}; agent: {agent}"


def project_name(box: boxes.Box) -> str:
    """The compose project: one per box, so two boxes never share a namespace."""
    return PROJECT_PREFIX + box.name


def render_compose(box: boxes.Box, image: str | None = None) -> str:
    """``compose.yaml`` from ``castrum.toml``: one service, the agent, seven mounts, one limit."""
    project_mount = _yaml(box.project.as_posix() + ':' + PROJECT_MOUNT + ':ro')
    home_mount = _yaml((box.root / 'cella').as_posix() + ':' + STATE_MOUNT)
    evidence_mount = _yaml(
        (box.root / 'tabularium').as_posix() + ':' + TABULARIUM_MOUNT + ':ro'
    )
    desk_mount = _yaml((box.root / 'desk').as_posix() + ':' + DESK_MOUNT)
    harness_mount = _yaml((REPO / 'harness').as_posix() + ':' + HARNESS_MOUNT + ':ro')
    doctrine_mount = _yaml((REPO / 'docs').as_posix() + ':' + DOCTRINE_MOUNT + ':ro')
    # The verdict's own code: the architect is asked what Trajan checks, and answering from a
    # summary instead of the checks would be a claim about code nobody read.
    trajan_mount = _yaml((REPO / 'trajan').as_posix() + ':' + TRAJAN_MOUNT + ':ro')
    return "\n".join(
        [
            "# Generated by `pantheon up` from castrum.toml. Edit castrum.toml, not this file.",
            "",
            f"name: {_yaml(project_name(box))}",
            "",
            "services:",
            f"  {SERVICE}:",
            f"    image: {_yaml(image or box.image or '')}",
            "    # The agent, supervised by the image's own s6 tree: a crash restarts, it does not",
            "    # hide behind a status that says running.",
            '    command: ["gateway", "run"]',
            "    # Hermes refuses `--user`: it starts as root and remaps what it writes to",
            "    # HERMES_UID/HERMES_GID. The key comes from the caller's environment, never",
            "    # from this file; the boundary is the read-only mount, not the uid.",
            "    environment:",
            f"      - HERMES_UID={os.getuid()}",
            f"      - HERMES_GID={os.getgid()}",
            # The desk is a place the agent may write: its file tool refuses anything
            # outside this list, and a contract it cannot write is a hand it does not have.
            f"      - HERMES_WRITE_SAFE_ROOT={STATE_MOUNT}:{DESK_MOUNT}",
            f"    working_dir: {STATE_MOUNT}",
            "    volumes:",
            f"      - {project_mount}",
            f"      - {home_mount}",
            f"      - {evidence_mount}",
            f"      - {desk_mount}",
            f"      - {harness_mount}",
            f"      - {doctrine_mount}",
            f"      - {trajan_mount}",
            f"    mem_limit: {box.mem_limit}",
            # A box needs no kernel capability: it reads a read-only tree, writes two
            # directories and talks to the model over the network. Dropping them all means a
            # bug in the agent cannot chown, mount, or poke the host.
            "    cap_drop:",
            "      - ALL",
            # The image's supervisor starts as root and hands the agent the host's uid with
            # s6-applyuidgid; without SETUID/SETGID that call fails and the container never
            # reaches the gateway ("unable to set supplementary group list"). CHOWN is what
            # the entrypoint needs to make the box's volume belong to that uid. Only the
            # supervisor has them: the agent itself runs without a single capability.
            "    cap_add:",
            "      - SETUID",
            "      - SETGID",
            "      - CHOWN",
            # The box's volume is 0700 and belongs to the agent's uid; root without this
            # capability cannot even enter it, and the image's entrypoint does exactly that
            # ("cd: can't cd to /opt/data") before the gateway starts.
            "      - DAC_OVERRIDE",
            # No setuid binary may raise the process's rights again: the caps are not
            # "dropped for now", they are gone for the life of the container.
            "    security_opt:",
            '      - "no-new-privileges:true"',
            # One process per check, and a check that forks in a loop stops at this number
            # instead of taking the host's process table with it.
            f"    pids_limit: {PIDS_LIMIT}",
            '    restart: "no"',
            "",
        ]
    )


def up(box: boxes.Box, image: str | None = None) -> Container:
    """Write the compose file, seed the agent's home, start it, and report what answered."""
    if image is not None:
        box = _with_image(box, boxes.check_image(image))
    if box.image is None:
        raise boxes.HarnessError(
            "the box has no image: `pantheon up --image nousresearch/hermes-agent@sha256:...` "
            "pins one first (a tag can move, a digest cannot)"
        )
    box.compose.write_text(render_compose(box), encoding="utf-8")
    _prepare(box)
    _compose(box, "up", "-d")
    facts = state(box)
    if not facts.running:
        return facts
    _provision(box)
    if _model_key(box) is None:
        facts = replace(
            facts,
            detail=facts.detail
            + "; no model key: the agent starts, but it cannot call the model",
        )
    return _await_agent(box, facts)


def down(box: boxes.Box) -> Container:
    """Stop and remove the container; the box's files stay where they are."""
    if not box.compose.is_file() or not boxes.compose_services(box.compose):
        return Container(
            False, f"{project_name(box)}-{SERVICE}-1", box.image or "", "nothing to stop"
        )
    _compose(box, "down", "--remove-orphans")
    return state(box)


def state(box: boxes.Box) -> Container:
    """What compose says about the box's container, or why it says nothing."""
    name = f"{project_name(box)}-{SERVICE}-1"
    if not box.compose.is_file():
        return Container(False, name, box.image or "", "no container yet: `pantheon up` starts it")
    try:
        done = _compose(box, "ps", "--all", "--format", "json")
    except boxes.HarnessError as error:
        return Container(False, name, box.image or "", f"cannot be inspected: {error}")
    rows = _parse_ps(done.stdout)
    for item in rows:
        if str(item.get("State", "")).lower() == "running":
            return Container(True, name, box.image or "", f"since {item.get('Status', 'running')}")
    if rows:
        status = str(rows[0].get("Status", "stopped"))
        return Container(False, name, box.image or "", f"stopped: {status}")
    return Container(False, name, box.image or "", "no container yet: `pantheon up` starts it")


def agent_status(box: boxes.Box) -> AgentStatus | None:
    """Ask the agent about itself; ``None`` when there is no container to ask."""
    if not box.compose.is_file():
        return None
    try:
        done = _compose(box, "exec", "-T", SERVICE, HERMES, "status")
    except boxes.HarnessError:
        return None
    return parse_status(done.stdout)


def parse_status(text: str) -> AgentStatus | None:
    """The agent's own summary: four labelled lines, not a guess about the process."""
    fields: dict[str, str] = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        name, _, value = line.partition(":")
        key = name.strip().lower()
        if key in {"model", "provider", "gateway", "platforms"}:
            fields[key] = value.strip()
    if not fields:
        return None
    return AgentStatus(
        gateway=fields.get("gateway"),
        model=fields.get("model"),
        provider=fields.get("provider"),
        platforms=fields.get("platforms"),
    )


def _prepare(box: boxes.Box) -> None:
    """Give the agent its home once: the box's profile, a model, and the key it needs.

    The key is the box's own secret: it lives in ``cella/.env`` (mode 600, outside git), not in
    the compose file and not in the harness. ``sudo`` strips the caller's environment, so an
    environment passthrough would reach compose and never reach the container.
    """
    home = box.root / "cella"
    home.mkdir(parents=True, exist_ok=True)
    # The desk and the skill that explains it: the agent's hands must exist before it wakes.
    desk.ensure(box)
    desk.install_skill(box)
    # The rules of orchestration are what the agent reads as conventions, and they are refreshed
    # on every `up`: a stale mirror is a rule the box stopped following without saying so.
    doctrine.mirror(box.root)
    soul = box.root / "persona" / "SOUL.md"
    target = home / "SOUL.md"
    if soul.is_file() and not target.exists():
        target.write_text(soul.read_text(encoding="utf-8"), encoding="utf-8")
    if not (home / "config.yaml").is_file():
        # The image knows its own schema version; asking it is safer than writing the file.
        for key, value in (
            ("model.provider", AGENT_PROVIDER),
            ("model.default", AGENT_MODEL),
        ):
            _compose(
                box,
                "run",
                "--rm",
                "--no-deps",
                "-T",
                # The seed must not pass `--user`: the image refuses to start with an
                # arbitrary UID and says so instead of running. Ownership is already right
                # — compose carries HERMES_UID/HERMES_GID, and the image remaps the files
                # it writes to them, so running as root here lands the home on the caller.
                SERVICE,
                HERMES,
                "config",
                "set",
                key,
                value,
            )
    for key, value in COMPRESSION:
        _compose(
            box,
            "run",
            "--rm",
            "--no-deps",
            "-T",
            SERVICE,
            HERMES,
            "config",
            "set",
            key,
            value,
        )
    for key, value in APPROVALS:
        _compose(
            box,
            "run",
            "--rm",
            "--no-deps",
            "-T",
            SERVICE,
            HERMES,
            "config",
            "set",
            key,
            value,
        )
    _prepare_roles(box)
    secret = _model_key_from_env()
    if secret is not None:
        _write_secret(box, secret)


@dataclass(frozen=True, slots=True)
class Role:
    """Another voice in the box: his own Hermes profile, his own soul, his own rights.

    One Hermes home carries one ``SOUL.md``, so a role that must speak for himself needs a profile
    (ADR-066) and, when his role is read-only, a lock that is a mechanism rather than a promise
    (ADR-067). ``shell`` says whether the role may run commands at all: the reproducer and the
    architect must (the architect to read everything), the censor must not.
    """

    name: str
    soul: str
    template: str
    description: str
    shell: bool


ROLES = (
    Role(ARCHITECT_PROFILE, ARCHITECT_SOUL, "aurelius.md", ARCHITECT_DESCRIPTION, shell=True),
    Role(
        "explorator",
        "EXPLORATOR.md",
        "explorator.md",
        "Разведчик и репродьюсер коробки: воспроизводит поломку, пишет красную до правки "
        "проверку и отчёт о причине; ничего не чинит.",
        shell=True,
    ),
    Role(
        "censor",
        "CENSOR.md",
        "censor.md",
        "Цензор коробки: сверяет правку с отчётом и контрактом, ничего не правит и не запускает.",
        shell=False,
    ),
)
"""The box's named subagents. The names are the ones the rules use (ADR-069, ADR-070)."""

ROLE_TOOLSETS_OFF = ("delegation", "cronjob", "image_gen", "computer_use")
"""What no box role has any use for: none of them spawns work or drives a desktop."""
SHELL_TOOLSETS = ("terminal", "code_execution")
"""The toolsets a read-only role must not have at all, whatever the hook says."""
GUARD_FLAG = "--allow-shell"
"""Given to the guard only for a role that has to run commands (the reproducer and the architect).

Shell rights do not widen write rights: the same guard still denies every write outside the role's
own home, every secret, and every command that changes the project or the system."""


def _prepare_roles(box: boxes.Box) -> None:
    """Give every role his own home, once: a profile, a soul, and the rights his role needs."""
    for role in ROLES:
        _prepare_role(box, role)


def _prepare_role(box: boxes.Box, role: Role) -> None:
    """One role: create his profile when he has no soul, then re-assert the lock on every ``up``."""
    home = box.root / "cella" / "profiles" / role.name
    if not (home / "SOUL.md").is_file():
        _compose(
            box,
            "run",
            "--rm",
            "--no-deps",
            "-T",
            SERVICE,
            HERMES,
            "profile",
            "create",
            role.name,
            "--description",
            role.description,
        )
        soul = box.root / "persona" / role.soul
        if not soul.is_file():
            soul = REPO / "harness" / "profiles" / role.template
        home.mkdir(parents=True, exist_ok=True)
        (home / "SOUL.md").write_text(soul.read_text(encoding="utf-8"), encoding="utf-8")
    if role.name == ARCHITECT_PROFILE:
        _seed_living_document(box, home)
    _lock_role(box, role, home)
    # The same approvals as the launch profile, for the same reason (ADR-064): nobody is at
    # the other end of a `-q` turn, so a flagged action must not come back as "blocked".
    for key, value in APPROVALS:
        _compose(
            box,
            "run",
            "--rm",
            "--no-deps",
            "-T",
            SERVICE,
            HERMES,
            "--profile",
            role.name,
            "config",
            "set",
            key,
            value,
        )


def _seed_living_document(box: boxes.Box, home: Path) -> None:
    """The architect's living document, seeded once and never overwritten.

    A template that rewrote itself on every ``up`` would be a form the owner fills in and the box
    erases; the seed is only a starting shape, and the text in it is the architect's afterwards.
    """
    living = home / "ARCHITECTURE.md"
    if living.is_file():
        return
    source = box.root / "persona" / "ARCHITECTURE.md"
    if not source.is_file():
        source = REPO / "harness" / "profiles" / "ARCHITECTURE.md"
    home.mkdir(parents=True, exist_ok=True)
    living.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")


def _lock_role(box: boxes.Box, role: Role, home: Path) -> None:
    """Write the lock, not the promise: the guard script, the hook that fires it, narrow toolsets.

    The script is refreshed on every ``up`` (it is code, not the owner's text); the hook entry is
    added only when the profile's config has none, so an owner's own hooks are never overwritten.
    """
    guard = home / "hooks" / ARCHITECT_GUARD
    guard.parent.mkdir(parents=True, exist_ok=True)
    source = REPO / "harness" / "profiles" / "aurelius-guard.py"
    guard.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    guard.chmod(0o700)
    config = home / "config.yaml"
    text = config.read_text(encoding="utf-8") if config.is_file() else ""
    command = f"{ARCHITECT_PYTHON} {STATE_MOUNT}/profiles/{role.name}/hooks/{ARCHITECT_GUARD}"
    if role.shell:
        command += f" {GUARD_FLAG}"
    if "pre_tool_call" in text:
        # The rights may have changed since the hook was written: the flag is part of the rights,
        # so the line is kept current instead of being left as it was on the first ``up``.
        current = re.sub(
            r"^(\s*command:\s*)\"?[^\n]*hooks/" + re.escape(ARCHITECT_GUARD) + r"[^\n]*\"?$",
            lambda match: f'{match.group(1)}"{command}"',
            text,
            flags=re.M,
        )
        if current != text:
            config.write_text(current, encoding="utf-8")
            text = current
    else:
        block = ARCHITECT_HOOK.format(
            lead="\n" if text and not text.endswith("\n") else "",
            matcher=ARCHITECT_MATCHER,
            python=command.split(" ", 1)[0],
            guard=command.split(" ", 1)[1],
        )
        config.parent.mkdir(parents=True, exist_ok=True)
        with config.open("a", encoding="utf-8") as stream:
            stream.write(block)
        text += block
    if "hooks_auto_accept" not in text:
        # Non-interactive turns never see the consent prompt, so the hook must be pre-approved.
        _compose(
            box,
            "run",
            "--rm",
            "--no-deps",
            "-T",
            SERVICE,
            HERMES,
            "--profile",
            role.name,
            "config",
            "set",
            "hooks_auto_accept",
            "true",
        )
    if role.shell:
        # A right that was taken away on an earlier ``up`` must be given back, or the lock would
        # quietly outlive the decision that changed it.
        _compose(
            box,
            "run",
            "--rm",
            "--no-deps",
            "-T",
            SERVICE,
            HERMES,
            "--profile",
            role.name,
            "tools",
            "enable",
            *SHELL_TOOLSETS,
        )
    off = ROLE_TOOLSETS_OFF if role.shell else (*SHELL_TOOLSETS, *ROLE_TOOLSETS_OFF)
    _compose(
        box,
        "run",
        "--rm",
        "--no-deps",
        "-T",
        SERVICE,
        HERMES,
        "--profile",
        role.name,
        "tools",
        "disable",
        *off,
    )


def _model_key_from_env() -> str | None:
    return os.environ.get("PANTHEON_MODEL_KEY") or os.environ.get(MODEL_KEY_ENV)


def _model_key(box: boxes.Box) -> str | None:
    """Is there a key the agent could use: in this process, or already in its home?"""
    if _model_key_from_env() is not None:
        return "environment"
    path = box.root / "cella" / ".env"
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in lines:
        if line.startswith(f"{MODEL_KEY_ENV}=") and len(line) > len(MODEL_KEY_ENV) + 1:
            return "cella"
    return None


def _write_secret(box: boxes.Box, key: str) -> None:
    """Keep one key line in the agent's own .env; never in the compose file, never printed."""
    path = box.root / "cella" / ".env"
    try:
        lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    except OSError:
        lines = []
    kept = [line for line in lines if not line.startswith(f"{MODEL_KEY_ENV}=")]
    kept.append(f"{MODEL_KEY_ENV}={key}")
    path.write_text("\n".join(kept) + "\n", encoding="utf-8")
    path.chmod(0o600)


def _provision(box: boxes.Box) -> None:
    """Install what the checks need and the image lacks: a failed install is an error."""
    for package in BOX_PACKAGES:
        probe = _compose(
            box, "exec", "-u", "0", SERVICE, "sh", "-c", f"command -v {package}", strict=False
        )
        if probe.returncode == 0:
            continue
        _compose(
            box,
            "exec",
            "-u",
            "0",
            SERVICE,
            "sh",
            "-c",
            f"apt-get update -qq && apt-get install -y -qq {package}",
        )


def _await_agent(box: boxes.Box, facts: Container) -> Container:
    """A container that is up is not yet an agent that answers: wait, then say which it is."""
    deadline = time.monotonic() + STARTUP_SECONDS
    while time.monotonic() < deadline:
        agent = agent_status(box)
        if agent is not None and agent.running:
            return replace(facts, agent=agent)
        time.sleep(1)
    return replace(
        facts,
        detail=facts.detail + f"; the agent did not answer within {STARTUP_SECONDS} s",
    )


def _parse_ps(output: str) -> list[dict[str, object]]:
    """Compose prints a JSON array in v2 and one object per line in some versions."""
    text = output.strip()
    if not text:
        return []
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        rows = []
        for line in text.splitlines():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return [row for row in rows if isinstance(row, dict)]
    if isinstance(data, dict):
        return [data]
    return [row for row in data if isinstance(row, dict)]


def _with_image(box: boxes.Box, image: str) -> boxes.Box:
    """Persist a newly pinned image into the box's file, then use that box."""
    updated = boxes.Box(
        root=box.root, name=box.name, project=box.project, created=box.created, image=image
    )
    box.file.write_text(boxes.render_box(updated), encoding="utf-8")
    return updated


def _yaml(value: str) -> str:
    return json.dumps(value)


def _compose(
    box: boxes.Box, *args: str, env: dict[str, str] | None = None, strict: bool = True
) -> subprocess.CompletedProcess[str]:
    prefix = docker_prefix()
    command = [
        *prefix,
        "compose",
        "-p",
        project_name(box),
        "-f",
        str(box.compose),
        *_run_args(args),
    ]
    try:
        done = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
            timeout=300,
            env=env,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise boxes.HarnessError(f"cannot run docker: {error}") from error
    if strict and done.returncode != 0 and args[0] != "ps":
        detail = (done.stderr or done.stdout).strip().splitlines()
        raise boxes.HarnessError(
            "docker compose "
            + " ".join(args)
            + " failed: "
            + ("; ".join(detail[-4:]) or f"exit {done.returncode}")
        )
    return done


def _run_args(args: tuple[str, ...]) -> tuple[str, ...]:
    """``compose run`` must not leave the image's supervisor holding the command open.

    The image's entrypoint starts the gateway under s6, so a one-off ``run`` of ``hermes config``
    finished its work and then the container stayed up: the caller waited for a command that was
    already over, and ``up`` timed out at five minutes. Pointing the run at the CLI itself skips
    the supervisor; a service start (``up``) still uses the image's own entrypoint.
    """
    if not args or args[0] != "run" or SERVICE not in args:
        return args
    rest = list(args)
    at = rest.index(SERVICE)
    tail = rest[at + 1 :]
    if tail and tail[0] == HERMES:
        tail = tail[1:]
    return (*rest[:at], "--entrypoint", HERMES, SERVICE, *tail)


def docker_prefix() -> tuple[str, ...]:
    """The docker command that works here: the override, then plain, then ``sudo -n``."""
    override = os.environ.get(DOCKER_ENV)
    # An explicit override wins or fails: falling back to the real daemon after a broken
    # override would run real containers in a test that asked for none.
    candidates: list[tuple[str, ...]] = (
        [tuple(shlex.split(override))] if override else [("docker",), ("sudo", "-n", "docker")]
    )
    for prefix in candidates:
        if not prefix or shutil.which(prefix[0]) is None:
            continue
        try:
            done = subprocess.run(
                [*prefix, "version", "--format", "{{.Server.Version}}"],
                capture_output=True,
                text=True,
                check=False,
                timeout=20,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if done.returncode == 0:
            return prefix
    raise boxes.HarnessError(
        "docker is not usable: `${DOCKER_ENV}`, `docker` and `sudo -n docker` cannot reach "
        "the daemon. "
        "The container needs the daemon socket; without it the box and the project still work, "
        "they just have no container."
    )
