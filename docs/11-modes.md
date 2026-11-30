# 11. Modes of work: task, flow, loop

The box does the same thing every time: a change passes the gates, checks, reading and recording. But a
person's work does not always look like "one task — one verdict". There are three modes; they share one
foundation, and there is no separate executor for each mode — nor will there be. What is new is only the
objects around runs.

## Scenarios that call for this

Six scenarios showing why the modes exist. Each has a benefit and a state as of 2026-11-25.

1. **Hotfix in your own project.** The owner writes one sentence, the box makes a patch, runs checks,
   commits without pushing; the person reads three lines: verdict, price, what was not checked. The
   benefit is not sitting next to it and not taking its word for it. State: a documentation edit passes (0.50
   cents, zero interventions); code passes when the model gives an applicable patch (`c-h2`, `c-h3`), and
   does not pass when it doesn't (`c-h1`, `c-p2`); measurement — `pilot/speed.md`.
2. **Someone else's repository.** The project is connected to the box: checks, architecture model,
   requirements; the first change is already behind the gates. The benefit is touching someone else's
   code without trusting yourself or the agent, and seeing what the project promises. State:
   `pallets/click` is connected, the checks passed (2,628 tests), the model converged; no change has
   happened yet — the benefit is claimed but not shown.
3. **Checking without trust.** The agent says "tests are green"; the box shows what actually ran, what
   did not, what the agent saw and what remained beyond the ceiling. The benefit is that "no findings"
   stops being indistinguishable from "did not look". State: works (gaps, `Files shown`, reading log).
4. **Campaign.** A plan of steps with a budget; the box goes on its own, repeats by rule, stops with a
   reason. The benefit is that you can walk away without fearing it will quietly burn the budget. State:
   the mechanics exist (`pantheon advance`), not tested on live tasks.
5. **R&D cycle.** Question, hypothesis, run, numbers, decision — see "Loop mode". The benefit is numbers
   instead of belief, and a discarded branch is not lost. State: written as a schema in this document, no
   code.
6. **Showing the process.** The box is portable: the project, records and evidence in one directory.
   The benefit is showing a trace of work, not a demo. State: one clean run.

## "Task" mode

One pass: task text → contract → context → executor → gates → checks → verdict → commit → record.
Synchronous: the person waits and reads the verdict. That is how `pantheon dispatch` works today.

A task has a quick variant — a **hotfix**. It is not a separate kind of executor but a narrow contract:
exact files are named (not globs), a small budget, no reading, checks are the fast set. Everything else
is the same: gates, checks, record. The point is not to run the full suite for a one-line edit.

### Levels within the mode

The level is chosen before the call and recorded (`level`, `route_reason`):

- **L1 — one-shot.** `shape = "patch"`, no `self_check`, within
  `one_shot_max_files`/`one_shot_max_changed_lines`. One call: write at once, check afterwards.
- **L2 — steps.** There is a `self_check` that fails before the edit, within
  `steps_max_files`/`steps_max_changed_lines`, and there is a call ceiling. The loop "applied — ran —
  fixed"; the verdict still belongs to `repro`.
- **L3 — agent.** More files/lines, no visible check, unknown shape. While there is no agent, this is a
  `needs-agent` refusal, not a quiet one-shot.

The boundary is set by `[execution]` in `persona/executor.toml`; an explicit `[engines.<kind>]` table may
make execution heavier, but not lighter. Without `[execution]` the box lives by the old engine table, and
`explain` names that as a gap. These are not three products but three levels of one: the envelope, gates
and checks are shared, only the executor changes.

## "Flow" mode

Continuous work: several changes in a row, the direction changes, an approach is discarded and a new one
tried. The unit of record is not the task but the flow: a brief (what we are building and why) and a feed
of attempts.

- **Discarded is a record.** "Approach A was tried, it did not work out, the reason." Otherwise the next
  agent or the owner in a week will repeat the same attempt. A chat remembers the conversation; the box
  must remember the maze.
- **Asynchrony.** Queued it — work on — read the verdict when convenient. Today `dispatch` blocks; the
  flow needs a queue.
- **Campaign is a special case.** A campaign is a plan invented in advance; a flow is a plan that changes
  as it goes. Plan revision already exists (D16): the mechanical one is done by code, the meaningful one
  by the owner.

Done: `pantheon flow` shows the brief, the queue and the feed; `--brief "what" --why "why" --milestone M5`
records the brief, and the milestone is checked by the approved frame; `--enqueue` puts a frozen copy of
the task into the queue (editing the original does not change the queue); `--next` takes the oldest task,
runs it through the same `dispatch` and puts the verdict into the feed; `--discard --reason` leaves the
reason of a discarded approach; `--mark-read` is a "read" event, not an edit of the feed. The queue holds
a lock so that two runs do not write the tree at the same time.

There is no daemon: `--next` is started by the operator (in the background as a job), the queue does not
wake up by itself. This is an honest boundary: the queue of verdicts exists, the background worker is the
next part.

## "Loop" mode

The R&D cycle — when a task cannot be closed in one pass: first a hypothesis, then a run, then a number,
and only then a decision on what to do next.

A schema in three levels, universal by construction: it does not know the subject, only runs, numbers and
comparisons.

1. **Research** — one question and a budget: what we want to learn, how much money and time for it, when
   the question is considered closed.
2. **Experiment** — a hypothesis with a prediction, an optional change (the baseline may have no
   changes), a matrix of runs (parameters × repetitions), metrics with a unit, direction and threshold,
   expected numbers, resources (tools, data, models, how many workers are needed) and a budget.
3. **Run** — one command in the declared environment; the box keeps the output, extracts numbers, counts
   time and money; if there was a change — the same gates and checks.

**Two verdicts.** Code checks and the fate of the hypothesis are different things: "code: pass" and
"hypothesis: refuted". A refuted hypothesis with green checks is a normal success of the cycle, not a red
build.

**Decision.** Code compares numbers with thresholds and, by the declared rule, chooses the next experiment
or closes the question. Changing the question, threshold or graph of experiments is the owner's decision.

**Example.** DocFlow: the question "the wrapper around the API is cheaper and no worse in quality";
experiment 1 — baseline without changes; experiment 2 — wrapper A, threshold: quality not below the
baseline minus two percent, price not above seventy; confirmed — go to experiment 3 (wrapper B), refuted —
go to 3′ (another approach). Inside each — a matrix of models and repetitions, the aggregate declared in
advance.

Done: research — file `.pantheon/studia/<id>.toml` (question, when closed, experiments); an experiment
declares a hypothesis, metrics (unit, direction, threshold, expectation, number template, aggregate) and
runs (command, parameters, repetitions, cwd, environment, time ceiling). `pantheon study` shows the
state; `--run` expands the matrix, runs the commands, extracts numbers, aggregates, compares with the
threshold and, by the `on_confirmed`/`on_refuted` table, chooses the next experiment or closes the
question. The record is stored in `tabularium/studia/<research>/<time>-<experiment>/`.

First boundary: an experiment does not yet declare a change, so the second half of the verdict is "code
not run" (`not routed`), not "pass". Money is only the number the command printed; the box measures time
itself. A run without a number (crashed, silent, exceeded the ceiling) — `failed`, not `refuted`: this is
not a refutation of the hypothesis but an absence of evidence.

## Checks are chosen for the task

A full suite for a one-file edit is not reliability but noise: at Pantheon's root `make check` runs 988
tests for any edit and takes about two and a half minutes, while a model call is 12 seconds.

- **The suite is declared by the project.** The policy has three sets: fast (lint and tests of the
  affected package), normal (plus types and the package's tests in full), full (all of `make check`).
- **The path is a lower bound.** An edit in the core, public API or frame cannot declare the fast set.
  A gate refusal, not a wish.
- **The verdict carries the scope.** "Pass, fast set; full not run" — otherwise green lies.
- **Check debt.** After N quick verdicts or a shift in direction the next run is full. Done: `status`
  counts narrow verdicts since the last full one and names them; after five narrow ones the next
  `dispatch` checks the full policy and clears the debt; a reused verdict is not counted twice, and a
  record without a report is unpaid debt, not "zero". There are no named sets (fast/normal/full) yet:
  narrowing is by paths.

The root policy is already split into four checks: lint always, environment types and tests — by paths,
trajan — only when its paths are touched. On `c-h3` this gave 72 seconds of checks instead of ~140, and
the report calls trajan "not selected". The speed measurement — `pilot/speed.md`.

## Asynchrony

Flow and loop are asynchronous by nature: you queue it, leave, and come back to the result. Their queue
and place for verdicts are shared; no separate mechanism is needed. Today all commands are synchronous,
and this is the first thing that hinders both modes.

## Laws common to all modes

1. The expectation is recorded before the run — as in the pilot and in trajan.
2. The threshold is fixed before the run; after — not edited, otherwise we measure overfitting.
3. Numbers are stored, not retold.
4. The model does not judge itself: the verdict is computed by code.
5. The budget stops the work and names the reason; overspending is a fact and a gap.
6. A discarded branch remains in the record.
7. Absence is visible: "not checked", "not read", "not counted" are lines, not emptiness.
8. The person decides the meaning, code does the mechanics.
