"""The box's socket: any agent, from any provider, works on a box through MCP (ADR-098).

The box stays a service on the host — its records, its door, its algorithm. An agent is a guest:
it opens a chat wherever it lives (Claude Code, Codex, Gemini CLI, anything that speaks MCP) and
connects with a key. The key is the role: its ``authorized_keys`` line runs ``pantheon-remote``
with ``--reads-only`` or not, and ``ssh -i <key> <host> mcp`` starts this server on the far end,
on stdio, with that frame. Nothing here is new power: every command goes through the same
``parse`` and the same reads-only rule as a plain door call.

The protocol is the small part of MCP an agent needs: ``initialize`` (with the instructions that
tell the guest where it is), ``tools/list``, ``tools/call``, ``ping``. Messages are one JSON object
per line; the standard library is enough.

The desk: a guest that does not live on the host has no file system in the box, so the socket
keeps a desk per role inside the box (``claude/mcp/<role>/``). A task, a draft or a note written
there is named to the door by its box path, and ``handoff.md`` there is what the next guest in
the same role reads first: the chat belongs to the agent, the memory to the box.
"""

from __future__ import annotations

import json
import shlex
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import IO, Any

from . import agents, doctrine, remote
from . import box as boxes

PROTOCOL = "2025-06-18"
"""The MCP version this server speaks; a client asking for another gets its own echoed back, the
messages used here being the same in every version since 2024-11-05."""

DESK = Path("claude") / "mcp"
"""The guest desks, inside the box: one folder per role."""

DESK_LIMIT = 200_000
"""The largest file a guest writes or reads on its desk, in characters."""

OUTPUT_LIMIT = 60_000
"""The most of a command's output returned to the guest; the rest is named, not hidden."""

INSTRUCTIONS = """\
You are connected to a Pantheon box as its {role}. The box is a service on its host: it keeps the
project's records and memory, and it is the only way the project changes — a task goes through
the box's algorithm (contract, gates, checks, commit). You never edit the project yourself.

Start every session with `read_rules`: it returns your role, the box's rules and the handoff the
previous guest in this role left. Keep `handoff.md` on your desk current before you stop: the
chat is yours, the memory is the box's, and the next agent in this role may be another model.

Tools: `pantheon` runs one box command (`help` lists them; {power}), `desk_write`, `desk_read`
and `desk_list` work with your desk inside the box; a file there is named to a command by the
box path `desk_write` returns.
"""

ROLE_POWER = {
    "orchestrator": "you may dispatch tasks, within the day's money ceiling",
    "architect": "your key only reads, and `know build` only with `--draft`",
}


class Socket:
    """One guest's connection: its role, its frame, and the boxes under the fort."""

    def __init__(self, castra: Path, role: str, reads_only: bool) -> None:
        self.castra = castra
        self.role = role
        self.reads_only = reads_only

    # -- the protocol ----------------------------------------------------------------------

    def handle(self, message: dict[str, Any]) -> dict[str, Any] | None:
        """One request in, one response out; a notification gets no answer."""
        method = message.get("method")
        ident = message.get("id")
        if ident is None:
            return None
        try:
            if method == "initialize":
                result: dict[str, Any] = self._initialize(message.get("params") or {})
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                result = self._call(message.get("params") or {})
            else:
                return _error(ident, -32601, f"method not found: {method}")
        except (KeyError, TypeError, ValueError) as error:
            return _error(ident, -32602, f"invalid params: {error}")
        return {"jsonrpc": "2.0", "id": ident, "result": result}

    def _initialize(self, params: dict[str, Any]) -> dict[str, Any]:
        asked = params.get("protocolVersion")
        return {
            "protocolVersion": asked if isinstance(asked, str) and asked else PROTOCOL,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "pantheon-box", "version": "1"},
            "instructions": INSTRUCTIONS.format(
                role=self.role, power=ROLE_POWER.get(self.role, "")
            ),
        }

    def _call(self, params: dict[str, Any]) -> dict[str, Any]:
        name = params["name"]
        arguments = params.get("arguments") or {}
        handlers: dict[str, Callable[..., dict[str, Any]]] = {
            "pantheon": self.pantheon,
            "read_rules": self.read_rules,
            "desk_write": self.desk_write,
            "desk_read": self.desk_read,
            "desk_list": self.desk_list,
        }
        if name not in handlers:
            return _text(f"no such tool: {name}", error=True)
        try:
            return handlers[name](**arguments)
        except remote.Refused as refused:
            return _text(f"refused: {refused}", error=True)
        except boxes.HarnessError as error:
            return _text(str(error), error=True)

    # -- the tools ---------------------------------------------------------------------------

    def pantheon(self, command: str) -> dict[str, Any]:
        """Run one box command through the door's frame and return what it printed."""
        words = shlex.split(command)
        if words and words[0] == "pantheon":
            words = words[1:]
        if not words or words[0] in ("help", "-h", "--help"):
            return _text(remote._frame())
        if self.reads_only:
            remote.admit_reads(words)
        run = remote.parse(words, self.castra)
        done = subprocess.run(
            [sys.executable, str(remote.REPO / "bin" / "pantheon"), *run],
            cwd=str(remote.REPO),
            capture_output=True,
            text=True,
            check=False,
        )
        output = (done.stdout + ("\n" + done.stderr if done.stderr else "")).strip()
        if len(output) > OUTPUT_LIMIT:
            output = output[:OUTPUT_LIMIT] + f"\n[… {len(output) - OUTPUT_LIMIT} more characters]"
        return _text(f"exit {done.returncode}\n{output}", error=done.returncode != 0)

    def read_rules(self, box: str) -> dict[str, Any]:
        """The role's soul, the box's rules and the last handoff in this role."""
        found = self._box(box)
        parts = [f"# You are the {self.role} of the box `{found.name}`"]
        soul_file = agents.CLAUDE_SOULS.get(self.role)
        soul = found.root / "persona" / soul_file if soul_file else None
        if soul is not None and soul.is_file():
            parts.append(soul.read_text(encoding="utf-8"))
        rules = doctrine.text(found.root)
        if rules:
            parts.append("# The box's rules of orchestration\n\n" + rules)
        handoff = self._desk(found) / "handoff.md"
        if handoff.is_file():
            parts.append("# handoff.md on your desk\n\n" + handoff.read_text(encoding="utf-8"))
        else:
            parts.append("# handoff.md\n\nNo guest in this role has left one yet.")
        return _text("\n\n".join(parts))

    def desk_write(self, box: str, path: str, content: str) -> dict[str, Any]:
        """Write a file on the role's desk inside the box; return its box path."""
        if len(content) > DESK_LIMIT:
            return _text(f"the file is over {DESK_LIMIT} characters", error=True)
        found = self._box(box)
        target = self._on_desk(found, path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return _text(f"written: {target.relative_to(found.root)}")

    def desk_read(self, box: str, path: str) -> dict[str, Any]:
        found = self._box(box)
        target = self._on_desk(found, path)
        if not target.is_file():
            return _text(f"no such file on the desk: {path}", error=True)
        return _text(target.read_text(encoding="utf-8")[:DESK_LIMIT])

    def desk_list(self, box: str) -> dict[str, Any]:
        found = self._box(box)
        desk = self._desk(found)
        if not desk.is_dir():
            return _text("the desk is empty")
        names = sorted(str(p.relative_to(desk)) for p in desk.rglob("*") if p.is_file())
        return _text("\n".join(names) or "the desk is empty")

    # -- helpers -----------------------------------------------------------------------------

    def _box(self, name: str) -> boxes.Box:
        return remote._box(name, self.castra)

    def _desk(self, found: boxes.Box) -> Path:
        return found.root / DESK / self.role

    def _on_desk(self, found: boxes.Box, path: str) -> Path:
        desk = self._desk(found).resolve()
        target = (desk / path).resolve()
        if desk != target and desk not in target.parents:
            raise remote.Refused(f"{path} is outside your desk")
        return target


def _text(text: str, *, error: bool = False) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": error}


def _error(ident: object, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": ident, "error": {"code": code, "message": message}}


BOX_ARG = {"box": {"type": "string", "description": "the box's name, e.g. docflow"}}
TOOLS: list[dict[str, Any]] = [
    {
        "name": "read_rules",
        "description": "Your role, the box's rules and the last handoff in your role. Call first.",
        "inputSchema": {"type": "object", "properties": BOX_ARG, "required": ["box"]},
    },
    {
        "name": "pantheon",
        "description": (
            "Run one box command, e.g. `status docflow`, `stuck docflow`, `records docflow`, "
            "`dispatch docflow --task claude/mcp/orchestrator/t-1.toml`. `help` lists them."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"command": {"type": "string"}},
            "required": ["command"],
        },
    },
    {
        "name": "desk_write",
        "description": "Write a file on your desk inside the box; returns the box path to name it.",
        "inputSchema": {
            "type": "object",
            "properties": {
                **BOX_ARG,
                "path": {"type": "string", "description": "relative to your desk"},
                "content": {"type": "string"},
            },
            "required": ["box", "path", "content"],
        },
    },
    {
        "name": "desk_read",
        "description": "Read a file from your desk inside the box.",
        "inputSchema": {
            "type": "object",
            "properties": {**BOX_ARG, "path": {"type": "string"}},
            "required": ["box", "path"],
        },
    },
    {
        "name": "desk_list",
        "description": "List the files on your desk inside the box.",
        "inputSchema": {"type": "object", "properties": BOX_ARG, "required": ["box"]},
    },
]


def serve(socket: Socket, reader: IO[str], writer: IO[str]) -> None:
    """Read one JSON message per line, answer each request on its own line."""
    for line in reader:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError as error:
            answer: dict[str, Any] | None = _error(None, -32700, f"parse error: {error}")
        else:
            answer = socket.handle(message) if isinstance(message, dict) else None
        if answer is not None:
            writer.write(json.dumps(answer, ensure_ascii=False) + "\n")
            writer.flush()
