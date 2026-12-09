"""The guests' meter (ADR-102): numbers out of a transcript, never words, and spend reads them."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from harness import spend, usage


def answer(ident: str, at: str, output: int, *, text: str = "secret words") -> dict[str, object]:
    return {
        "type": "assistant",
        "timestamp": at,
        "sessionId": "s-1",
        "message": {
            "id": ident,
            "model": "claude-opus-5-5",
            "content": [{"type": "text", "text": text}],
            "usage": {
                "input_tokens": 3,
                "output_tokens": output,
                "cache_read_input_tokens": 1000,
                "cache_creation_input_tokens": 200,
            },
        },
    }


def transcript(directory: Path, *events: dict[str, object]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(event) for event in events]
    lines.insert(1, "not json")
    lines.append(json.dumps({"type": "user", "message": {"content": "hi"}}))
    (directory / "t.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_the_transcript_directory_follows_claude_codes_naming() -> None:
    path = usage.transcripts(Path("/home/a/agents/docflow/orchestrator"), Path("/home/a"))
    assert path == Path("/home/a/.claude/projects/-home-a-agents-docflow-orchestrator")


def test_an_answer_repeated_per_block_is_counted_once_with_its_last_numbers(
    tmp_path: Path,
) -> None:
    directory = tmp_path / "projects" / "x"
    transcript(
        directory,
        answer("m-1", "2026-12-09T01:00:00Z", 10),
        answer("m-1", "2026-12-09T01:00:00Z", 15),
        answer("m-2", "2026-12-09T02:00:00Z", 7),
    )
    found = usage.answers(directory)
    assert [(a.id, a.output) for a in found] == [("m-1", 15), ("m-2", 7)]
    target = tmp_path / "usage" / "docflow" / "orchestrator.jsonl"
    usage.write(target, found)
    written = target.read_text(encoding="utf-8")
    assert "secret words" not in written
    assert usage.read(target) == found


def test_spend_shows_the_guests_tokens_with_no_price(tmp_path: Path) -> None:
    meters = tmp_path / "usage"
    usage.write(
        meters / "docflow" / "architect.jsonl",
        [
            usage.Answer("m-1", "2026-01-01T00:00:00Z", "m", "s", 1, 1, 1, 1),
            usage.Answer("m-2", datetime.now(UTC).isoformat(), "m", "s", 3, 10, 1000, 200),
        ],
    )
    report = spend.collect(
        tmp_path / "castra", tmp_path / "dsh", "day", subscription=True, guests=meters
    )
    [row] = report.rows
    assert row.source == "docflow/architect (claude)"
    assert row.kind == spend.SUBSCRIPTION
    assert (row.calls, row.tokens_in, row.tokens_out, row.tokens_cache) == (1, 203, 10, 1000)
    assert row.money_cents is None
    text = spend.render(report, "day", None)
    assert "subscription, no money charged: docflow/architect (claude) — 213 tokens" in text
