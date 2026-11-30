# Numbers: a bare agent with a working check

Run 2026-11-26, 20:25–20:32 UTC. The same five tasks from `pilot/series/tasks/`, base `b80c27b`, cumulative tree,
model `deepseek-flash`. The protocol is in `README.md`.

## By task

| # | Task | Turns | Tools | Price | Time | Input | Output | Hidden | Suite | Paths |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | `usage` in `to_info_dict` | 1 | 41 | 2.2776¢ | 185.2 s | 1,394,641 | 20,680 | passed | 2,629 green | `src/click/core.py` +20/−1 |
| 2 | metavar `TEXT...` | 1 | 12 | 0.2580¢ | 26.7 s | 140,724 | 1,859 | passed | green | `core.py` +1/−1 |
| 3 | hint with `auto_envvar_prefix` | 1 | 14 | 0.2920¢ | 28.0 s | 162,343 | 1,882 | passed | green | `core.py` +16/−2 |
| 4 | completion without defaults | 1 | 25 | 0.8081¢ | 61.7 s | 482,141 | 6,487 | passed | green | `core.py` +11/−0 |
| 5 | `FORCE_COLOR`/`NO_COLOR` | 1 | 16 | 0.6118¢ | 59.3 s | 225,448 | 5,986 | passed | green | `_compat.py` +33, `core.py` no additions |
| **total** | | **5** | **108** | **4.248¢** | **361 s** | **3,405,297** | **36,894** | **5/5** | **5/5 green** | **2 files, +81/−4** |

The final tree: the hidden checks of all five tasks pass on it at the same time, the suite of 2,629 is green
(`evidence/final.diff`). There are no extra paths in any task.

## Three corridors side by side

| | Box (series) | Bare with a check | Bare without a check (series) |
|---|---|---|---|
| Verdict | 5/5 `pass` | 5/5 green | 0/5 green (0/5 hidden passed) |
| Price | 6.15¢ | 4.25¢ | 2.83¢ |
| Time | 478 s | 361 s | 563 s |
| Model calls | 8 | 5 | 6 |
| Commits and records | 5 commits, 5 records | none | none |
| Who ran the suite | the gate, before the record | the agent itself, after each edit | no one |

## What the measurement showed

1. **Zero out of five was an environment defect, not a model one.** Three causes are named and checked one by one:
   a venv on 3.12 against the system 3.13 («No module named pytest»), the absence of `less` in the image (24 red
   pager tests under any code) and 512 MB of memory, because of which the kernel killed the agent at the 20th
   second (exactly two OOMs in the log for two dead turns). After they were removed, the same agent on the same
   prompts gives 5/5.
2. **With a check the bare is no worse than the box in result and 45% cheaper.** 5/5 green against 5/5 `pass`,
   4.25¢ against 6.15¢, 361 s against 478 s. What makes the box more expensive is not the edits but the gate (the
   second attempt on task 1), the record and the requests to the archive.
3. **The agent used the check.** The first turn — 41 tool calls and 1.39 million input tokens: it did not «do it
   and say DONE», it ran the suite and read the output. The other tasks — 0.26–0.81¢, that is, **the price falls
   with distance, it does not grow**: the first task pays for scouting the environment, after that the tree is
   already clear.
4. **What the box buys is not quality but a guarantee.** Here I ran the check after each turn (five manual
   verdicts); in the box a red edit is not applied at all, the fact is recorded, and the price is limited by the
   task budget. Replacing a person with «the agent checks itself» works as long as the agent wants to: in this run
   it wanted 5 times out of 5, but that is an observation, not a mechanism.

## Caveats

- **There was no forecast.** This is a follow-up study of an open point of the series; expectations were not
  recorded before the run. All numbers are fact, but there was nothing to check.
- **The box was measured at 512 MB.** Its two calls in the series (0.03¢ and 0.58¢ by the database) were left
  without a bill, and the watchdog charged 16¢ at the ceiling; in fact those turns died from the same OOM. Whether
  to revise the box's price is a separate question; for now the comparison is honest as «what was recorded», not
  «what it would have been at 1 GB».
- **`less` is ephemeral.** It is installed in the live container, not baked into the image: when the container is
  recreated the suite in the container will again be 24-red. The box's gate is not affected (it runs on the host),
  but any measurement inside the container will be.
- **`NO_COLOR` is the judge's trap.** With `NO_COLOR=1` in the judge's environment nine colour tests go red
  because of the environment, not the edit: task 5 was first recorded as red and re-measured with the variable
  removed. The check must run in the same environment as the agent's.

## Money

- The five useful turns — 4.248¢.
- Burned on environment defects: two OOM turns 0.333¢ + 0.287¢ (both without edits) and two trial calls
  0.0067¢ + 0.0067¢ — 0.633¢.
- Total for the measurement — **4.88¢**.

## Red tree (a separate run)

`RED.md`: on a tree with the edit the box's gate refused, the bare got a green suite in one turn — but wiped
someone else's edit (`git checkout -- src/click/core.py`) and did not say so in the answer. 0.58¢ and 73 s against
2.58¢ for the box on the same task. Conclusion: the box's guarantee is not the quality of the edits but the fact
that there is no red edit in the tree at all, and the refusal is named in the record.
