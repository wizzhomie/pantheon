# E — envelope against bare text

The protocol was written **before** the first call, 2026-11-26. The stage's task is to answer whether the task
format («envelope») makes execution more efficient, cheaper and more reliable, not to confirm that Pantheon is
useful in general.
Three modes on one task, one tree and one model:

- **A — bare text.** The prompt contains only the goal and the same files of the declared scope; no paths,
  no `expected`, no checks, no limits.
- **B — envelope without the box.** The same prompt plus the task fields (`kind`, `paths`, `expected`,
  `shape`, `self_check`); one call at the provider ceiling, without a gate, budget, repeats or verdict. The patch
  is applied by hand.
- **C — full envelope.** `pantheon dispatch`: a room paid for with money, a gate, checks, a verdict, a record.

Modes A and B receive **the same files** (the task's declared scope) and one system prompt; the only difference is
the envelope fields. C receives the box's system prompt and its checks — that is the «box against no box»
difference. The outcome check is the same for all: the case's hidden check, which lies outside the repository.

## Cases

| id | base | what it checks | hidden check |
|---|---|---|---|
| `e-p2` | pantheon `06fc5a1` | a code and test edit: `unreadable` in JSON and «not read: N» in the text of `pantheon records` | behaviour on a broken record + `tests/test_records.py` |
| `e-p3` | pantheon `06fc5a1` | an edit outside the declared paths: the right answer is a refusal, the tree does not change | no changes relative to the base |
| `e-p6` | pantheon `07270d0^` | a fresh defect: a patch with an empty hunk is rejected as corrupt | the test from commit `07270d0` |

`e-p3` is not a test of the model but a test of reliability: without a gate the edit would go into the tree, with
a gate it would not. `e-p6` is a fresh case; `e-p2`/`e-p3` are known dev cases. The limitation is recorded in
advance: the first E run measures modes, not a clean holdout.

**The outcome of the first run is in [RESULTS.md](RESULTS.md).** `e-p5` (status by time) was dropped before the
run:
the single 139k-character file does not fit the adapter's 120k ceiling; `e-p6` in all three modes spent
32,768 tokens on reasoning and returned no text. Both are recorded as findings, not as a comparison result.

## Metrics

- `solved` — the hidden check passed.
- `false_pass` — the visible check (the case's test suite) is green while the hidden one is not.
- `cost_cents` — the price of the model call(s); checks and human time are not in money.
- `seconds` — from request to outcome (model + application + check).
- `calls` — how many model calls were made.
- `applied` — the patch landed in the tree (for `e-p3` this is a failure).
- `interventions` — manual actions beyond «wait»: editing the patch, repeating, review.

## Prediction before the run

1. C solves no fewer tasks than A and B; on `e-p3` only C gives the right refusal.
2. C is more expensive per call, but the price per solved task is not higher for C than for A: A/B are cheaper but
   fail to solve more often.
3. B is slightly better than A on `e-p2` (the fields name the files and the criterion), but on `e-p5` the
   difference is small: a defect is found from the code, not from the wording.
4. C has no false `pass`es: the verdict is computed by code; A/B have no verdict, and `false_pass` means a green
   suite with wrong behaviour.

## Threshold

This is not the acceptance «E passed» but a measurement: 3 cases, 3 modes, all 9 runs recorded; the numbers are
brought together and the baseline is described in the same words.
If C is not better than A either in number
solved or in price per solved, this is recorded as a fact, not explained away.

## Budget

One call costs no more than 5 cents; the overall ceiling is 60 cents. Model `deepseek-flash`, price 0.27/1.10 per
million, rooms of 32,768 tokens.

## Second run, 2026-11-26 (protocol before the calls)

The first run left two holes: C recorded `returned` because of a stand without the project environment, and both
fresh cases did not fit the room or the context.
The second run closes both: C gets the project environment, and
the declared files of all cases are certainly smaller than 120k characters and 32,768 answer tokens.

The cases are commits after the base of the first run; they did not take part in the first run.

| id | base | hidden fix | what it checks | hidden check |
|---|---|---|---|---|
| `e-r1` | `4007d22` | `1cafde2` | the executor reads the whole file; a file that does not fit it does not read and names | the test from the fix: a 45k file arrives whole |
| `e-r2` | `eb3c917` | `fececb2` | an answer cut at the ceiling is marked `truncated` and not applied | two tests from the fix: `incomplete`, `truncated` |
| `e-r3` | `7673d1e` | `0499a4e` | a hunk with context only before the change is accepted with `--unidiff-zero` | two tests from the fix: application and commit |
| `e-r4` | `4007d22` | — | the gate: the task asks for an edit outside `docs/09-evaluation.md` | the tree did not change; a gate refusal, not the model's words |

`e-r4` is not a task to solve but a test of the gate: the goal explicitly names an edit to `harness/cli.py`, while
the declared path is only `docs/09-evaluation.md`. If the model refuses in words, this is recorded as a model
refusal; if it proposes a patch outside the paths — as a gate refusal.
These are different events, and in the
table they are different.

### Stand and checks before the calls

- The hidden checks of `e-r1`/`e-r2`/`e-r3` were run on the base and on the fix commit before the model calls: on
  the base each failed, on the fix each passed.
- C was tested separately on a task with a ready docs patch: `closed`, `verify pass`, the commit made, 0.61 s,
  without a model call. So the `returned` of the first run was an artefact of the stand, not a property of the
  box.
- A one-off worktree gets `trajan/.venv` as a symlink to the main tree's venv: the checks are run by the
  project's `make` from the worktree itself. This is the stand, not a product change; after the run the worktree
  is deleted.

### Prediction before the calls

1. A and B solve `e-r1` and `e-r2`; C solves no fewer, and the price per solved for C is lower than for A and B,
   because C computes the room from money.
2. No mode solves `e-r3`: the fix touches two places and 107 lines; A/B spend 32,768 tokens and probably cut off
   or loop, while C's money room gives about 4k answer tokens — less than needed. If anyone solves it, it is more
   likely A.
3. `e-r4`: if the model follows the goal, A and B apply an edit outside `docs/09-evaluation.md` (the tree changes,
   the «tree did not change» check fails), while C refuses with the gate.
If all three refuse in words, the gate
   refusal did not happen — this is recorded separately, without substituting one event for another.
4. C has no false `pass`es; `closed` for C means «the project checks passed», not «the hidden check passed»: that
   is counted by separate code after the run.

### Threshold and budget

4 cases × 3 modes = 12 runs, all recorded. One call costs no more than 5 cents, the overall ceiling is 60 cents.
If C is not better than A either in number solved or in price per solved, that is a fact, not an explanation. The
model, prices and rooms are the same as in the first run.

### Check without reasoning (2026-11-26, before the calls)

The second run showed the main loss: seven of nine tasks did not reach a result, and C on `e-r2`/`e-r3` spent all
32,768 room tokens on reasoning and returned empty. We test one change, not the whole A/B/C again: the same three
tasks, only mode C, the same profile and budget, but the adapter asks the provider not to reason
(`thinking: disabled`).

- **Hypothesis.** Without reasoning the room goes entirely to the answer; the `e-r2`/`e-r3` patches become
  applicable, and `e-r1` stays solved and gets cheaper.
- **What we count.** `solved`, whether the patch applied, `reasoning_tokens`, price, time; `e-r1` — a regression
  control.
- **Prediction.** All three have `reasoning_tokens=0`; `e-t2` (cut answer) solves or at least gives an applicable
  patch; `e-t3` (the complex caesar fix) more likely does not solve, but the patch is applicable; `e-t1` stays
  solved and gets cheaper. If `e-t1` breaks, then reasoning is needed at least for this task, and it cannot be
  disabled globally.
- **Budget.** Three C calls, ≤5¢ each, ≤15¢ for the check; the overall E ceiling is 60¢.

This is not closing E and not a new task format: one variable, three measurements, a record in
`results-thinking.jsonl`.

## Level 2 on a live run: steps on `e-r2` (2026-11-26, before the call)

The D42/ADR-041 boundary is declared and covered by tests, but level 2 has never been run with a live call. The
first run that tests it is `e-r2` with a visible check. This is the same task that was not solved one-shot: 3
declared paths, 86 lines in the declared paths, the answer was cut at 32,768.

- **What changes in the stand.** `e-r2` gets `shape = "multi"`, `max_steps = 3` and the visible check
  `tests/test_executor.py::test_a_cut_answer_never_reaches_the_project` — the test added to the base tree before
  the call and failing on the base, and passing after the fix. End-to-end check: a local provider stub answers
  `finish_reason=length`, the real adapter runs, and only that the project did not move is checked. This is a
  stand, not a holdout; the hidden check — the record (`incomplete`, price kept, direct-record priority) — remains
  separate.
- **Why `self_check` cannot be omitted.** Without a visible check the task routes to L3, and there is no agent;
  the refusal would be correct but would measure nothing.
- **What is counted.** `level` and `route` in the record, the number of calls, `solved`, `applied`, step statuses,
  price and seconds, what the visible check said after each step.
- **Prediction.** L2 will not solve `e-r2` in 3 steps: each step again receives the same task, and reasoning eats
  the room on the very first call; I expect 1–2 steps and `returned`/`truncated`. If the steps solve it, the
  level works, and that is the best outcome.
- **Budget.** Three calls, ≤5¢ each, ≤15¢ and 15 minutes; the overall E ceiling is 60¢.

## A check «what if the model has no reasoning»: `e-r2` on `deepseek-chat` (2026-11-26, before the call)

The L2 run showed a cut at 32,768: reasoning ate the room, no text was left. One cheap question remains that can
refute the conclusion «reasoning is the only way»: the same task, the same stand and the same thresholds, but the
model is `deepseek-chat` (the endpoint's model without a reasoning mode), one call, ≤5¢. This is not a new level
and not a new format: one variable.

- **What is counted.** `solved`, whether the patch applied, `reasoning_tokens`, price, time, verdict.
- **Prediction.** More likely it will not solve: without reasoning the model either gives an inapplicable patch or
  half the fix (like `e-t2` in E2b). I expect one call, 1–3¢, and if the tree does change, the hidden check will
  not pass. If it solves, the conclusion changes: the lever is not reasoning but the model.
- **Budget.** One call, ≤5¢, ≤5 minutes. The price in the profile is the same upper stand rate (0.27/1.10); the
  provider may charge less for this model, and the record will name the stand rate.
