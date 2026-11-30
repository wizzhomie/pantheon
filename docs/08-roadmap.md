# 08. Implementation Roadmap

The order differs from §8 of the concept: inside "Stage 1" the work goes from what already exists to
what does not. The reason is simple — the verification contour is written and measured, while the
orchestrator and the box are not; starting with the unverified and ending with the verified would mean
carrying risk into the most expensive moment.

## Stage 0. Architecture Discovery (documentation)

**Output:** this documentation, ADR-001…030, the risk register, the MVP specification, the evaluation
strategy.

**Closed when:** decisions D1–D10 are accepted or explicitly rejected; no object has two owners; the
MVP criteria are declared.

**Closed 2026-11-25:** the output exists in full, object owners are not duplicated, the criteria are
declared in [07-mvp.md](07-mvp.md). D4–D10 were confirmed by the owner in one go (rather than left as
"recommended, awaiting confirmation"), the decision table and the ADRs were brought into one place:
ADR-003 was moved to "Accepted", the status of the others did not change. A discrepancy was fixed
along the way: ADR-005…012 were "Accepted", while the decision table kept them pending.

---

## Stage 1. The Box and an End-to-End Slice

**1.1. Box format.** `pantheon new|up|down|status`, `castrum.toml`, compose, profile, mounting.
*Closed when:* a box is created on a copy of the repository and `status` shows the project, the policy
and the requirements without starting Augustus.

**1.2. Trajan as a component.** trajan is invoked by a box command: change + policy → report.
*Closed when:* the report is machine-readable and the verdict matches a direct run of trajan on the
same change.

**1.3. Caesar as the gates.** Contract, attempt, artifacts, refusal when a change goes outside the
declared paths.
*Closed when:* an attempt to write outside the contract is rejected by the environment and recorded as
a refusal.

**1.4. Aurelius as a check.** `architecture.toml` + a deterministic check on top of the existing
boundary tool.
*Closed when:* on three repositories (one of them trajan) the check gives a reproducible result, and
on a known-correct model — zero violations.

**1.5. Augustus in the contour.** Task, routing by table, calls to 1.2–1.4, event recording, acta.
*Closed when:* a task goes the way "text → contract → execution → verdict → record" and the scenario
repeats twice with the same outcome.

**1.6. MVP acceptance.** The scenario from [07-mvp.md](07-mvp.md), eight criteria.
*Closed 2026-11-24:* the scenario was walked on a clean clone, all eight criteria were met after a
re-run; the records are in the shift handoff (`memory/handoff.md`) and in the boxes `/tmp/mvp-*`. The
eighth criterion was closed together with the executor (1.7), which appeared later than the rest.

**1.7. Executor.** `persona/executor.toml`, the protocol "task on stdin — patch and price on stdout",
budget, protection against writing past the gates, a reference API adapter and recording tokens with
money.
*Closed 2026-11-24:* a task without a patch went the way "text → executor → gates → verdict →
record"; a live run of `deepseek-flash` recorded 0.41 cents and 11 921/406 tokens in the
`task.executed` event. The eighth acceptance criterion is closed. Protocol — [10-executor.md](10-executor.md).

**What this proves:** the box is a working unit, not a diagram; each contour is useful on its own.

**1.8. Reviewer.**
*Closed 2026-11-24:* the same box agent reads the change, only from the other side of the contour:
`pantheon verify --review` passes a reviewer command to Trajan (`trajan.llm.command:from_env`),
`bin/pantheon-review` puts the system prompt and the diff into the container and returns the answer in
the form of `LLMResponse`, and Trajan anchors every finding to the repository. The reading bill is
written next to the run (`review-usage.jsonl`) and lands in the record, the acta and `status`. Live
run: a small change that neither the tests nor the linter see — 3 findings, all confirmed,
`pass_with_conditions`, 11 107+1 029 tokens, 0.08 cents; `dispatch --review` — `pass`, `closed`,
"read by deepseek-flash", 0.02 cents.

*What reading brings (measurement 2026-11-24, clone `trajan`, the box's agent):* a new public function
with a mismatch between docstring and code, without protection against division by zero — 3 findings,
all confirmed by an anchor (it returns `int` with a `float` annotation, the docstring promises tenths,
`ZeroDivisionError` when `total == 0`), `pass_with_conditions`, 0.095 cents with green checks; an edit
of two comments in an existing module — 0 findings, `pass`, 0.16 cents; a note in `docs/` — 0 findings,
`pass`, 0.016 cents, and of the checks only lint and the floor remained. Price does not follow value:
the cheapest reading found three defects, the most expensive found none. Reading pays off on a change
that introduces behaviour and pays nothing on comments and documentation — so it is worth reading by
paths, not always.

**1.9. The reader is declared by the box.**
*Closed 2026-11-24:* `persona/reviewer.toml` (`enabled`, `model`, `max_cents`) — the same way the box
declares the executor; `pantheon new` lays down a disabled example, `status` prints the `reviewer`
line, `dispatch` and `resume` read the file, and `--review`/`--no-review` override it for one run. The
reading ceiling does not cancel a call that has already happened; it names it as a gap.
Tests: `tests/test_reviewer_profile.py` (12), `tests/test_unknowns.py` (3 for the declared reader).
*Added 2026-11-25:* `when_paths` — only changes that touch the declared paths are read, and the skip
is named `not read by declaration` in the `dispatch` output, in the record (`review_skipped`), in the
acta and in the gaps (D29, ADR-028). Live check: a documentation edit in the `retry` box — no reading,
0 cents, `pass` by the checks.

**1.10. Architectural role, campaign and project phases.**
*Started 2026-11-24: path policy by kind is done — the built-in table and `.pantheon/kinds.toml`, and
  the gate refusal `outside-kind` / `kind-forbidden`; a commit after the verdict — done 2026-11-24;
  frame approval by a record with a digest — done 2026-11-24; the architect role in a task — done
  2026-11-24; the campaign object, a verdict by code and step launch — done 2026-11-24; the records
  digest, the context pack, the safeguards and the campaign runner — done 2026-11-24.
  Remaining: phase artifacts as objects. The decisions on the campaign and the architect are accepted
  and recorded (ADR-013…030).* A second session of the same agent — the architect-adviser:
it reads the project and the git history, does not write code or tests, does not push; its products —
brief, audit, ADR, model and requirements — enter the project only through the gates. Project phases
(brief → audit → architecture → plan → build) become objects; the brief lives in the repository, the
audit in the box. A campaign ties the frame to the work: steps with dependencies and acceptance, plan
revisions, a verdict computed by code. Frame approval is a record of the environment with the model's
digest; the kind of task limits paths at the gates; a commit only after the check, with the verdict in
the message.

*Order of work (agreed 2026-11-24):* (1) path policy by kind — done 2026-11-24; (2) a commit after the
check — done 2026-11-24: a green verdict turns the change into a commit (built in a temporary index, a
service author, the verdict and the report in the message), `--no-commit` leaves the tree and writes
the reason, the `auto` mode was declared and the runner has executed it since 2026-11-24 — see (7);
(3) the architecture package and frame approval — done 2026-11-24: the frame is an explicit list
(model, path policy, requirements), `pantheon approve` writes a record with a digest, a dispatch says
`approved` / `changed` / `never` / `empty` and names the gap; (4) the architect session — done
2026-11-24: the role `role = "architect"` and the kind `architecture` go together, the request to the
agent is built from the role, approval checks that the package parses; (5) the campaign and the plan —
large, done 2026-11-24: the campaign file, plan validation, a verdict by code, step launch
(`pantheon step`) and plan revision with a reason. The auto-mode safeguards and the retry rule were
done 2026-11-24: `mode` and `attempts` in the plan, `step --retry` by a code decision, draft rollback,
a stop on the same diff (D19–D22, ADR-018, ADR-019, ADR-021); (6) the records digest and the context
pack — done 2026-11-24: code writes the project's memory and assembles a pack for the task (D21,
ADR-020); (7) the autonomous campaign runner — done 2026-11-24: `pantheon advance` drives an auto
campaign by the retry rule, the iteration ceiling is the sum of the plan's attempts, and a stop writes
the reason to `run-*.json` and fasti (D23, ADR-022). Each step is useful on its own, without "half a
year of foundation first".

## Stage 2. Depth

**2.1. The agent in the container.**
*Closed 2026-11-24:* `pantheon up` starts `gateway run` under the image's supervisor; `status` asks the
agent (`hermes status`) and distinguishes "the container is up" from "the agent answers"; the project
and artifacts are mounted `ro`, the model key lives in `cella/.env` (600, outside git), and UID
remapping makes the box's files host files. The executor `bin/pantheon-executor-container` takes a task
through the agent inside the container, while Caesar applies it on the host. Live run: 0.13 cents, the
diff applied, Trajan `pass`, `closed`.

- Formalisation of architectural contracts and the `target` model; Aurelius's proposals with a human signature.
- Expanding powers and permissions: several tools, approvals for critical actions.
**2.2. Failures and recovery.**
*Closed 2026-11-24:* `pantheon dispatch` freezes the task and the declared patch in
`tabularium/<id>/`; `pantheon resume` continues from the step where it stopped, without calling the
model if the change is already recorded, and without applying it if the call cost more than the
budget until the limit is raised. Three tasks interrupted at different steps (after the gates, by the
budget, with a killed executor) give the same verdict and the same tree as a clean run:
`test_three_tasks_interrupted_in_different_ways_reach_the_same_verdict`.
**2.3. Uncertainty.**
*Closed 2026-11-24:* every record and acta carries a "what we did not check" section: a verdict from
the checks only (nobody read the change), a reused verdict, an unconfirmed architecture, a check that
did not happen, an unreported spend, a missing budget. `status` shows the newest task's gaps,
`dispatch --json` as a list. An empty list is printed explicitly.
- Reproducibility: digests of the model, policy, context, and tool versions in every run.

*Closed when:* an interrupted task continues without manual reconstruction, and a repeated run gives
the same verdict on three tasks in a row.

---

## Stage 3. Efficiency

**3.1. Reuse of checks.**
*Closed 2026-11-24, as a whole run:* `pantheon verify` and the check inside `dispatch` compute a
digest of the tree, the policy and Trajan and do not run the checks if such a run has already happened
and is no more than a day old. Only a settled verdict is reused (`pass`/`pass_with_conditions`);
`hold` and `inconclusive` are computed again, and `reused from` is visible in the record and in the
acta. Live run in the `trajan` box: 58 s cold, 0.1 s repeated, and a repeat after a file was restored —
0.1 s again.
*Added 2026-11-24 after the reviewer:* the check plan by paths is closed too. A check declares
`when_paths`, and when a change is available (and the contour gets it only with a reader), a check
that does not match is honestly marked `not selected` with a reason. In the policy of `trajan` itself,
`tests` and `types` are declared that way; `lint` and the test floor always remain. The reuse digest
now
includes the content of the diff and the fact of reading, while Trajan's own records
(`.trajan/runs/`, `.trajan/cache/`) are not in it. Live run: an edit in `docs/` — 1.4 s instead of
~60 s, a repeated `dispatch` of the same task — 0.17 s without a model call.
- The review cache and reuse of evidence: *the key now includes the diff itself*
  (2026-11-25) — otherwise two different changes that looked the same after the prompt was truncated
  got one review. *Done 2026-11-25:* the reader names which part of the change it did not see (D31,
  ADR-030): the report prints `Files shown` and `truncated`, the box writes "the reader was shown N
  of M files" or "the change was cut before reading" into the gaps; live check — a 368 KB diff, the
  reader saw zero files, the gap was named, the bill was 1.0965 cents against a ceiling of 1.
- Budgets and refusal in advance, not after an overspend.
- Model choice by task complexity — *done 2026-11-25:* a `[models.<kind>]` table in
  `persona/executor.toml` with a model and a rate, the choice by `kind` before the call, the decision
  in the record and the event (D30, ADR-029). The value has not been measured yet: it needs a set of
  tasks and numbers.
- Access to models without an API key: the executor through the official headless CLI mode
  (`claude -p`, `codex exec`) as a separate adapter. Then a task's budget is counted in attempts and
  minutes, not cents, the report honestly says "the model is not ours, the vendor's limits", and the
  subscription session becomes the box's secret. Decided: after the MVP, not in it.

*Closed when:* the cost of a typical task falls without a fall in quality on the set from §09 (the same
verdicts, fewer tokens).

**3.2. Context engineering.**
*Started 2026-11-24, closed 2026-11-25.* The records digest and the pack for a task are done: code
writes the project's memory (`tabularium/commentarii/digest.json`) and assembles for the model call the
frame with its digest, past tasks by path with the reason they were selected, pointers to full records
and a size ceiling; everything left out is named in the pack. The reading log and the reading ceiling
per task are done: the executor answers with a `reading` block, a task or step declares
`max_read_chars`, and any trimming is named. Record addressing is done (D28, ADR-027): the address
`<task>/<time>`, `records` in a task or step, checked against the digest before the model call. The
closing measurement: the same task `c-ab-median` in two clones with the same text and model — without
a ceiling 17 932 / 2 687 tokens and 0.78 cents (17 files), with `max_read_chars = 25000` —
10 132 / 2 440 and 0.54 cents (8 files), the verdict `pass` in both, the diffs differ only in
docstrings.

*Closed when:* the cost of a typical task falls without a fall in quality on the set from §09 (the same
verdicts, fewer tokens). By tokens it is met on one pair: −44% input and −31% price with the same
verdict. The number of calls is the same — they are cut by the check cache (3.1), not by reading; this
is recorded as a fact, not presented as a success. The sample is one pair of runs; there is no spread.

---

## Stage 4. Third-Party Repositories

**4.0. The testing gate.** *Opened 2026-11-25: five conditions are met, testing can begin.* Five
conditions without which a run is a demonstration, not a test:

1. **D4–D10 are confirmed** — stage 0 is closed formally, not on the strength of working code.
2. **The pilot protocol is in the repository**: three cases, expectations before the run, a comparison
   threshold, a template for recording numbers (verdict, findings, price, interventions).
3. **A third-party repository is connected**: a clone, a box, a draft `architecture.toml` and its
   approval, a path policy — without this the "unfamiliar structure" case from §09 is not tested.
4. **Runs on a copy, pushing is forbidden** at the box level: a failed test does not touch someone
   else's code.
5. **A bill ceiling per case with headroom and an overspend rule**: an overspend is recorded as a fact
   and as a gap, not written off silently.

**Gate state 2026-11-25:** the pilot protocol is recorded (`pilot/README.md`, three dev cases and the
threshold before the run) — condition 2 is closed. The first third-party repository is connected:
`pallets/click` is cloned, the project's environment is installed (venv, `pytest`, click itself),
`.trajan/policy.toml` and `.trajan/context.toml` are written, the frame is approved,
`pantheon verify click` — `pass` (2628 tests), `pantheon arch click` — `ok` — condition 3 is closed.
Condition 4 is closed by construction: the box does not push (D14), the pilot runs on copies.
Condition 5 — a ceiling is declared in the cases and in the pilot rules, and an overspend is recorded.
Condition 1 was closed 2026-11-25: D4–D10 were confirmed by the owner, stage 0 is closed formally (see
the beginning of the document).

**Search for a real defect 2026-11-25:** the defect `pallets/click#2847` was reproduced by hand, the
shape of the task was found — one file, one named function, the defect's input as a `repro` check;
across all runs the box held the verdict (not one false `pass` after `c-d3`, not one silent
application, including a cut-off answer). The defect, however, **was not fixed**: `deepseek-flash` (the
only model the endpoint serves — the name in the request does not change the answer) gives a patch
correct in idea but loses the place, and after ~8.5 thousand prompt tokens goes into a repeat of one
hunk. Five runs, 1.66 cents of the ten added; the limit of stage 4 is the model, not the task
formulation.

**Direction refined 2026-11-25, evening.** The owner set this defect aside and brought an architectural
brief. A reading of the code showed: Pantheon already has five of eight layers, and the limit is the
"one shot, no tools, diff only" mode, not the strength of the model and not the answer ceiling. So the
next step is a second execution mode (steps through the gates, a visible check after each step), not a
stronger model. The first part of the plan — the task budget as a total and a stop without progress —
was done 2026-11-25 (`952a790`, D38/ADR-037); the second, the real one — the `steps` engine — was done
2026-11-25 (D39/ADR-038): the `[engines.<kind>]` table, a loop through the gates with a visible check
after each step, `turn`/`turns` in the protocol, stops from records, a commit from all steps,
continuation of the loop in `resume`. The plan and open questions are in the shift memory.

**What a live run costs, as opposed to code.** The engine's acceptance is a run on `c-d10` with a
prediction made before the launch: a verdict by `repro`, at most six steps and six cents. The run was
made 2026-11-25 and **failed**: four calls, none applied, 4.03 cents — every answer was empty, the
model spent the answer ceiling on thinking (both in `steps` and in the control `one-shot`). The cause
was measured: this task needs 17 402 thinking tokens, while the shape gave 8 192.

**The room was fixed 2026-11-26 (D40/ADR-039).** Money is the budget, the call room is derived: the
box computes it from what is left of `max_cents` (a reserve for the prompt and the step), converts it
to tokens at the output price and cuts it by the provider's ceiling; the shape declares only the scale
of the edit. Records name `finish_reason`, `billing_status`, the room, `reasoning_tokens` and
`answer_tokens`, and a call without a key is no longer counted as a spend. The "at least two steps"
acceptance was removed: one successful step is a success, and the loop's continuation is checked by a
deterministic test. Live `c-d11` with a 6-cent budget passed 2026-11-26: one step, 15 498 thinking +
250 answer, 1.95 cents, 64.2 s, the visible check and `repro` — pass, commit `2abb654`. Acceptance D
is met; stage 4 is closed.

**Envelope amendment and explanation were done 2026-11-26 (D41/ADR-040).** `amend` writes a successor
task with `parent`, `why`, the difference (paths, budget, call ceiling), a `task.amended` event and a
"replaced by" line in `status` and the acta; `park` sets a task aside with a reason, and
`dispatch`/`resume` do not take it; `explain` is a read-only resolver of the same rules as `dispatch`
(frame, milestone, route, limits, room, checks, gaps). Acceptance: `status` shows both tasks and the
link, the successor's acta names the difference, `explain` writes nothing to disk and matches the
record by route, engine and milestone. Live acceptance on click: `amend` c-d11 → `c-d11-b`, `status`
with both tasks and the link, `explain` without a record; it also found `status` sorting by time and
the box ceiling as the bound of the total. Tests: 431 in harness, 693 in trajan.

**E, first run 2026-11-26 — a measurement, not a closure.** The envelope alone did not make the model
better: on three tasks that fit in the room, bare text, the envelope without the box, and the full box
solved everything; the envelope without the box turned out the most expensive (5.64¢ against 4.29¢ for
bare text), and the box the cheapest (2.17¢) and fast, but thanks to the money room, not the wording.
The refusal on `e-p3` showed the difference between "the model refused" and "the gates refused". Fresh
`e-p6` did not fit in 32 768 thinking tokens, `e-p5` did not fit in 120k of context; both are recorded
as a limit of the model/adapter.

**E, second run 2026-11-26 — fresh tasks and a real C verdict.** Four cases, all declared files fit in
the context and the answer: A 0/3, B 1/3, C 1/3. B solved `e-r1` in 1.45¢ and 39 s, C — in 3.80¢ and
180 s; A gave an inapplicable patch. Nobody solved the other tasks: the patches did not apply or the
model burned 32 768 tokens on thinking. C gave a real verdict for the first time (`closed`/`returned`
with `truncated`), not a stand-in `returned`. The gates rejected a manual patch outside the paths, but
the model did not propose such a patch: B and C stayed within the declared scope. 12 calls in total,
33.57¢. The conclusion is the same in substance: files that fit are not enough; the limit is answer
discipline and the thinking budget, not the envelope and not the price. The numbers are in
`pilot/e/RESULTS.md`.

**A check without thinking 2026-11-26 — negative.** Three tasks, C only, the same profile; the adapter
asked the endpoint not to spend the room on thinking. The `e-t1` control, which used to be solved,
broke (the patch was cut); `e-t2` produced a patch in 10.5 s, but it did not apply; `e-t3` was cut
again. 8.90¢, none solved. Turning thinking off does not cure non-applicability and breaks what was
already solved; the switch remains diagnostic. The next correction is the answer shape (`shape`) and
one repair retry on `git apply`.

**The execution boundary was fixed 2026-11-26 (D42/ADR-041).** One-shot is L1 only: `shape = patch`,
no `self_check`, ≤2 files and ≤30 lines. L2 is `steps` with a visible check, ≤3 files and ≤100 lines,
with a call ceiling. L3 is everything else: an agent, and until there is one, a `needs-agent` refusal,
not a silent one-shot. The thresholds live in `[execution]`; `[engines]` can only make it heavier;
`level` and `route_reason` are visible in `explain` and the record. These are not three products but
three levels of one: the envelope, gates and checks are shared, the executor is replaceable.

**Level 2 was checked by a live run 2026-11-26.** `e-r2` with a visible check and `max_steps = 3` went
to `level 2`/`steps`; the very first call was cut at 32 768 (thinking, zero text), the step was
`truncated`, the loop did not reach the second step, the tree was intact, 4.21¢. The record and
`dispatch --json` lost `level`/`route_reason` (the level was only in `explain` and the notes) — fixed,
a test added, the acta prints the level. Conclusion: the level works, but the limit is not the level,
it is the call: a cut is terminal, and `steps` does not buy a second attempt. The next lever is the
agent (L3), which does a small action in each call rather than the whole diff.

**E was closed as a measurement 2026-11-26 (D43/ADR-042).** `deepseek-chat` on the same `e-r2`: the
request named a model without thinking, the endpoint answered `deepseek-flash` and without
`reasoning_tokens`; three calls, 4.73¢, the first step applied and failed the visible check, the second was
refused by the gates (the patch did not apply), the third was cut at 24 165 answer tokens. Not solved.
The outcome of three measurements: thinking is a way of planning, not a lever; we do not tune ceilings
and rooms; L2 remains a safety net, not a direction. The next executor is the agent (L3), and it runs
as the box's engine: the same task, the same gates and records, the tools (read, run a check, propose
an edit) are executed by the box, money is the only hard limit, and a stop is by fact, not by the
number of steps. The build is postponed: the task of this stage is not new constraints but constructive
work on the mechanism and keeping it from drifting.

**The scenario was fixed 2026-11-26 (D44/ADR-043).** All live cases are repairs: a defect exists now,
the criterion of done is a `repro` that fails on the base and passes on a known fix; the scope is the
boundary of the edit, the policy checks are regression, and the baseline must be green. Building
(a feature, a new capability) is a different scenario: there is no failing defect, the criterion is a
specification written before the work and the owner's acceptance; its flow is deliberately undefined
and will be a separate decision at the first feature. The rules must not be mixed: features would start
inventing a defect, and repairs would start taking a green test as proof.

**The check of the check was built 2026-11-26.** `pantheon preflight <box> --task <file> [--fix <ref>]`
— read-only: it runs `repro` on the working tree (it must fail) and, if a fix is named, in a worktree of
that commit (it must pass). A check that is green on the base is refused before the model is paid for;
a check that does not pass on the fix names the disagreement. It writes nothing: an error of the
criterion costs no money and leaves no trace that reads as work. 10 tests, including "the project and
worktrees stay as they were" and "the check runs with the project's interpreter".

What we deliberately do not do before the first case: narrow the agent's toolset (that is a line on the
bill, and the test will show it), measure model quality by kind of task (that is part of the test), a
CLI adapter for a subscription, public access to the agent, phase artifacts, contracts with the
`target` model.

- Three third-party projects of different stacks and sizes, connected by the box.
- A search for a real defect or an architectural violation confirmed by a person.
- A comparison with work without Pantheon by the §09 protocol.

*Closed when:* there are confirmed findings on third-party repositories, and the comparison numbers are
recorded in advance and reproducible.

---

## Stage 5. Modes and Rails

*Proposed 2026-11-25 (ADR-031…034); 5.1, 5.2, 5.3, 5.4, 5.5 and 5.6 are done in a first version. The
testing gate (4.0) does not move because of this: the pilot follows its own protocol.*

**5.1. Checks for the task.** Sets (fast, normal, full), a lower bound by paths, the scope in the
verdict, check debt.
*Done 2026-11-25:* the root policy was split into four checks (lint always, types and environment
tests by path, trajan only on its own paths); on `c-h3` the checks took 72 s instead of ~140, trajan
was named "not selected", the verdict prints "3 of 4 checks". The debt counter was done 2026-11-25:
narrow verdicts are visible in `status`, and after five narrow ones the next `dispatch` runs the full
policy and pays off the debt.
*Closed when:* an edit of one file in `harness/` does not run trajan's tests, and the verdict names the
set; the full set remains the control point.

**5.2. The fast set and a speed measurement.** `pilot/speed.md`: three hotfixes, modes A and B, time by
steps, the threshold declared before the run.
*Measurement 2026-11-25, the threshold was not met:* when the patch lands, B is twice as fast (74 s
against 142 on `c-h3`, a repeat of 74.7 s, the same verdict); zero interventions. But three runs out of
six gave no applicable patch (`c-h1` A and B, `c-h2` A) — the model confuses the context, the gates
recount the headers but not the context. The price on `c-h3` is 0.11 cents above A: B's prompt
includes a pointer to 300 names. Conditions 2 and 4 of the threshold are violated; the analysis is in
`pilot/speed.md`.
*Closed when:* B is no slower than A by the declared threshold and loses no findings.

**5.3. Flow and queue.** A brief and a feed of attempts, a discarded approach as a record, an
asynchronous queue of verdicts.
*Done 2026-11-25:* a brief with a milestone, a queue of frozen copies, `--next` through the same
`dispatch` under a lock, `--discard` with a reason, `--mark-read`; the feed is one history. There is no
daemon — the operator launches `--next`, so verdicts still block unless they are run in the background.
*Closed when:* two edits in a row with a discarded approach read as one history, and verdicts do not
block the work.

**5.4. R&D cycle.** A study, an experiment, a run, two verdicts (code and hypothesis), a decision by
code.
*Done 2026-11-25:* a study as a file, a matrix of parameters and repeats, number extraction by pattern,
an aggregate and a threshold, a decision by table, a record of the result; a run without a number is
`failed`. An experiment cannot declare a change or code checks — the code verdict is "did not run".
*Closed when:* one cycle gives numbers and a decision, and a refuted hypothesis stays in the record.

**5.5. Onboarding and the frame.** A conversation point by point, a brief, goals, milestones, metrics,
principles, approval.
*Done 2026-11-25:* the frame as a `.pantheon/rails.toml` file, shown and approved by a record with a
digest and delegations (`pantheon rails`), with every unfilled part named. For now the operator
conducts the conversation.
*Closed when:* a new project is connected by a conversation and its frame is approved by a record.

**5.6. Rails and trajectories.** A task names a milestone; three types of revision with a risk note;
"at discretion" is recorded.
*Done 2026-11-25:* a task declares `milestone`, an approved frame refuses without a milestone and with
a foreign one, `outside_plan` leaves the reason, the record and the acta name the milestone; revisions
`add`/`replace`/`revisit` write the reason and the two risk answers, and a heavy revision refuses tasks
until a new approval.
*Closed when:* a task outside the plan is refused, and a change of direction leaves a record with its
price.

Order: 5.1 and 5.2 are done (5.2 — the threshold was not met, recorded as a fact); 5.5 is started —
the frame does not depend on the quality of the model; 5.3, 5.4 and 5.6 come after the rails.

---

## What we will not do (and this is recorded)

Microservices and brokers; a multi-user mode; our own agent runtime; our own code analyser; dozens of
providers; a "real box" before the MVP; automatic LLM routing; work on several boxes in parallel.
