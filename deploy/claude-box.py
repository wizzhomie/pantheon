#!/usr/bin/env python3
"""The box's Claude agents, in the box (ADR-096, as the owner meant it): one container per role.

Next to the box's Hermes container, never instead of it: the same project read-only, the same
records, the same harness, under their own compose project, so `pantheon up` (which writes the
box's own compose file) neither sees nor rewrites them. Each container runs `claude
remote-control` for one role: the owner talks to it from the Claude app.

    deploy/claude-box.py render <box-dir>     write the role files and the compose file; print paths
    deploy/claude-box.py up <box-dir>         render, then start the two containers (sudo docker)
    deploy/claude-box.py down <box-dir>       stop them; the Hermes container is not touched
    deploy/claude-box.py pin <box-dir>        note each running role's chat, so a restart rejoins it

A role's chat is pinned in ``<box>/claude/<role>.session``: with it the container rejoins that
chat on every start (``--session-id``; the settings travel with it, checked on 2.1.337), without
it a start opens a new chat. Delete the file and run ``up`` to give a role a fresh chat.

What a role container has:
- uid of the agent user (not the owner's): the owner's 600 files, `.env` among them, stay closed;
- the agent user's home, for its own subscription login and its role folder;
- the claude binary of the host, read-only; the role's settings (instructions at session start,
  the architect's lock before every tool call), read-only and owned by root.
"""

from __future__ import annotations

import json
import os
import pwd
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from harness import agents, doctrine, remote  # noqa: E402
from harness import box as boxes  # noqa: E402

USERS = {
    "orchestrator": os.environ.get("PANTHEON_AGENT_USER", "pantheon-agent"),
    "architect": os.environ.get("PANTHEON_ARCHITECT_USER", "pantheon-aurelius"),
}
"""Each role is its own OS user (ADR-097): their homes and desks are apart by ownership, so an
agent free on the host cannot write the other's. Both are in the group ``pantheon-agents``."""


ON_HOST = frozenset(
    name
    for name in os.environ.get("PANTHEON_ROLES_ON_HOST", "orchestrator,architect").split(",")
    if name
)
"""Roles that left their container and work on the host as guests (ADR-097, ADR-098): their
service is `deploy/host/pantheon-<box>-<role>.service`, so the compose file has no container for
them; starting one would put two clients on the same pinned chat."""


def _user(role: str) -> str:
    return USERS[role]
CLAUDE_DIR = Path("/usr/lib/node_modules/@anthropic-ai/claude-code")
SHARED = Path("/usr/local/lib/pantheon")
"""Root-owned: the agents read these and cannot change them."""
ROLES = ("orchestrator", "architect")
NAMES = {"orchestrator": "Август · оркестратор", "architect": "Аврелий · архитектор"}
PYTHON = "/opt/hermes/.venv/bin/python3"
READ_ONLY_DOOR: dict[str, dict[str, dict[str, str | None] | None]] = {
    "architect": remote.READS_ONLY,
}
"""The roles whose door only reads. The rule lives in ``harness/remote.py`` and is held twice: by
the door script, which the agent cannot edit, and by the far end, through the key's
``--reads-only`` (ADR-097: an agent free on the host can call ssh past the script)."""
DOOR_SCRIPT = """#!{python}
# The box's door for its Claude agents (ADR-095): one ssh call whose far end runs only
# bin/pantheon-remote. The agent names the command, the door names the key.
import os, shlex, sys
ALLOWED = {allowed}
words = sys.argv[1:] or ["help"]
if ALLOWED is not None:
    if words[0] not in ALLOWED:
        sys.exit(f"door: this role's door only reads: {{', '.join(sorted(ALLOWED))}}")
    actions = ALLOWED[words[0]]
    if actions is not None:
        action = words[1] if len(words) > 1 else ""
        if action not in actions:
            sys.exit(f"door: {{words[0]}} here takes only: {{', '.join(sorted(actions))}}")
        flag = actions[action]
        if flag and not any(w == flag or w.startswith(flag + "=") for w in words[2:]):
            sys.exit(f"door: {{words[0]}} {{action}} here only with {{flag}}: it writes nothing")
key = os.path.expanduser("~/.ssh/id_box")
os.execvp("ssh", ["ssh", "-i", key, "-o", "BatchMode=yes", "-o",
                  "StrictHostKeyChecking=accept-new", "ubuntu@host.docker.internal",
                  shlex.join(words)])
"""
"""The image's python: the lock is a python script."""

RECALL_BUDGET = 6000
"""What the compaction hook may print. Claude Code keeps about 10 000 characters of one hook's
output and replaces a longer one with a 2 KB preview; the role's own text arrives in another hook
at the same moment, so this one stays well under the limit and points to the file for the rest."""
KEEP = (
    "the owner's preferences and decisions in this chat",
    "the task in hand and its next step",
    "the files and records it rests on",
    "open questions, and who holds each",
)
"""What must outlive a compaction, whatever the summary kept (the "fact retrieval" of the Koog
team: a fixed list of concepts beats a free retelling, which drops details and sends the agent
exploring again)."""
RECALL_SCRIPT = """#!{python}
# After Claude Code compacts the context, the box gives the agent back what must not be lost:
# a fixed list of what to keep, and the head of its own handoff.md. Installed root-owned.
import sys
from pathlib import Path
home = Path(sys.argv[1])
budget = {budget}
keep = {keep!r}
lines = ["## Your context was just compacted", "",
         "Before the next step, make sure you still hold these four; the summary above may "
         "have lost details. Take what is missing from your handoff below, or ask the owner: "
         "do not guess.", ""]
lines += [f"{{n}}. {{item}}" for n, item in enumerate(keep, 1)]
handoff = home / "handoff.md"
if not handoff.is_file():
    lines += ["", f"There is no {{handoff}} yet: write one now, starting with these four."]
    print("\\n".join(lines))
    sys.exit(0)
text = handoff.read_text(encoding="utf-8", errors="replace")
room = budget - sum(len(line) + 1 for line in lines) - 300
head, used = [], 0
for line in text.splitlines():
    if used + len(line) + 1 > room:
        break
    head.append(line)
    used += len(line) + 1
lines += ["", f"### {{handoff}}, the first {{used}} of {{len(text)}} characters", "", *head]
if used < len(text):
    lines += ["", f"The rest is in {{handoff}}: read it now, before the next step."]
print("\\n".join(lines))
"""

WHERE = """## Where things are in this box

- `/work/project` — the project, read-only. Its secrets (`.env`) are closed to you; work that
  needs them is run by the box on the host, not by you.
- `/work/tabularium` — verdicts, `/work/desk` — the desk, `/work/harness`, `/work/docs`,
  `/work/trajan` — Pantheon itself and its decisions. All read-only.
- `/opt/data` — the box itself, read-only: tasks (`mandata`), records (`acta`, `archivum`),
  the frame. The owner's secrets in it are closed to you.
- `/opt/data/claude/facts/ARCHITECTURE-FACTS.md` — the latest architecture snapshot (the door's
  `arch` writes it in a closed part of the box; a copy lands here each time it changes).
- `/opt/data/claude/work/{role}` — your desk inside the box, writable: a contract, a patch, a
  draft or a note you want the box to act on goes here, because the door only takes files
  inside the box. Your home and this desk are the only places you write.
- Your home is `{home}`: your `handoff.md` and your notes live there. Begin `handoff.md` with
  what must outlive a compaction ({keep}): after one, the box hands you back its head. If it has no
  `handoff.md` yet, read `predecessor/` there first: what the DeepSeek agent in this role left
  (its handoff, notes, memory). Take what still holds, say what you could not confirm, then
  write your own `handoff.md`.

## The door: how you make the box run something

You do not run the product's checks with its keys yourself; the box does, on the host, and you
read the answer. The door runs any `pantheon` command and nothing else:

    {door} help

`help` says what the door takes; any other `pantheon` command goes the same way, e.g.
`{door} status docflow`. You never name the key: the door does.{door_limits}
Name files as you see them (`/opt/data/...`, `/work/project/...`); a file outside the box is
refused. The verdict is computed on the host and written there: you read it, you do not write it.
"""


def _box(path: Path) -> boxes.Box:
    return boxes.read_box(path / "castrum.toml")


def _home(box: boxes.Box, role: str) -> Path:
    return Path(f"/home/{_user(role)}/agents/{box.name}/{role}")


def _image(box: boxes.Box) -> str:
    compose = (box.root / "compose.yaml").read_text(encoding="utf-8")
    for line in compose.splitlines():
        stripped = line.strip()
        if stripped.startswith("image:"):
            return stripped.split(":", 1)[1].strip().strip('"')
    raise SystemExit(f"no image in {box.root / 'compose.yaml'}")


INJECT_LIMIT = 9500
"""Claude Code puts at most about 10 000 characters of a SessionStart hook into the context; a
longer output is saved to a file and only a preview is shown (seen on 2.1.337: the orchestrator
got the first 2 KB of its soul and nothing of where the project is). The injected text stays
under this, and the box's rules, the long part, are a file the agent is told to read."""
TO_ARCHITECT = """## Questions Augustus hands you

The box's rules tell Augustus when a question is yours (a boundary, the plan, a metric, a
departure from a decision). He says so to the owner and leaves the same note in
`/opt/data/claude/work/orchestrator/to-aurelius.md`. Read it at the start of a conversation and
when the owner mentions it; answer in this chat, and keep the answer in your notes.
"""
RULES_NOTE = """## The box's rules of orchestration

They are long, so they are a file: read `{path}` at the start of every session, before any
work, and again after the context was compacted. They are the rules this box follows.
"""


KNOW_NOTE = """
`know` is yours to read the knowledge graph: `know status docflow`, `know brief docflow <paths>`,
`know impact docflow <paths>`. You author the declared part: write a draft on your desk and check
it with `know build docflow --draft /opt/data/claude/work/architect/<file>` — it shows gaps and
warnings against the code and writes nothing. Your draft reaches the project through Augustus and
the gates; the owner signs it. You do not write the project, its `.pantheon/`, the built graph
or the verdicts."""


def _told(box: boxes.Box, role: str, home: Path, shared: Path, out: Path) -> str:
    """What the role is told at session start: short enough to arrive whole."""
    soul = agents._soul(box.root, role)[0].strip()
    limits = ""
    if role in READ_ONLY_DOOR:
        allowed = ", ".join(sorted(READ_ONLY_DOOR[role]))
        limits = f"\nYour door only reads: {allowed}. Running and spending is Augustus's work."
        if "know" in READ_ONLY_DOOR[role]:
            limits += KNOW_NOTE
    where = WHERE.format(
        home=home, role=role, door=shared / f"door-{role}", door_limits=limits, keep="; ".join(KEEP)
    )
    parts = [soul, agents.LIVING.strip(), where.strip()]
    if role == "architect":
        parts.append(TO_ARCHITECT.strip())
    if role in agents.DOCTRINE_ROLES:
        rules = doctrine.text(box.root)
        if rules is not None:
            (out / "rules.md").write_text(rules, encoding="utf-8")
            parts.append(RULES_NOTE.format(path=shared / "rules.md").strip())
    text = "\n\n".join(parts) + "\n"
    if len(text) > INJECT_LIMIT:
        raise SystemExit(f"{role}: {len(text)} characters at session start, over {INJECT_LIMIT}")
    return text


def render(path: Path, out: Path) -> dict[str, Path]:
    """Write each role's instructions, settings and the compose file into ``out``."""
    box = _box(path)
    out.mkdir(parents=True, exist_ok=True)
    services: list[str] = []
    (out / "recall").write_text(
        RECALL_SCRIPT.format(python=PYTHON, budget=RECALL_BUDGET, keep=KEEP), encoding="utf-8"
    )
    for role in ("orchestrator", "architect"):
        home = _home(box, role)
        shared = SHARED / box.name
        text = _told(box, role, home, shared, out)
        (out / f"{role}.md").write_text(text, encoding="utf-8")
        allowed = READ_ONLY_DOOR.get(role)
        (out / f"door-{role}").write_text(
            DOOR_SCRIPT.format(
                python=PYTHON, allowed=repr(allowed) if allowed is not None else "None"
            ),
            encoding="utf-8",
        )
        recall = f"{PYTHON} {shared}/recall {home}"
        hooks: dict[str, object] = {
            "SessionStart": [
                {"hooks": [{"type": "command", "command": f"cat {shared}/{role}.md"}]},
                {"matcher": "compact", "hooks": [{"type": "command", "command": recall}]},
            ]
        }
        if role == "architect":
            desk = f"/opt/data/claude/work/{role}"
            guard = f"{PYTHON} {SHARED}/guard.py --claude --allow-shell --home {home} --also {desk}"
            lock = {"type": "command", "command": guard}
            hooks["PreToolUse"] = [{"matcher": "*", "hooks": [lock]}]
        settings = {"permissions": {"allow": list(agents.ACT_TOOLS)}, "hooks": hooks}
        (out / f"{role}.json").write_text(
            json.dumps(settings, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        other = next(name for name in ROLES if name != role)
        user = _user(role)
        agent = pwd.getpwnam(user)
        # One user for both roles (an override) needs the other's home hidden by a mount; two
        # users keep it apart by ownership, and the other's home is not mounted at all.
        hidden = f'\n      - "{_home(box, other)}:size=1m"' if _user(other) == user else ""
        """The other role's home is covered by an empty tmpfs: one uid, two private homes."""
        pinned = out / f"{role}.session"
        if pinned.is_file() and pinned.read_text(encoding="utf-8").strip():
            opening = f'"--session-id", "{pinned.read_text(encoding="utf-8").strip()}"'
        else:
            opening = f'"--name", "{NAMES[role]}", "--spawn", "session"'
        if role in ON_HOST:
            continue
        services.append(
            f"""  {role}:
    image: "{_image(box)}"
    user: "{agent.pw_uid}:{agent.pw_gid}"
    entrypoint: ["/opt/claude/bin/claude.exe"]
    command: ["remote-control", {opening},
              "--settings", "{shared}/{role}.json"]
    working_dir: "{home}"
    environment:
      - HOME=/home/{user}
      # The project belongs to the owner's uid; git refuses such a tree unless it is named.
      - GIT_CONFIG_COUNT=1
      - GIT_CONFIG_KEY_0=safe.directory
      - GIT_CONFIG_VALUE_0=/work/project
    stdin_open: true
    extra_hosts:
      - "host.docker.internal:host-gateway"
    volumes:
      - "/home/{user}:/home/{user}"
      - "{CLAUDE_DIR}:/opt/claude:ro"
      - "{SHARED}:{SHARED}:ro"
      - "{SHARED / box.name / "passwd"}:/etc/passwd:ro"
      - "{SHARED / box.name / "group"}:/etc/group:ro"
      - "{box.project}:/work/project:ro"
      - "{box.root}:/opt/data:ro"
      # Each role writes only its own desk and reads the other's: one uid serves both
      # containers, so the boundary is the mount, not the user.
      - "{box.root / "claude" / "work" / role}:/opt/data/claude/work/{role}"
      - "{box.root / "claude" / "work" / other}:/opt/data/claude/work/{other}:ro"
      - "{box.root / "tabularium"}:/work/tabularium:ro"
      - "{box.root / "desk"}:/work/desk:ro"
      - "{REPO_LIVE / "harness"}:/work/harness:ro"
      - "{REPO_LIVE / "docs"}:/work/docs:ro"
      - "{REPO_LIVE / "trajan"}:/work/trajan:ro"
    tmpfs:{hidden}
      - "/home/{user}/DocFlow:size=1m"
    mem_limit: 2g
    cap_drop:
      - ALL
    security_opt:
      - "no-new-privileges:true"
    pids_limit: 256
    restart: unless-stopped
"""
        )
    # ssh refuses a uid without a passwd entry: the container gets one for the agent, and root.
    entries = {name: pwd.getpwnam(name) for name in dict.fromkeys(USERS.values())}
    (out / "passwd").write_text(
        "root:x:0:0:root:/root:/bin/sh\n"
        + "".join(
            f"{name}:x:{entry.pw_uid}:{entry.pw_gid}::/home/{name}:/bin/sh\n"
            for name, entry in entries.items()
        ),
        encoding="utf-8",
    )
    (out / "group").write_text(
        "root:x:0:\n"
        + "".join(f"{name}:x:{entry.pw_gid}:\n" for name, entry in entries.items()),
        encoding="utf-8",
    )
    compose = (
        "# Written by deploy/claude-box.py (ADR-096): the box's Claude agents, by its Hermes.\n"
        f'name: "pantheon-{box.name}-claude"\n\nservices:\n' + "\n".join(services)
    )
    (out / "claude.compose.yaml").write_text(compose, encoding="utf-8")
    return {"compose": out / "claude.compose.yaml", "dir": out}


REPO_LIVE = Path(os.environ.get("PANTHEON_LIVE_REPO", "/home/ubuntu/pantheon"))
"""The checkout the box's Hermes mounts: the Claude agents read the same harness and docs."""


FACTS_UNIT = """[Unit]
Description=Pantheon {box}: copy the architecture snapshot where the Claude architect can read it

[Path]
PathChanged={source}

[Install]
WantedBy=multi-user.target
"""
FACTS_SERVICE = """[Unit]
Description=Pantheon {box}: copy the architecture snapshot where the Claude architect can read it

[Service]
Type=oneshot
User={owner}
ExecStart=/usr/bin/install -D -m 0644 {source} {target}
"""


def _facts_units(box: boxes.Box, out: Path) -> str:
    """`pantheon arch` writes the snapshot into the Hermes architect's home, inside the box's
    closed part; a path unit copies that one file to /opt/data/claude/facts/, which the Claude
    containers see read-only. Nothing else of the closed part is opened."""
    source = box.root / "cella" / "profiles" / "aurelius" / "ARCHITECTURE-FACTS.md"
    target = box.root / "claude" / "facts" / "ARCHITECTURE-FACTS.md"
    name = f"pantheon-{box.name}-facts"
    owner = pwd.getpwuid(box.root.stat().st_uid).pw_name
    (out / f"{name}.path").write_text(FACTS_UNIT.format(box=box.name, source=source))
    (out / f"{name}.service").write_text(
        FACTS_SERVICE.format(box=box.name, owner=owner, source=source, target=target)
    )
    return name


def _run(*command: str) -> None:
    print("+", " ".join(command))
    subprocess.run(command, check=True)


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in {"render", "up", "down", "pin"}:
        print(__doc__)
        return 2
    action, path = argv[0], Path(argv[1]).resolve()
    box = _box(path)
    staged = path / "claude"
    compose = staged / "claude.compose.yaml"
    if action == "pin":
        for role in ROLES:
            logs = subprocess.run(
                ["sudo", "-n", "docker", "logs", f"pantheon-{box.name}-claude-{role}-1"],
                capture_output=True,
                text=True,
                check=False,
            )
            found = re.findall(r"session_[A-Za-z0-9]+", logs.stdout + logs.stderr)
            if not found:
                print(f"{role}: no chat in the logs, not pinned")
                continue
            (staged / f"{role}.session").write_text(found[-1] + "\n", encoding="utf-8")
            print(f"{role}: pinned to {found[-1]}")
        return 0
    if action == "down":
        _run("sudo", "-n", "docker", "compose", "-f", str(compose), "down")
        return 0
    render(path, staged)
    facts = _facts_units(box, staged)
    print(f"rendered into {staged}")
    if action == "up":
        target = SHARED / box.name
        _run("sudo", "-n", "install", "-d", "-m", "0755", "-o", "root", "-g", "root", str(target))
        names = [f"{role}{suffix}" for role in ROLES for suffix in (".md", ".json")]
        extra = ["rules.md"] if (staged / "rules.md").is_file() else []
        for executable in [*(f"door-{role}" for role in ROLES), "recall"]:
            _run(
                "sudo",
                "-n",
                "install",
                "-m",
                "0755",
                "-o",
                "root",
                "-g",
                "root",
                str(staged / executable),
                str(target / executable),
            )
        for name in [*names, "passwd", "group", *extra]:
            source = staged / name
            _run(
                "sudo",
                "-n",
                "install",
                "-m",
                "0644",
                "-o",
                "root",
                "-g",
                "root",
                str(source),
                str(target / source.name),
            )
        for suffix in (".path", ".service"):
            _run(
                "sudo",
                "-n",
                "install",
                "-m",
                "0644",
                "-o",
                "root",
                "-g",
                "root",
                str(staged / f"{facts}{suffix}"),
                f"/etc/systemd/system/{facts}{suffix}",
            )
        _run("sudo", "-n", "systemctl", "daemon-reload")
        _run("sudo", "-n", "systemctl", "enable", "--now", f"{facts}.path")
        _run("sudo", "-n", "systemctl", "start", f"{facts}.service")
        _run("sudo", "-n", "docker", "compose", "-f", str(compose), "up", "-d")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
