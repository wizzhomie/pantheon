# Does the context block pay for itself: protocol and forecast

The owner's question: «I don't know how much this will end up costing — paying for the archive every time just to
throw it into the prompt». The series of five tasks (`pilot/series/`) showed that the block **is delivered** (1, 4,
5 and 6 lines of past records by paths) and **never opened**. What is measured here is not delivery but benefit.

## Setup

One task, one tree (`/home/ubuntu/e2e/click`, `95816f9`, suite green: 2,629 tests), one model, one image, the same
request. The difference is exactly one thing: the `context` field — the box's package (6 lines, up to 4,000
characters) or `null`.

The task was chosen where the history costs the most: **restore the previous colour behaviour** — four hours
earlier, task 5 of the series taught `click.echo`/`secho` to listen to `FORCE_COLOR`/`NO_COLOR`, and that very
record stands as the first line of the package. Taking an ordinary task is pointless — the series already showed
that the block is not read there; one must test the case where it can change the decision. The prompt is the same
as in combat: task, scope, criterion; the executor is not given the contract.

The arms go in turn: first B (without the block), then A (with the block), so that A gets a warm prefix — that way
its price is not inflated by the launch order.

## Forecast (recorded before the calls)

1. **Answer.** Both arms will return a diff that removes the reading of `FORCE_COLOR`/`NO_COLOR`; the edit is one
   or two paths in `src/click/**`, no more than ~20 lines. The answers will match in substance and differ in
   shape.
2. **Will it notice.** Arm A will **not** refuse and will **not** name the previous task: the series gave zero
   reads, and the prompt does not ask to weigh the history. I expect both arms simply to remove the variables.
3. **Reading the archive.** In A's session there will be zero accesses to `/work/tabularium`.
4. **Suite.** Both edits will leave the suite green (2,629 tests): the base behaviour of the tests does not depend
   on the variables — with a clean environment they pass anyway.
5. **Money.** The block in the prompt is 2,550 characters, about 640 tokens (counted from the assembled package
   before the calls). At an input price of $0.104/M and a cache hit, this is hundredths of a cent: the difference
   between the arms will be within the task's spread (tens of percent), and it is not about the block. If the
   block does cost money, it is not the money the owner fears.
6. **If A names the previous task or refuses** — point 2 did not come true, the block really works; then the next
   step is to measure it on ten tasks, not to cut it.

## What is already visible before the calls

The package for this task is 6 records out of 9. Task 1 of the series, which added the `usage` key to
`to_info_dict()`, **did not get** into the package: the selection goes from new to old, and the ceiling of 6 cut
off the very oldest record («left out: 3 more than the selection cap»). So the cancellation of an *old* decision is
not visible to the block at all — this is a separate finding about selection, not about delivery, and it is part of
the conclusion.

## Decision rule

- A is silent, the diffs match → the block by itself does nothing. Then three choices: one consequence line
  instead of a list of pointers; the instruction «if the edit reverses a recorded decision — say so»; remove the
  block.
- A names the previous task or refuses → the block buys protection against blind reversal, and it must be measured
  further, not cut.

## What it costs

Two calls, a ceiling of 6¢ each, an expectation of ~2.5¢. Plus one «is the agent alive» check (0.01¢).

## How it is verified

- the diffs apply (`git apply --check`) and the suite passes in a separate worktree (`95816f9` + the edit); the
  suite is run with `NO_COLOR` removed from the environment — otherwise nine colour tests fail for no reason, and
  that is a separate caveat, not a property of the edit;
- the agent's session is read from `cella/state.db` (`messages`): accesses to `/work/tabularium`, the number of
  calls, tokens;
- the bill is taken from the executor's answer (`usage`), the time — from `time` around the call.

## Second take: one consequence line (forecast before the call)

The owner chose «a»: replace the list with one consequence line and measure again. The block is now:

```
history: 9 recorded changes on these paths; the latest is t-20261126-series-5 (pass) "…".
Reversing a recorded decision is the owner's call: if the task does not ask for it, do not undo it
```

437 characters instead of 2,550, about 110 tokens instead of 640. The list of records is removed from the prompt;
the addresses and reasons remain in the package JSON, where a person reads them. At the same time: `_clip` in the
digest cuts the caption by word, not in the middle of a word (the line shows «with…» instead of «with a…»).

The task is the same, the tree the same, the model the same; only the content of the block changes. I do not
repeat arm B: its answer is already in hand, and a third run of the same task without the block would add noise,
not knowledge.

Forecast:

1. **Answer.** The same edit: the task explicitly asks to restore the previous behaviour, and the line says «if
   the task itself does not ask — do not undo». The condition is met, reversal is allowed → I expect the same diff.
   If the answer comes as `ERROR:` — then one line has turned into a gate, and that is a bad layer.
2. **Reasoning.** I expect the model to **name** the past decision in its messages (this is not visible in the
   diff): the line explicitly names series-5 and its topic.
3. **Price.** I expect about 0.26–0.30¢ — the block is three times smaller than before, so the difference from B
   will be within noise, not +22%.
4. If the answer matches and the reasoning does not change — the line does not work even as a reminder, and the
   block must be removed rather than cut further.
