"""Run the replay pilot: one model call per request, one JSONL line per call.

The request files were built by ``make.py`` and are the DeepSeek chat payload itself — model,
messages, temperature, max_tokens — with the field names ``harness/executors/deepseek.py`` uses.
The adapter's own transport functions are reused (``_post``, ``_content``, ``_usage_payload``);
its ``main()`` is a diff executor, so calling it here would send its diff system prompt instead
of the planning one this pilot measures.

No retry: a call that fails or answers prose is recorded with ``parse: "failed"`` and its raw
text, because a retry would change what one call costs and hide how often the format is broken.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from harness.executors import deepseek  # noqa: E402

ARMS = ("a", "b")
FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def key() -> str:
    """The key, or a refusal that says how to set it and that nothing was spent."""
    chosen = os.environ.get(deepseek.KEY_ENV) or os.environ.get(deepseek.FALLBACK_KEY_ENV)
    if not chosen:
        raise SystemExit(
            f"no model key: set {deepseek.KEY_ENV} (or {deepseek.FALLBACK_KEY_ENV}); "
            "nothing was sent and nothing was spent"
        )
    return chosen


def parse_answer(text: str) -> tuple[dict[str, list[str]] | None, str]:
    """The planning object out of an answer, fenced or bare, or ``None`` for prose.

    The answer is not repaired and not retried: a fence is stripped because every model adds
    one, but a missing ``files``/``risks``/``unknowns`` list is a failed answer, not an empty one.
    """
    cleaned = text.strip()
    fenced = FENCE.search(cleaned)
    if fenced is not None:
        cleaned = fenced.group(1).strip()
    data: Any = None
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start != -1 and end > start:
            try:
                data = json.loads(cleaned[start : end + 1])
            except json.JSONDecodeError:
                data = None
    if not isinstance(data, dict):
        return None, "failed"
    parsed: dict[str, list[str]] = {}
    for field in ("files", "risks", "unknowns"):
        value = data.get(field)
        if not isinstance(value, list):
            return None, "failed"
        parsed[field] = [str(item) for item in value]
    return parsed, "ok"


def call(payload: dict[str, object], chosen_key: str) -> dict[str, object]:
    """One call through the adapter's transport; the bill is what the endpoint reported."""
    url = os.environ.get(deepseek.URL_ENV) or deepseek.DEFAULT_URL
    started = time.monotonic()
    try:
        answer = deepseek._post(url, chosen_key, payload)
        text, reported_model, finish = deepseek._content(answer)
    except deepseek.ApiError as error:
        return {
            "parse": "failed",
            "tokens_in": None,
            "tokens_out": None,
            "cost_cents": None,
            "seconds": round(time.monotonic() - started, 2),
            "files": [],
            "risks": [],
            "unknowns": [],
            "raw": "",
            "error": str(error),
            "finish_reason": None,
            "reported_model": None,
        }
    usage = deepseek._usage_payload(answer) or {}
    parsed, status = parse_answer(text)
    return {
        "parse": status,
        "tokens_in": usage.get("prompt_tokens"),
        "tokens_out": usage.get("completion_tokens"),
        "cost_cents": usage.get("cost_cents"),
        "seconds": round(time.monotonic() - started, 2),
        "files": [] if parsed is None else parsed["files"],
        "risks": [] if parsed is None else parsed["risks"],
        "unknowns": [] if parsed is None else parsed["unknowns"],
        "raw": text,
        "error": None,
        "finish_reason": finish,
        "reported_model": reported_model,
    }


def load_manifest(directory: Path) -> dict[str, Any]:
    path = directory / "manifest.json"
    try:
        data: Any = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise SystemExit(f"{path} cannot be read: {error}") from error
    if not isinstance(data, dict) or not isinstance(data.get("cases"), list):
        raise SystemExit(f"{path} carries no cases")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="the run directory written by make.py")
    parser.add_argument("--arm", choices=("a", "b", "both"), default="both")
    parser.add_argument("--limit", type=int, default=None, help="only the first N cases")
    args = parser.parse_args(argv)
    if args.limit is not None and args.limit < 1:
        raise SystemExit("--limit must be at least 1")

    chosen_key = key()
    manifest = load_manifest(args.directory)
    cases = manifest["cases"]
    if args.limit is not None:
        cases = cases[: args.limit]
    arms = ARMS if args.arm == "both" else (args.arm,)
    calls_path = args.directory / "calls.jsonl"
    calls_path.parent.mkdir(parents=True, exist_ok=True)
    made = 0
    failed = 0
    spend: list[float] = []
    for case in cases:
        if not isinstance(case, dict) or not isinstance(case.get("id"), str):
            raise SystemExit(f"{args.directory / 'manifest.json'}: a case has no id")
        for arm in arms:
            relative = (case.get("requests") or {}).get(arm)
            if not isinstance(relative, str):
                raise SystemExit(f"{case['id']}: manifest has no request for arm {arm}")
            request_path = args.directory / relative
            try:
                payload: Any = json.loads(request_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as error:
                raise SystemExit(f"{request_path} cannot be read: {error}") from error
            if not isinstance(payload, dict):
                raise SystemExit(f"{request_path} is not a JSON object")
            result = call(payload, chosen_key)
            made += 1
            if result["parse"] != "ok" or result["error"] is not None:
                failed += 1
            if isinstance(result["cost_cents"], float):
                spend.append(result["cost_cents"])
            record = {
                "case": case["id"],
                "arm": arm,
                "at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                "model": payload.get("model"),
                **result,
            }
            with calls_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            print(
                f"{case['id']:<26} {arm}  {result['parse']:<6} "
                f"files={len(result['files']):<2} "
                f"cost={result['cost_cents'] if result['cost_cents'] is not None else '—'}¢ "
                f"{result['seconds']}s"
            )
    total = f"{sum(spend):.4f}¢" if spend else "not reported"
    print(f"calls: {made}, failed: {failed}, cost: {total}, log: {calls_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
