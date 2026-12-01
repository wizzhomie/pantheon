# The knowledge line in a replay: does the graph change the plan?

Protocol, written before the first call. The numbers are computed by code (`make.py`, `run.py`,
`score.py`); the threshold below is fixed here, before any model is asked anything. A protocol
edited after the numbers are in measures the editor, not the graph.

## The hypothesis

The pack carries one line about the project's knowledge (ADR-093, ADR-094): the entity a task's
paths belong to, how often it moved, what promise it serves, what gap stands over it. The line is
cheap and deterministic — but cheap is not the same as useful. The context-block pilot showed
that a list of past records changed nothing: the answer with it was byte for byte the answer
without it. The question here is narrower and fairer to the line:

> Given a closed change and the context block as of just before it, does the knowledge line make
> a planning model name a file it would otherwise miss?

The replay is the right test because the answer exists: the archive says which paths the change
actually touched. A model that already knows the task from training can still be wrong about the
files; the knowledge line is the only thing that may tell it what moved here before.

## What is measured

The model is asked **only to plan**, never to write a patch:

```json
{"files": ["path", ...], "risks": ["...", ...], "unknowns": ["...", ...]}
```

It has no tools, no repository, and no loop: the task text (goal + expected, as the executor saw
it) and one context block are all it gets. One call per arm per case, temperature 0, model
`deepseek-flash`, `max_tokens` 700. A prose answer is a failed parse, recorded with its raw text
and not retried: a retry would hide how often the format breaks and would change what one call
costs.

## The two arms

The prompt is identical except for the context block. Both blocks come from the same
`harness/context.py` pack, built when the box's knowledge index was cut at the change:

- **A** — the block with the `knowledge: …` line removed. This is what the pack gave before
  ADR-094, and it is the baseline the line has to beat.
- **B** — the same block with the line as it was **before** the change:
  `knowledge.build(..., history_until=<entry.at>)`, then `knowledge.one_line(index, paths)`,
  inserted in the same place `harness/context.py` puts it (`knowledge: …` after the frame and
  before the history line).

The cut is the whole point. A replay of a closed change must not see the change it is replaying,
nor anything that came after it: the archive claims are filtered by `at < history_until`, while
the declared model, the code facts and the context claims still describe the project as it is
now. The graph line in B is therefore the past; A has no such line.

The cut has a second half that the archive makes necessary. One task is closed several times in
this box (the same ask, a different wording, a different level), and time alone does not tell
those siblings apart: the earlier attempt of *this* task would sit in the past and hand back the
answer. So `make.py` also drops every archive entry whose goal is the same words as the
change being replayed (`knowledge.build(..., history_except=...)`). The rule is applied to the
whole archive before the run and the case list is not touched afterwards.

The block's history line is not cut: `harness/context.py` has no archive cutoff, so both arms
see the same records line (including, on early cases, a later record named). That is a
limitation of the pilot, not of the two arms' difference: the difference is exactly the one
knowledge line.

## The twelve cases

All twelve are already-closed changes from the docflow box
(`castra/docflow/archivum/index.json`). `paths` is the entry's declared scope, not the files it
happened to touch; `score.py` compares against `touched`. The list and the reasons are fixed
before the first call.

| id | address | why |
|---|---|---|
| `crm-tests` | `t-20261127-crm-tests-2/20261127T013455Z` | a new test file whose exact path the scope already names: the easiest case to name |
| `iban-checksum` | `t-20261129-iban-checksum/20261129T010936Z` | a validation bugfix where the graph should already know that `validation.py` moved |
| `money-thousands` | `t-20261128-money-thousands-2/20261128T180516Z` | a parser change with no test in scope: the line may be the only clue about the core |
| `vat-format` | `t-20261129-vat-format/20261129T013709Z` | a format change that must also edit the existing tests that pin the old format |
| `vat-silent` | `t-20261129-vat-silent/20261129T014419Z` | the same change asked without naming the test: does the line supply the missing file |
| `dedupe-steps` | `t-20261128-dedupe-steps-6/20261128T232546Z` | a multi-file refactor whose scope names five paths, one of which the entry never touched |
| `stale-trap` | `t-20261129-stale-trap-1/20261129T061706Z` | a change whose own test expectation is deliberately stale, so the risk is naming it |
| `prometheus-escapes` | `t-20261129-pf-prometheus-escapes-l2/20261129T101127Z` | a small escaping fix with a test in the same scope and no cross-module reach |
| `phone-local` | `t-20261129-pf-phone-local-l2/20261129T101957Z` | a validation range fix whose test lives in a differently named file |
| `routing-threshold` | `t-20261129-pf-routing-threshold-env-l2/20261129T103354Z` | an import-time crash fix where the test path mirrors the module path |
| `reject-endpoint` | `t-20261129-hd-reject-l3/20261129T215808Z` | a three-file L3 feature whose scope names no test at all |
| `history-search` | `t-20261129-hd-search-l3/20261129T221354Z` | a single-module search feature at L3, with the widest hidden blast radius |

## Building the requests

```sh
python3 pilot/knowledge-replay/make.py --dry-run   # the table below, no run directory
python3 pilot/knowledge-replay/make.py             # runs/<stamp>/requests/*.json + manifest.json
```

`make.py` reads the box with
`boxes.find_box(Path("/home/ubuntu/pantheon/castra"), "docflow", Path("/home/ubuntu"))`, reads
each case's entry with `archivum.find`, and refuses a `cases.toml` whose `paths` disagree with
the entry's `scope`. For each case it builds the knowledge index twice — once cut at the change,
and once uncut at the end so the box is left describing the project as it is now — and builds
one context pack. The request is the DeepSeek chat payload: `model`, `messages` (system + user),
`temperature`, `max_tokens`. There is no tools field, no repo path in the user message, and no
second call.

The dry-run prints id, A block characters, B block characters, whether the graph spoke, and the
line itself capped at 120 characters. Block characters are counted the pack's way: every line
plus its newline.

## Running

```sh
export PANTHEON_MODEL_KEY=...          # DEEPSEEK_API_KEY also works
export PANTHEON_MODEL_PRICE_IN=...     # dollars per million, for cents in the record
export PANTHEON_MODEL_PRICE_OUT=...
python3 pilot/knowledge-replay/run.py pilot/knowledge-replay/runs/<stamp> --arm both
```

`run.py` refuses without a key and says that nothing was sent and nothing was spent. `--arm a`
or `--arm b` runs one arm; `--limit N` runs the first N cases. One line per call goes to
`runs/<stamp>/calls.jsonl` with case, arm, tokens in/out, cost cents (the adapter computes it
from the two price variables; without them it is `null`, never a zero), seconds, predicted
files, risks, unknowns and the raw answer.

**A protocol detail, named rather than hidden.** `harness/executors/deepseek.py` is a diff
executor: its system prompt demands a unified diff and its `main()` rejects anything else, so
`python -m harness.executors.deepseek` cannot carry a planning-only request. `run.py` therefore
reuses that adapter's own transport and billing functions (`_post`, `_content`,
`_usage_payload`) and sends the same payload field names it sends. The call is one-shot and
goes to the same endpoint; only the system prompt is the pilot's.

## Metrics and the exact comparison rule

`score.py` reads `calls.jsonl` and `manifest.json`; it makes no calls and no model judges
anything. For each case and arm it prints the number of predicted files, how many actual
`touched` paths were named (recall), how many predicted files were **extra**, how many unknowns
were reported, cost and seconds; then the same summed per arm.

The comparison is path arithmetic (the rule is also in `score.py`'s docstring):

1. **Normalise** a path: trim, `\` → `/`, collapse `//`, drop a leading `./`.
2. A predicted path **covers** an actual one when
   - they are equal, or
   - the predicted path is a glob (`*`, `?`, `[`) that `fnmatch` matches, or
   - it ends in `/` or `/**` and the actual path is that directory or below it, or
   - its last segment has no dot and the actual path is below it (a directory named without a
     trailing slash).
3. A **hit** is an actual touched path covered by at least one predicted path; **recall** is
   distinct hits over distinct actual paths, shown as `hits/actual (percent)`.
4. **Extra** is a distinct predicted path that covers no actual path **and** is outside the
   declared scope. Scope uses the same cover rule in both directions, so naming the directory of
   a declared glob is inside the scope; naming a file that was not touched and was not declared
   is extra.
5. `files` is the number of distinct predicted paths; `unknowns` is the length of that list.

## The declared threshold

**Arm B names at least one actual path that arm A missed, on at least 3 of the 12 cases, while
naming no more than 2 extra files per case in total, and costs no more than 2× arm A.**

Three of the twelve are controls: on `crm-tests`, `dedupe-steps` and `prometheus-escapes` the
graph has nothing to say after the sibling cut (the files are tests, or the only earlier work is
the same ask), so the line is empty and B is byte-for-byte A. They are kept because silence is a
statement: a graph that says nothing must cost nothing and change nothing. The threshold applies
to the nine cases that carry a line; the controls must stay identical, and if they do not, the
line is being inserted somewhere it does not belong.

`score.py` prints this rule against the numbers and says `MET` or `NOT MET`; it does not change
the rule. Cost is the sum of the `cost_cents` the adapter reported, and the comparison is B/A.

If it is not met, the conclusion is the one the threshold was written for: the knowledge line
did not change planning, and variant A (the pack without it, or the line's upkeep) does not earn
its place. A near miss is still a miss; the next step is a different question, not a re-cut
threshold on the same twelve cases.

## Limitations

- **The model has seen these tasks in training.** The docflow archive is public work, and
  `deepseek-flash` may recognise a task from its text. The replay measures a model with memory,
  not a naive planner.
- **No repository access in either arm.** Both arms get the task and the block only; they cannot
  open the files. A real executor would read the tree and might not need the line at all.
- **The archive's diff may have been imperfect.** `touched` is what the closed change actually
  wrote, not necessarily the ideal answer; a model can name a right file the change missed, and
  score that as a miss or an extra.
- **The predictor may be wrong.** Twelve cases, one run, one model, one temperature: the numbers
  are a signal, not a population estimate.
- **Two lines are an inventory, not a history.** On `iban-checksum` and `money-thousands` no
  earlier change touched the file, so the line names the component and the promise it serves and
  counts nothing. That is the graph being honest about a young file; it is also the weakest form
  of the line, and it is in the run on purpose.
- **The pack's history line is not historical.** Both arms see the records line as of now; only
  the knowledge line is cut at the change. On early cases that line can name a later record.
- **Code facts are current, not historical.** The cutoff filters archive claims only, as
  specified: the declared model and code facts still describe the project after the change.
- **`make.py` writes the box's knowledge index** while it builds each cutoff, and rebuilds it
  uncut at the end. That is a normal `pantheon know build`, not a repository change, but it is a
  side effect on the box.

## Status

Run on 2026-12-01: threshold **NOT MET**, because the metric was the wrong question — the prompt
hands the model the declared paths, and they already are the answer. `REPORT.md` carries the
numbers, the two attempts (2.79 ¢), and what the next test has to measure instead.
