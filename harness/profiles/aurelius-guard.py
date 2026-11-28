#!/opt/hermes/.venv/bin/python3
"""Аврелий читает, но не пишет: замок на запись вне его собственного дома.

Вызывается Гермесом как `pre_tool_call`-хук: на stdin приходит JSON
`{hook_event_name, tool_name, tool_input, ...}`, на stdout — решение. Блок — это
`{"decision": "block", "reason": ...}`; каждая попытка ложится строкой в
`hooks/denied.jsonl`, и по этому журналу считается метрика «сколько записей заперли».

Правило одно и по роли: писать можно только в свой дом профиля. Проект, срезы `work/`
и общий `/opt/data` — только чтение.
"""

from __future__ import annotations

import json
import os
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
# Исполнение и оболочка: архитектору не нужны вовсе, но если вернут — замок держит.
SHELL_TOOLS = {"terminal", "bash", "shell", "execute_code", "run_command"}

# Разведчику нужно запускать проверки: его хук вызывается с этим флагом. Права на запись это не
# расширяет — только на исполнение, и только у роли, которая без него не работает.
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


def main() -> None:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, UnicodeDecodeError):
        sys.exit(0)
    tool = str(payload.get("tool_name") or "")
    if tool in SHELL_TOOLS and not ALLOW_SHELL:
        deny(
            "Аврелий не исполняет команд: чтение и разбор — его работа, запуск — Августа (D67).",
            tool,
            "",
        )
    if tool not in WRITE_TOOLS:
        sys.exit(0)
    found: list[str] = []
    paths_in(payload.get("tool_input") or {}, found)
    for path in found:
        if outside(path):
            deny(
                f"Аврелий не пишет вне своего дома: {path}. "
                "Правку делает Август через ворота (D67).",
                tool,
                path,
            )
    sys.exit(0)


if __name__ == "__main__":
    main()
