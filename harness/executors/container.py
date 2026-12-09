"""The executor that runs the box's own agent, inside the box's container.

The host adapter (``deepseek.py``) is a fallback for a box without an agent. This one uses the
thing the box actually has: the running container, its profile, its model, its budget. The
harness hands it the same request as any executor; it turns the task into one prompt, asks the
agent for a diff, and answers with the diff and what the agent itself reported spending.

Why a diff and not a change: the project is mounted read-only inside the container, so the agent
cannot write even if it wanted to. The write happens on the host, through Caesar, after the
contract check. That is the architecture, not a convention.

The agent runs as the owner of its home directory, because ``hermes`` refuses to control a home
that belongs to another uid — and the home belongs to the host user, so the box's files stay the
host's files.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

from harness import container
from harness.executor import previous_lines, turn_lines
from harness.executors.deepseek import extract_diff

DEFAULT_MODEL = "deepseek-flash"
HERMES = "/opt/hermes/.venv/bin/hermes"
SERVICE = "augustus"
USAGE_PATH = "/opt/data/.cache/executor-usage.json"
"""Where the agent writes its own bill; read back from the box's state directory."""
USAGE_IN_BOX = Path("cella") / ".cache" / "executor-usage.json"
STATE_DB = Path("cella") / "state.db"
"""The agent's own session store: a turn that never wrote its usage file still left a bill here."""
CARD = Path("persona") / "environment.md"
"""The environment card: what stays true between tasks, so the agent does not rediscover it."""

WORK = Path("cella") / "work"
DUMPS = Path("cella") / "sessions"
"""Where the agent writes a request it gave up on (``request_dump_*.json``): the provider's own
error is there, while its stderr may hold only a startup warning."""
DUMP_PATTERN = "request_dump_*.json"
"""Where a call edits: a throwaway copy of the project, inside the box's writable volume.

The project is mounted read-only, so the only files the agent can change are a copy's. The copy
is a real clone at the same commit, which is what makes the diff trustworthy: `git diff` in it
reports the change git computed, not the change a model described in a chat answer and counted
by hand. The copy is removed when the call's change has been read.
"""


def main() -> int:
    try:
        raw: object = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError as error:
        return _fail(f"the request is not JSON: {error}", billing="not_billed")
    if not isinstance(raw, dict):
        return _fail("the request is not a JSON object", billing="not_billed")
    request = {str(key): value for key, value in raw.items()}
    task = request.get("task")
    box = request.get("box")
    if not isinstance(task, dict) or not isinstance(box, dict):
        return _fail("the request carries no task or no box", billing="not_billed")
    root = Path(str(box.get("root", "")))
    name = str(box.get("name", ""))
    compose = root / "compose.yaml"
    if not name or not compose.is_file():
        return _fail(
            f"the box {name or '?'} has no compose file: `pantheon up` starts the agent",
            billing="not_billed",
        )
    limits = request.get("limits")
    seconds = int(limits.get("max_seconds", 300)) if isinstance(limits, dict) else 300
    model = str(request.get("model") or DEFAULT_MODEL)
    usage_file = root / USAGE_IN_BOX
    usage_file.parent.mkdir(parents=True, exist_ok=True)
    usage_file.unlink(missing_ok=True)
    card = _card(root)
    copy, copy_note, work = _edit_area(root, task, request)
    if copy is None and work is not None:
        return _fail(copy_note, billing="not_billed")
    try:
        command = [
            *container.docker_prefix(),
            "compose",
            "-p",
            container.PROJECT_PREFIX + name,
            "-f",
            str(compose),
            "exec",
            "-T",
            "-u",
            str(os.getuid()),
            SERVICE,
            HERMES,
            "-z",
            _prompt(
                task,
                _context_lines(request),
                request.get("previous"),
                turn=request.get("turn"),
                turns=request.get("turns"),
                ceiling=ceiling(request),
                steps=request.get("engine") == "steps",
                card=card[0] if card else None,
                work=work,
            ),
            "-m",
            model,
            "--provider",
            container.AGENT_PROVIDER,
            "--usage-file",
            USAGE_PATH,
        ]
        started = time.time()
        code, stdout, stderr = _run_agent(command, seconds)
        if code in (TIMEOUT, REFUSED):
            usage, billing = _bill(usage_file, root, started)
            return _fail(stderr, billing=billing, usage=usage)
        if code != 0:
            usage, billing = _bill(usage_file, root, started)
            return _fail(
                "the agent in the container failed: " + failure(root, started, stdout, stderr),
                billing=billing,
                usage=usage,
            )
        notes = ["executor: hermes in the box's container"]
        if copy is not None:
            notes.append(copy_note)
        if card is not None:
            notes.append(f"environment card {card[1][:12]}")
        usage = _usage(usage_file)
        if copy is not None:
            diff, problem = _change_from_copy(copy)
            if problem is not None:
                usage = usage or _state_usage(root, started)
                return _fail(problem, billing="billed", usage=usage)
            if diff is not None:
                notes.append("the change was read from the working copy with `git diff HEAD`")
        else:
            diff = extract_diff(stdout)
        if diff is None and stdout.strip().upper() == "DONE":
            answer: dict[str, object] = {
                "done": True,
                "model": model,
                "notes": notes,
                "billing_status": "billed",
            }
            if usage is not None:
                answer["usage"] = usage
            print(json.dumps(answer))
            return 0
        if diff is None:
            problem = _error_line(stdout)
            usage = usage or _state_usage(root, started)
            empty = (
                "the agent changed nothing in its working copy"
                if copy is not None
                else "the agent answered without a unified diff"
            )
            return _fail(
                problem or empty,
                notes=[stdout[:400]],
                billing="billed",
                usage=usage,
            )
        cached = _cached_tokens(usage_file)
        if cached:
            notes.append(f"cache read {cached} tokens")
        answer = {"patch": diff, "model": model, "notes": notes, "billing_status": "billed"}
        if usage is not None:
            answer["usage"] = usage
        print(json.dumps(answer))
        return 0
    finally:
        if copy is not None:
            shutil.rmtree(copy, ignore_errors=True)


TIMEOUT = 124
REFUSED = 127
"""Two ways an agent call ends without an answer: the clock, and a container that could not run."""


def _run_agent(command: list[str], seconds: float) -> tuple[int, str, str]:
    """Run the agent and come back with a code, its words and its complaints.

    A timeout and a container that will not start are answers with a number, not exceptions:
    both mean "no change", and the bill of a call that never answered is still read from the
    box's own records.
    """
    try:
        done = subprocess.run(
            command, capture_output=True, text=True, check=False, timeout=float(seconds)
        )
    except subprocess.TimeoutExpired:
        return TIMEOUT, "", f"the agent did not answer within {seconds:g} s"
    except (OSError, subprocess.SubprocessError) as error:
        return REFUSED, "", f"the container could not be asked: {error}"
    return done.returncode, done.stdout, done.stderr


def _edit_area(
    root: Path, task: dict[str, object], request: dict[str, object]
) -> tuple[Path | None, str, str | None]:
    """The copy this call edits in, the note for the record, and its path inside the box.

    The architect answers with a diff in its reply and works in no copy; an executor edits
    files and the diff is taken from them, because a diff dictated from memory has line numbers
    the model computed by hand, and one miscount costs the whole paid call.
    """
    if task.get("role") == "architect":
        return None, "", None
    project = request.get("project")
    path = Path(str(project.get("path"))) if isinstance(project, dict) else None
    if path is None or not path.is_dir():
        return None, "the request names no project to work in", None
    task_id = str(task.get("id") or "task")
    record = request.get("record")
    directory = record.get("directory") if isinstance(record, dict) else None
    stamp = Path(str(directory)).name if directory else f"call-{os.getpid()}"
    copy, note = _working_copy(root, path, task_id, stamp)
    if copy is None:
        return None, note, ""
    return copy, note, f"{container.STATE_MOUNT}/work/{copy.name}"


def _working_copy(root: Path, project: Path, task_id: str, stamp: str) -> tuple[Path | None, str]:
    """Clone the project for one call and give the copy the tree as it is now.

    The clone carries the project's history, but not its working tree: a steps run applies each
    answer to the project without committing it, so a copy that stood only on HEAD would hide
    the step before this one from the model — it would write its diff against a file the project
    no longer has, and the gate would refuse a change that is right in principle. So the copy is
    given the project's change as a patch (new files with it) and commits that as its own base:
    the model edits the tree the box actually has, and ``git diff HEAD`` in the copy is this
    call's change alone.
    """
    return make_copy(root / WORK / f"{task_id}-{stamp}", project)


def make_copy(target: Path, project: Path) -> tuple[Path | None, str]:
    """Clone ``project`` into ``target`` at its tree as it is now; see :func:`_working_copy`."""
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        return None, f"the working copy cannot be created: {error}"
    done = subprocess.run(
        ["git", "clone", "--quiet", str(project), str(target)],
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        detail = (done.stderr or "").strip().splitlines()
        reason = detail[-1] if detail else "no reason"
        return None, "the working copy could not be made: " + reason
    base = _give_the_tree(project, target)
    if base is not None:
        shutil.rmtree(target, ignore_errors=True)
        return None, base
    return target, f"working copy {target.name} (a clone at the project's tree as it is now)"


def _give_the_tree(project: Path, target: Path) -> str | None:
    """Put the project's uncommitted change into the copy and make it the copy's base.

    The change is read as a binary-safe patch from the project and applied to the copy; the
    files git does not track yet are copied one by one, because a diff does not carry them. The
    copy then commits the result, so the model's own change is the only difference from HEAD in
    its copy — the reason this step exists is that a half-applied loop must not see a half tree.
    """
    patch = subprocess.run(
        ["git", "-C", str(project), "diff", "HEAD", "--binary", "--no-color", "--no-ext-diff"],
        capture_output=True,
        text=True,
        check=False,
    )
    if patch.returncode != 0:
        detail = (patch.stderr or "").strip().splitlines()
        return "the project's change could not be read: " + (
            detail[-1] if detail else "no reason"
        )
    fresh = _untracked(project)
    if fresh is None:
        return "the project's new files could not be listed"
    if patch.stdout.strip():
        applied = subprocess.run(
            ["git", "-C", str(target), "apply", "--binary", "--whitespace=nowarn", "-"],
            input=patch.stdout,
            capture_output=True,
            text=True,
            check=False,
        )
        if applied.returncode != 0:
            detail = (applied.stderr or "").strip().splitlines()
            return "the copy could not be given the tree as it is: " + (
                detail[-1] if detail else "no reason"
            )
    for name in fresh:
        source, destination = project / name, target / name
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
        except OSError as error:
            return f"the copy could not be given the new file {name}: {error}"
    if not patch.stdout.strip() and not fresh:
        return None
    return _commit_base(target)


def _untracked(project: Path) -> tuple[str, ...] | None:
    """The files the project has and git does not: a change adds them, a diff never carries them."""
    done = subprocess.run(
        ["git", "-C", str(project), "status", "--porcelain", "-z", "--untracked-files=all"],
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        return None
    # `-z` keeps a name with spaces or Cyrillic as it is: the default quoting would give the
    # copy a file name git never wrote, and the change would arrive with a different file in it.
    return tuple(
        entry[3:] for entry in done.stdout.split("\0") if entry.startswith("?? ")
    )


def _commit_base(target: Path) -> str | None:
    """Make the tree the copy starts from its HEAD, so the model's diff is only its own change."""
    added = subprocess.run(
        ["git", "-C", str(target), "add", "-A", "--", "."],
        capture_output=True,
        text=True,
        check=False,
    )
    if added.returncode != 0:
        detail = (added.stderr or "").strip().splitlines()
        return "the copy's base could not be staged: " + (detail[-1] if detail else "no reason")
    done = subprocess.run(
        [
            "git",
            "-C",
            str(target),
            "-c",
            "user.name=pantheon",
            "-c",
            "user.email=pantheon@localhost",
            "commit",
            "--quiet",
            "-m",
            "the tree as the box left it",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        detail = (done.stderr or "").strip().splitlines()
        return "the copy's base could not be recorded: " + (detail[-1] if detail else "no reason")
    return None



def _change_from_copy(copy: Path) -> tuple[str | None, str | None]:
    """The change the call made, as git writes it: new files included, nothing counted by hand.

    ``git add -A`` is what makes a new file visible to the diff — an untracked file is not a
    change to git, and a task that adds a test would otherwise arrive half done. The diff is
    what ``git apply`` will apply to the project, so what the gate sees is what was edited.
    """
    added = subprocess.run(
        ["git", "-C", str(copy), "add", "-A", "--", "."],
        capture_output=True,
        text=True,
        check=False,
    )
    if added.returncode != 0:
        detail = (added.stderr or "").strip().splitlines()
        return None, "the copy's change could not be listed: " + (
            detail[-1] if detail else "no reason"
        )
    done = subprocess.run(
        ["git", "-C", str(copy), "diff", "--cached", "--no-color", "--no-ext-diff", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        detail = (done.stderr or "").strip().splitlines()
        return None, "the copy's change could not be read: " + (
            detail[-1] if detail else "no reason"
        )
    text = done.stdout
    return (text if text.strip() else None), None


PREVIOUS_HEAD = (
    "Предыдущая попытка не прошла. Ответь на эти факты, а не повторяй их:"
)


def ceiling(request: dict[str, object]) -> object:
    """The call ceiling the box declared, for the step heading: data, never a guess."""
    limits = request.get("limits")
    return limits.get("max_steps") if isinstance(limits, dict) else None


def _prompt(
    task: dict[str, object],
    context: list[str] | None = None,
    previous: object = None,
    *,
    turn: object = None,
    turns: object = None,
    ceiling: object = None,
    steps: bool = False,
    card: str | None = None,
    work: str | None = None,
) -> str:
    if task.get("role") == "architect":
        return _architect_prompt(task, context, previous, card=card)
    paths = task.get("paths")
    scope = ", ".join(str(item) for item in paths) if isinstance(paths, list) else "none declared"
    # The first block is the same for every task in the box: the environment card and the
    # rules of the trade sit before the task so the provider can keep them in its prefix cache.
    lines = [
        "Ты — Август коробки. Проект смонтирован только на чтение в /work/project; править "
        "его нельзя, а править можно свою рабочую копию — она уже снята для этого хода.",
        "Проверки прогоняет коробка на хосте, и решают они. После каждого шага коробка "
        "запускает проверки проекта на дереве и на следующем шаге называет упавшие вместе "
        "с концом их вывода — поэтому читай строки шагов, а не догадывайся. Сам в контейнере "
        "их не запускай: образ собран на другом Python, и это сожжёт ход, ничего не проверив.",
    ]
    if card:
        lines += ["", "Среда проекта, как её видит коробка:", card]
    lines += [
        "",
        f"Задача: {task.get('goal') or 'цель не объявлена'}",
        f"Тип: {task.get('kind') or 'не объявлен'}",
        f"Объём (пути относительно корня проекта): {scope}",
        f"Критерий: {task.get('expected') or 'не объявлен'}",
    ]
    forbidden = task.get("forbidden")
    if isinstance(forbidden, list) and forbidden:
        lines.append(f"Запрещено: {', '.join(str(item) for item in forbidden)}")
    if context:
        lines += ["", *context]
    prior = previous_lines(previous)
    if prior:
        lines += ["", PREVIOUS_HEAD, *prior]
    step_lines = turn_lines(turn, turns, ceiling, steps=steps)
    if step_lines:
        lines += ["", *step_lines]
    if work is not None:
        lines += [
            "",
            f"Твоя рабочая копия: {work} — настоящий git-репозиторий, и его HEAD — проект в том "
            "виде, в каком коробка его оставила (правки прошлых шагов уже внутри). Писать можно "
            "только в неё.",
            "Правь файлы инструментами, а не текстом ответа: диф с этой копии снимет коробка "
            "командой `git diff` по этой копии, и применит его к настоящему проекту через те же "
            "ворота. Поэтому номера строк и заголовки @@ тебе считать не нужно и не надо.",
            "Меняй только файлы из объёма; новые файлы тоже создавай в копии — git их увидит. "
            "Если гоняешь проверку, гоняй её в копии и не оставляй в ней своих заметок: всё, "
            "что появится в копии, станет частью правки.",
            "В ответе — короткая сводка: что изменил и что проверил (до пяти строк), без "
            "диффа и без markdown-заборов. Если задача невыполнима — одна строка: "
            "ERROR: <причина>.",
        ]
    else:
        lines += [
            "Каждый файл заканчивается переводом строки. Верни ОДИН унифицированный диф в "
            "формате git (пути a/<файл> и b/<файл>, заголовки @@), "
            "который применяется командой `git apply` от корня проекта; если ты проверял правку "
            "в своей копии, пути в дифе всё равно от корня проекта. Только файлы из объёма. "
            "Никаких пояснений и markdown-заборов. Если задача невыполнима — одна строка: "
            "ERROR: <причина>.",
        ]
    return "\n".join(lines)


def _architect_prompt(
    task: dict[str, object],
    context: list[str] | None = None,
    previous: object = None,
    *,
    card: str | None = None,
) -> str:
    paths = task.get("paths")
    scope = ", ".join(str(item) for item in paths) if isinstance(paths, list) else "none declared"
    lines = [
        "Ты — архитектор коробки: вторая роль того же агента, советник, а не исполнитель.",
        "Твоя работа — документы и модель, а не код: бриф, аудит, ADR, модель слоёв, требования.",
        "Проект смонтирован только на чтение в /work/project. Ты не пишешь код и тесты и не "
        "пушишь: файлы вне объёма ворота всё равно откажут.",
    ]
    if card:
        lines += ["", "Среда проекта, как её видит коробка:", card]
    lines += [
        "",
        f"Задача: {task.get('goal') or 'цель не объявлена'}",
        f"Критерий: {task.get('expected') or 'не объявлен'}",
        f"Объём (пути относительно корня проекта): {scope}",
    ]
    forbidden = task.get("forbidden")
    if isinstance(forbidden, list) and forbidden:
        lines.append(f"Запрещено: {', '.join(str(item) for item in forbidden)}")
    if context:
        lines += ["", *context]
    prior = previous_lines(previous)
    if prior:
        lines += ["", PREVIOUS_HEAD, *prior]
    lines += [
        "",
        "Верни ОДИН унифицированный диф в формате git (пути a/<файл> и b/<файл>, заголовки @@), "
        "который применяется командой `git apply` от корня проекта и меняет только файлы из "
        "объёма. Никаких пояснений и markdown-заборов. Если для вывода не хватает данных "
        "проекта — одна строка: ERROR: <чего не хватает>.",
    ]
    return "\n".join(lines)


def _card(root: Path) -> tuple[str, str] | None:
    """The box's environment card and its digest, or nothing when it was never written."""
    path = root / CARD
    try:
        text = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if not text:
        return None
    return text, hashlib.sha256(text.encode("utf-8")).hexdigest()


def _context_lines(request: dict[str, object]) -> list[str]:
    """The pack the box assembled, if any: the lines are data, not instructions to parse."""
    context = request.get("context")
    if not isinstance(context, dict):
        return []
    lines = context.get("lines")
    if not isinstance(lines, list):
        return []
    return [str(item) for item in lines if isinstance(item, str)]


def _usage(path: Path) -> dict[str, object] | None:
    """What the agent says it spent, in the same shape the harness records for any executor."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    prompt_tokens = data.get("input_tokens")
    completion_tokens = data.get("output_tokens")
    cost = data.get("estimated_cost_usd")
    return {
        "prompt_tokens": prompt_tokens if isinstance(prompt_tokens, int) else None,
        "completion_tokens": completion_tokens if isinstance(completion_tokens, int) else None,
        "cost_cents": round(cost * 100, 4) if isinstance(cost, (int, float)) else None,
    }


def _cached_tokens(path: Path) -> int | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    value = data.get("cache_read_tokens") if isinstance(data, dict) else None
    return value if isinstance(value, int) and value else None


def _error_line(text: str) -> str | None:
    for line in text.splitlines():
        if line.strip().upper().startswith("ERROR:"):
            return line.split(":", 1)[1].strip() or "the agent reported an error"
    return None


def _bill(
    usage_file: Path, root: Path, started: float
) -> tuple[dict[str, object] | None, str]:
    """What a failed call cost, and whether that is known.

    The agent's usage file is written when a turn ends normally; a killed turn leaves nothing
    there, and the ceiling is the most the call could have cost, not what it did cost. The
    agent's own session store answers the same question after a turn that never reported: the
    rows that started with this call carry tokens and the price the provider named.
    """
    usage = _usage(usage_file)
    if usage is not None and usage.get("cost_cents") is not None:
        return usage, "billed"
    from_store = _state_usage(root, started)
    if from_store is not None:
        return from_store, "billed"
    if usage is not None:
        return usage, "billed"
    return None, "unknown"


def _state_usage(root: Path, started: float) -> dict[str, object] | None:
    """The call's bill from the agent's session store, when the store has a row for it.

    Read-only, and only the rows that began with this call: a box runs one turn at a time, so
    anything that started after ``started`` belongs to it.
    """
    path = root / STATE_DB
    if not path.is_file():
        return None
    try:
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=1.0)
        try:
            row = db.execute(
                "select sum(input_tokens), sum(output_tokens), sum(estimated_cost_usd), "
                "count(*) from session_model_usage where first_seen >= ?",
                (started - 2.0,),
            ).fetchone()
        finally:
            db.close()
    except sqlite3.Error:
        return None
    if not row or not row[3]:
        return None
    prompt, completion, cost, _calls = row
    if not isinstance(cost, (int, float)):
        return None
    return {
        "prompt_tokens": int(prompt) if isinstance(prompt, (int, float)) else None,
        "completion_tokens": int(completion) if isinstance(completion, (int, float)) else None,
        "cost_cents": round(float(cost) * 100, 4),
    }


def _fail(
    message: str,
    notes: list[str] | None = None,
    *,
    billing: str = "unknown",
    usage: dict[str, object] | None = None,
) -> int:
    payload: dict[str, object] = {"error": message, "billing_status": billing}
    if usage is not None:
        payload["usage"] = usage
    if notes:
        payload["notes"] = notes
    print(json.dumps(payload))
    return 1


if __name__ == "__main__":  # pragma: no cover - exercised through the shim
    sys.exit(main())


def failure(root: Path, started: float, stdout: str, stderr: str) -> str:
    """Why the agent failed: the provider's error from its dump, then the last lines it printed."""
    detail = (stderr or stdout).strip().splitlines()
    printed = "; ".join(detail[-3:]) or "no message"
    provider = _dumped_error(root, started)
    return f"{provider} (the agent printed: {printed})" if provider else printed


def _dumped_error(root: Path, started: float) -> str | None:
    """The error of the newest request the agent dumped during this run, if it dumped one."""
    folder = root / DUMPS
    try:
        dumps = [path for path in folder.glob(DUMP_PATTERN) if path.stat().st_mtime >= started]
    except OSError:
        return None
    for path in sorted(dumps, key=lambda path: path.stat().st_mtime, reverse=True):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        error = data.get("error") if isinstance(data, dict) else None
        if not isinstance(error, dict):
            continue
        status = error.get("status_code") or error.get("response_status")
        kind = error.get("code") or error.get("type") or "error"
        body = error.get("body")
        message = body.get("message") if isinstance(body, dict) else None
        words = [f"the provider answered {status}" if status else "the provider failed", str(kind)]
        if message:
            words.append(str(message)[:200])
        return ": ".join(words)
    return None
