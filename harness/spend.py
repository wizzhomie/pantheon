"""What the work cost: money where a route has a price, tokens always.

Two questions, and they are not the same question. "How much money did this spend" is what the
owner asks about a bill; "how many tokens did this spend" is what he asks when a route is paid
for by subscription, where money is not the measure at all. So every row carries both: tokens
always, money only when the route has a price, and the row says which kind it is.

Where the numbers come from, and why the sum does not double count:

- **The box's own ledger.** Every model call made inside a box goes through Hermes, and Hermes
  writes `session_model_usage` into the profile's `state.db` (the box's home for the orchestrator,
  the role's home for a role). That row carries tokens, the provider's cost estimate and the
  source of the prices — so the box is its own meter.
- **The guests on a subscription** (ADR-102). The orchestrator and the architect are Claude
  sessions on the owner's subscription; a meter run as root copies the numbers of their
  transcripts to ``/srv/pantheon/usage/<box>/<role>.jsonl``, and they are read here as
  subscription rows: tokens, no price.
- **The harness that runs these words.** The agent session the owner talks to is not inside a box:
  its calls are answered by the provider directly, and its usage lives in the harness's session
  log. Those rows are read here, and a model named `hermes-*` is skipped: it is the same call the
  box already recorded, seen from the other end.

The price table is the one the box's own estimate was fitted to — three numbers, recovered from
250 recorded rows to a median error of 1e-17 dollars: 0.15, 0.60 and 0.003 dollars per million
fresh input, output and cache-read tokens. A route on a subscription has no price at all; the
counter then shows tokens and says "no price: subscription" instead of inventing a dollar figure.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import box as boxes
from . import usage

PRICE_IN = 0.15
PRICE_OUT = 0.60
PRICE_CACHE = 0.003
"""Dollars per million tokens, the table the box's own estimate uses (fitted to its ledger)."""

API = "api"
SUBSCRIPTION = "subscription"
UNPRICED = "unpriced"
DSH_HOME = Path(os.environ.get("DSH_HOME", "~/.dsh")).expanduser()
DSH_SESSIONS = "sessions"
SUBSCRIPTION_ENV = "PANTHEON_SPEND_SUBSCRIPTION"
SESSION_LOG = "session.v4.jsonl.zstd"
HERMES_MODEL = "hermes-"


@dataclass(frozen=True, slots=True)
class Row:
    """One meter: where the calls were made, what they cost, how many tokens they moved."""

    source: str
    kind: str
    calls: int
    tokens_in: int
    tokens_out: int
    tokens_cache: int
    money_cents: float | None

    @property
    def tokens(self) -> int:
        return self.tokens_in + self.tokens_out + self.tokens_cache


@dataclass
class Report:
    """The rows, the totals and anything the counter could not read — named, not hidden."""

    rows: list[Row] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)

    @property
    def money_cents(self) -> float:
        return sum(row.money_cents or 0.0 for row in self.rows)

    @property
    def tokens(self) -> int:
        return sum(row.tokens for row in self.rows)

    @property
    def unpriced(self) -> list[Row]:
        return [row for row in self.rows if row.money_cents is None]


@dataclass
class _Sum:
    """A running total for one meter name: the same fields, added up."""

    calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    tokens_cache: int = 0
    money_cents: float | None = None

    def add(self, row: Row) -> None:
        self.calls += row.calls
        self.tokens_in += row.tokens_in
        self.tokens_out += row.tokens_out
        self.tokens_cache += row.tokens_cache
        if row.money_cents is None:
            return
        self.money_cents = round((self.money_cents or 0.0) + row.money_cents, 4)


def merged(rows: list[Row]) -> list[Row]:
    """One row per meter name: a session is a call pattern, not a line a person reads."""
    sums: dict[tuple[str, str], _Sum] = {}
    for row in rows:
        sums.setdefault((row.source, row.kind), _Sum()).add(row)
    out = [
        Row(
            source=source,
            kind=kind,
            calls=total.calls,
            tokens_in=total.tokens_in,
            tokens_out=total.tokens_out,
            tokens_cache=total.tokens_cache,
            money_cents=total.money_cents,
        )
        for (source, kind), total in sums.items()
    ]
    out.sort(key=lambda row: (row.money_cents is None, -(row.money_cents or 0.0)))
    return out


def window_start(window: str, now: datetime | None = None) -> datetime:
    """When the window begins: ``today``, ``24h``, ``90m``, ``7d`` or a bare number of hours."""
    moment = now or datetime.now(UTC)
    value = window.strip().lower()
    if value in ("today", "day"):
        local = datetime.now().astimezone()
        start = local.replace(hour=0, minute=0, second=0, microsecond=0)
        return start.astimezone(UTC)
    units = {"h": 3600, "m": 60, "d": 86400}
    if value and value[-1] in units:
        number, unit = value[:-1], value[-1]
        if number.isdigit():
            return moment - timedelta(seconds=int(number) * units[unit])
    if value.isdigit():
        return moment - timedelta(hours=int(value))
    raise boxes.HarnessError(
        f"cannot read the window {window!r}: write `today`, `24h`, `90m` or `7d`"
    )


def money_cents(tokens_in: int, tokens_out: int, tokens_cache: int) -> float:
    """What these tokens cost at the table above, in cents."""
    dollars = (
        tokens_in * PRICE_IN + tokens_out * PRICE_OUT + tokens_cache * PRICE_CACHE
    ) / 1_000_000
    return dollars * 100


def box_rows(castra: Path, cutoff: float) -> Report:
    """Every box and every role home under one castra directory, read from its own ledger."""
    report = Report()
    for path in sorted(castra.glob("*/cella/state.db")) + sorted(
        castra.glob("*/cella/profiles/*/state.db")
    ):
        # `castra/<box>/cella/state.db` is the box's own home, `castra/<box>/cella/profiles/<role>`
        # is a role's home: the box name is the directory that owns `cella`.
        # `castra/<box>/cella/state.db` is the box's own home; `castra/<box>/cella/profiles/<role>`
        # is a role's home. The label is `<box>/<home>`, because that is what a person says.
        if path.parent.name == "cella":
            name, home = path.parents[1].name, "orchestrator"
        else:
            name, home = path.parents[3].name, path.parent.name
        rows, gap = _read_ledger(path, cutoff, f"{name}/{home}")
        report.rows.extend(rows)
        if gap:
            report.gaps.append(gap)
    return report


def _read_ledger(path: Path, cutoff: float, label: str) -> tuple[list[Row], str | None]:
    import sqlite3

    try:
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error:
        return [], f"{label}: the ledger cannot be read"
    try:
        found = connection.execute(
            "select api_call_count, input_tokens, output_tokens, cache_read_tokens, "
            "estimated_cost_usd, cost_source from session_model_usage where last_seen >= ?",
            (cutoff,),
        ).fetchall()
    except sqlite3.Error:
        return [], f"{label}: the ledger cannot be read (no usage table)"
    finally:
        connection.close()
    rows: list[Row] = []
    for calls, tokens_in, tokens_out, cache, cost, source in found:
        priced = isinstance(cost, (int, float)) and bool(source)
        rows.append(
            Row(
                source=label,
                kind=API if priced else UNPRICED,
                calls=int(calls or 0),
                tokens_in=int(tokens_in or 0),
                tokens_out=int(tokens_out or 0),
                tokens_cache=int(cache or 0),
                money_cents=round(float(cost) * 100, 4) if priced else None,
            )
        )
    return rows, None


def dsh_rows(home: Path, cutoff: float, subscription: bool) -> Report:
    """The sessions the owner and his subagents ran outside a box, from the harness's own log."""
    report = Report()
    root = home / DSH_SESSIONS
    if not root.is_dir():
        report.gaps.append(f"{root}: no session log here")
        return report
    if shutil.which("zstd") is None:
        report.gaps.append("`zstd` is missing: the session logs cannot be read")
        return report
    for log in sorted(root.glob(f"*/*/{SESSION_LOG}")):
        rows, gap = _read_session(log, cutoff, subscription)
        report.rows.extend(rows)
        if gap:
            report.gaps.append(gap)
    return report


def _read_session(path: Path, cutoff: float, subscription: bool) -> tuple[list[Row], str | None]:
    """One session log: its header names it, its usage events are the meter."""
    try:
        text = subprocess.run(
            ["zstd", "-dc", "--", str(path)], capture_output=True, text=True, timeout=300
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return [], f"{path.parent.name}: the log cannot be decompressed"
    if not text:
        return [], f"{path.parent.name}: the log is empty or unreadable"
    label = ""
    descriptor = ""
    tokens_in = tokens_out = tokens_cache = calls = 0
    for line in text.splitlines():
        # Every event is one JSON object per line and starts with its type, so the type is read
        # from the prefix: searching the raw text would match the same words inside a tool result
        # (this file is read by the agent that prints session logs), and that is how a label
        # becomes a command line.
        if not line.startswith('{"type"'):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind_of_event = event.get("type")
        if kind_of_event == "session":
            label = _label(event, path.parent.name[:8])
            continue
        if kind_of_event == "subagent/descriptor":
            data = event.get("data")
            if isinstance(data, dict) and data.get("label"):
                descriptor = str(data["label"])[:40]
            continue
        if kind_of_event not in ("assistant/message", "compaction/summary"):
            continue
        data = event.get("data")
        if not isinstance(data, dict):
            continue
        usage = data.get("usage")
        if not isinstance(usage, dict):
            continue
        when = event.get("time")
        if not isinstance(when, (int, float)) or when / 1000 < cutoff:
            continue
        message = data.get("message")
        model = ""
        if isinstance(message, dict):
            source = message.get("source")
            if isinstance(source, dict):
                model = str(source.get("model") or "")
        if model.startswith(HERMES_MODEL):
            continue
        tokens_in += int(usage.get("inputTokens") or 0)
        tokens_out += int(usage.get("outputTokens") or 0)
        tokens_cache += int(usage.get("cacheReadTokens") or 0)
        calls += 1
    if not calls:
        return [], None
    if descriptor:
        label = f"subagent {descriptor}"
    source_name = label or path.parent.name[:8]
    kind = SUBSCRIPTION if subscription else API
    money = None if subscription else round(money_cents(tokens_in, tokens_out, tokens_cache), 4)
    return [
        Row(
            source=source_name,
            kind=kind,
            calls=calls,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            tokens_cache=tokens_cache,
            money_cents=money,
        )
    ], None


def _descriptor_label(text: str) -> str | None:
    """The subagent's own name, when the log carries one: a person reads a name, not an id."""
    for line in text.splitlines():
        if "subagent/descriptor" not in line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        data = event.get("data")
        if isinstance(data, dict) and data.get("label"):
            return str(data["label"])[:40]
    return None


def _label(event: dict[str, object], fallback: str) -> str:
    origin = str(event.get("origin") or "")
    return f"subagent {fallback}" if origin == "subagent" else "the owner's session"


def guest_rows(root: Path, cutoff: float) -> Report:
    """The subscription guests' own meters: one row per answer, tokens and no price."""
    report = Report()
    if not root.is_dir():
        return report
    since = datetime.fromtimestamp(cutoff, UTC)
    for path in sorted(root.glob("*/*.jsonl")):
        label = f"{path.parent.name}/{path.stem} (claude)"
        for answer in usage.read(path):
            try:
                at = datetime.fromisoformat(answer.at.replace("Z", "+00:00"))
            except ValueError:
                report.gaps.append(f"{label}: an answer without a readable time")
                continue
            if at < since:
                continue
            report.rows.append(
                Row(
                    source=label,
                    kind=SUBSCRIPTION,
                    calls=1,
                    tokens_in=answer.input + answer.cache_write,
                    tokens_out=answer.output,
                    tokens_cache=answer.cache_read,
                    money_cents=None,
                )
            )
    return report


def collect(
    castra: Path,
    home: Path,
    window: str,
    subscription: bool,
    detail: bool = False,
    guests: Path | None = None,
) -> Report:
    """Every meter for one window, merged: the boxes, the subscription guests, the harness."""
    start = window_start(window)
    cutoff = start.timestamp()
    report = Report()
    parts = (
        box_rows(castra, cutoff),
        guest_rows(guests if guests is not None else usage.usage_root(), cutoff),
        dsh_rows(home, cutoff, subscription),
    )
    for part in parts:
        report.rows.extend(part.rows)
        report.gaps.extend(part.gaps)
    if not detail:
        report.rows = merged(report.rows)
    else:
        report.rows.sort(key=lambda row: (row.money_cents is None, -(row.money_cents or 0.0)))
    return report


def render(report: Report, window: str, ceiling_cents: float | None) -> str:
    """The answer as lines a person reads: a row per meter, then the totals and the gaps."""
    lines = [f"spend {window}: {len(report.rows)} meters"]
    lines.append(
        f"{'cents':>9}  {'calls':>5}  {'in':>9}  {'out':>8}  {'cache':>10}  kind          source"
    )
    for row in report.rows:
        money = f"{row.money_cents:9.2f}" if row.money_cents is not None else "        —"
        lines.append(
            f"{money}  {row.calls:5d}  {row.tokens_in:9d}  {row.tokens_out:8d}  "
            f"{row.tokens_cache:10d}  {row.kind:13s} {row.source}"
        )
    priced = [row for row in report.rows if row.money_cents is not None]
    lines.append("")
    lines.append(f"money  {report.money_cents:.2f} cents over {len(priced)} priced meters")
    lines.append(f"tokens {report.tokens} in {len(report.rows)} meters (all of them)")
    for row in report.unpriced:
        if row.kind == SUBSCRIPTION:
            fresh = row.tokens_in + row.tokens_out
            lines.append(
                f"subscription, no money charged: {row.source} — {fresh} tokens in and out, "
                f"{row.tokens_cache} read from cache"
            )
        else:
            lines.append(
                f"no price yet: {row.source} — the ledger has not priced these calls "
                f"({row.tokens} tokens)"
            )
    if ceiling_cents is not None:
        over = report.money_cents - ceiling_cents
        if over > 0:
            lines.append(f"over the ceiling: {over:.2f} cents past {ceiling_cents:.2f}")
        else:
            lines.append(f"under the ceiling: {abs(over):.2f} cents left of {ceiling_cents:.2f}")
    for gap in report.gaps:
        lines.append(f"not read: {gap}")
    return "\n".join(lines)


def as_json(report: Report, window: str) -> dict[str, object]:
    """The same answer for a reader that is not a person."""
    return {
        "window": window,
        "money_cents": round(report.money_cents, 4),
        "tokens": report.tokens,
        "meters": [
            {
                "source": row.source,
                "kind": row.kind,
                "calls": row.calls,
                "tokens_in": row.tokens_in,
                "tokens_out": row.tokens_out,
                "tokens_cache": row.tokens_cache,
                "money_cents": row.money_cents,
            }
            for row in report.rows
        ],
        "gaps": report.gaps,
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def now_seconds() -> float:
    """The clock, behind a name, so a test can stand in front of it."""
    return time.time()
