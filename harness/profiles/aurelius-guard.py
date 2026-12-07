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
2. **Writing is allowed only into the profile's own home** and into the places `--also` names
   (the Claude architect's desk in the box, where his drafts wait for Augustus). Any write
   elsewhere is a block.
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
import shlex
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


def _also() -> tuple[Path, ...]:
    """Other places the role may write, each named by `--also DIR`. Nothing else is widened."""
    found: list[Path] = []
    args = sys.argv[1:]
    for index, word in enumerate(args[:-1]):
        if word == "--also":
            found.append(Path(args[index + 1]).resolve())
    return tuple(found)


HOME = _home()
ALSO = _also()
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


SINKS = frozenset({"/dev/null", "/dev/stdout", "/dev/stderr"})
"""Places a shell sends output it throws away or shows: writing there changes nothing."""


def outside(path: str) -> bool:
    """Is this path outside the architect's own home and the places `--also` names?"""
    if path in SINKS:
        return False
    try:
        resolved = Path(os.path.expanduser(path)).resolve()
    except (OSError, RuntimeError):
        return True
    return not any(root == resolved or root in resolved.parents for root in (HOME, *ALSO))


# Programs whose heredoc is code, not data: its body is still judged.
INTERPRETERS = ("python", "sh", "bash", "dash", "zsh", "node", "perl", "ruby", "php", "env")
HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
SEPARATORS = frozenset({";", "|", "||", "&&", "&", "|&"})
REDIRECTS = frozenset({">", ">>", ">|", "&>", "&>>"})
DATA_PROGRAMS = frozenset({"echo", "printf"})
SHELLS = frozenset({"sh", "bash", "dash", "zsh"})


def split_command(command: str) -> tuple[list[str], list[str]]:
    """The command as shell lines and code lines, with the text it only carries taken out.

    The body of a heredoc fed to a program that does not run it (`cat <<EOF > note.md`) is data:
    a path or a secret's name written *inside* a note is neither a write target nor a read. A
    heredoc fed to an interpreter (`python3 - <<EOF`) is code and is kept as code lines, judged
    by what code does (`write_text`, `open(..., 'w')`), not by shell syntax.
    """
    lines = command.split("\n")
    shell: list[str] = []
    code: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        shell.append(line)
        index += 1
        match = HEREDOC.search(line)
        if match is None:
            continue
        segment = re.split(r"&&|\|\||;|\|", line[: match.start()])[-1]
        words = shell_words(segment)
        program = Path(words[0]).name if words else ""
        is_code = program.startswith(INTERPRETERS)
        while index < len(lines):
            body = lines[index]
            index += 1
            if body.strip() == match.group(2):
                break
            if is_code:
                code.append(body)
    return shell, code


def lexed(line: str) -> list[str] | None:
    """Shell words of one line, quotes respected and operators split out; None if unsure."""
    try:
        lexer = shlex.shlex(line, posix=True, punctuation_chars=";&|<>")
        lexer.whitespace_split = True
        lexer.commenters = ""
        return list(lexer)
    except ValueError:
        return None


def simple_commands(tokens: list[str]) -> list[tuple[list[str], list[str]]]:
    """One line's simple commands, each as (its words, the files it redirects into)."""
    found: list[tuple[list[str], list[str]]] = []
    words: list[str] = []
    into: list[str] = []
    skip = False
    for position, token in enumerate(tokens):
        if skip:
            skip = False
            continue
        if token in SEPARATORS:
            found.append((words, into))
            words, into = [], []
        elif token in REDIRECTS:
            following = tokens[position + 1] if position + 1 < len(tokens) else ""
            if following and following not in SEPARATORS:
                into.append(following)
                skip = True
        else:
            words.append(token)
    found.append((words, into))
    return found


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
    shell, code = split_command(command)
    targets: list[str] = []
    for line in shell:
        tokens = lexed(line)
        if tokens is None:
            targets.extend(rough_targets(line))
            continue
        for words, into in simple_commands(tokens):
            targets.extend(into)
            targets.extend(targets_of(words))
            if len(words) > 2 and Path(words[0]).name in SHELLS and words[1] == "-c":
                targets.extend(write_targets(words[2]))
        if WRITE_CALL.search(line):
            targets.extend(paths_of_text(line))
    for line in code:
        if WRITE_CALL.search(line):
            targets.extend(paths_of_text(line))
    return targets


def targets_of(words: list[str]) -> list[str]:
    """What one simple command writes, by the program's own rules (cp's last word, rm's all)."""
    while words and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):
        words = words[1:]
    if not words:
        return []
    name = Path(words[0]).name
    args = [word for word in words[1:] if not word.startswith("-")]
    how = WRITE_NAMES.get(name)
    if how == "last" and args:
        return [args[-1]]
    if how == "all":
        return args
    if name == "sed" and "-i" in words:
        return args[1:] if len(args) > 1 else args
    return []


def rough_targets(command: str) -> list[str]:
    """The first, cruder reading, for a line the lexer cannot split: it may refuse too much,
    never too little."""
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


def read_words(command: str) -> list[str]:
    """The words a command may read or write, for the secret check: everything but what
    `echo`/`printf` only print, and but the bodies of data heredocs. A command substitution in
    printed text still runs, so a line that has one is read whole."""
    shell, code = split_command(command)
    found: list[str] = []
    for line in shell:
        tokens = lexed(line)
        if tokens is None or "$(" in line or "`" in line:
            found.extend(shell_words(line))
            continue
        for words, into in simple_commands(tokens):
            found.extend(into)
            if words and Path(words[0]).name in DATA_PROGRAMS:
                continue
            found.extend(words)
    for line in code:
        found.extend(shell_words(line))
        found.extend(paths_of_text(line))
    return found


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
                f"The architect does not write outside his own home and desk: {path}. "
                "The edit is made by Augustus through the gates (D67).",
                tool,
                path,
            )
    if tool in SHELL_TOOLS:
        command = command_of(payload)
        shell, code = split_command(command)
        lowered = "\n".join([*shell, *code]).lower()
        for word in read_words(command):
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
        # Every target is judged: the old pre-filter by words missed a quoted `'rm`.
        for path in write_targets(command):
            if outside(path):
                deny(
                    f"The shell does not write outside his own home and desk: {path}.",
                    tool,
                    path,
                )
    sys.exit(0)


if __name__ == "__main__":
    main()
