"""Roles: the box's named subagents, run with an empty context and a brief.

The owner's rule, learned from how he worked with Claude: a subagent does not continue a dialogue. It
is started empty, handed a prompt from the orchestrator, and keeps what it learned in a short notes
file of its own — not by replaying its transcript. The orchestrator reads a bounded report, so its own
context does not grow with every step.

Three bounds make that real instead of aspirational:

* **the brief** is what the orchestrator writes: the contract, exact paths, the previous report, the
  notes path. It is capped (``BRIEF_LIMIT``); anything longer travels as a file path the role reads
  itself, so a big context is never paid for twice;
* **the notes** live in the role's own home, one small file per task — the only state that crosses
  invocations, and it dies with the task;
* **the report** comes back in fixed fields and is capped (``REPORT_LIMIT``).

A task, not a step, is the border: one contract is one chain, however many steps it takes.
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from . import box as boxes
from . import container

BRIEF_LIMIT = 4000
"""Characters of prompt one call may cost. Longer brief goes as a file path instead."""
NOTES_LIMIT = 2000
"""Characters of notes a role may carry between calls: a summary, not a diary."""
REPORT_LIMIT = 1500
"""Characters of answer the orchestrator reads back. The rest stays in the role's own home."""
TIMEOUT_SECONDS = 1800.0
"""One step is work: reproducing a bug and writing a red check can outlive a short chat turn."""
WORK = Path("work")
"""Per-task scratch inside the role's own home: ``work/<task>/notes.md`` and the reports."""
HERMES = "/opt/hermes/.venv/bin/hermes"
CONTAINER_WORKDIR = "/opt/data"
REPORT_FENCE = "report"
"""The role returns its report inside a fenced block named ``report``; everything else is chatter."""


@dataclass(frozen=True, slots=True)
class Report:
    """What one call produced: the report the orchestrator reads, and where the rest was kept."""

    role: str
    task: str
    step: int
    session: str
    report: str
    answer: str
    tokens: dict[str, int]
    seconds: float
    brief_chars: int
    notes: Path
    saved: Path

    def json(self) -> dict[str, object]:
        return {
            "role": self.role,
            "task": self.task,
            "step": self.step,
            "session": self.session,
            "report": self.report,
            "answer": self.answer,
            "tokens": self.tokens,
            "seconds": self.seconds,
            "brief_chars": self.brief_chars,
            "notes": str(self.notes),
            "saved": str(self.saved),
        }


def homes(box: boxes.Box, role: str) -> Path:
    """The role's own home inside the box's volume — where his notes and reports live."""
    return box.root / "cella" / "profiles" / role


def notes(box: boxes.Box, role: str, task: str) -> Path:
    """The one file carried between calls of the same task."""
    return homes(box, role) / WORK / task / "notes.md"


def reports(box: boxes.Box, role: str, task: str) -> Path:
    """Where the full answers of this task are kept, numbered by step."""
    return homes(box, role) / WORK / task


def read_notes(box: boxes.Box, role: str, task: str) -> str:
    """What the role wrote for itself last time, or an empty string."""
    try:
        return notes(box, role, task).read_text(encoding="utf-8")[:NOTES_LIMIT]
    except OSError:
        return ""


def next_step(box: boxes.Box, role: str, task: str) -> int:
    """The first free step number: a session per step, never a continued dialogue."""
    directory = reports(box, role, task)
    taken = {path.stem for path in directory.glob("*.json")} if directory.is_dir() else set()
    step = 1
    while str(step) in taken:
        step += 1
    return step


def brief(
    box: boxes.Box,
    role: str,
    task: str,
    text: str,
    *,
    previous: str | None = None,
    files: tuple[str, ...] = (),
    step: int,
) -> str:
    """The orchestrator's prompt: bounded, pointed at files instead of pasting them."""
    parts = [
        f"Ты — {role}. Ты запущен с пустым контекстом: истории прошлых вызовов у тебя нет.",
        f"Задача: {task}. Это шаг {step}.",
        "",
        "## Бриф от оркестратора",
        text.strip(),
    ]
    if files:
        parts += ["", "## Файлы, которые надо прочитать самому"] + [f"- {item}" for item in files]
    if previous:
        parts += ["", "## Прошлый отчёт", previous.strip()[:REPORT_LIMIT]]
    notes_path = f"{CONTAINER_WORKDIR}/profiles/{role}/{WORK}/{task}/notes.md"
    parts += [
        "",
        "## Твои заметки",
        f"Файл: {notes_path}. Прочитай его, если он есть, и в конце перепиши коротко: что проверил,",
        f"что нашёл, что осталось. Не больше {NOTES_LIMIT} символов. Это единственная память между",
        "вызовами: диалог не продолжается, заметки остаются.",
        "",
        "## Что вернуть",
        f"Отчёт в блоке ```{REPORT_FENCE} … ``` — не больше {REPORT_LIMIT} символов, поля по твоей роли.",
        "Всё остальное — в заметках, а не в ответе.",
    ]
    joined = "\n".join(parts)
    if len(joined) <= BRIEF_LIMIT:
        return joined
    keep = BRIEF_LIMIT - 200
    return joined[:keep] + "\n\n[бриф обрезан: остальное — по путям к файлам]\n"


def parse_report(answer: str) -> str:
    """The fenced report, or a capped answer when the role forgot the fence."""
    marker = f"```{REPORT_FENCE}"
    start = answer.find(marker)
    if start >= 0:
        body = answer[start + len(marker) :]
        end = body.find("```")
        if end >= 0:
            body = body[:end]
        return body.strip()[:REPORT_LIMIT]
    return answer.strip()[:REPORT_LIMIT]


def compose_names(box: boxes.Box) -> str:
    """The box's container, named the way compose names it."""
    return f"{container.project_name(box)}-{container.SERVICE}-1"


def ask(
    box: boxes.Box,
    role: str,
    task: str,
    text: str,
    *,
    previous: str | None = None,
    files: tuple[str, ...] = (),
    timeout: float = TIMEOUT_SECONDS,
    step: int | None = None,
) -> Report:
    """One empty-context call of a role: a new session, the brief, the report back."""
    if role not in {item.name for item in container.ROLES}:
        known = ", ".join(sorted(item.name for item in container.ROLES))
        raise boxes.HarnessError(f"no such role {role!r}; the box names {known}")
    chosen = next_step(box, role, task) if step is None else step
    prompt = brief(box, role, task, text, previous=previous, files=files, step=chosen)
    session = f"{role}-{task}-{chosen}"
    argv = [
        *container.docker_prefix(),
        "exec",
        "-u",
        str(os.getuid()),
        "-w",
        CONTAINER_WORKDIR,
        compose_names(box),
        HERMES,
        "--profile",
        role,
        "chat",
        "-Q",
        "--format",
        "stream-json",
        "-c",
        session,
        "--create-if-missing",
        "-q",
        prompt,
    ]
    try:
        done = subprocess.run(argv, capture_output=True, text=True, check=False, timeout=timeout)
    except subprocess.TimeoutExpired as error:
        raise boxes.HarnessError(
            f"the {role} did not answer in {timeout:.0f} seconds: the step is still running in the "
            "box, and its session will show what it did"
        ) from error
    except (OSError, subprocess.SubprocessError) as error:
        raise boxes.HarnessError(f"cannot reach the box's agent: {error}") from error
    answer = _result_text(done.stdout)
    if answer is None:
        detail = (done.stderr or "").strip().splitlines()[-1:] or ["no message"]
        raise boxes.HarnessError(f"the {role} answered nothing: {detail[0][:300]}")
    report = Report(
        role=role,
        task=task,
        step=chosen,
        session=session,
        report=parse_report(answer),
        answer=answer,
        tokens=_result_tokens(done.stdout),
        seconds=_result_seconds(done.stdout),
        brief_chars=len(prompt),
        notes=notes(box, role, task),
        saved=reports(box, role, task) / f"{chosen}.json",
    )
    return _save(report)


def _result_text(stdout: str) -> str | None:
    """The last ``result`` event of a stream-json turn, or ``None`` when there was none."""
    found: str | None = None
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict) or event.get("type") != "result":
            continue
        text = event.get("text")
        found = text.strip() if isinstance(text, str) else ""
    return found


def _result_tokens(stdout: str) -> dict[str, int]:
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and event.get("type") == "result":
            counted = event.get("tokens")
            if isinstance(counted, dict):
                return {str(key): int(value) for key, value in counted.items() if isinstance(value, int)}
    return {}


def _result_seconds(stdout: str) -> float:
    for line in reversed(stdout.splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and event.get("type") == "result":
            milliseconds = event.get("duration_ms")
            return float(milliseconds) / 1000.0 if isinstance(milliseconds, (int, float)) else 0.0
    return 0.0


def _save(report: Report) -> Report:
    """Keep the whole answer beside the task, so the orchestrator can read only the report."""
    report.saved.parent.mkdir(parents=True, exist_ok=True)
    report.saved.write_text(json.dumps(report.json(), indent=2, ensure_ascii=False), encoding="utf-8")
    return report
