# The replay ran, and the metric was the wrong question

Run 2026-12-01, 08:31 and 08:34 UTC. The protocol and the threshold were written in `README.md`
before the calls; this file is what the numbers said, including that the pilot's own metric does
not measure what the line is for.

## Two attempts

| | first | second |
|---|---|---|
| `max_tokens` | 700 | 3000 |
| Calls that parsed | 6 of 24 | 23 of 24 |
| Cost | 1.17 ¢ | 1.61 ¢ |

The first attempt cut 18 answers mid-JSON: `deepseek-flash` writes a long `risks` list and the
700-token room was not enough. Nothing was scored from it, the room was raised, and the whole
set was re-run from scratch. The failed attempt is kept in `runs/20261201T083157Z` and its cost
is counted: **2.79 ¢ for both attempts**, not one.

The single failure in the second attempt is `dedupe-steps` arm B: 3000 tokens, no JSON. It is
recorded as a failed parse and not retried, by the protocol.

## Numbers

| | A — no line | B — with the line |
|---|---|---|
| Actual paths named (recall) | 25 of 25 | 21 of 25 |
| Extra paths outside scope | 0 | 0 |
| Cost | 0.79 ¢ | 0.82 ¢ |
| Calls that parsed | 12 of 12 | 11 of 12 |

`score.py`: **B added a hit on 0 of 12 cases, extra 0 per case, cost 1.03× — threshold NOT MET.**

The `21 of 25` is the one failed parse, not a wrong answer. Where both arms answered, they named
the same files.

## Why this result does not say what it looks like

The prompt hands the model the scope:

```
paths the change may touch: validation.py, tests/test_iban_checksum.py
```

and on all twelve cases `touched ⊆ scope`. Naming the declared paths therefore scores 100%,
and the model does exactly that in both arms: the `files` lists are the scope, reordered. The
knowledge line had no room to change a set that was already given.

The `risks` differ in wording and not in substance: on `stale-trap` both arms notice that the
old expectation pins `1 234,56` and may be stale; on `reject-endpoint` both arms warn that the
queue filter and the record shape can drift. No answer in either arm cites a history entry,
which is the thing the line exists to make possible.

So the honest reading is narrower than the threshold:

- the line does not change file planning **when the paths are already declared**;
- the replay cannot separate "the line is useless" from "the question was already answered";
- the two arms cost the same, so the line is cheap; it is not shown to be useful.

A run that cannot fail is not evidence. This one could not fail for the reason it was built for.

## What the next test must measure

The graph's claim is not "find the files". It is "say what moved here, what binds, what is
missing" — a decision, not a path list. A test that can see that difference has to have an
outcome a parser can check:

1. **A decision trap with a code-checkable outcome.** A task whose naive plan conflicts with a
   recorded decision; the expected answer names the decision and asks the owner. Scored by
   string match on the record address, and by the code that already verifies citations
   (`harness/contradiction.py` — a claim without a resolvable citation counts as nothing).
2. **The live pilot** (`README.md` §step 2 of the research): the same task through the executor
   with and without the line in the pack, outcome read from the box's record — interventions,
   gates failed, paths outside intent. Cost 60–180 ¢, and the only test that sees the line in
   the place it is actually used.

The replay machinery (`make.py`, `run.py`, `score.py`) stays: it is the cheap harness for the
first variant, once the task is a trap instead of a file hunt.
