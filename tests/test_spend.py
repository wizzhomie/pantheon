"""The spend meter: two questions, one answer.

The tests are about the claims the command makes: a window is read the way a person writes it,
money is priced from the table the box's own estimate uses, a session log is read by event type
and not by a search through its text, and a route without a price says "no price" instead of
inventing a number.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from harness import box as boxes
from harness import spend


def write_ledger(
    path: Path, rows: list[tuple[int, int, int, int, float | None, str | None]]
) -> None:
    """A box ledger with the fields the meter reads, and nothing else."""
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.execute(
        "create table session_model_usage (session_id text, api_call_count integer, "
        "input_tokens integer, output_tokens integer, cache_read_tokens integer, "
        "estimated_cost_usd real, cost_source text, first_seen real, last_seen real)"
    )
    now = spend.now_seconds()
    for call, (calls, tokens_in, tokens_out, cache, cost, source) in enumerate(rows):
        connection.execute(
            "insert into session_model_usage values (?,?,?,?,?,?,?,?,?)",
            (f"s{call}", calls, tokens_in, tokens_out, cache, cost, source, now - 10, now - 5),
        )
    connection.commit()
    connection.close()


def test_a_window_is_read_the_way_a_person_writes_it() -> None:
    now = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
    assert spend.window_start("24h", now) == now - timedelta(hours=24)
    assert spend.window_start("90m", now) == now - timedelta(minutes=90)
    assert spend.window_start("7d", now) == now - timedelta(days=7)
    assert spend.window_start("3", now) == now - timedelta(hours=3)


def test_today_is_local_midnight() -> None:
    start = spend.window_start("today")
    local = datetime.now().astimezone()
    assert start.astimezone() == local.replace(hour=0, minute=0, second=0, microsecond=0)


def test_a_window_that_means_nothing_is_a_refusal() -> None:
    with pytest.raises(boxes.HarnessError, match="cannot read the window"):
        spend.window_start("soon")


def test_money_is_the_table_the_box_itself_uses() -> None:
    # 1M fresh input, 1M output, 1M cache read: 0.15 + 0.60 + 0.003 dollars, in cents.
    assert spend.money_cents(1_000_000, 1_000_000, 1_000_000) == pytest.approx(75.3)
    assert spend.money_cents(0, 0, 0) == 0.0


def test_a_box_ledger_is_priced_by_the_ledger_not_by_us(tmp_path: Path) -> None:
    castra = tmp_path / "castra"
    write_ledger(
        castra / "docflow" / "cella" / "state.db",
        [(3, 10_000, 2_000, 100_000, 0.02, "official_docs_snapshot")],
    )
    write_ledger(
        castra / "docflow" / "cella" / "profiles" / "aurelius" / "state.db",
        [(2, 5_000, 1_000, 50_000, None, None)],
    )
    report = spend.box_rows(castra, spend.now_seconds() - 3600)
    by_source = {row.source: row for row in report.rows}
    assert by_source["docflow/orchestrator"].money_cents == pytest.approx(2.0)
    assert by_source["docflow/orchestrator"].kind == spend.API
    assert by_source["docflow/aurelius"].money_cents is None
    assert by_source["docflow/aurelius"].kind == spend.UNPRICED
    assert by_source["docflow/aurelius"].tokens == 56_000


def test_a_ledger_that_cannot_be_read_is_a_named_gap(tmp_path: Path) -> None:
    castra = tmp_path / "castra"
    broken = castra / "docflow" / "cella" / "state.db"
    broken.parent.mkdir(parents=True)
    broken.write_text("not a database", encoding="utf-8")
    report = spend.box_rows(castra, spend.now_seconds() - 3600)
    assert report.rows == []
    assert report.gaps and "cannot be read" in report.gaps[0]


def make_session(path: Path, events: list[dict[str, object]]) -> Path:
    """A session log the way the harness writes one: one JSON object per line, zstd-compressed."""
    if shutil.which("zstd") is None:
        pytest.skip("`zstd` is not installed: a session log cannot be made")
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "\n".join(json.dumps(event) for event in events) + "\n"
    raw = path.with_suffix("")
    raw.write_text(body, encoding="utf-8")
    subprocess.run(["zstd", "-q", "-f", str(raw), "-o", str(path)], check=True)
    raw.unlink()
    return path


def usage_event(
    model: str, tokens_in: int, tokens_out: int, cache: int, ms: int
) -> dict[str, object]:
    return {
        "type": "assistant/message",
        "time": ms,
        "data": {
            "message": {"role": "assistant", "source": {"model": model}},
            "usage": {
                "inputTokens": tokens_in,
                "outputTokens": tokens_out,
                "cacheReadTokens": cache,
            },
        },
    }


def test_a_session_is_read_by_event_type_not_by_searching_its_text(tmp_path: Path) -> None:
    now = int(spend.now_seconds() * 1000)
    make_session(
        tmp_path / "sessions" / "--ws--" / "a" / "session.v4.jsonl.zstd",
        [
            {"type": "session", "id": "session-a", "origin": "owner"},
            # A tool result that happens to contain the words of a header: a search would take it
            # for one, and the meter would then report a session as a subagent.
            {
                "type": "tool/result",
                "time": now,
                "data": {"content": '{"type":"session","origin":"subagent"}'},
            },
            usage_event("deepseek-flash", 1_000, 500, 2_000, now),
        ],
    )
    report = spend.dsh_rows(tmp_path, now / 1000 - 3600, subscription=False)
    assert len(report.rows) == 1
    row = report.rows[0]
    assert row.source == "the owner's session"
    assert row.calls == 1 and row.tokens_in == 1_000 and row.tokens_cache == 2_000
    assert row.money_cents == pytest.approx(spend.money_cents(1_000, 500, 2_000))
    assert row.kind == spend.API


def test_a_hermes_call_is_left_to_the_box_that_already_counted_it(tmp_path: Path) -> None:
    now = int(spend.now_seconds() * 1000)
    make_session(
        tmp_path / "sessions" / "--ws--" / "a" / "session.v4.jsonl.zstd",
        [
            {"type": "session", "id": "session-a"},
            usage_event("hermes-architect", 1_000, 10, 0, now),
        ],
    )
    report = spend.dsh_rows(tmp_path, now / 1000 - 3600, subscription=False)
    assert report.rows == []


def test_a_subscription_route_shows_tokens_and_no_money(tmp_path: Path) -> None:
    now = int(spend.now_seconds() * 1000)
    make_session(
        tmp_path / "sessions" / "--ws--" / "a" / "session.v4.jsonl.zstd",
        [{"type": "session", "id": "session-a"}, usage_event("deepseek-flash", 1_000, 10, 5, now)],
    )
    report = spend.dsh_rows(tmp_path, now / 1000 - 3600, subscription=True)
    assert report.rows[0].kind == spend.SUBSCRIPTION
    assert report.rows[0].money_cents is None
    assert report.rows[0].tokens == 1_015


def test_an_old_call_is_outside_the_window(tmp_path: Path) -> None:
    now = int(spend.now_seconds() * 1000)
    old = now - 48 * 3600 * 1000
    make_session(
        tmp_path / "sessions" / "--ws--" / "a" / "session.v4.jsonl.zstd",
        [{"type": "session", "id": "session-a"}, usage_event("deepseek-flash", 1_000, 10, 0, old)],
    )
    report = spend.dsh_rows(tmp_path, now / 1000 - 3600, subscription=False)
    assert report.rows == []


def test_one_row_per_meter_name() -> None:
    rows = [
        spend.Row("the owner's session", spend.API, 2, 10, 5, 100, 1.5),
        spend.Row("the owner's session", spend.API, 3, 20, 5, 200, 2.5),
        spend.Row("docflow/orchestrator", spend.UNPRICED, 1, 1, 1, 1, None),
    ]
    merged = spend.merged(rows)
    assert len(merged) == 2
    owner = next(row for row in merged if row.source == "the owner's session")
    assert owner.calls == 5 and owner.money_cents == pytest.approx(4.0) and owner.tokens == 340
    assert merged[-1].money_cents is None


def test_the_lines_name_money_tokens_and_the_unpriced_route() -> None:
    report = spend.Report(
        rows=[
            spend.Row("the owner's session", spend.API, 2, 1_000, 500, 2_000, 3.5),
            spend.Row("docflow/aurelius", spend.UNPRICED, 1, 10, 5, 0, None),
        ]
    )
    text = spend.render(report, "24h", ceiling_cents=5.0)
    assert "money  3.50 cents" in text
    assert "tokens 3515" in text
    assert "no price yet: docflow/aurelius" in text
    assert "under the ceiling" in text


def test_going_past_the_ceiling_is_said_out_loud() -> None:
    report = spend.Report(rows=[spend.Row("x", spend.API, 1, 10, 5, 0, 12.0)])
    assert "over the ceiling: 2.00 cents" in spend.render(report, "24h", ceiling_cents=10.0)


def test_the_json_is_the_same_answer_for_a_reader_that_is_not_a_person() -> None:
    report = spend.Report(rows=[spend.Row("x", spend.API, 1, 10, 5, 0, 12.0)])
    answer = spend.as_json(report, "24h")
    assert answer["money_cents"] == 12.0 and answer["tokens"] == 15
    meters = answer["meters"]
    assert isinstance(meters, list) and meters[0]["source"] == "x"


def test_both_meters_are_merged_for_one_window(tmp_path: Path) -> None:
    castra = tmp_path / "castra"
    write_ledger(
        castra / "docflow" / "cella" / "state.db",
        [(1, 10, 5, 0, 0.01, "official_docs_snapshot")],
    )
    now = int(spend.now_seconds() * 1000)
    make_session(
        tmp_path / "dsh" / "sessions" / "--ws--" / "a" / "session.v4.jsonl.zstd",
        [{"type": "session", "id": "session-a"}, usage_event("deepseek-flash", 1_000, 10, 0, now)],
    )
    report = spend.collect(castra, tmp_path / "dsh", "1h", subscription=False)
    sources = {row.source for row in report.rows}
    assert sources == {"docflow/orchestrator", "the owner's session"}
    assert report.money_cents == pytest.approx(1.0 + spend.money_cents(1_000, 10, 0))
