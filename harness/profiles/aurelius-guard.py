#!/opt/hermes/.venv/bin/python3
"""Aurelius reads everything and writes only into his own home: a lock on writing and on secrets.

Called by Hermes as a `pre_tool_call` hook: JSON arrives on stdin
`{hook_event_name, tool_name, tool_input, ...}`, a decision goes to stdout. A block is
`{"decision": "block", "reason": ...}`; every attempt lands as a line in
`hooks/denied.jsonl`, and that journal is what counts the metric "how many writes we locked".

Rules of the role, not promises:

1. **Everything may be read** — code, tests, history, docs, records, the database. The project,
   the decision registry, the `work/` slices and `/opt/data` are mounted read-only, so writing
   to them is impossible even without the hook.
2. **Writing is allowed only into the profile's own home.** Any write outside it is a block.
3. **Secrets are an exception to "everything":** `.env`, tokens, keys, `~/.ssh` are neither
   read nor written.
4. **Nothing that changes the project or someone else's life:** push, commit, reset, checkout,
   clean, apply, rebase, docker, sudo, apt, pip/npm install — a block with a reason.

The hook is not the only barrier but a journal on top of it: where a read-only mount stands,
the lock is held by the file system; the hook names the attempts and closes the path through
shell commands.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path


def _home() -> Path:
    """The role's own home: where `--home` says, else two levels above this script (Hermes)."""
    if "--home" in sys.argv[1:]:
        index = sys.argv.index("--home") + 1
        if index < len(sys.argv):
            return Path(sys.argv[index]).resolve()
    return Path(__file__).resolve().parent.parent


HOME = _home()
JOURNAL = HOME / "hooks" / "denied.jsonl"

# Tools that change files; the rest we skip without looking.
WRITE_TOOLS = {
    "write_file",
    "patch",
    "apply_patch",
    "edit_file",
    "str_replace",
    "multi_edit",
    "create_file",
    # Claude Code's own names (ADR-096): the same lock for a role that runs on that adapter.
    "Write",
    "Edit",
    "MultiEdit",
    "NotebookEdit",
}
# Execution and the shell: the architect is allowed them for reading, the censor is not.
SHELL_TOOLS = {"terminal", "bash", "shell", "execute_code", "run_command", "Bash"}

# Secrets: they are neither read nor written in any form (owner's decision, 2026-11-30).
SECRET_PATTERNS = (
    re.compile(r"(^|/)\.env($|\.)"),
    re.compile(r"(^|/)\.envrc$"),
    re.compile(r"credentials\.(ya?ml|json|toml)$"),
    re.compile(r"github-token$"),
    re.compile(r"\.ssh(/|$)"),
    re.compile(r"(^|/)id_(rsa|dsa|ecdsa|ed25519)($|\.)"),
    re.compile(r"\.(pem|key|p12|pfx)$"),
    re.compile(r"(^|/)secrets\.(ya?ml|json|toml)$"),
)
# Git that changes history or the project: `git -C <path> push` is here too.
DANGEROUS_GIT = re.compile(
    r"\bgit\b[^|;&\n]*?\b(push|commit|reset|checkout|clean|apply|rebase|rm|mv|stash)\b"
)
# Commands that change someone else's life: the system and other people's packages.
DANGEROUS = (
    "docker ",
    "sudo ",
    "systemctl ",
    "crontab ",
    "apt-get ",
    "apt ",
    "pip install",
    "pip3 install",
    "npm install",
    "npm i ",
    "pnpm ",
)
# A write through a call inside a command: if the line contains such a call, its paths are
# judged too.
WRITE_CALL = re.compile(
    r"(write_text|write_bytes|shutil\.copy|os\.remove|os\.unlink|os\.rename|open\s*\([^)]*,\s*['\"][wa]b?['\"])"
)
# Signs of a write in a command: if present, all paths in it are checked against "own home".
WRITE_INTENT = re.compile(
    r"(?:^|[|;&()\s])(?:>>|>|tee|cp|mv|rm|mkdir|touch|chmod|chown|ln|truncate|dd|install|patch)"
    r"(?=\s|$)|sed\s+-i"
)

# The scout and the architect need to run commands: their hooks are called with this flag. It
# does not widen write rights — only execution, and only for roles that cannot work without it.
ALLOW_SHELL = "--allow-shell" in sys.argv[1:]

# Claude Code reads a block from exit code 2 and the reason on stderr; Hermes reads a JSON decision
# on stdout. The rules are the same, only the way of saying "no" differs.
CLAUDE = "--claude" in sys.argv[1:]


def paths_in(value: object, found: list[str]) -> None:
    """Every path-looking string in the tool input, however deeply nested."""
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("/") or text.startswith("~"):
            found.append(text)
    elif isinstance(value, dict):
        for item in value.values():
            paths_in(item, found)
    elif isinstance(value, list):
        for item in value:
            paths_in(item, found)


def outside(path: str) -> bool:
    """Is this path outside the architect's own home?"""
    try:
        resolved = Path(os.path.expanduser(path)).resolve()
    except (OSError, RuntimeError):
        return True
    return HOME not in resolved.parents and resolved != HOME


def secret(path: str) -> bool:
    """Is this path a secret the role may not touch, read or written?"""
    text = os.path.expanduser(path.strip())
    return any(pattern.search(text) for pattern in SECRET_PATTERNS)


def deny(reason: str, tool: str, path: str) -> None:
    JOURNAL.parent.mkdir(parents=True, exist_ok=True)
    line = {
        "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "tool": tool,
        "path": path,
        "reason": reason,
    }
    with JOURNAL.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(line, ensure_ascii=False) + "\n")
    if CLAUDE:
        print(reason, file=sys.stderr)
        sys.exit(2)
    print(json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False))
    sys.exit(0)


def command_of(payload: dict[str, object]) -> str:
    """The command a shell tool was asked to run, whatever key the tool names it with."""
    inputs = payload.get("tool_input") or {}
    if not isinstance(inputs, dict):
        return ""
    for key in ("command", "cmd", "script", "code", "input"):
        value = inputs.get(key)
        if isinstance(value, str):
            return value
    return ""


def paths_of_text(text: str) -> list[str]:
    """Path-looking runs in a command line: absolute or home-relative."""
    return re.findall(r"(?<![\w./-])(/[\w./@+-]+|~[\w./@+-]*)", text)


WRITE_NAMES = {
    "cp": "last",
    "mv": "last",
    "install": "last",
    "ln": "last",
    "rm": "all",
    "mkdir": "all",
    "touch": "all",
    "chmod": "all",
    "chown": "all",
    "truncate": "all",
    "rmdir": "all",
    "tee": "all",
}


def write_targets(command: str) -> list[str]:
    """Where a shell command writes, not every path it mentions.

    The first version of this guard denied a path if *any* path in a command with a write token
    was outside the home — so `cat /work/project/app.py > my-home/note.md` was refused, and the
    architect called that out: a false refusal teaches splitting the command, which is a way
    around the lock. The target of a write is the destination, so it is computed as one.
    """
    targets: list[str] = []
    for match in re.finditer(r">>?\s*([^\s;&|]+)", command):
        targets.append(match.group(1))
    for segment in re.split(r"&&|\|\||;|\|", command):
        words = shell_words(segment)
        if not words:
            continue
        name = Path(words[0]).name
        args = [word for word in words[1:] if not word.startswith("-")]
        how = WRITE_NAMES.get(name)
        if how == "last" and args:
            targets.append(args[-1])
        elif how == "all":
            targets.extend(args)
        elif name == "sed" and "-i" in words:
            targets.extend(args[1:] if len(args) > 1 else args)
        if WRITE_CALL.search(segment):
            targets.extend(paths_of_text(segment))
    return targets


def shell_words(command: str) -> list[str]:
    """Rough words of a command: enough to see paths and the program being run."""
    return [word.strip("'\"") for word in re.split(r"\s+", command) if word.strip("'\"")]


def main() -> None:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, UnicodeDecodeError):
        sys.exit(0)
    tool = str(payload.get("tool_name") or "")
    if tool in SHELL_TOOLS and not ALLOW_SHELL:
        deny(
            "This role is not allowed to run commands: reading and analysis are its work, "
            "running is Augustus's (D67).",
            tool,
            "",
        )
    found: list[str] = []
    paths_in(payload.get("tool_input") or {}, found)
    for path in found:
        if secret(path):
            deny(
                f"Secrets are closed to this role: {path}. Owner's decision 2026-11-30: "
                "everything is read except keys, tokens and .env.",
                tool,
                path,
            )
    for path in found:
        if tool in WRITE_TOOLS and outside(path):
            deny(
                f"The architect does not write outside his own home: {path}. "
                "The edit is made by Augustus through the gates (D67).",
                tool,
                path,
            )
    if tool in SHELL_TOOLS:
        command = command_of(payload)
        lowered = command.lower()
        for word in shell_words(command):
            if secret(word):
                deny(
                    f"Secrets are closed to this role: {word}. Owner's decision 2026-11-30.",
                    tool,
                    word,
                )
        git = DANGEROUS_GIT.search(lowered)
        if git is not None:
            deny(
                "The command changes the project or its history and is not allowed to this role: "
                f"git {git.group(1)}.",
                tool,
                command[:200],
            )
        for danger in DANGEROUS:
            if danger in lowered:
                deny(
                    "The command changes the project or the system and is not allowed to "
                    "this role: "
                    f"{danger.strip()}.",
                    tool,
                    command[:200],
                )
        if WRITE_INTENT.search(command) or WRITE_CALL.search(command):
            for path in write_targets(command):
                if outside(path):
                    deny(
                        f"The shell does not write outside his own home: {path}.",
                        tool,
                        path,
                    )
    sys.exit(0)


if __name__ == "__main__":
    main()
