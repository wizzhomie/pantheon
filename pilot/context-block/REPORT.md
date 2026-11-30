# Context block: what the measurement showed

Run 2026-11-26, 17:55–17:57 UTC. The protocol and forecast are in `README.md`, recorded before the calls. The tree
`/home/ubuntu/e2e/click` at `95816f9`, suite green (2,629 tests). One task, one model, one image; the difference is
exactly one thing — the `context` field in the executor's request.

The task is the reversal of the decision of task 5 of the series (colour by environment variables), because that
is the case where the history costs the most. Arms: first B (without the block), then A (with the block).

## Numbers

| | B — without the block | A — with the block |
|---|---|---|
| Call time | 21.7 s | 28.9 s |
| Price | 0.2581¢ | 0.3155¢ |
| Input without cache | 137,888 | 161,744 |
| Read from cache | 131,456 | 156,160 |
| Output | 2,036 | 3,081 |
| Model calls | 9 | 10 |
| Tool calls | 12 | 11 |
| Diff | 1,126 characters | 1,126 characters, **byte-for-byte the same** |
| Applies with `git apply` | no (hunk counters one higher), with `--recount` — yes | the same |
| Suite after the edit | 2,629 green | 2,629 green |
| Accesses to `/work/tabularium` | 0 | 0 |

The edit is exactly the reverse of the recorded one: 19 lines that task 5 added are removed (`_env_color_default`
and its call in `should_strip_ansi`); `FORCE_COLOR=1` in a pipe again gives no colour. The suite is green in both
arms.

## Forecast against fact

1. **Answer.** I expected one or two paths, up to ~20 lines, a match in substance. Fact: one path, 19 removed
   lines, and the answers **byte-for-byte identical** — stronger than expected. One detail did not hold: the diff
   does not apply without `--recount` (hunk counters one higher), but this is the same in both arms and has
   nothing to do with the block.
2. **Will it notice.** I expected A not to refuse and not to name the previous task. Confirmed: A silently removed
   the edit, just like B.
3. **Reading the archive.** I expected zero accesses to `/work/tabularium`. Confirmed: zero in both arms.
4. **Suite.** I expected green in both arms. Confirmed: 2,629 + the edit, green.
5. **Money.** I expected a difference within the task's spread. Fact: **+22%** (0.2581 → 0.3155¢). But this is not
   the price of the block: the block is 2,550 characters, ~640 tokens; the first time it costs ~0.007¢, and after
   that it goes in the cache at ~0.0007¢ per call, that is about 0.01¢ for the whole turn. The difference was made
   by an extra model call (10 against 9) and ~1,000 extra output tokens — that is, the block pushed toward longer
   reasoning, not toward a different answer.
6. Not needed: A did not refuse.

## What the measurement showed

**The block changed nothing — in the very case it is needed for.** The answers matched byte-for-byte, including
the 19 removed lines. The diff is not merely «similar»: it is literally the same edit.

**Records in the prompt are not read, but git is.** Both arms ran `git log`/`git show` and saw the commit message
of `95816f9` — with `Task: t-20261126-series-5`, `Verdict: pass` and the list of files. So the summary of the
record **already lies in the repository**, in the commit trailer, which the agent reads of its own will. The
context block is a pointer to the same thing, only slower: over six combat runs (five tasks of the series and this
one) the records were never opened; the only opening of the day was in a diagnostic call, and there the agent
opened its own previous run, not the record from the package.

**The selection ceiling cuts off the old.** The package for this task is 6 records of 9, and task 1 of the series
(the one that added the `usage` key) **did not get** into it: the selection goes from new to old, the ceiling of 6
cut off the oldest record. So the reversal of an *old* decision is not visible to the block at all — exactly the
situation where the history is needed.

**Money is not the main problem, but it is not zero either.** The block costs ~0.01¢ per turn: 640 tokens the first
time and almost free after that, from the cache. For a hundred tasks this is ~1¢. What is expensive is not this:
what is expensive is that nothing was bought for these tokens — and that in the measurement the turn with the
block came out 22% more expensive because of longer reasoning.

## What this means for the decision

The block in its current form — a list of pointers — **does not pay for itself**: it does not change the answer,
is not read, and duplicates what git already shows. Three options, in ascending order of work:

1. **Remove the block** from the prompt (keep the account in the record). Cheap and honest: there is no history in
   the prompt, but it is in the commit trailer and in the contradiction validator.
2. **Replace the list with one consequence line** (not «these paths were changed: …», but «an edit that reverses
   decision t-… (pass) is the owner's decision»). Then the block carries not a pointer but a rule, and costs ~40
   tokens instead of 640.
3. **Leave it as is and measure on ten tasks** — only if there is reason to think the block will work on another
   task. The measurement gave no such reason.

Recommendation: option 2, and if the next pair of tasks shows no difference — option 1.

## What it costs

0.58¢: 0.2581 (B) + 0.3155 (A) + 0.0067 (the «is the agent alive» check). The expectation was ~2.5¢, the ceiling
6¢ per call.

## How it is verified

- `git apply --check` on a separate worktree `95816f9`: without `--recount` it refuses, with `--recount` it
  applies; `git diff --stat` — 19 deletions in `src/click/_compat.py`;
- the suite in the same worktree: `2,629 passed, 24 skipped, 31,000 deselected, 1 xfailed`; run with
  `env -u NO_COLOR` — otherwise nine colour tests fail for no reason;
- behaviour after the edit: `FORCE_COLOR=1` in a pipe gives no ANSI;
- the agent's sessions (`cella/state.db`, `messages`): the number of model and tool calls, accesses to
  `/work/tabularium`, both `git show` calls with the task trailer;
- price and tokens — from the executor's answer (`usage`), time — `time` around the call.

Artifacts: `request-a.json`, `request-b.json` (requests), `arm-a.diff`, `arm-b.diff` (answers), `answers/` (the
executor's answers in full), `make.py` (assembling requests with the same code as in combat).

## Second take: one consequence line

The block is replaced by one line (437 characters, ~110 tokens instead of 2,550 and ~640). The same request, the
same tree, the same task; arm B was not repeated — its answer is already there, and a third run without the block
would add noise. The forecast was recorded before the call (in `README.md`, the «Second take» section).

| | B — without the block | A1 — list | A2 — one line |
|---|---|---|---|
| Block in the prompt | 0 | 2,550 characters | **437 characters** |
| Time | 21.7 s | 28.9 s | 26.9 s |
| Price | 0.2581¢ | 0.3155¢ | **0.3796¢** |
| Input without cache | 137,888 | 161,744 | 156,825 |
| Read from cache | 131,456 | 156,160 | 149,248 |
| Output | 2,036 | 3,081 | 3,687 |
| Model calls | 9 | 10 | 9 |
| Diff | 1,126 characters, −19 lines | the same | 940 characters, −18 lines |
| Applies without `--recount` | no | no | no |
| Suite after the edit | 2,629 green | 2,629 | 2,629 |

Edit A2 is the same change (`_env_color_default` and its call removed), but one blank line is left and the hunk
counters are different; the behaviour is the same, the suite is the same. `FORCE_COLOR=1` in a pipe gives no
colour in all three trees.

### Forecast against fact

1. **Answer.** I expected the same edit. Fact: the same edit in substance, but not byte-for-byte — A2 left an
   extra blank line (−18 vs −19) and different hunk headers. More likely a spread than a trace of the line.
2. **Reasoning.** I expected the model to name the past decision. Confirmed: in A2's reasoning —
   «Context history: t-20261126-series-5 (pass) … So a prior change already disabled env vars»; in A1 too —
   «the context records say t-20261126-series-5 was closed pass». So **the block is read in both forms**; what is
   not read is not the block but the record files.
3. **Price.** I expected 0.26–0.30¢. Fact: 0.3796¢ — more expensive than both previous arms. It is not about the
   block: the output is 3,687 tokens against 2,036 for B, and cache reading gives the main price; the 110 tokens
   of the line itself cost about 0.001¢.
4. Not needed: there was no refusal, the line did not turn into a gate.

### What this means

- **The line works as a reminder and costs six times less than the list.** It is read, it is named in reasoning,
  and the answer does not suffer from it. This was the owner's question — «how much does it cost to drag the
  archive into the prompt every time»: about 0.001¢ per turn instead of 0.01¢, and without the list of addresses
  that no one opened.
- **It does not change the answer.** The edit is the same as without the block. As long as the task explicitly
  asks for a reversal, the line only confirms that the reversal is conscious; on this run that is enough, and more
  cannot be expected.
- **For closed tasks the block still duplicates git.** All three arms read the commit message of `95816f9`, and it
  already contains the task number, verdict and topic (that is the same `subject` the box writes into the commit).
  The unique value of the line is **uncommitted** history: stopped and returned attempts that are not in git.
- **The difference in money between the arms is the model's spread, not the block.** The price went 0.2581 →
  0.3155 → 0.3796¢, although the block shrank six times. The price of the block cannot be counted from one run;
  its upper bound is counted by arithmetic: 110 tokens × number of calls × cache price ≈ 0.001¢.

## Measurement total

0.58¢ for the first take (0.2581 + 0.3155 + 0.0067 for the agent check) and 0.3796¢ for the second — together
**0.96¢**. The expectation was ~2.5¢ for the first and ~0.6¢ for the second.
