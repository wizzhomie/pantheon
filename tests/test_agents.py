"""The persistent agents' adapter, against a stand-in for ``claude`` that records how it was run."""

from __future__ import annotations

import fcntl
import json
import stat
from pathlib import Path

import pytest

from harness import agents
from harness import box as boxes

FAKE = '''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
record = os.path.join(os.environ["CLAUDE_CONFIG_DIR"], "calls.jsonl")
with open(record, "a") as out:
    out.write(json.dumps({"argv": args, "env": sorted(os.environ)}) + "\\n")
def emit(obj):
    print(json.dumps(obj), flush=True)
if "--resume" in args and args[args.index("--resume") + 1] != "sess-1":
    emit({"type": "result", "subtype": "error", "is_error": True,
          "result": "No conversation found with session ID", "session_id": ""})
    sys.exit(1)
emit({"type": "system", "subtype": "init", "session_id": "sess-1",
      "apiKeySource": open(os.path.join(os.environ["CLAUDE_CONFIG_DIR"], "key_source")).read()
      if os.path.exists(os.path.join(os.environ["CLAUDE_CONFIG_DIR"], "key_source")) else "none"})
for piece in ("Hel", "lo"):
    emit({"type": "stream_event", "event": {"type": "content_block_delta",
          "delta": {"type": "text_delta", "text": piece}}})
emit({"type": "result", "subtype": "success", "is_error": False, "result": "Hello",
      "session_id": "sess-1", "total_cost_usd": 0.0123,
      "usage": {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 100}})
'''


@pytest.fixture
def fake(tmp_path: Path) -> Path:
    path = tmp_path / "claude"
    path.write_text(FAKE, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def spec(tmp_path: Path, **over: object) -> agents.AgentSpec:
    fields: dict[str, object] = {
        "role": "orchestrator",
        "adapter": "claude",
        "auth": "subscription",
        "home": tmp_path / "home",
    }
    fields.update(over)
    return agents.AgentSpec(**fields)  # type: ignore[arg-type]


def environ(tmp_path: Path, **extra: str) -> dict[str, str]:
    config = tmp_path / "config"
    config.mkdir(exist_ok=True)
    base = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "CLAUDE_CONFIG_DIR": str(config)}
    return {**base, **extra}


def calls(tmp_path: Path) -> list[dict[str, object]]:
    lines = (tmp_path / "config" / "calls.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def test_the_answer_streams_and_the_session_is_kept(tmp_path: Path, fake: Path) -> None:
    pieces: list[str] = []
    turn = agents.ask(
        spec(tmp_path), "hi", environ=environ(tmp_path), claude=str(fake), on_text=pieces.append
    )
    assert pieces == ["Hel", "lo"]
    assert turn.text == "Hello" and turn.session_id == "sess-1"
    assert turn.tokens == {"input": 10, "output": 5, "cache_read": 100}
    assert agents.read_session(tmp_path / "home") == "sess-1"


def test_a_subscription_turn_has_tokens_and_no_price(tmp_path: Path, fake: Path) -> None:
    turn = agents.ask(spec(tmp_path), "hi", environ=environ(tmp_path), claude=str(fake))
    bill = turn.bill()
    assert bill["money_usd"] is None and bill["note"] == "no price: subscription"
    assert bill["route"] == "subscription" and bill["tokens"]


def test_the_second_message_resumes_the_session(tmp_path: Path, fake: Path) -> None:
    env = environ(tmp_path)
    agents.ask(spec(tmp_path), "one", environ=env, claude=str(fake))
    agents.ask(spec(tmp_path), "two", environ=env, claude=str(fake))
    first, second = calls(tmp_path)
    assert "--resume" not in first["argv"]  # type: ignore[operator]
    argv = second["argv"]
    assert isinstance(argv, list) and argv[argv.index("--resume") + 1] == "sess-1"


def test_bare_is_never_used_and_the_stream_flags_are_there(tmp_path: Path, fake: Path) -> None:
    agents.ask(spec(tmp_path), "hi", environ=environ(tmp_path), claude=str(fake))
    argv = calls(tmp_path)[0]["argv"]
    assert isinstance(argv, list) and "--bare" not in argv
    assert {"stream-json", "--verbose", "--include-partial-messages"} <= set(argv)
    assert argv[argv.index("--permission-prompts") + 1] == "none"


@pytest.mark.parametrize("name", agents.OUTRANKING)
def test_a_subscription_agent_refuses_to_run_next_to_a_key(
    tmp_path: Path, fake: Path, name: str
) -> None:
    env = environ(tmp_path, **{name: "secret-value-123"})
    with pytest.raises(agents.AgentError) as error:
        agents.ask(spec(tmp_path), "hi", environ=env, claude=str(fake))
    assert name in str(error.value) and "secret-value-123" not in str(error.value)
    assert not (tmp_path / "config" / "calls.jsonl").exists()


def test_an_api_agent_needs_its_key_and_passes_it_on_purpose(tmp_path: Path, fake: Path) -> None:
    api = spec(tmp_path, auth="api")
    with pytest.raises(agents.AgentError, match="ANTHROPIC_API_KEY is not set"):
        agents.ask(api, "hi", environ=environ(tmp_path), claude=str(fake))
    turn = agents.ask(
        api, "hi", environ=environ(tmp_path, ANTHROPIC_API_KEY="k"), claude=str(fake)
    )
    assert "ANTHROPIC_API_KEY" in calls(tmp_path)[0]["env"]  # type: ignore[operator]
    assert turn.bill()["money_usd"] == 0.0123


def test_the_child_does_not_inherit_the_callers_secrets(tmp_path: Path, fake: Path) -> None:
    env = environ(tmp_path, DEEPSEEK_API_KEY="d", PANTHEON_MODEL_KEY="m", AWS_SECRET="a")
    agents.ask(spec(tmp_path), "hi", environ=env, claude=str(fake))
    names = calls(tmp_path)[0]["env"]
    assert isinstance(names, list)
    seen = set(names)
    assert not seen & {"DEEPSEEK_API_KEY", "PANTHEON_MODEL_KEY", "AWS_SECRET"}
    assert {"PATH", "HOME", "CLAUDE_CONFIG_DIR"} <= seen


def test_a_lost_session_is_an_error_and_not_a_new_conversation(
    tmp_path: Path, fake: Path
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    (home / agents.SESSION_FILE).write_text('{"session_id": "gone"}', encoding="utf-8")
    with pytest.raises(agents.AgentError, match="No conversation found"):
        agents.ask(spec(tmp_path), "hi", environ=environ(tmp_path), claude=str(fake))
    assert agents.read_session(home) == "gone"


def test_reset_is_the_only_way_to_a_fresh_conversation(tmp_path: Path, fake: Path) -> None:
    env = environ(tmp_path)
    agents.ask(spec(tmp_path), "one", environ=env, claude=str(fake))
    agents.reset(spec(tmp_path))
    agents.ask(spec(tmp_path), "two", environ=env, claude=str(fake))
    assert "--resume" not in calls(tmp_path)[1]["argv"]  # type: ignore[operator]


def test_a_second_message_waits_its_turn_instead_of_writing_one_transcript_twice(
    tmp_path: Path, fake: Path
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    with (home / agents.LOCK_FILE).open("a") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        with pytest.raises(agents.AgentBusy):
            agents.ask(spec(tmp_path), "hi", environ=environ(tmp_path), claude=str(fake))


def test_tools_and_the_other_user_travel_in_the_command(tmp_path: Path) -> None:
    custom = spec(
        tmp_path,
        run_as="pantheon-agent",
        state=tmp_path / "state",
        model="opus",
        allowed_tools=("Read", "Bash(ssh *)"),
        disallowed_tools=("Edit", "Write"),
    )
    command = agents.argv(custom, "hi", "sess-9")
    assert command[:6] == ["sudo", "-n", "-H", "-u", "pantheon-agent", "-D"]
    assert command[6] == str(tmp_path / "home") and command[7] == "--"
    assert command[command.index("--allowedTools") + 1 :][:2] == ["Read", "Bash(ssh *)"]
    assert "Edit" in command and command[command.index("--model") + 1] == "opus"
    assert command[command.index("--resume") + 1] == "sess-9"


def test_an_acting_agent_writes_and_runs_commands_without_a_prompt(tmp_path: Path) -> None:
    """Headless, a prompt is a refusal: the acting tools are allowed, once each, by default."""
    command = agents.argv(spec(tmp_path, allowed_tools=("Read", "Bash")), "hi", None)
    allowed = command[command.index("--allowedTools") + 1 :]
    assert allowed == ["Read", *agents.ACT_TOOLS]
    talker = agents.argv(spec(tmp_path, act=False), "hi", None)
    assert "--allowedTools" not in talker


def test_act_is_read_from_the_file_and_must_be_a_bool(tmp_path: Path) -> None:
    box = boxes.new_box(tmp_path / "castra", _project(tmp_path))
    target = box.root / agents.AGENTS_FILE
    head = 'schema_version = 1\n[agent.architect]\nadapter = "claude"\n'
    target.write_text(head + "act = false\n", encoding="utf-8")
    assert agents.read_specs(box)["architect"].act is False
    target.write_text(head + 'act = "yes"\n', encoding="utf-8")
    with pytest.raises(agents.AgentError, match="act must be true or false"):
        agents.read_specs(box)


SUDO = '''#!/usr/bin/env python3
import os, sys
args = sys.argv[1:]
with open(os.environ["CLAUDE_CONFIG_DIR"] + "/sudo.txt", "w") as out:
    out.write(" ".join(args[: args.index("--")]) + "\\n" + os.getcwd() + "\\n")
os.execv(args[args.index("--") + 1], args[args.index("--") + 1 :])
'''


def test_an_agent_with_its_own_user_never_touches_its_home_from_the_caller(
    tmp_path: Path, fake: Path
) -> None:
    """The home is the agent user's: session and lock live where the caller can write."""
    sudo = tmp_path / "sudo"
    sudo.write_text(SUDO, encoding="utf-8")
    sudo.chmod(sudo.stat().st_mode | stat.S_IXUSR)
    home = tmp_path / "agent-home"  # not created: the caller could not enter it
    custom = spec(tmp_path, run_as="pantheon-agent", home=home, state=tmp_path / "state")
    turn = agents.ask(
        custom, "hi", environ=environ(tmp_path), claude=str(fake), sudo=str(sudo)
    )
    assert turn.session_id == "sess-1"
    assert not home.exists()
    assert agents.read_session(tmp_path / "state") == "sess-1"
    flags, working = (tmp_path / "config" / "sudo.txt").read_text(encoding="utf-8").splitlines()
    assert flags == f"-n -H -u pantheon-agent -D {home}"
    assert working == str(tmp_path / "state")


def test_run_as_without_a_state_directory_is_refused(tmp_path: Path, fake: Path) -> None:
    with pytest.raises(agents.AgentError, match="state"):
        agents.ask(
            spec(tmp_path, run_as="pantheon-agent"),
            "hi",
            environ=environ(tmp_path),
            claude=str(fake),
        )


def test_an_absent_file_gives_no_agents_and_a_bad_one_is_named(tmp_path: Path) -> None:
    box = boxes.new_box(tmp_path / "castra", _project(tmp_path))
    assert agents.read_specs(box) == {}
    target = box.root / agents.AGENTS_FILE
    target.write_text(
        'schema_version = 1\n[agent.orchestrator]\nadapter = "claude"\nauth = "subscription"\n'
        'home = "/srv/agents/orchestrator"\nallowed_tools = ["Read"]\n',
        encoding="utf-8",
    )
    found = agents.read_specs(box)["orchestrator"]
    assert found.adapter == "claude" and found.home == Path("/srv/agents/orchestrator")
    assert found.allowed_tools == ("Read",)
    target.write_text(
        'schema_version = 1\n[agent.orchestrator]\nadapter = "claude"\ncolour = "red"\n',
        encoding="utf-8",
    )
    with pytest.raises(agents.AgentError, match="unknown keys"):
        agents.read_specs(box)
    target.write_text(
        'schema_version = 1\n[agent.orchestrator]\nadapter = "gpt"\n', encoding="utf-8"
    )
    with pytest.raises(agents.AgentError, match="adapter must be one of"):
        agents.read_specs(box)


def _project(tmp_path: Path) -> Path:
    project = tmp_path / "project"
    project.mkdir()
    (project / "a.py").write_text("VALUE = 1\n", encoding="utf-8")
    return project


def test_a_subscription_call_that_used_a_key_is_refused(tmp_path: Path, fake: Path) -> None:
    env = environ(tmp_path)
    (tmp_path / "config" / "key_source").write_text("ANTHROPIC_API_KEY", encoding="utf-8")
    with pytest.raises(agents.AgentError, match="did not go on the subscription"):
        agents.ask(spec(tmp_path), "hi", environ=env, claude=str(fake))
    assert not (tmp_path / "home" / agents.SESSION_FILE).exists()


def test_the_subscription_turn_names_its_key_source(tmp_path: Path, fake: Path) -> None:
    turn = agents.ask(spec(tmp_path), "hi", environ=environ(tmp_path), claude=str(fake))
    assert turn.key_source == "none"


def test_the_command_is_lean_by_default_and_names_its_tools(tmp_path: Path) -> None:
    command = agents.argv(spec(tmp_path, tools=("Bash", "Read")), "hi", None)
    assert "--disable-slash-commands" in command and "--strict-mcp-config" in command
    assert command[command.index("--tools") + 1] == "Bash,Read"
    assert command[command.index("--mcp-config") + 1] == '{"mcpServers":{}}'


def test_a_box_can_ask_for_claudes_whole_set(tmp_path: Path) -> None:
    command = agents.argv(spec(tmp_path, lean=False), "hi", None)
    assert "--tools" not in command and "--disable-slash-commands" not in command
    assert "--strict-mcp-config" not in command


def test_tools_and_lean_are_read_from_the_box(tmp_path: Path) -> None:
    box = boxes.new_box(tmp_path / "castra", _project(tmp_path))
    (box.root / agents.AGENTS_FILE).write_text(
        'schema_version = 1\n[agent.architect]\nadapter = "claude"\n'
        'tools = ["Read", "Grep"]\nlean = false\n',
        encoding="utf-8",
    )
    found = agents.read_specs(box)["architect"]
    assert found.tools == ("Read", "Grep") and found.lean is False


def test_a_guard_routes_every_tool_call_through_the_lock(tmp_path: Path) -> None:
    guard = tmp_path / "lock" / "guard.py"
    command = agents.argv(spec(tmp_path, guard=guard), "hi", None)
    settings = json.loads(command[command.index("--settings") + 1])
    hook = settings["hooks"]["PreToolUse"][0]
    assert hook["matcher"] == "*"
    line = hook["hooks"][0]["command"]
    assert str(guard) in line and "--claude" in line and f"--home {tmp_path / 'home'}" in line


def test_no_guard_means_no_hook(tmp_path: Path) -> None:
    assert "--settings" not in agents.argv(spec(tmp_path), "hi", None)


def test_the_orchestrator_reads_its_soul_and_the_rules_and_the_architect_only_its_soul(
    tmp_path: Path,
) -> None:
    box = boxes.new_box(tmp_path / "castra", _project(tmp_path))
    persona = box.root / "persona"
    (persona / "SOUL.md").write_text("# Augustus soul\n", encoding="utf-8")
    (persona / "AURELIUS.md").write_text("# Aurelius soul\n", encoding="utf-8")
    (persona / "RULES.md").write_text("# The rules\n", encoding="utf-8")
    lead = agents.instructions(box.root, "orchestrator")
    assert lead.text.startswith("# Augustus soul") and "# The rules" in lead.text
    assert agents.HANDOFF in lead.text and len(lead.sha256) == 64
    frame = agents.instructions(box.root, "architect")
    assert frame.text.startswith("# Aurelius soul") and "# The rules" not in frame.text
    (persona / "RULES.md").write_text("# The rules, edited\n", encoding="utf-8")
    assert agents.instructions(box.root, "orchestrator").sha256 != lead.sha256


def test_the_architect_falls_back_to_the_harness_soul_and_the_orchestrator_does_not(
    tmp_path: Path,
) -> None:
    box = boxes.new_box(tmp_path / "castra", _project(tmp_path))
    (box.root / "persona" / "AURELIUS.md").unlink()
    template = (agents.REPO / "harness" / "profiles" / "aurelius.md").read_text(encoding="utf-8")
    assert agents.instructions(box.root, "architect").text.startswith(template.strip())
    (box.root / "persona" / "SOUL.md").unlink()
    with pytest.raises(agents.AgentError, match="no soul"):
        agents.instructions(box.root, "orchestrator")


def test_a_role_the_claude_agent_wrote_for_itself_comes_before_the_shared_soul(
    tmp_path: Path,
) -> None:
    box = boxes.new_box(tmp_path / "castra", _project(tmp_path))
    persona = box.root / "persona"
    (persona / "SOUL.md").write_text("# Augustus soul, the Hermes agent's\n", encoding="utf-8")
    (persona / "CLAUDE-AUGUSTUS.md").write_text("# Augustus, as Claude\n", encoding="utf-8")
    lead = agents.instructions(box.root, "orchestrator")
    assert lead.text.startswith("# Augustus, as Claude"), "the Claude agent's own text wins"
    assert "the Hermes agent's" not in lead.text
    assert str(persona / "CLAUDE-AUGUSTUS.md") in lead.sources
    frame = agents.instructions(box.root, "architect")
    assert "# Augustus, as Claude" not in frame.text, "the other role keeps its shared soul"


def test_two_roles_with_one_soul_are_refused(tmp_path: Path) -> None:
    """Seen in a live box: persona/SOUL.md held the architect's text."""
    box = boxes.new_box(tmp_path / "castra", _project(tmp_path))
    persona = box.root / "persona"
    (persona / "SOUL.md").write_text((persona / "AURELIUS.md").read_text(encoding="utf-8"))
    with pytest.raises(agents.AgentError, match="same text as the architect"):
        agents.instructions(box.root, "orchestrator")
    (persona / "SOUL.md").write_text("# The box's Aurelius\n\nIn another language.\n")
    with pytest.raises(agents.AgentError, match="opens as the architect"):
        agents.instructions(box.root, "orchestrator")
    (persona / "SOUL.md").write_text("# Август этой коробки\n", encoding="utf-8")
    assert agents.instructions(box.root, "orchestrator").text.startswith("# Август")


def test_the_instructions_travel_with_every_turn_and_the_turn_names_them(
    tmp_path: Path, fake: Path
) -> None:
    box = boxes.new_box(tmp_path / "castra", _project(tmp_path))
    told = spec(tmp_path, box_root=box.root)
    turn = agents.ask(told, "hi", environ=environ(tmp_path), claude=str(fake))
    argv = calls(tmp_path)[0]["argv"]
    assert isinstance(argv, list)
    sent = argv[argv.index("--append-system-prompt") + 1]
    assert sent == agents.instructions(box.root, "orchestrator").text
    assert turn.instructions_sha256 == agents.instructions(box.root, "orchestrator").sha256
    plain = agents.ask(spec(tmp_path), "again", environ=environ(tmp_path), claude=str(fake))
    assert plain.instructions_sha256 is None
    assert "--append-system-prompt" not in calls(tmp_path)[1]["argv"]  # type: ignore[operator]


def test_a_box_file_ties_its_roles_to_the_box(tmp_path: Path) -> None:
    box = boxes.new_box(tmp_path / "castra", _project(tmp_path))
    (box.root / agents.AGENTS_FILE).write_text(
        'schema_version = 1\n[agent.architect]\nadapter = "claude"\n', encoding="utf-8"
    )
    assert agents.read_specs(box)["architect"].box_root == box.root
