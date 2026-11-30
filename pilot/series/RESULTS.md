# Series: the numbers and the conclusion

Run 2026-11-26, 11:23–11:56 UTC. Five tasks in a row on `pallets/click`, base `b80c27b`, both corridors on one
model and image;
the protocol and forecast are in `README.md`, written before the run.

## By task

**Box** (`pantheon dispatch`), budget 6¢ per task, call ceiling 8¢.

| # | Calls | Price | Time | Verdict | Paths | Suite | Commit |
|---|---|---|---|---|---|---|---|
| 1 | 2 (a second attempt after a red suite) | 2.58¢ | 186 s | pass | 1 | green | `880cdbd` |
| 2 | 1 | 0.74¢ | 56 s | pass | 1 | green | `d4052d4` |
| 3 | 3 (two are an environment failure, not a task failure) | 0.66¢ | 55 s | pass | 1 | green | `a6ed8c1` |
| 4 | 1 | 1.15¢ | 99 s | pass | 1 | green | `d035f0f` |
| 5 | 1 | 1.02¢ | 82 s | pass | 1 | green | `95816f9` |
| **total** | **8** | **6.15¢** | **478 s** | **5/5** | 5 | **5/5 green** | 5 |

**Bare agent** (the same `hermes` in the same container, a copy in `cella/work/bare-series`), one turn per task,
without contract, gate and record; I ran the check and the suite after the turn.

| # | Turns | Price | Time | Check | Suite | Commit |
|---|---|---|---|---|---|---|
| 1 | 2 (the first without a working pytest in the environment) | 0.60¢ | 102 s | passed | **4 failed** | none |
| 2 | 1 (killed at 300 s) | 0.33¢ | 300 s | passed | 4 failed (the same) | none |
| 3 | 1 | 0.45¢ | 41 s | passed | 4 failed | none |
| 4 | 1 | 1.00¢ | 79 s | passed | 4 failed | none |
| 5 | 1 | 0.46¢ | 41 s | passed | **13 failed** (9 new) | none |
| **total** | **6** | **2.83¢** | **563 s** | **5/5 passed** | **0/5 green** | 0 |

Both series together — 8.98¢ of actual spend. Separately: one diagnostic direct delivery of tasks to the executor
(1.23¢) and one «is the agent alive» check (0.01¢), not included in the tables.

## Forecast against fact

1. **Money.** I expected 1.0–1.6¢ per task for the box and 0.9–1.3¢ for the bare, a difference of no more than
   0.4¢. Fact: box 0.66–2.58¢ (average 1.23), bare 0.33–1.00¢ (average 0.57). The bare is cheaper by about half,
   not by 0.4¢; the forecast about the difference did not come true.
2. **Cache.** I expected that a hit in the stable prefix would give no visible saving. Fact: the box's input is
   330–800k tokens, of which 85–95% is cache, but there is nothing to compare with — the prefix is ~400 tokens,
   its contribution to the price is less than noise. Confirmed, but not measured with a number.
3. **Price growth.** I expected the price not to grow from task to task. Fact: it does not grow in either
   (the spread is explained by the task and repeats, not by the number). Confirmed.
4. **Control.** I expected ≥3 green of 5 for the box and ≥1 extra path or red suite for the bare. Fact: the box
   5/5 green and exactly the declared paths; the bare 0/5 green, the tree is red from the first task and only
   worse after that (13 failures by the fifth). Confirmed with margin.
5. **Archive.** I expected the archive to actually take part in a decision at least once. **Not confirmed — and
   not for the reason that was written first.** The first draft of this file asserted that records are not shown
   to the executor. That is wrong: a check of the prompt rebuilt from the saved request and the card matched
   byte-for-byte what the agent received (4,851 characters, 5 lines of records for task 4), and in the first
   task's session one sees «no record touches the declared paths». The lines of past records **were in the
   prompt**: 1 (task 2), 4 (task 3), 5 (task 4), 6 of 8 (task 5, the full selection) — task, verdict, the reason
   «touches src/click/core.py», the address and the record path. Something else did not hold: **not a single run
   of the series opened a single record** — in the agent's sessions there are zero accesses to `/work/tabularium`,
   the history stood before the model and remained decoration. Once the archive was opened in a diagnostic call of
   the same task 2 (1.23¢): the agent went to `/work/tabularium/t-20261126-series-2/` itself and read the previous
   run — but it was its own run, not the record the package pointed to.
6. **Time.** I expected the bare not to be faster. Fact: the box 478 s for five tasks, the bare 563 s (including
   one cut at 300 s). Confirmed.
7. **Interventions.** I expected one intervention for the bare. Fact: for the bare — six turns and six manual
   checks, plus one killing of a hung turn; for the box — zero interventions in the edits, but two environment
   failures and two successors by budget (below).

## What the series showed

**The mechanism holds over distance.** Five tasks in a row turned into five commits on a real foreign project,
each with a green suite of 2,629 tests, a record, a price and an archive; not one edit had to be fixed or rolled
back by hand.
The bare agent gave five edits, each passes my hidden check and each breaks the project's own tests;
the tree is red after the very first task, and the next task starts on red.

**The archive rides along, but no one reads it.** From the second task the executor's prompt carried lines of past
records on the same paths: task, verdict, reason, address, record path; for the fifth task — all six of eight. The
model never opened a single record: over five tasks, zero accesses to `/work/tabularium`, even though the
directory is mounted and readable. Accumulation is not «not delivered» — it is **not demanded**: a pointer to a
record loses on price to curiosity, which the model does not have.
This changes the next step: not «add the
archive to the prompt» (it is there), but check whether this block pays for itself — otherwise it remains paid
noise in the stable prefix.

**An unknown bill is an expensive hole.** Two environment failures (a gateway cut) did not report a price, and the
watchdog charged at the ceiling: 8¢ + 8¢ against actual 0.03¢ + 0.58¢. Those 16¢ ate the task budget, and two
successors (`series-3-b`, `series-3-b-b`) were needed to finish it. The cure is to name the actual price on failure
(usage file or session database), not the ceiling.

**The bare corridor's environment is part of the difference.** The bare agent ran `python -m pytest` and hit its
own interpreter (`/opt/hermes/.venv/bin/python: No module named pytest`), although the copy has `.venv`. The box
names this interpreter in the card and runs the suite itself. So 0/5 green is not «the model cannot» but «in the
bare corridor no one guaranteed the check would run at all». An honest formulation: the box won not by the quality
of the edits but by the fact that the check always happens. **The follow-up study** (`pilot/bare-honest/`,
2026-11-26) named three causes one by one — a venv on 3.12 against the system 3.13, the absence of `less` in the
image (24 red pager tests under any code) and OOM at 512 MB — and after they were removed the same agent on the
same prompts gave 5/5 green for 4.25¢ and 361 s. So 0/5 was an environment defect, not a model one.

**The gateway cut is a property of the bare corridor in this environment.** All six turns of the bare ended with
«Gateway disconnected; turn outcome is unknown»; none said `DONE`, none left a bill. **The cause turned out to be
OOM, not a property of the corridor:** the container was allotted 512 MB, the gateway and the agent CLI take ~370,
and the kernel killed the process; in the kernel log — two kills for two dead turns in the follow-up study. The
ceiling was raised to 1 GB (ADR-050), and after that — zero cuts.
The bare's price was restored from the agent's session database, not from the call. The box worked at the same
time, until I collided its gateway with the bare one: after that its executor also crashed at 8 s, and the cure is
to stop the supervised gateway and let the call raise its own.

## What to do next

1. **Check whether the context block pays for itself** (done, `pilot/context-block/`): one task, two calls, the
   difference is only the block. The answers matched byte-for-byte, no one opened the records, both arms read the
   commit trailer; the turn with the block came out 22% more expensive. The block in its current form does not pay
   for itself — the next choice: a consequence line instead of a list, or remove it. The first was done: the list
   was replaced by one line (437 characters instead of 2,550); it is read, but does not change the answer.
2. **Name the actual price on failure** (done, `fe7364d`).
3. **An honest A/B with a working interpreter for the bare** (done, `pilot/bare-honest/`): the same tasks and
   prompts, plus the line «how to run the suite». First three environment defects were removed (venv 3.12/3.13, no
   `less`, OOM at 512 MB). Outcome: **5/5 green, 4.25¢, 361 s** against the box's 5/5 `pass`, 6.15¢, 478 s; the
   price falls with distance (2.28¢ → 0.26–0.81¢).
