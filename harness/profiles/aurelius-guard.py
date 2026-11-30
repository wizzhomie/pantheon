#!/opt/hermes/.venv/bin/python3
"""Аврелий читает всё, а пишет только в свой дом: замок на запись и на секреты.

Вызывается Гермесом как `pre_tool_call`-хук: на stdin приходит JSON
`{hook_event_name, tool_name, tool_input, ...}`, на stdout — решение. Блок — это
`{"decision": "block", "reason": ...}`; каждая попытка ложится строкой в
`hooks/denied.jsonl`, и по этому журналу считается метрика «сколько записей заперли».

Правила роли, а не обещания:

1. **Читать можно всё** — код, тесты, историю, доки, записи, базу. Проект, реестр решений,
   срезы `work/` и `/opt/data` смонтированы только на чтение, так что запись в них невозможна
   и без хука.
2. **Писать можно только в свой дом профиля.** Любая запись вне его — блок.
3. **Секреты — исключение из «всё»:** `.env`, токены, ключи, `~/.ssh` не читаются и не пишутся.
4. **Ничего, что меняет проект или чужую жизнь:** push, commit, reset, checkout, clean, apply,
   rebase, docker, sudo, apt, pip/npm install — блок с причиной.

Хук — не единственная преграда, а журнал поверх неё: где стоит read-only монтирование, там
замок держит файловая система; хук называет попытки и закрывает путь через команды оболочки.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

HOME = Path(__file__).resolve().parent.parent
JOURNAL = HOME / "hooks" / "denied.jsonl"

# Инструменты, которые меняют файлы; остальные пропускаем, не глядя.
WRITE_TOOLS = {
    "write_file",
    "patch",
    "apply_patch",
    "edit_file",
    "str_replace",
    "multi_edit",
    "create_file",
}
# Исполнение и оболочка: архитектору они разрешены на чтение, цензору — нет.
SHELL_TOOLS = {"terminal", "bash", "shell", "execute_code", "run_command"}

# Секреты: их не читают и не пишут ни в каком виде (решение владельца, 2026-11-30).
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
# Гит, который меняет историю или проект: `git -C <path> push` тоже сюда.
DANGEROUS_GIT = re.compile(
    r"\bgit\b[^|;&\n]*?\b(push|commit|reset|checkout|clean|apply|rebase|rm|mv|stash)\b"
)
# Команды, которые меняют чужую жизнь: систему и чужие пакеты.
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
# Запись через вызов внутри команды: если в строке есть такой вызов, пути в ней тоже судятся.
WRITE_CALL = re.compile(
    r"(write_text|write_bytes|shutil\.copy|os\.remove|os\.unlink|os\.rename|open\s*\([^)]*,\s*['\"][wa]b?['\"])"
)
# Признаки записи в команде: если они есть, все пути в ней проверяются на «свой дом».
WRITE_INTENT = re.compile(
    r"(?:^|[|;&()\s])(?:>>|>|tee|cp|mv|rm|mkdir|touch|chmod|chown|ln|truncate|dd|install|patch)"
    r"(?=\s|$)|sed\s+-i"
)

# Разведчику и архитектору нужно запускать команды: их хуки вызываются с этим флагом. Права на
# запись это не расширяет — только на исполнение, и только у ролей, которые без него не работают.
ALLOW_SHELL = "--allow-shell" in sys.argv[1:]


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
            "Этой роли не положено исполнять команды: чтение и разбор — её работа, "
            "запуск — Августа (D67).",
            tool,
            "",
        )
    found: list[str] = []
    paths_in(payload.get("tool_input") or {}, found)
    for path in found:
        if secret(path):
            deny(
                f"Секреты закрыты для роли: {path}. Решение владельца 2026-11-30: "
                "читается всё, кроме ключей, токенов и .env.",
                tool,
                path,
            )
    for path in found:
        if tool in WRITE_TOOLS and outside(path):
            deny(
                f"Аврелий не пишет вне своего дома: {path}. "
                "Правку делает Август через ворота (D67).",
                tool,
                path,
            )
    if tool in SHELL_TOOLS:
        command = command_of(payload)
        lowered = command.lower()
        for word in shell_words(command):
            if secret(word):
                deny(
                    f"Секреты закрыты для роли: {word}. Решение владельца 2026-11-30.",
                    tool,
                    word,
                )
        git = DANGEROUS_GIT.search(lowered)
        if git is not None:
            deny(
                f"Команда меняет проект или историю и роли не положена: git {git.group(1)}.",
                tool,
                command[:200],
            )
        for danger in DANGEROUS:
            if danger in lowered:
                deny(
                    f"Команда меняет проект или систему и роли не положена: {danger.strip()}.",
                    tool,
                    command[:200],
                )
        if WRITE_INTENT.search(command) or WRITE_CALL.search(command):
            for path in write_targets(command):
                if outside(path):
                    deny(
                        f"Оболочка не пишет вне своего дома: {path}.",
                        tool,
                        path,
                    )
    sys.exit(0)


if __name__ == "__main__":
    main()
