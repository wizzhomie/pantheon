"""The box's persistent agents as adapters: one call, whoever answers.

ADR-096. The orchestrator and the architect are not roles with an empty start (``roles.py``);
they are conversations that go on. What a conversation needs from a model is small: say a
message into a named session and get an answer and a bill. This module is that, for the
``claude`` adapter: the unmodified ``claude -p`` run on the owner's subscription.

Three things it will not do, because each one costs money or safety without a word:

* **It will not bill the API by accident.** In ``-p`` mode an ``ANTHROPIC_API_KEY`` in the
  environment *outranks* the subscription login. A subscription agent therefore refuses to run
  when one is there, and the child gets a short list of variables, not the caller's whole
  environment: a key the service happens to hold never reaches it.
* **It will not start a second conversation to cover a lost first one.** The session id is kept
  in the agent's home; if it cannot be resumed the call fails and says so. A fresh start is the
  owner's act (``reset``), because a new session has forgotten everything and should not look
  like the old one.
* **It will not talk into one session twice at once.** Two runs on one session write one
  transcript; a lock in the home makes the second wait its turn, visibly (``AgentBusy``).

Where the answer's numbers are read from a stream the page does not describe in full (the names
of the token counters), they are read defensively and the bill says what it could not read.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shlex
import subprocess
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from . import box as boxes
from . import doctrine

AGENTS_FILE = Path("persona") / "agents.toml"
SESSION_FILE = "session.json"
LOCK_FILE = ".turn.lock"
ADAPTERS = frozenset({"hermes", "claude"})
AUTHS = frozenset({"subscription", "api"})
SPEC_KEYS = frozenset(
    {
        "adapter",
        "auth",
        "home",
        "state",
        "run_as",
        "model",
        "tools",
        "lean",
        "guard",
        "act",
        "allowed_tools",
        "disallowed_tools",
    }
)
TIMEOUT_SECONDS = 1800.0

REPO = Path(__file__).resolve().parent.parent
SOULS = {
    "orchestrator": ("SOUL.md", None),
    "architect": ("AURELIUS.md", "aurelius.md"),
}
"""Where each persistent role's soul is in ``persona/``, and the harness's own text when the box
has none. The orchestrator has no fallback: a box without its own soul has no orchestrator."""
CLAUDE_SOULS = {
    "orchestrator": "CLAUDE-AUGUSTUS.md",
    "architect": "CLAUDE-AURELIUS.md",
}
"""The role as the Claude agent wrote it for itself, read before the shared soul when the box has
it. A model works best from a text written for that model (the Koog team's finding), and the
shared ``SOUL.md`` stays the Hermes agent's: one box, two kinds of agent, one file each. Written
by the agent as a draft on its desk, installed by someone else after the owner read it."""
NAMES = {
    "orchestrator": ("Augustus", "Август"),
    "architect": ("Aurelius", "Аврелий"),
}
"""How each role's soul names it in its first line, in the languages the boxes use."""
DOCTRINE_ROLES = frozenset({"orchestrator"})
"""Who carries the box's rules of orchestration (``persona/RULES.md``), as Hermes' ``AGENTS.md``
gave them to the default profile only."""
HANDOFF = "handoff.md"
LIVING = """## How you live here

You run as Claude Code on the owner's subscription, in one session that goes on, as your own
operating-system user. Your home is your own directory; the project and the owner's files are
outside it.

- **Your memory is files, not this conversation.** At the start of a conversation, and after the
  context was compacted, read `handoff.md` in your home first, if it is there. When the
  conversation is long, or before you stop on unfinished work, rewrite it briefly: what was done,
  by what it was checked, what remains, where the records are. Do not retell history in the
  answer: it is in the file and in the box's records.
- A tool call may be refused by the box's lock or by the operating system. Say what was refused
  and why you needed it; do not look for a way around it.
"""
"""What the adapter adds to every role: the same discipline ADR-074 gave Hermes, said for the
place the agent now lives."""

ACT_TOOLS = ("Bash", "Edit", "Write", "NotebookEdit")
"""What an acting agent may do without a prompt. `claude -p` has no one to answer a prompt, so
without these every write and every command is refused, the agent's own notes included (seen on
2.1.337, 2026-12-06). Where a write may land is judged by the lock (`guard`) and, first, by the
agent's own OS user; a `PreToolUse` deny still wins over this list."""

SUBSCRIPTION_KEY_SOURCE = "none"
"""What `claude` reports as `apiKeySource` when the login, not a key, pays for the call. Seen on
a Pro login (2.1.337): `none`. Any other value on a subscription route is a refusal, not a guess."""

OUTRANKING = (
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
)
"""Variables that move Claude Code off the subscription: a key, a token, or a cloud provider."""
PASSED = (
    "PATH",
    "HOME",
    "USER",
    "LANG",
    "LC_ALL",
    "TERM",
    "TMPDIR",
    "CLAUDE_CONFIG_DIR",
    "CLAUDE_CODE_OAUTH_TOKEN",
    "HTTPS_PROXY",
    "HTTP_PROXY",
    "NO_PROXY",
    "SSL_CERT_FILE",
)
"""What the child sees. Everything else, the box's model keys included, stays with the caller."""


class AgentError(boxes.HarnessError):
    """The agent could not answer, and the reason is the message."""


class AgentBusy(AgentError):
    """Another turn is still running in this session."""


@dataclass(frozen=True, slots=True)
class AgentSpec:
    """What a box declares for one role in ``persona/agents.toml``."""

    role: str
    adapter: str
    auth: str = "subscription"
    home: Path | None = None
    state: Path | None = None
    run_as: str | None = None
    model: str | None = None
    tools: tuple[str, ...] | None = None
    """The built-in tools the agent has at all; ``None`` leaves claude's own set (about 30)."""
    lean: bool = True
    """No MCP servers, no skills, no slash commands: what the account loads by itself and a
    persistent agent never asked for. Measured on a Pro login (2.1.337): about 11k tokens of the
    26k a one-word call carries are skills and slash commands, 2k are MCP servers."""
    guard: Path | None = None
    """The lock script (``harness/profiles/aurelius-guard.py``) installed where the agent can read
    it and not write it. Set, every tool call of the agent passes it first; unset, no hook."""
    box_root: Path | None = None
    """The box the role belongs to: its ``persona/`` is where the instructions come from. Unset,
    the agent gets no instructions beyond claude's own."""
    act: bool = True
    """The agent writes and runs commands without a prompt (:data:`ACT_TOOLS`); false leaves
    claude's own rule, which in a headless call means it only reads and talks."""
    allowed_tools: tuple[str, ...] = ()
    disallowed_tools: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Turn:
    """One answer: the text, the session it belongs to, and what it cost in tokens and money."""

    text: str
    session_id: str
    tokens: dict[str, int] = field(default_factory=dict)
    estimate_usd: float | None = None
    route: str = "subscription"
    key_source: str | None = None
    instructions_sha256: str | None = None
    """Which instructions the agent was given for this turn; ``None`` when it was given none."""

    def bill(self) -> dict[str, object]:
        """Tokens always; money only where the route has a price. A subscription has none."""
        priced = self.route == "api" and self.estimate_usd is not None
        return {
            "route": self.route,
            "tokens": dict(self.tokens),
            "money_usd": self.estimate_usd if priced else None,
            "note": "" if priced else "no price: subscription",
        }


def read_specs(box: boxes.Box) -> dict[str, AgentSpec]:
    """The roles a box gives to an adapter. No file means none: the box stays as it was."""
    path = box.root / AGENTS_FILE
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return {}
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise AgentError(f"{AGENTS_FILE} is not valid TOML: {error}") from error
    if data.get("schema_version") != 1:
        raise AgentError(f"{AGENTS_FILE}: schema_version must be 1")
    table = data.get("agent", {})
    if not isinstance(table, dict):
        raise AgentError(f"{AGENTS_FILE}: [agent.<role>] tables expected")
    specs: dict[str, AgentSpec] = {}
    for role, entry in table.items():
        if not isinstance(entry, dict):
            raise AgentError(f"{AGENTS_FILE}: [agent.{role}] must be a table")
        unknown = sorted(set(entry) - SPEC_KEYS)
        if unknown:
            raise AgentError(f"{AGENTS_FILE}: [agent.{role}] has unknown keys: {unknown}")
        adapter = entry.get("adapter")
        if adapter not in ADAPTERS:
            raise AgentError(
                f"{AGENTS_FILE}: [agent.{role}] adapter must be one of {sorted(ADAPTERS)}"
            )
        auth = entry.get("auth", "subscription")
        if auth not in AUTHS:
            raise AgentError(
                f"{AGENTS_FILE}: [agent.{role}] auth must be one of {sorted(AUTHS)}"
            )
        home = entry.get("home")
        state = entry.get("state")
        tools = entry.get("tools")
        if tools is not None and not (
            isinstance(tools, list) and all(isinstance(item, str) for item in tools)
        ):
            raise AgentError(f"{AGENTS_FILE}: [agent.{role}] tools must be a list of names")
        guard = entry.get("guard")
        if guard is not None and not isinstance(guard, str):
            raise AgentError(f"{AGENTS_FILE}: [agent.{role}] guard must be a path")
        lean = entry.get("lean", True)
        if not isinstance(lean, bool):
            raise AgentError(f"{AGENTS_FILE}: [agent.{role}] lean must be true or false")
        act = entry.get("act", True)
        if not isinstance(act, bool):
            raise AgentError(f"{AGENTS_FILE}: [agent.{role}] act must be true or false")
        specs[role] = AgentSpec(
            box_root=box.root,
            role=role,
            adapter=adapter,
            auth=auth,
            home=Path(home) if isinstance(home, str) else None,
            state=Path(state) if isinstance(state, str) else None,
            run_as=entry.get("run_as") if isinstance(entry.get("run_as"), str) else None,
            model=entry.get("model") if isinstance(entry.get("model"), str) else None,
            tools=tuple(tools) if tools is not None else None,
            lean=lean,
            guard=Path(guard) if guard else None,
            act=act,
            allowed_tools=tuple(str(item) for item in entry.get("allowed_tools", ())),
            disallowed_tools=tuple(str(item) for item in entry.get("disallowed_tools", ())),
        )
    return specs


def guard_environment(spec: AgentSpec, environ: Mapping[str, str]) -> None:
    """A subscription agent does not run next to a key that would take its place."""
    if spec.auth != "subscription":
        if not environ.get("ANTHROPIC_API_KEY"):
            raise AgentError(f"{spec.role}: auth = \"api\" but ANTHROPIC_API_KEY is not set")
        return
    present = [name for name in OUTRANKING if environ.get(name)]
    if present:
        raise AgentError(
            f"{spec.role}: this agent is on the subscription, and {', '.join(present)} is set: "
            "in `claude -p` it would be used instead and bill the API. Unset it, or declare "
            "auth = \"api\" for this role on purpose"
        )


def child_environment(spec: AgentSpec, environ: Mapping[str, str]) -> dict[str, str]:
    """The short list of variables the child gets."""
    passed = {name: environ[name] for name in PASSED if environ.get(name)}
    if spec.auth == "api":
        passed["ANTHROPIC_API_KEY"] = environ["ANTHROPIC_API_KEY"]
    return passed


def home_of(spec: AgentSpec) -> Path:
    """Where the agent works: its soul, its notes, its settings. Its own user's, if it has one."""
    if spec.home is None:
        raise AgentError(f"{spec.role}: no home declared in {AGENTS_FILE}")
    return spec.home


def state_of(spec: AgentSpec) -> Path:
    """Where the *caller* keeps the session id and the lock.

    An agent run as its own OS user owns its home and the caller cannot write there, so the
    two things the caller must write live in a directory the caller owns. Without ``run_as``
    the home itself is the place.
    """
    if spec.state is not None:
        return spec.state
    if spec.run_as:
        raise AgentError(f"{spec.role}: run_as needs a `state` directory the caller can write")
    return home_of(spec)


def read_session(state: Path) -> str | None:
    try:
        data = json.loads((state / SESSION_FILE).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    value = data.get("session_id") if isinstance(data, dict) else None
    return value if isinstance(value, str) and value else None


def reset(spec: AgentSpec) -> None:
    """Forget the session: the next message starts a conversation that remembers nothing."""
    (state_of(spec) / SESSION_FILE).unlink(missing_ok=True)


@dataclass(frozen=True, slots=True)
class Instructions:
    """The role's instructions as sent, and a hash a record can name (as the doctrine does)."""

    text: str
    sha256: str
    sources: tuple[str, ...]


def _soul(box_root: Path, role: str) -> tuple[str, str]:
    """The role's soul text and where it came from; the error names what is missing."""
    if role not in SOULS:
        raise AgentError(f"{role}: no soul is known for this role (known: {sorted(SOULS)})")
    name, fallback = SOULS[role]
    own = box_root / "persona" / CLAUDE_SOULS[role]
    path = own if own.is_file() else box_root / "persona" / name
    if not path.is_file() and fallback is not None:
        path = REPO / "harness" / "profiles" / fallback
    try:
        return path.read_text(encoding="utf-8"), str(path)
    except OSError as error:
        raise AgentError(f"{role}: no soul at {path}") from error


def instructions(box_root: Path, role: str) -> Instructions:
    """Render what the role reads every turn from ``persona/`` (ADR-096, point 5).

    Rendered on every call, as the doctrine mirror is refreshed on every ``up``: an edit in the
    box reaches the next turn. Two roles with the same soul are refused, because the agent
    then introduces itself as the other one (the reason ADR-066 gave the architect a profile).
    """
    soul, origin = _soul(box_root, role)
    heading = next((line for line in soul.splitlines() if line.strip()), "")
    for other in SOULS:
        if other == role:
            continue
        if _soul(box_root, other)[0].strip() == soul.strip():
            raise AgentError(
                f"{role}: its soul ({origin}) is the same text as the {other}'s: "
                "one of the two files in persona/ holds the wrong role"
            )
        named = [name for name in NAMES[other] if name.lower() in heading.lower()]
        if named:
            raise AgentError(
                f"{role}: its soul ({origin}) opens as the {other} ({heading.strip()!r}): "
                "that file holds the wrong role"
            )
    parts, sources = [soul.strip()], [origin]
    rules = doctrine.text(box_root) if role in DOCTRINE_ROLES else None
    if rules is not None:
        parts.append(rules.strip())
        sources.append(str(doctrine.source(box_root)))
    parts.append(LIVING.strip())
    text = "\n\n".join(parts) + "\n"
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return Instructions(text=text, sha256=digest, sources=tuple(sources))


def _guard_settings(spec: AgentSpec) -> str:
    """Settings that route every tool call through the lock, as inline JSON for ``--settings``.

    The shell is allowed (both persistent roles run commands); the writes are still judged by
    where they land: only the agent's own home.
    """
    assert spec.guard is not None
    line = shlex.join(
        ["python3", str(spec.guard), "--claude", "--allow-shell", "--home", str(home_of(spec))]
    )
    hook = {"matcher": "*", "hooks": [{"type": "command", "command": line}]}
    return json.dumps({"hooks": {"PreToolUse": [hook]}}, separators=(",", ":"))


def argv(
    spec: AgentSpec,
    text: str,
    session: str | None,
    *,
    claude: str = "claude",
    sudo: str = "sudo",
    told: Instructions | None = None,
) -> list[str]:
    """The one command. ``--bare`` is never here: it skips the subscription login.

    The instructions travel inline: the agent's own user cannot read a file in the caller's
    home, and the caller cannot write into the agent's."""
    command = [
        claude,
        "-p",
        text,
        "--output-format",
        "stream-json",
        "--verbose",
        "--include-partial-messages",
        "--permission-prompts",
        "none",
    ]
    if session:
        command += ["--resume", session]
    if spec.model:
        command += ["--model", spec.model]
    if told is not None:
        command += ["--append-system-prompt", told.text]
    if spec.lean:
        command += ["--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}']
        command += ["--disable-slash-commands"]
    if spec.guard is not None:
        command += ["--settings", _guard_settings(spec)]
    if spec.tools is not None:
        command += ["--tools", ",".join(spec.tools)]
    allowed = list(dict.fromkeys([*spec.allowed_tools, *(ACT_TOOLS if spec.act else ())]))
    if allowed:
        command += ["--allowedTools", *allowed]
    if spec.disallowed_tools:
        command += ["--disallowedTools", *spec.disallowed_tools]
    if spec.run_as:
        # -H: the agent's own HOME, so its own login and settings; -D: its home as the working
        # directory, because the caller cannot stand there to start it.
        prefix = [sudo, "-n", "-H", "-u", spec.run_as]
        if spec.home is not None:
            prefix += ["-D", str(spec.home)]
        command = [*prefix, "--", *command]
    return command


def _tokens(usage: object) -> dict[str, int]:
    """The counters, by the names the API uses; anything else is left out, not guessed."""
    if not isinstance(usage, dict):
        return {}
    names = {
        "input_tokens": "input",
        "output_tokens": "output",
        "cache_read_input_tokens": "cache_read",
        "cache_creation_input_tokens": "cache_write",
    }
    return {
        short: int(usage[long])
        for long, short in names.items()
        if isinstance(usage.get(long), (int, float))
    }


def ask(
    spec: AgentSpec,
    text: str,
    *,
    environ: Mapping[str, str] | None = None,
    claude: str = "claude",
    sudo: str = "sudo",
    on_text: Callable[[str], None] | None = None,
    timeout: float = TIMEOUT_SECONDS,
) -> Turn:
    """Say ``text`` to the agent in its own session and return the answer.

    ``on_text`` is called with each piece of the answer as it arrives, so a window can draw it.
    """
    if spec.adapter != "claude":
        raise AgentError(f"{spec.role}: adapter {spec.adapter!r} is not run by this module")
    source = os.environ if environ is None else environ
    guard_environment(spec, source)
    home = home_of(spec)
    state = state_of(spec)
    state.mkdir(parents=True, exist_ok=True)
    if not spec.run_as:
        home.mkdir(parents=True, exist_ok=True)
    with (state / LOCK_FILE).open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise AgentBusy(
                f"{spec.role}: another message is still being answered in this session"
            ) from error
        session = read_session(state)
        told = instructions(spec.box_root, spec.role) if spec.box_root is not None else None
        command = argv(spec, text, session, claude=claude, sudo=sudo, told=told)
        try:
            process = subprocess.Popen(
                command,
                cwd=state if spec.run_as else home,
                env=child_environment(spec, source),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
        except OSError as error:
            raise AgentError(f"{spec.role}: cannot start `{claude}`: {error}") from error
        result: dict[str, object] | None = None
        key_source: str | None = None
        try:
            assert process.stdout is not None
            for line in process.stdout:
                event = _event(line)
                if event is None:
                    continue
                if event.get("type") == "system" and event.get("subtype") == "init":
                    reported = event.get("apiKeySource")
                    key_source = reported if isinstance(reported, str) else None
                piece = _delta(event)
                if piece and on_text is not None:
                    on_text(piece)
                if event.get("type") == "result":
                    result = event
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired as error:
            process.kill()
            raise AgentError(f"{spec.role}: no answer in {timeout:.0f} seconds") from error
        stderr = process.stderr.read() if process.stderr else ""
    if result is None:
        tail = (stderr or "no output").strip().splitlines()[-1:] or ["no output"]
        raise AgentError(f"{spec.role}: `claude` returned no result: {tail[0][:300]}")
    if result.get("is_error") or process.returncode not in (0, None):
        message = str(result.get("result") or stderr or "unknown error").strip()
        raise AgentError(f"{spec.role}: {message[:400]}")
    if spec.auth == "subscription" and key_source != SUBSCRIPTION_KEY_SOURCE:
        raise AgentError(
            f"{spec.role}: the call did not go on the subscription "
            f"(key source {key_source!r}, expected {SUBSCRIPTION_KEY_SOURCE!r}): "
            "it may have been paid by a key; check the login and the environment"
        )
    identifier = result.get("session_id")
    if not isinstance(identifier, str) or not identifier:
        raise AgentError(f"{spec.role}: the answer carries no session id, so it cannot continue")
    (state / SESSION_FILE).write_text(
        json.dumps({"session_id": identifier}) + "\n", encoding="utf-8"
    )
    cost = result.get("total_cost_usd")
    return Turn(
        text=str(result.get("result") or ""),
        session_id=identifier,
        tokens=_tokens(result.get("usage")),
        estimate_usd=float(cost) if isinstance(cost, (int, float)) else None,
        route=spec.auth,
        key_source=key_source,
        instructions_sha256=told.sha256 if told is not None else None,
    )


def _event(line: str) -> dict[str, object] | None:
    line = line.strip()
    if not line:
        return None
    try:
        data = json.loads(line)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _delta(event: dict[str, object]) -> str:
    """The piece of text a streaming event carries, or nothing."""
    if event.get("type") != "stream_event":
        return ""
    inner = event.get("event")
    delta = inner.get("delta") if isinstance(inner, dict) else None
    if isinstance(delta, dict) and delta.get("type") == "text_delta":
        return str(delta.get("text") or "")
    return ""
