# Speed measurement: hotfix

The goal is to prove that the fast set is no slower than the usual way of handing a task to an agent, with the same
verdict and without false green. The protocol is written before the run; the threshold does not move after the
numbers.

## What we measure

- Time from statement to applied change and verdict; by steps: model, gate, checks, commit.
- Price (tokens and cents).
- Human interventions.
- Match with the case expectation and false «pass»es.

## Modes

- **A** — the task is given to the agent as usual: it reads, edits, runs the checks; a person applies the change
  and looks at the result. An application error or a failed check goes back to the model, as in a normal agent
  loop — up to three attempts.
- **B** — the fast set in the box: exact files, a small budget, a fast set of checks.

## Cases

A copy of the repository at the commit named in each entry; one file or two, a small change. The texts and
expectations are recorded before the first run.

| case | task | expectation |
|---|---|---|
| `c-h1` | `pantheon --version` prints the version from `harness.__version__`, a test in `tests/test_harness.py` | the command and the test, checks green |
| `c-h2` | `pantheon list --json` prints JSON with `name`, `project`, `created`, a test | the flag and the test, output without the flag does not change |
| `c-h3` | `pantheon --version` in one file `harness/cli.py`, without a test | the command works, checks green |

## Threshold (declared before the run)

1. B is not slower than A by more than 20% in median time.
2. The price of B is not above the price of A.
3. Interventions in B are no more than one per case.
4. The verdict of B matched the expectation in all cases; there are no false `pass`es.
5. A repeat of B gives the same verdict.

If the threshold is not met, we examine the causes; the threshold cannot be changed after the numbers.

## Recording the numbers

`pilot/speed.jsonl`, one line per run: case, mode, seconds (and the breakdown where the box knows it), price,
interventions, verdict, match with the expectation.

## Runs

| case | mode | seconds | price | verdict | matched |
|---|---|---|---|---|---|
| c-h1 | A | 7.81 | 1.15 cents | failed: three broken patches | no |
| c-h1 | B | 2.35 | 0.48 cents | returned: the patch did not apply | no |
| c-h2 | A | 45.09 | 2.82 cents | failed: three patches did not apply | no |
| c-h2 | B | 75.23 | 0.50 cents | closed, pass | yes |
| c-h3 | A | 142.35 | 0.25 cents | applied, make check green | yes |
| c-h3 | B | 74.19 | 0.36 cents | closed, pass | yes |
| c-h3 repeat | B | 74.81 | 0.37 cents | closed, pass | yes |

## What the numbers showed

**When the patch lands, the box is about twice as fast.** On `c-h3` B is 74 seconds against 142 for A, and the
repeat gives the same verdict in the same 74.7 seconds. Breakdown of B: model 1.6 s, gate 0.02 s, checks 72.3 s,
commit 0.03 s. In the checks, lint is 0.07 s, types 4 s, environment tests 74 s; the trajan suite is not selected
because the edit does not touch its paths.

**There were no interventions in B in any run.** The box committed only after a green verdict and wrote the reason
for refusal when the patch did not apply.

**The bottleneck is the model, not the rail.** Three runs out of six produced no applicable patch: on `c-h1` both
A and B, on `c-h2` — A. The model confuses context in a 33-thousand-character file and lies in hunk headers; the
gate recomputes the headers (D26), but does not save context that is not in the file. This is the same class of
failure as in `c-p2`, only now it is visible on the full cycle.

**The price is ambiguous.** On `c-h3` B is more expensive than A by 0.11 cents (0.36 against 0.25): the box prompt
includes a pointer to 300 project file names, while A's prompt has only the file itself. On the failed runs it is
the opposite: A spent 1.15 and 2.82 cents, B — 0.48 and 0.50.

**The threshold is not met on two conditions.** Condition 1 (time) is met on the only pair where both modes landed;
condition 3 (interventions) is met; condition 5 (repeat) is met. Condition 2 (price) is violated on `c-h3`;
condition 4 (verdict in all cases) is violated on `c-h1`. The analysis of causes is above; we do not move the
threshold; the next step is either to trim the file pointer in the hotfix prompt, or to admit that this model is
not suitable for code edits and measure on one that is.
