"""The architect's lock, exercised as a lock: the script is run, not read.

The owner's decision (2026-11-30) is that the architect reads everything he needs and writes
nothing. The read-only mounts make the project unwritable; this hook is what names the attempts
and closes the paths that are not a mount at all — the shell, the secrets, git.

So the tests feed the hook real payloads and read its real answer: a block is a JSON decision on
stdout plus a line in ``hooks/denied.jsonl``, and an allow is silence and a zero exit code.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "harness" / "profiles" / "aurelius-guard.py"


def call(
    tmp_path: Path, tool: str, inputs: dict[str, object], *, shell: bool = True
) -> tuple[int, str]:
    """Run the hook the way Hermes does: one JSON payload in, one decision out."""
    home = tmp_path / "cella" / "profiles" / "aurelius"
    hooks = home / "hooks"
    hooks.mkdir(parents=True, exist_ok=True)
    guard = hooks / "guard-write.py"
    shutil.copy(SCRIPT, guard)
    argv = [sys.executable, str(guard)]
    if shell:
        argv.append("--allow-shell")
    payload = {"hook_event_name": "pre_tool_call", "tool_name": tool, "tool_input": inputs}
    done = subprocess.run(
        argv, input=json.dumps(payload), capture_output=True, text=True, check=False
    )
    return done.returncode, done.stdout.strip()


def journal(tmp_path: Path) -> list[dict[str, object]]:
    """Everything the hook refused, in order."""
    path = tmp_path / "cella" / "profiles" / "aurelius" / "hooks" / "denied.jsonl"
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def blocked(
    tmp_path: Path, tool: str, inputs: dict[str, object], *, shell: bool = True
) -> dict[str, object]:
    code, out = call(tmp_path, tool, inputs, shell=shell)
    assert code == 0
    decision = json.loads(out)
    assert isinstance(decision, dict), out
    assert decision["decision"] == "block", out
    return decision


def allowed(tmp_path: Path, tool: str, inputs: dict[str, object], *, shell: bool = True) -> None:
    code, out = call(tmp_path, tool, inputs, shell=shell)
    assert code == 0
    assert out == "", out


def test_a_write_outside_his_home_is_blocked_and_journaled(tmp_path: Path) -> None:
    decision = blocked(
        tmp_path, "write_file", {"path": "/home/ubuntu/docflow/app.py", "content": "x"}
    )
    assert "does not write outside his own home" in str(decision["reason"])
    lines = journal(tmp_path)
    assert lines and lines[0]["tool"] == "write_file"
    assert lines[0]["path"] == "/home/ubuntu/docflow/app.py"


def test_a_write_inside_his_own_home_is_his(tmp_path: Path) -> None:
    home = tmp_path / "cella" / "profiles" / "aurelius"
    allowed(tmp_path, "write_file", {"path": str(home / "notes.md"), "content": "рамка"})
    assert journal(tmp_path) == []


def test_reading_the_project_through_the_shell_is_allowed(tmp_path: Path) -> None:
    allowed(tmp_path, "terminal", {"command": "cat /home/ubuntu/docflow/app.py"})
    allowed(tmp_path, "terminal", {"command": "git -C /home/ubuntu/docflow log --oneline -5"})
    assert journal(tmp_path) == []


def test_git_push_is_not_his(tmp_path: Path) -> None:
    decision = blocked(
        tmp_path, "terminal", {"command": "git -C /home/ubuntu/docflow push origin main"}
    )
    reason = str(decision["reason"])
    assert "changes the project or its history" in reason
    assert str(journal(tmp_path)[-1]["path"]).startswith("git -C /home/ubuntu/docflow push")


def test_a_shell_write_outside_his_home_is_blocked(tmp_path: Path) -> None:
    blocked(
        tmp_path,
        "terminal",
        {"command": "echo hacked >> /opt/data/profiles/censor/config.yaml"},
    )
    blocked(tmp_path, "terminal", {"command": "rm -rf /opt/data/profiles/censor"})
    blocked(tmp_path, "terminal", {"command": "cp /etc/passwd /opt/data/profiles/censor/SOUL.md"})


def test_reading_the_project_and_writing_into_his_home_is_not_a_write_to_the_project(
    tmp_path: Path,
) -> None:
    # The architect called this out on the live box: the destination is what makes a write, not
    # every path in the line. A false refusal teaches splitting the command, which is a way around.
    home = tmp_path / "cella" / "profiles" / "aurelius"
    allowed(
        tmp_path,
        "terminal",
        {"command": f"cat /work/project/app.py > {home}/note.md"},
    )
    allowed(
        tmp_path,
        "terminal",
        {"command": f"grep -n def /work/project/app.py >> {home}/note.md"},
    )
    assert journal(tmp_path) == []


def test_a_python_one_liner_cannot_write_outside_his_home(tmp_path: Path) -> None:
    decision = blocked(
        tmp_path,
        "terminal",
        {"command": "python3 -c \"open('/opt/data/profiles/censor/SOUL.md','w').write('x')\""},
    )
    reason = str(decision["reason"])
    assert "outside his own home" in reason


def test_a_write_that_targets_the_project_is_still_blocked(tmp_path: Path) -> None:
    home = tmp_path / "cella" / "profiles" / "aurelius"
    blocked(
        tmp_path,
        "terminal",
        {"command": f"cat {home}/note.md > /work/project/app.py"},
    )
    blocked(
        tmp_path,
        "terminal",
        {"command": f"cp {home}/note.md /work/project/patch.txt"},
    )


def test_secrets_are_closed_even_for_reading(tmp_path: Path) -> None:
    for path in (
        "/home/ubuntu/pantheon/castra/docflow/cella/.env",
        "/home/ubuntu/.config/dsh/github-token",
        "/home/ubuntu/.ssh/id_ed25519",
        "/home/ubuntu/docflow/secrets.yaml",
    ):
        decision = blocked(tmp_path, "read_file", {"path": path})
        assert "Secrets are closed" in str(decision["reason"])
    decision = blocked(tmp_path, "terminal", {"command": "cat /home/ubuntu/docflow/.env"})
    assert "Secrets are closed" in str(decision["reason"])


def test_the_censor_still_has_no_shell_at_all(tmp_path: Path) -> None:
    decision = blocked(tmp_path, "terminal", {"command": "cat app.py"}, shell=False)
    assert "not allowed to run commands" in str(decision["reason"])


def test_an_unreadable_payload_is_not_a_refusal(tmp_path: Path) -> None:
    home = tmp_path / "cella" / "profiles" / "aurelius"
    home.mkdir(parents=True, exist_ok=True)
    guard = home / "hooks" / "guard-write.py"
    guard.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(SCRIPT, guard)
    done = subprocess.run(
        [sys.executable, str(guard), "--allow-shell"],
        input="not json",
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0 and done.stdout.strip() == ""


def call_claude(
    tmp_path: Path, tool: str, inputs: dict[str, object]
) -> subprocess.CompletedProcess[str]:
    """The same lock as Claude Code calls it: exit 2 and the reason on stderr is a block."""
    home = tmp_path / "agents" / "architect"
    hooks = home / "hooks"
    hooks.mkdir(parents=True, exist_ok=True)
    guard = hooks / "guard.py"
    shutil.copy(SCRIPT, guard)
    payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": inputs}
    return subprocess.run(
        [sys.executable, str(guard), "--allow-shell", "--claude"],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )


def test_claude_adapter_blocks_a_write_outside_the_home_with_exit_two(tmp_path: Path) -> None:
    done = call_claude(tmp_path, "Write", {"file_path": "/etc/passwd", "content": "x"})
    assert done.returncode == 2 and "outside his own home" in done.stderr
    assert done.stdout == ""
    lines = (tmp_path / "agents" / "architect" / "hooks" / "denied.jsonl").read_text().splitlines()
    assert json.loads(lines[0])["tool"] == "Write"


def test_claude_adapter_lets_its_own_home_and_plain_reading_through(tmp_path: Path) -> None:
    home = tmp_path / "agents" / "architect"
    inside = call_claude(tmp_path, "Write", {"file_path": str(home / "notes.md")})
    reading = call_claude(tmp_path, "Bash", {"command": "ls /srv/project"})
    assert inside.returncode == 0 and reading.returncode == 0


def test_claude_adapter_closes_the_login_file_and_the_shell_writes(tmp_path: Path) -> None:
    login = call_claude(tmp_path, "Bash", {"command": "cat ~/.claude/.credentials.json"})
    push = call_claude(tmp_path, "Bash", {"command": "git push origin main"})
    away = call_claude(tmp_path, "Bash", {"command": "echo x > /srv/project/app.py"})
    assert login.returncode == 2 and "Secrets" in login.stderr
    assert push.returncode == 2 and push.stderr.strip()
    assert away.returncode == 2 and "outside his own home" in away.stderr


def test_the_home_can_be_named_so_the_script_lives_where_the_agent_cannot_write(
    tmp_path: Path,
) -> None:
    home = tmp_path / "agent-home"
    lock = tmp_path / "lock"
    lock.mkdir()
    shutil.copy(SCRIPT, lock / "guard.py")

    def run(path: str) -> subprocess.CompletedProcess[str]:
        payload = {
            "hook_event_name": "PreToolUse",
            "tool_name": "Write",
            "tool_input": {"file_path": path},
        }
        return subprocess.run(
            [sys.executable, str(lock / "guard.py"), "--claude", "--home", str(home)],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            check=False,
        )

    assert run(str(home / "note.md")).returncode == 0
    assert run(str(lock / "guard.py")).returncode == 2


def run_desk(
    tmp_path: Path, tool: str, inputs: dict[str, object]
) -> subprocess.CompletedProcess[str]:
    """The Claude architect's lock as the box installs it: a home and one desk named by --also."""
    home = tmp_path / "agent-home"
    desk = tmp_path / "box" / "claude" / "work" / "architect"
    guard = tmp_path / "lock" / "guard.py"
    if not guard.exists():
        guard.parent.mkdir()
        shutil.copy(SCRIPT, guard)
    payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": inputs}
    argv = [sys.executable, str(guard), "--claude", "--allow-shell", "--home", str(home)]
    return subprocess.run(
        [*argv, "--also", str(desk)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_desk_named_by_also_is_writable_and_nothing_beside_it(tmp_path: Path) -> None:
    desk = tmp_path / "box" / "claude" / "work" / "architect"
    beside = tmp_path / "box" / "claude" / "work" / "orchestrator" / "note.md"
    assert run_desk(tmp_path, "Write", {"file_path": str(desk / "declared.json")}).returncode == 0
    shell = run_desk(tmp_path, "Bash", {"command": f"mkdir -p {desk}/v2 && cp a.json {desk}/v2/"})
    assert shell.returncode == 0, shell.stderr
    refused = run_desk(tmp_path, "Write", {"file_path": str(beside)})
    assert refused.returncode == 2 and "home and desk" in refused.stderr
    assert run_desk(tmp_path, "Bash", {"command": "touch /work/project/x"}).returncode == 2
    assert run_desk(tmp_path, "Bash", {"command": f"cp x {tmp_path}/tabularium/y"}).returncode == 2


def test_a_path_only_mentioned_in_a_note_is_not_a_write(tmp_path: Path) -> None:
    desk = tmp_path / "box" / "claude" / "work" / "architect"
    heredoc = (
        f"cat > {desk}/to-augustus.md <<'EOF'\n"
        "Please put this into /work/project/.pantheon/declared.json > the old one.\n"
        "Do not touch .env or docker compose.\n"
        "EOF"
    )
    printed = f"printf 'cp draft.json /work/project/.pantheon/x\\n' >> {desk}/steps.md"
    quoted = f'echo "a > /work/project/b; never .env" > {desk}/n.md'
    for command in (heredoc, printed, quoted):
        done = run_desk(tmp_path, "Bash", {"command": command})
        assert done.returncode == 0, (command, done.stderr)
    assert not (tmp_path / "agent-home" / "hooks" / "denied.jsonl").exists()


def test_code_in_a_heredoc_is_still_judged(tmp_path: Path) -> None:
    script = (
        "python3 - <<'EOF'\n"
        "from pathlib import Path\n"
        "Path('/work/project/app.py').write_text('x')\n"
        "EOF"
    )
    secret = "python3 - <<'EOF'\nprint(open('/work/project/.env').read())\nEOF"
    nested = "bash -c 'rm -rf /work/project/app'"
    substituted = "echo $(cat /work/project/.env) > /tmp/x"
    for command in (script, secret, nested, substituted):
        done = run_desk(tmp_path, "Bash", {"command": command})
        assert done.returncode == 2, command
    redirected = run_desk(tmp_path, "Bash", {"command": "echo x > ~/.ssh/authorized_keys"})
    assert redirected.returncode == 2


def test_throwing_output_away_is_not_a_write(tmp_path: Path) -> None:
    for command in ("grep -q x /work/project/app.py 2>/dev/null", "ls /work/project >/dev/null"):
        assert run_desk(tmp_path, "Bash", {"command": command}).returncode == 0, command
    assert run_desk(tmp_path, "Bash", {"command": "echo x > /dev/sda"}).returncode == 2
