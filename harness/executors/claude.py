"""The executor that runs Claude Code on the owner's subscription, in a copy of the project.

The same protocol as every executor: the task arrives as JSON on stdin, the answer is one diff
plus what it spent. The model edits files in a throwaway clone with Claude's own file tools,
and the diff is read from the clone with git, so nothing is counted by hand (ADR-103).

Where it may act, and as whom:

- it runs as the agent user that holds the subscription login (``--run-as``), through the one
  sudo rule that user has: ``/usr/bin/claude``;
- it has five tools only: Read, Glob, Grep, Edit and Write. No shell, no web, no MCP servers,
  no skills; the edits are allowed inside its copy and nowhere else, and a headless call has no
  one to grant anything more;
- the copy lives in ``--area`` (``/srv/pantheon/exec/<box>``), a directory the caller owns and
  the agent's group may write. The project itself is never handed to the model.

The call is paid by the subscription, so the answer says ``not_billed`` and carries tokens, not
cents. A call that reports any other key source than the login is refused, because then a key
may have paid for it.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

from harness.executor import previous_lines, turn_lines
from harness.executors.container import (
    _card,
    _change_from_copy,
    _context_lines,
    _error_line,
    _fail,
    ceiling,
    make_copy,
)

CLAUDE = "/usr/bin/claude"
DEFAULT_MODEL = "claude-sonnet-5-5"
TOOLS = ("Read", "Glob", "Grep", "Edit", "Write")
SUBSCRIPTION_KEY_SOURCE = "none"
"""What ``claude`` reports as ``apiKeySource`` when the login pays (see harness/agents.py)."""
PASSED = ("PATH", "LANG", "LC_ALL", "TERM", "TMPDIR")
"""What the child sees; keys and provider switches stay with the caller."""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pantheon-executor-claude")
    parser.add_argument("--run-as", required=True, help="the OS user with the subscription login")
    parser.add_argument("--area", required=True, type=Path, help="where the copies are made")
    parser.add_argument("--claude", default=CLAUDE)
    parser.add_argument("--sudo", default="sudo")
    options = parser.parse_args(argv)
    try:
        raw: object = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError as error:
        return _fail(f"the request is not JSON: {error}", billing="not_billed")
    if not isinstance(raw, dict):
        return _fail("the request is not a JSON object", billing="not_billed")
    request = {str(key): value for key, value in raw.items()}
    task = request.get("task")
    box = request.get("box")
    project = request.get("project")
    if not isinstance(task, dict) or not isinstance(box, dict) or not isinstance(project, dict):
        return _fail("the request carries no task, box or project", billing="not_billed")
    source = Path(str(project.get("path", "")))
    if not source.is_dir():
        return _fail("the request names no project to work in", billing="not_billed")
    limits = request.get("limits")
    seconds = int(limits.get("max_seconds", 300)) if isinstance(limits, dict) else 300
    model = str(request.get("model") or DEFAULT_MODEL)
    record = request.get("record")
    directory = record.get("directory") if isinstance(record, dict) else None
    stamp = Path(str(directory)).name if directory else f"call-{os.getpid()}"
    target = options.area / f"{task.get('id') or 'task'}-{stamp}"
    copy, copy_note = make_copy(target, source)
    if copy is None:
        return _fail(copy_note, billing="not_billed")
    try:
        share(copy)
        card = _card(Path(str(box.get("root", ""))))
        text = prompt(
            task,
            _context_lines(request),
            request.get("previous"),
            turn=request.get("turn"),
            turns=request.get("turns"),
            ceiling=ceiling(request),
            steps=request.get("engine") == "steps",
            card=card[0] if card else None,
        )
        command = command_for(options, copy, model, text)
        code, result, key_source, problem = run(command, seconds)
        usage, cached = bill(result)
        notes = [f"executor: claude -p on the subscription, model {model}", copy_note]
        if cached:
            notes.append(f"cache read {cached} tokens")
        estimate = result.get("total_cost_usd") if result else None
        if isinstance(estimate, (int, float)):
            notes.append(f"API-equivalent estimate {estimate:.4f} USD, not charged")
        if problem is not None:
            return _fail(problem, notes, billing="unknown", usage=usage)
        if key_source != SUBSCRIPTION_KEY_SOURCE:
            return _fail(
                f"the call did not go on the subscription (key source {key_source!r}): it may "
                "have been paid by a key; check the login and the environment",
                notes,
                billing="unknown",
                usage=usage,
            )
        answer_text = str(result.get("result") or "") if result else ""
        if code != 0 or (result and result.get("is_error")):
            return _fail(
                "claude failed: " + (answer_text or "no message")[:400],
                notes,
                billing="not_billed",
                usage=usage,
            )
        diff, trouble = _change_from_copy(copy)
        if trouble is not None:
            return _fail(trouble, notes, billing="not_billed", usage=usage)
        answer: dict[str, object] = {"model": model, "notes": notes, "billing_status": "not_billed"}
        if usage is not None:
            answer["usage"] = usage
        if diff is None:
            if answer_text.strip().upper() == "DONE":
                answer["done"] = True
                print(json.dumps(answer))
                return 0
            reason = _error_line(answer_text) or "the model changed nothing in its copy"
            return _fail(reason, [*notes, answer_text[:400]], billing="not_billed", usage=usage)
        answer["patch"] = diff
        answer["summary"] = answer_text[:2000]
        print(json.dumps(answer))
        return 0
    finally:
        shutil.rmtree(copy, ignore_errors=True)


def share(copy: Path) -> None:
    """Let the agent's group write the copy: the caller cloned it, the agent edits it.

    The area is setgid to that group, so every file already carries it; only the write bit is
    missing, because git writes files with the caller's umask."""
    for folder, dirs, files in os.walk(copy):
        for name in [*dirs, *files]:
            path = Path(folder) / name
            if path.is_symlink():
                continue
            mode = path.stat().st_mode
            path.chmod(mode | stat.S_IWGRP | stat.S_IRGRP | (stat.S_IXGRP if path.is_dir() else 0))
    copy.chmod(copy.stat().st_mode | stat.S_IWGRP | stat.S_IRGRP | stat.S_IXGRP)


def command_for(options: argparse.Namespace, copy: Path, model: str, text: str) -> list[str]:
    """The one command: the agent user, standing in its copy, with five tools and no extras."""
    inside = f"//{str(copy).lstrip('/')}/**"
    return [
        options.sudo,
        "-n",
        "-H",
        "-u",
        options.run_as,
        "-D",
        str(copy),
        "--",
        options.claude,
        "-p",
        text,
        "--output-format",
        "stream-json",
        "--verbose",
        "--model",
        model,
        "--tools",
        ",".join(TOOLS),
        "--allowedTools",
        "Read",
        "Glob",
        "Grep",
        f"Edit({inside})",
        f"Write({inside})",
        "--strict-mcp-config",
        "--mcp-config",
        '{"mcpServers":{}}',
        "--disable-slash-commands",
    ]


def run(
    command: list[str], seconds: float
) -> tuple[int, dict[str, object] | None, str | None, str | None]:
    """Run the call; return its exit code, the result event, the key source and a problem."""
    environment = {name: os.environ[name] for name in PASSED if name in os.environ}
    try:
        done = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
            timeout=float(seconds),
            env=environment,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        return 124, None, None, f"claude did not answer within {seconds:g} s"
    except OSError as error:
        return 127, None, None, f"claude could not be started: {error}"
    result: dict[str, object] | None = None
    key_source: str | None = None
    for line in done.stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("type") == "system" and event.get("subtype") == "init":
            reported = event.get("apiKeySource")
            key_source = reported if isinstance(reported, str) else None
        if event.get("type") == "result":
            result = event
    if result is None:
        tail = (done.stderr or done.stdout or "no output").strip().splitlines()[-1:]
        return done.returncode, None, key_source, "claude returned no result: " + (
            tail[0][:300] if tail else "no output"
        )
    return done.returncode, result, key_source, None


def bill(result: dict[str, object] | None) -> tuple[dict[str, object] | None, int | None]:
    """Tokens in the harness's shape: written cache counts as input, read cache is a note."""
    usage = result.get("usage") if result else None
    if not isinstance(usage, dict):
        return None, None

    def count(name: str) -> int:
        value = usage.get(name)
        return int(value) if isinstance(value, (int, float)) else 0

    cached = count("cache_read_input_tokens")
    return {
        "prompt_tokens": count("input_tokens") + count("cache_creation_input_tokens"),
        "completion_tokens": count("output_tokens"),
    }, cached or None


def prompt(
    task: dict[str, object],
    context: list[str] | None = None,
    previous: object = None,
    *,
    turn: object = None,
    turns: object = None,
    ceiling: object = None,
    steps: bool = False,
    card: str | None = None,
) -> str:
    """The task as the model reads it: the rules of the copy first, so they stay cached."""
    paths = task.get("paths")
    scope = ", ".join(str(item) for item in paths) if isinstance(paths, list) else "none declared"
    lines = [
        "You are the executor of a Pantheon box. Your working directory is a throwaway git "
        "clone of the project, at the tree the box has now. Edit files here with your tools; "
        "the box reads your change with `git diff` and applies it to the real project through "
        "its write gate. You cannot run commands: the box runs the checks and decides.",
        "Change only the files in scope. A new file you create is part of the change; leave no "
        "notes or scratch files in the copy.",
    ]
    if card:
        lines += ["", "The project's environment, as the box sees it:", card]
    lines += [
        "",
        f"Task: {task.get('goal') or 'no goal declared'}",
        f"Kind: {task.get('kind') or 'not declared'}",
        f"Scope (paths from the project root): {scope}",
        f"Done means: {task.get('expected') or 'not declared'}",
    ]
    forbidden = task.get("forbidden")
    if isinstance(forbidden, list) and forbidden:
        lines.append(f"Forbidden: {', '.join(str(item) for item in forbidden)}")
    if context:
        lines += ["", *context]
    prior = previous_lines(previous)
    if prior:
        lines += ["", "The previous attempt did not pass. Answer these facts:", *prior]
    step_lines = turn_lines(turn, turns, ceiling, steps=steps)
    if step_lines:
        lines += ["", *step_lines]
    lines += [
        "",
        "When you are done, answer with a short summary: what you changed, up to five lines. "
        "If the work is already finished and nothing needs changing, answer exactly DONE. If "
        "the task cannot be done, answer one line: ERROR: <reason>.",
    ]
    return "\n".join(lines)


if __name__ == "__main__":  # pragma: no cover - exercised through the shim
    sys.exit(main())
