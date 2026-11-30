# Honest A/B: a bare agent with a working check

Point 3 of the series' «what to do next» (`pilot/series/RESULTS.md`) remained open: the bare agent's suite never
ran,
so 0/5 green could not be attributed to either the model or the edits. Here the same bare agent gets the same
check as the box, and the same five tasks.

This is a **follow-up study**, not a new experiment: there is no forecast before the run, and this is recorded as a
caveat in the report. Everything else is as in the series: base `b80c27b`, five tasks in the same order, the same
model `deepseek-flash`,
the same container and image.

## How it differs from the series

1. **The prompts are verbatim the same** — taken from the series' session (`cella/state.db`, the first messages of
   the five sessions), only the copy path was changed (`bare-series` → `bare-honest`).
2. **One line is added** — how to run the suite: `cd /opt/data/work/bare-honest &&
   PYTHONPATH=src:.venv/lib/python3.12/site-packages /usr/bin/python3 -m pytest -q` (the full suite, ~6 s) and
   «do not install anything».
3. **The copy is separate** (`cella/work/bare-honest`), rolled back to `b80c27b` and clean; `bare-series` stays
   untouched as evidence of the first run.

## Three environment defects found before the run

All of this was present in the series too, but then it was written off as «the model cannot» or «a gateway cut».

1. **Interpreter.** The `.venv` in the copy is built on Python 3.12, while `/usr/bin/python3` in the container is
   3.13.5. The venv looks for `lib/python3.13/site-packages`, which does not exist, so `.venv/bin/python -m
   pytest` says «No module named pytest» although pytest 9.2.0 is there. A cure without installation: name
   `PYTHONPATH=src:.venv/lib/python3.12/site-packages` — the packages are pure and work.
2. **`less` is absent from the image.** The pager tests (`tests/test_utils/test_echo_via_pager.py`) call `less`; it
   is not in the container, so the suite is **always** 2605 green + 24 red under any code. Installed in the live
   container (`apt-get install less`), not baked into the image — it will disappear when the container is recreated.
3. **512 MB of memory per container.** `MEMORY_LIMIT = "512m"` in `harness/container.py`; the gateway and the
   agent CLI take ~370 MB, and the kernel kills `hermes` by OOM about 20 s after the turn starts. The first two
   turns died exactly so, and the kernel log has exactly two kills: 20:22:48 and 20:23:52. This is the same
   «Gateway disconnected; turn outcome is unknown» that all six bare turns of the series ended with, and one box
   call as well. The ceiling was raised to 1 GB (`MEMORY_LIMIT`, ADR-050), the container recreated; after that —
   zero OOMs over five turns and 41 tool calls.

About `less` and the interpreter: the box did not see this, because its gate runs the suite **on the host**
(`/home/ubuntu/e2e/click`), not in the container. The bare saw it because the only check it had was its own.

## How it was judged

After each turn, on the cumulative tree (edits are not rolled back — that is the distance):

- `git status` and `git diff` from `b80c27b` — which paths were touched;
- the task's hidden check (`repro` from `pilot/series/tasks/<n>*.toml`) — on the same tree;
- the full suite `pytest -q` on the host, **with `NO_COLOR` removed**: with `NO_COLOR=1` in the environment nine
  colour tests go red because of the environment, not the edit (I got this wrong once and recorded task 5 as red
  until I re-measured).

Ceilings: 340 s per turn, two failures in a row — a pause and a review.

## Where it lives

- Numbers: `REPORT.md`; per task — `evidence/<n>.json` (the run report) and `evidence/<n>.diff` (the cumulative
  diff at the moment of the verdict), the final tree — `evidence/final.diff`.
- Raw turn logs: `castra/click/cella/work/bare-honest-runs/<n>/` (they do not get into git).
