"""The container executor: the box's own agent produces the diff, the host still gates it.

Docker is faked (see conftest): these tests are about the protocol around the agent — what it
is asked, what its bill is read as, and what happens when the box has no container or the
agent fails. The live path is covered by the box's own record, not here.
"""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from harness import box as boxes
from harness import container
from harness.executors import container as executor

IMAGE = "nousresearch/hermes-agent@sha256:" + "3e9f" * 16
DIFF = "--- a/docs/x.md\n+++ b/docs/x.md\n@@ -1 +1 @@\n-a\n+b\n"


def make_box(tmp_path: Path) -> boxes.Box:
    project = tmp_path / "probe"
    (project / ".trajan").mkdir(parents=True)
    (project / ".trajan" / "policy.toml").write_text('name = "probe"\n', encoding="utf-8")
    (project / "docs").mkdir()
    (project / "docs" / "x.md").write_text("a\n", encoding="utf-8")
    git(project, "init", "-q")
    git(project, "add", "-A")
    git(project, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base")
    box = boxes.new_box(tmp_path / "castra", project)
    box.compose.write_text(container.render_compose(box, IMAGE), encoding="utf-8")
    return box


def git(project: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(project), *args], check=True, capture_output=True)


def copy_of(box: boxes.Box) -> Path:
    """Where the adapter puts the call's working copy: the task id and the record's name."""
    return box.root / "cella" / "work" / "t-1-proposal-1"


def agent_that_edits(box: boxes.Box, body: str = "b\n") -> tuple[object, list[list[str]]]:
    """An agent that rewrites a file in its copy and answers with a summary, not a diff."""
    calls: list[list[str]] = []

    def fake(command: list[str], seconds: float) -> tuple[int, str, str]:
        calls.append(command)
        (copy_of(box) / "docs" / "x.md").write_text(body, encoding="utf-8")
        return 0, "переписал docs/x.md", ""

    return fake, calls


def request_for(box: boxes.Box) -> dict[str, object]:
    return {
        "task": {
            "id": "t-1",
            "goal": "add a line",
            "kind": "docs",
            "paths": ["docs/**"],
            "expected": "the line exists",
            "forbidden": ["delete"],
        },
        "box": {"name": box.name, "root": str(box.root)},
        "project": {"path": str(box.project)},
        "limits": {"max_seconds": 5, "max_cents": 2},
        "record": {"directory": str(box.root / "tabularium" / "t-1" / "proposal-1")},
        "model": "deepseek-flash",
    }


def run(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], payload: dict[str, object]
) -> tuple[int, dict[str, object]]:
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    code = executor.main()
    return code, json.loads(capsys.readouterr().out)


TASK_FACTS: dict[str, object] = {
    "goal": "add a line",
    "kind": "docs",
    "paths": ["docs/**"],
    "expected": "the line exists",
    "forbidden": ["delete"],
}


def test_the_prompt_names_the_copy_and_does_not_ask_for_a_diff() -> None:
    work = "/opt/data/work/t-1-proposal-1"
    prompt = executor._prompt(TASK_FACTS, work=work)
    assert "add a line" in prompt and "docs/**" in prompt
    assert "только на чтение" in prompt and work in prompt
    assert "git diff" in prompt and "сводка" in prompt
    assert "git apply" not in prompt
    assert "Запрещено: delete" in prompt
    assert "называет упавшие" in prompt, "the copy prompt says the box's checks come back"
    assert "не запускай" in prompt


def test_without_a_copy_the_old_diff_protocol_still_stands() -> None:
    """The architect answers with a diff in its reply and edits no copy."""
    prompt = executor._prompt(TASK_FACTS)
    assert "git apply" in prompt and "ERROR:" in prompt
    assert "пути в дифе всё равно от корня проекта" in prompt


def test_the_packs_line_reaches_the_container_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The pack is not only counted in the record: its line is in the prompt the agent gets."""
    box = make_box(tmp_path)
    record = (
        "history: 1 recorded change on these paths; the latest is t-0 (pass) "
        '"прошлая задача про core".'
    )
    payload = request_for(box)
    payload["context"] = {
        "schema_version": 1,
        "records_digest": "sha256:" + "a" * 64,
        "selected": ["t-0"],
        "omitted": {},
        "lines": ["CONTEXT (assembled by code from the box's records, not by a search):", record],
    }
    fake, calls = agent_that_edits(box)
    monkeypatch.setattr(executor, "_run_agent", fake)
    code, _answer = run(monkeypatch, capsys, payload)
    assert code == 0
    asked = " ".join(str(item) for item in calls[0])
    assert record in asked
    assert asked.count("history:") == 1


def test_a_request_without_a_pack_has_no_context_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    box = make_box(tmp_path)
    fake, calls = agent_that_edits(box)
    monkeypatch.setattr(executor, "_run_agent", fake)
    code, _ = run(monkeypatch, capsys, request_for(box))
    assert code == 0
    asked = " ".join(str(item) for item in calls[0])
    assert "CONTEXT (assembled by code" not in asked


def test_the_card_is_read_from_the_box_and_hashed(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    card = box.root / "persona" / "environment.md"
    card.write_text("# Среда\n- проект probe\n", encoding="utf-8")
    read = executor._card(box.root)
    assert read is not None
    text, digest = read
    assert text.startswith("# Среда") and "probe" in text
    assert digest == hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_two_tasks_share_the_card_and_the_rules_before_the_task() -> None:
    card = "# Среда\n- проект probe\n- проверка: pytest\n"
    first = executor._prompt(
        {"goal": "первая", "kind": "docs", "paths": ["docs/**"], "expected": "раз"},
        card=card,
    )
    second = executor._prompt(
        {"goal": "вторая", "kind": "bugfix", "paths": ["src/**"], "expected": "два"},
        card=card,
    )
    head = first.split("Задача:", 1)[0]
    assert head == second.split("Задача:", 1)[0]
    assert card.strip() in head
    assert "первая" not in head and "вторая" not in head


def test_the_agent_bill_is_read_in_cents(tmp_path: Path) -> None:
    bill = tmp_path / "usage.json"
    bill.write_text(
        json.dumps(
            {"input_tokens": 1000, "output_tokens": 40, "estimated_cost_usd": 0.0123}
        ),
        encoding="utf-8",
    )
    assert executor._usage(bill) == {
        "prompt_tokens": 1000,
        "completion_tokens": 40,
        "cost_cents": 1.23,
    }
    assert executor._usage(tmp_path / "absent.json") is None


def test_a_box_without_a_compose_file_is_refused_before_docker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    box = make_box(tmp_path)
    box.compose.unlink()
    payload = request_for(box)
    code, answer = run(monkeypatch, capsys, payload)
    assert code == 1
    assert "no compose file" in str(answer["error"])


def test_the_change_is_read_from_the_copy_and_not_from_the_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    box = make_box(tmp_path)
    fake, _calls = agent_that_edits(box)
    monkeypatch.setattr(executor, "_run_agent", fake)
    code, answer = run(monkeypatch, capsys, request_for(box))
    assert code == 0
    patch = str(answer["patch"])
    assert "--- a/docs/x.md" in patch and "+b" in patch and "-a" in patch
    assert "переписал docs/x.md" not in patch
    assert answer["model"] == "deepseek-flash"
    assert "hermes in the box's container" in str(answer["notes"])
    assert "git diff HEAD" in str(answer["notes"])


def test_the_copy_starts_from_the_tree_the_box_has_not_from_the_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A steps run leaves its answers in the project uncommitted; the next call must see them.

    A clone carries the commits, not the working tree. If the copy stood only on HEAD, the
    second step would write against the file from before the first step, and the gate would
    refuse a change that is right in principle: `patch does not apply`.
    """
    box = make_box(tmp_path)
    (box.project / "docs" / "x.md").write_text("b\n", encoding="utf-8")
    (box.project / "docs" / "new.md").write_text("fresh\n", encoding="utf-8")
    fake, _calls = agent_that_edits(box, "c\n")
    monkeypatch.setattr(executor, "_run_agent", fake)
    code, answer = run(monkeypatch, capsys, request_for(box))
    assert code == 0
    patch = str(answer["patch"])
    assert "-b" in patch and "+c" in patch, "the copy had the step, so the diff is only this call's"
    assert "-a" not in patch, "the previous step is in the copy's base, not in this change"
    assert "new.md" not in patch, "a new file from the previous step is not re-sent"
    assert "tree as it is now" in str(answer["notes"])


def test_a_new_file_in_the_copy_is_part_of_the_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    box = make_box(tmp_path)

    def fake(command: list[str], seconds: float) -> tuple[int, str, str]:
        (copy_of(box) / "docs" / "new.md").write_text("fresh\n", encoding="utf-8")
        return 0, "добавил тест", ""

    monkeypatch.setattr(executor, "_run_agent", fake)
    code, answer = run(monkeypatch, capsys, request_for(box))
    assert code == 0
    patch = str(answer["patch"])
    assert "new file mode" in patch and "+++ b/docs/new.md" in patch


def test_a_copy_that_was_not_edited_is_not_a_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    box = make_box(tmp_path)

    def fake(command: list[str], seconds: float) -> tuple[int, str, str]:
        return 0, "ничего не менял", ""

    monkeypatch.setattr(executor, "_run_agent", fake)
    code, answer = run(monkeypatch, capsys, request_for(box))
    assert code == 1
    assert "changed nothing" in str(answer["error"])


def test_the_copy_is_removed_after_the_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    box = make_box(tmp_path)
    fake, _calls = agent_that_edits(box)
    monkeypatch.setattr(executor, "_run_agent", fake)
    code, _answer = run(monkeypatch, capsys, request_for(box))
    assert code == 0
    assert not copy_of(box).exists()
    assert (box.project / "docs" / "x.md").read_text(encoding="utf-8") == "a\n"


def test_a_failing_agent_is_reported_not_swallowed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    box = make_box(tmp_path)
    monkeypatch.setenv("FAKE_DOCKER_FAIL", "1")
    code, answer = run(monkeypatch, capsys, request_for(box))
    assert code == 1
    assert "agent in the container failed" in str(answer["error"])


def test_the_providers_error_is_named_over_a_startup_warning(tmp_path: Path) -> None:
    """The agent's stderr held only a pnpm warning; the 402 was in its request dump."""
    import time

    started = time.time() - 1
    sessions = tmp_path / "cella" / "sessions"
    sessions.mkdir(parents=True)
    error = {
        "type": "insufficient_balance_error",
        "status_code": 402,
        "code": "insufficient_balance_error",
        "body": {"message": "Insufficient Balance", "code": "insufficient_balance_error"},
    }
    dump = {"reason": "non_retryable_client_error", "request": {"headers": {}}, "error": error}
    (sessions / "request_dump_local-x_1.json").write_text(json.dumps(dump), encoding="utf-8")
    warning = "install out of sync (pnpm: not installed or outdated)"
    said = executor.failure(tmp_path, started, "", warning)
    assert said.startswith("the provider answered 402: insufficient_balance_error")
    assert "Insufficient Balance" in said
    assert warning in said
    assert executor.failure(tmp_path, time.time() + 60, "", warning) == warning


def _session_store(box: boxes.Box, *, tokens: int, cents: float, started: float) -> Path:
    """A box whose agent left a bill in its own session store, as a killed turn does."""
    import sqlite3

    (box.root / "cella").mkdir(parents=True, exist_ok=True)
    path = box.root / "cella" / "state.db"
    db = sqlite3.connect(path)
    db.execute(
        "create table session_model_usage (session_id text, model text, billing_provider text, "
        "billing_base_url text, billing_mode text, task text, api_call_count integer, "
        "input_tokens integer, output_tokens integer, cache_read_tokens integer, "
        "cache_write_tokens integer, reasoning_tokens integer, estimated_cost_usd real, "
        "actual_cost_usd real, cost_status text, cost_source text, first_seen real, "
        "last_seen real)"
    )
    db.execute(
        "insert into session_model_usage (session_id, model, api_call_count, input_tokens, "
        "output_tokens, cache_read_tokens, estimated_cost_usd, first_seen, last_seen) "
        "values ('local-x', 'deepseek-flash', 3, ?, 40, 4000, ?, ?, ?)",
        (tokens, cents / 100, started, started),
    )
    db.commit()
    db.close()
    return path


def test_a_failed_call_names_what_it_spent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import time

    box = make_box(tmp_path)
    _session_store(box, tokens=900, cents=0.05, started=time.time())
    monkeypatch.setenv("FAKE_DOCKER_FAIL", "1")
    code, answer = run(monkeypatch, capsys, request_for(box))
    assert code == 1
    assert answer["billing_status"] == "billed"
    assert answer["usage"] == {
        "prompt_tokens": 900,
        "completion_tokens": 40,
        "cost_cents": 0.05,
    }


def test_a_failed_call_without_a_bill_is_still_unknown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    box = make_box(tmp_path)
    monkeypatch.setenv("FAKE_DOCKER_FAIL", "1")
    code, answer = run(monkeypatch, capsys, request_for(box))
    assert code == 1
    assert answer["billing_status"] == "unknown"
    assert "usage" not in answer


def test_the_agents_own_usage_file_wins_over_the_session_store(tmp_path: Path) -> None:
    import time

    box = make_box(tmp_path)
    _session_store(box, tokens=900, cents=0.05, started=time.time())
    usage = box.root / "cella" / ".cache" / "executor-usage.json"
    usage.parent.mkdir(parents=True, exist_ok=True)
    usage.write_text(
        json.dumps({"input_tokens": 10, "output_tokens": 2, "estimated_cost_usd": 0.001}),
        encoding="utf-8",
    )
    bill, billing = executor._bill(usage, box.root, time.time())
    assert billing == "billed"
    assert bill == {"prompt_tokens": 10, "completion_tokens": 2, "cost_cents": 0.1}
