# 03. Integration Architecture

## Principle

Components do not call each other as libraries. Interaction rests on three agreements:
**files** (project data and work records), **command** (argv → json + exit code), **identifier**
(everything that can be referred to has a stable id). This gives a launch from the box, from CI, from
an editor and from another machine without rewriting.

## Command surface (minimum)

| Command | What it does | Who calls it |
|---|---|---|
| `pantheon new <path>` | creates a box, writes `castrum.toml`, compose, profile | a person |
| `pantheon up` / `down` | starts and stops Augustus's container | a person |
| `pantheon status [box]` | state from the records: frame, records, tasks, gaps of the newest task | a person |
| `pantheon dispatch --task <file>` | a task through the contours: architecture, gates, checks, commit, summary in acta | Augustus, a person |
| `pantheon step --campaign <id> --step <id>` | a plan step the same way, with a record in the campaign state; `--retry` — another attempt by the retry rule | Augustus, a person |
| `pantheon advance --campaign <id>` | drives an auto campaign by its rule: a ready step, a retry by a code decision, a stop with a reason; `manual` and a dirty tree — a refusal | Augustus, a person |
| `pantheon resume <box> --task <id>` | continues an interrupted task from its artifacts; the model is called only for a retry | a person |
| `pantheon amend <box> --task <id> --why "…"` | writes a successor task with `parent`, `why` and the difference (paths, budget, call ceiling); the parent gets an event and a "replaced by" line | a person, Augustus |
| `pantheon park <box> --task <id> --why "…"` | sets a task aside with a reason; `dispatch` and `resume` do not take it, and a successor can bring it back | a person |
| `pantheon explain <box> --task <file\|id>` | read-only: frame, milestone, route, limits, room, checks and gaps before the call | a person, Augustus |
| `pantheon run --contract <file> --patch <file>` | Caesar: contract check, attempt, artifacts, event | Augustus, a person |
| `pantheon verify [box]` | Trajan: check plan, run, verdict, artifacts; with `--review` the box's agent reads it | Augustus, a person, CI |
| `pantheon arch [box]` | Aurelius: model against code, violations | Augustus, a person |
| `pantheon approve [box]` | accepts the project frame by a record with a digest | a person |
| `pantheon study [box]` | R&D cycle: the state of studies; `--run <research>` expands the matrix, runs the commands, counts the numbers and decides by the table | a person, the operator |
| `pantheon flow [box]` | flow: brief with a milestone, queue of frozen tasks, feed of attempts and verdicts; `--enqueue`, `--next` (the same `dispatch` under a lock), `--discard --reason`, `--mark-read` | a person, the operator |
| `pantheon rails [box]` | the owner's rails: brief, goals, milestones, metrics, principles and gaps; `--approve` writes a record with a digest and delegations, `--revise add\|replace\|revisit` — a departure record with a reason and two risk answers | a person |
| `pantheon campaign [box]` | verdict on campaign plans, computed by code | a person, Augustus |
| `pantheon records [box]` | rebuilds and prints the records digest | a person, Augustus |

All commands print json with `--json`, and the exit code means the result, not a mood: 0 — done,
1 — a refusal by a rule, 2 — an execution error or a run stopped with a named reason (`advance`, and
also `dispatch` and `resume` when a task has exhausted its budget or calls, or has stopped moving:
`stop_reason` in the record).

## End-to-end scenario flow

1. A person states a task in text. Augustus writes `mandata/<id>.toml`: the goal, the declared scope
   (paths, type: docs/hotfix/bugfix/feature/architecture/security), the criterion of readiness, the
   budget.
2. Augustus decides by the table (scope → contours) whether Aurelius is needed, and calls
   `pantheon arch check` or gets an extract of the constraints from the model.
3. Augustus calls `pantheon run`: Caesar validates the contract (paths, tools, limits, permissions),
   starts the executor, writes the attempt and the artifacts.
4. Augustus calls `pantheon verify`: Trajan builds a plan by paths and policy, runs the checks, calls
   the review, computes the verdict by code, writes the report and the event.
5. Augustus reads the verdict and updates the projection: the task is closed or returned with findings;
   on `HOLD` a retry is allowed only with a new record and a new budget.
6. Augustus writes a summary to `acta/` — one file per closed task (the `acta.written` event).

Steps 2–4 are separate commands, so any of them can be run by hand: that is the check of component
independence.

## Continuing an interrupted task

A task can stop halfway: the executor was killed, the machine rebooted, the budget ran out.
`pantheon dispatch` puts a snapshot of the task (`tabularium/<id>/task.json`) and a copy of the
declared patch next to the artifacts, so continuing requires neither the original task file nor a
memory of what happened. `pantheon resume <box> --task <id>` reads the snapshot and the artifacts and
continues from where it stopped:

| What is left on disk | What `resume` does |
|---|---|
| the gates applied the change, there is no check record | it checks the tree the gates changed |
| the proposal is recorded, there were no gates | it takes the recorded patch through the gates and the check |
| the call cost more than the budget | it refuses to apply until the limit is raised: `--max-cents` takes the call already paid for, not pays a second time |
| the executor did not answer | without `--retry` it refuses: there is nothing to continue with, so a new call comes first |
| the task returned with `hold` | `--retry` rolls back the draft of the previous attempt (for `steps` — all applied steps, the last first) and asks the model anew; the request carries `previous`: the verdict, the words of the failed check, the findings |
| `steps` stopped before the verdict, and calls or budget remain | it continues the loop by the records: applies the recorded proposal if it did not pass the gates, and asks for the next step with the `turns` history |

A stopped task (`stopped`) is neither closed nor returned: the record carries `stop_reason`, and
`--retry` will again refuse to pay until the cause is removed — the budget raised by `--max-cents` or
the task given more calls. These are different things: "returned with findings" means "there is
something to fix", "stopped" means "there is nothing left to pay for". For the `steps` engine, a loop
stop is not a sentence on the tree: if at least one step was applied, `verify` is still computed,
`stop_reason` stays in the record, and the exit code delivers the verdict. `state = stopped` and exit
code 2 remain the case of "nothing to change": a stop before the first applied step.

A retry carries the reason for a single task too, not only for a campaign step: the draft is rolled
back (`caesar.revert`), because the executor reads files from disk and would otherwise read as the
project what the gates rejected; if there is nothing to roll back, the retry refuses rather than
judging a tree with two changes.

What `resume` does not do: it does not ask the model again about a change already on disk; it does not
check a tree in which the applied change is no longer present (and does not close such a task); it
does not recompute a verdict already computed — a closed task is not open to continuation. The
`task.resumed` event and the `resumed from` line in the record and the acta say where the continuation
came from.

## Envelope amendment, park and explanation

A task does not change under its own record. `pantheon amend --task <id> --why "…"` writes a **new**
task `<id>-b` (the next free one), it has `parent` and `why`, and
`tabularium/<id>-b/amendment.json` holds the difference in paths, budget and call ceiling. The parent
gets a `task.amended` event, `amendments.json` with all successors and a "replaced by" line in `status`
and the acta; the successor's acta prints a "what changed from the parent" section. An empty
difference is a refusal: a successor without a change is the same name for the same task. A successor
inherits the parent's declared patch but not its attempts and not its verdict.

`pantheon park --task <id> --why "…"` writes `parked.json`: the task remains readable, but `dispatch`
and `resume` refuse until a successor appears. A park is not a pause: the only way back is a new task,
while the old verdict and price stay in place.

`pantheon explain --task <file|id>` reads the same functions as `dispatch`: the route with its write
gates, the engine and model tables, the limits, `_guard` and the room from the remainder, the check
policy, `repro`, `self_check`, the reader and the gaps. It writes neither a record nor a contract nor
an event; the test "explanation equals record" holds the resolver and `dispatch` together.

## Reuse of checks

A check on an unchanged tree is not run a second time. Before a run the box computes a digest: the
content of the project's working tree (the commit, the diff to it and the content of untracked files),
the policy file and Trajan's own sources. Next to every run it writes `box-verify.json` — what the
verdict rested on and which report it closed.

The tree is computed by paths from the repository root, not from the directory where the command was
launched: a project may live in a subdirectory, and its files still enter the digest. This is not
theory — in the demo box the project lives in `trajan/`, and without `--full-name` in `git ls-files`
the digest saw a set of paths with "absent" instead of content, so the model's edit left it unchanged
and the verdict about the old tree was reused for the new one. The test
`tests/test_reuse.py::test_a_project_inside_a_repository_digests_its_own_content` holds this.

If the digest matches a previous run, `verify` does not run the checks: the answer is taken from that
report, and the new record and the command output say `reused` and where exactly from. What is reused
and what is not:

| Case | What happens |
|---|---|
| `pass` or `pass_with_conditions`, the tree and policy are the same | a repeat: the same report, a new record with a reference to the old one |
| `hold` | a run anew: if a person looks again, they usually fixed something |
| `inconclusive` | a run anew: the verdict is not settled, and the cause could have been the environment |
| the tree, the policy file or Trajan's sources changed | a run anew |
| the previous run is more than a day old | a run anew: time is not in the digest |

What the digest does not cover, and what is therefore said aloud: files under `.gitignore` (a check
that reads them may answer differently on the same digest), the versions of the interpreter and
installed tools. Hence the one-day window and the mandatory `reused from` line in the record, the acta
and the `verify` output: a reuse is the statement "the inputs are the same", not "the checks passed
again".

## Who reads the change

Checks do not see meaning: they are green on division by zero too. So the change is read by the same
box agent that wrote it — but from the other side of the contour: it is given the diff, asked for
findings with an exact line citation, and then the repository decides, not the model.

Who reads is decided by the box — just as it decides who writes: the file `persona/reviewer.toml`
declares `enabled`, the model and the ceiling in cents. If the file is absent, the box reads nothing
by default, and `new` lays down an example that has to be enabled with one line; `status` shows what is
happening now. Flags override the file: `--review` reads once and on a box that declared nothing,
`--no-review` refuses for one run without touching the file. `--reviewer MODULE:FACTORY` remains for
your own reader, for example `trajan.review.factory:from_env` with a direct API key.

**Read only declared paths — done 2026-11-25.** `persona/reviewer.toml` can declare
`when_paths = ["src/**", "tests/**"]`: then only changes touching those paths are read, while
documentation changes are not read and cost nothing. The decision is made by the paths of the diff the
gates applied, before the reader is called; the skip does not stay silent: the reason
`not read by declaration (...)` is in the `dispatch` output, in the record (`review_skipped`), in the
acta under "what we did not check" and in `dispatch --json`. Without the key, all changes are read;
`--review` for one run is stronger than the declaration, because it is a person's request "read this".
`status` says which paths are read.

The reading ceiling is not the same as the executor's budget: the call has already happened, so a
reading more expensive than declared is not cancelled — it is recorded and named as a gap. That way
"closed" cannot be made quieter by the price turning out higher than expected.

The link between Trajan and the box is a command, not an import: `trajan.llm.command:from_env` puts
the JSON request into the stdin of `bin/pantheon-review`, which talks to the container through
`docker compose exec` — the same path as the executor's. The project inside is mounted read-only, so
the reader cannot "fix" what it judges. Every finding is checked by an anchor: the file is from the
diff, the line exists in it, the quote is literally that line; otherwise the finding stays
`unverified`, is visible in the report and does not move the verdict.

The reader's bill lies next to the run (`review-usage.jsonl`, one line per call) and lands in the
record, the acta and `status`; if the agent did not report a price, it says "not reported" there, not
zero. An answer Trajan served from its review cache is recorded with `cached: true`: there was no
call, and no bill is asked for it — otherwise the box would accuse the reader of hiding a bill it
never issued.

**The bill rechecked on an expensive reading — 2026-11-25.** Three cold readings of the same kind of
work (comment blocks in four modules) gave 21 573, 39 337 and 106 105 prompt tokens at 0.32, 0.50 and
0.55 cents and `cached: false` in the record: a paid call reports its price, and the ceiling was not
broken. The price cannot be recomputed from the record — the agent makes several calls per reading,
and most of the prompt is served by the provider's cache (75 392 of 106 105 tokens), and those numbers
are not in the record. The main finding: Trajan cuts a diff larger than 200 KB during parsing, and the
prompt at 120 KB, so the "expensive reading" actually showed the reader 1 file out of 4; the run still
counts as reading. The review cache key now includes the diff itself: before the fix, two different
changes that were identical after truncation got one review (`cached: true`, `calls: 0`).

**What the reader did not see is now said (2026-11-25).** Trajan's report prints `Files shown` and the
`truncated` flag, and the box compares the files shown with the number of touched paths and writes
into "what we did not check": "the reviewer was shown N of the M changed files" or "the change was cut
before the reviewer saw it". Live check in the `trajan-mvp` box: a 368 KB diff (line numbers up to
7 797), the reader saw not one file, the gap is named in the record; the bill 1.0965 cents against a
declared ceiling of 1 — the overspend is named separately, because truncation and price are two
different gaps.

**What was applied is what is read — fixed 2026-11-24.** The executor's diff lives in the attempt
(`tabularium/<task>/<n>/change.diff`), not in the task file, and before this fix `dispatch` believed
there was no change: a run that had just applied a diff wrote "nothing to read", and the enabled
reader stayed silent. Now the reader is given the diff from the attempt — the very one the gates
applied — and the record cannot say "not read" when there was something to read.

Live run 2026-11-24 in the `trajan-mvp` box: a small change that neither the tests nor the linter see
— 3 findings, all confirmed by an anchor (division by zero and two remarks), the verdict
`pass_with_conditions`, 11 107+1 029 tokens, 0.08 cents. Second run — `dispatch --review` on task
`t-docs`: `pass`, `closed`, "read by deepseek-flash", 0.02 cents, and under "what we did not check" one
line remained, `none`.

## The check plan for a change

A check in the policy can declare `when_paths` — the paths it guards. When the contour receives the
change itself (and it receives it only with a reader: Trajan refuses to look at "a change without a
reader"), the plan selects a check only if at least one changed path falls under its patterns. A
non-match is **not selected**: a decision, not a gap, and the report prints it as a separate table with
the reason, while the box's line prints it as the list `not selected: tests, types`.

In the policy of `trajan` itself `tests` and `types` are declared that way: an edit in `docs/`
cannot break them, and a minute of waiting for that is not needed. `lint` and the test floor (`test-floor`) remain on
every change: lint is cheap, and the floor is the check that will notice a green run obtained by
deleting tests.

## Reuse of checks and of the answer

The digest by which a verdict is reused now includes the change itself and the fact of reading: the
tree, the policy, Trajan's sources, the content of the diff and "read or not". Therefore:

- a verdict about a diff is not replaced by a verdict about the same tree without the diff — those are
  different questions;
- a read verdict is not passed off as unread, and vice versa;
- a repeated `dispatch` of the same task answers in 0.2 s without calling either the model or the
  checks, and the cost of the reading moves into the new record from the old one — otherwise the
  repeat would look cheaper than the run that paid for it.

Trajan's own records inside the project (`.trajan/runs/`, `.trajan/cache/`) are not in the digest: the
contour writes them during the run, otherwise the digest would change exactly because of the run that
had just judged the tree. The review cache remains: if the same diff has already been read, the second
run takes the answer from the cache, and the box says so — "served from the review cache, this run paid
nothing", not "price not reported".

## What the run did not check

The word "closed" in the record answers only for what was counted. So every record, acta and `status`
name the gaps explicitly, in a "what we did not check" section:

- the verdict came from a run of **checks only** (without `--review`) — nobody read the change, and the
  verdict says nothing about its meaning;
- the reader **was called and did not answer** — that is not the same as not being called;
- the reader **did not report the spend** — there was a reading, but there is no bill for it;
- the verdict **was reused**: the checks were not run now, this is an answer about the same tree
  computed earlier;
- the architecture **is not confirmed** (`unchecked`), because there is no model or no tool;
- a check **was not routed** or left no result;
- the executor **did not report the spend** — there is nothing to check the budget against;
- the task **declared no budget** — the run is bounded by nothing.

An empty list is printed as `- none`: "nothing is left" is a statement that also has to be seen, not
guessed from the absence of a line.

## Gates, git and frame approval

**The gates already check the kind, not only the contract.** The kind of task limits paths: without a
`.pantheon/kinds.toml` file the built-in policy applies — architecture owns `.pantheon/**`, `docs/**`
and `.trajan/context.toml`, while other kinds do not write into the frame. A project can declare its
own table; a broken table stops the gates rather than being ignored. A refusal is written into the
attempt as `outside-kind` or `kind-forbidden`.

**A commit after the verdict — done 2026-11-24.** A green verdict (`pass`) turns the change into a
commit: Caesar builds the commit from `HEAD` plus the recorded change in a temporary index, so edits
that lay in the tree before the gates do not enter the commit and remain edits — the verdict was about
the change, and the commit is about it too. In the message: the task, the verdict, the path to the
report, the digest of the change; the author is the service
`Pantheon <pantheon@harness.invalid>`; a push only at the owner's request. The verdict is not green —
the change stays a draft in the tree, there is no commit. The tree has moved on, the change is already in
`HEAD`, git refused — that is `skipped` or `failed` with the reason in `commit.json` and in fasti, not
silence; the dispatch record and the acta then carry the line "the change is in the tree but not in
git". `--no-commit` leaves the tree and also writes the reason. The campaign mode is the task's `mode`
field: `manual` is the usual one, `auto` is executed by the runner by the retry rule (D23, ADR-022).

**Frame approval — done 2026-11-24.** The frame is a named list of files:
`.pantheon/architecture.toml` (the model), `.pantheon/kinds.toml` (the path policy),
`.trajan/context.toml` (the requirements). The list is explicit, not `**`: a brief or a plan placed in
`.pantheon/` later must not silently become part of what the owner accepted. `pantheon approve` writes
a record `tabularium/forma/approval-<at>.json` into the box: the digest of every file, the total
digest, who accepted, why and at which commit. The record is not overwritten — a second acceptance is a
second record, so the history of what was accepted stays readable. A missing file is listed as missing,
and an empty frame cannot be approved: "nothing approved" would look like a settled question. Every
dispatch reads the frame and compares it with the new record — `approved`, `changed`, `never` or
`empty`; everything except `approved` goes into "what we did not check" and into the summary, and
`status` prints the `frame` line. A task can close against an unapproved frame, but it cannot close
quietly: the gap is named in the record and can be seen.

## Campaign and plan

**The campaign object and a verdict by code — done 2026-11-24.** A plan is a file in the repository
`.pantheon/expeditiones/<id>.toml`: the intent, the frame it was written against, steps, acceptance and
budget. A step declares an id, a goal, a kind, a role, paths, an expected result, dependencies, a
ceiling in cents and a contract (`[step.contract]`: the symptom, how it is visible, the boundaries, the
missing facts) — the same contract a task carries: without it a step is not handed on, and dispatch
refuses before payment. Acceptance is a list of points, and every point must name a step: covering free
text is the step's verdict, not someone's opinion.

The pre-start validation finds everything at once: a duplicate id, a dependency on a nonexistent step,
a loop (`s1 → s2 → s1`), a path outside what the kind owns, an architectural step with the executor
role and vice versa, an acceptance point on a nonexistent step, a non-positive budget, a step without a
contract. An unknown field is an error, not a wish.

State lives in the box, `tabularium/expeditio/<id>/state.json`: which steps are closed, with what
verdict, and what they cost. A record of someone else's campaign in its own state file is an error: one
record cannot lie about two plans. The verdict is computed by code: `ready` (nothing has run),
`in progress`, `incomplete` (all steps recorded, but something is not done), `complete` (every step
with a strict `pass`, acceptance rests on them, the frame is approved, the budget is not exceeded) or
`over budget`. `pantheon campaign` prints this for every campaign of the project, `--file` for one.

**Step launch — done 2026-11-24.** `pantheon step --campaign <id> --step <id>` builds a task from the
step and takes it the same way as `dispatch`: executor, gates, checks, reading, commit. A step is work,
so the route is extended with the `run` stage: otherwise a documentation step would close a clean check
of an untouched tree. A step is considered closed only if a change actually appeared; a run that wrote
nothing is recorded as `noop`, the campaign does not count it, and the command exits with code 1.
Dependencies are checked before launch: a step waits until its dependencies close with a strict `pass`.
If the plan file changed after the previous step, the launch refuses and requires `--reason` — that way
a mechanical edit (split, narrow, reorder) is recorded as a revision with a reason, while a semantic
edit without a reason simply does not pass. The step's verdict and cost are written into the campaign
state and fasti, and a repeated `pantheon campaign` shows the new verdict.

## Records digest and context pack

**Code writes the project's memory — done 2026-11-24.** Every finished task in the box leaves a record:
the contract, the gate attempt, the check report, the commit. Reading them all to answer "what has
already happened around these paths" costs more than the work itself, so code writes a cheap answer —
`tabularium/commentarii/digest.json`: one line per task (the goal, the kind, the verdict, the touched
paths, the address `<task>/<time>` and the path of the full record). The digest is deterministic (the
same records — the same digest; the build time is not in the hash), bounded (records, paths and the
goal's length are truncated) and honest at the edges: what did not fit is counted, an unreadable
record is named with a reason rather than disappearing. `pantheon records` rebuilds it and prints it,
`pantheon status` says `fresh` / `stale` / `not written yet`. The digest is written after the task's
record: otherwise every run would leave a stale index behind.

**The context pack — done 2026-11-24, revised 2026-11-26 (D50/ADR-049).** Before asking the model,
code assembles `tabularium/<task>/fascis-<at>.json`: the approved frame with its digest, past tasks
whose touched paths fall within the declared scope (with the reason "touches docs/design.md"), and what
follows from them. The prompt gets **one consequence line**: how many recorded changes concern the
declared paths, which is the latest (task, verdict, topic), and that cancelling a recorded decision is
the owner's business. The addresses, the selection reasons and the count of what was left out (another
area, the selection ceiling, its own past run, an unreadable record) remain in the pack's JSON and in
the `pantheon records` output, where a person reads them; they do not go into the prompt. The block's
ceiling is one line and 600 characters, and a long topic is cut at a word boundary. That is what came
out of the measurement (`pilot/context-block/`): the model read a list of six pointers but never opened
a full record, and the answer with it and without the block matched byte for byte; the list cost
2 550 characters (~640 tokens) in every model call. The line costs ~110 tokens and does what it does:
it reminds of what was decided without locking the task — a refusal for contradiction remains with the
validator (ADR-045 point 6) and with the owner. The pack goes into the executor's `request.json`, into
`dispatch-*.json`, into the acta, and is printed with `dispatch --json`: from the record one can see
what the model knew before its first token. The reading log is done: the executor answers with a
`reading` block (files, characters, token estimate, what remained beyond the ceiling), and it is
visible in the record, in the `dispatch` output, in `status` and in the acta. The reading ceiling is
declared in the task (`max_read_chars`) or in a campaign step.

**Record addressing — done 2026-11-25.** A record's address is `<task>/<time>`, exactly as
`pantheon records` prints it
(`t-1/20261124T120000Z -> tabularium/t-1/dispatch-20261124T120000Z.json`). A task or a campaign step
can name addresses itself:

```toml
records = ["t-format/20261123T101500Z"]
```

The box checks every address against the digest **before the model call**: a named record enters the
pack with the reason "named by the task", even if its paths do not intersect the declared scope; an
address that is not in the digest (a typo, a record older than the 200-line ceiling) is a refusal with
the address, not a silent skip. Named records occupy the same six slots as those found by paths and
are not duplicated; more than six named ones is a refusal, because the pack is not elastic. An
explicitly named record can also be the task's own past record: the declaration is stronger than the
default "we do not take our own".


**Mode, attempt ceiling and retry rule — done 2026-11-24.** A campaign declares `mode` (`manual` /
`auto`) and `attempts` — how many attempts one step is allowed. `auto` is executed by the runner —
`pantheon advance` (see below), while `manual` is not started by the runner. A retry is not a restart
on a whim: `pantheon step --retry` asks code for a decision, and an allowed retry carries the reason:
the verdict, the failed checks and the findings of the previous attempt go into the executor's request
(D25, ADR-024), otherwise the retry would fix something accidental. It stops at once if a stop is
recorded, if attempts are exhausted (`2 of 2`), if the campaign budget is spent, if there is no verdict
at all (the gates refused), or if a finding points outside the declared paths — then it is the plan or
the frame that changes, not the attempt. A retry is allowed when the cause of the verdict has a place
inside the paths (the finding's `location.file`) or a check named it: the check judges the declared
change. Before a retry the failed attempt's draft is rolled back with its own diff
(`git apply --reverse`, the `step.draft-reverted` event), so the retry starts from the accepted tree and
the commit remains "HEAD + change"; if the tree has moved on and a rollback is impossible, there is no
retry. A model that answered with the same diff is not applied a second time: the digest is compared in
the project's coordinates, and the step records the stop "the change did not change". A patch whose
header does not agree with its body is not truncated: the gates recompute the header from the body and
keep the original diff beside it (D26, ADR-025), so the checks judge what the model wrote and the
retry's reason refers to the real change. `pantheon campaign` shows `mode`, `attempt N of M` and, for
every unclosed step, `next: retry` or `next: stop` with the reason.

**A live refusal obtained 2026-11-25.** Step `spread` (`c-rt1`) did not see its contract test beyond
the reading ceiling; the first attempt failed with
`ImportError: cannot import name 'EmptySpreadError'` (verdict `hold`, 0.45 cents), the retry received
this text in `previous`, added the error class and closed `pass` on the second attempt (0.42 cents).
The retry did not change the contract test — the commit contained only the module. Analysis —
`memory/measurement-2026-11-24.md`.

## Autonomous campaign run

**The runner executes the plan — done 2026-11-24.** `pantheon advance --campaign <id>` takes the first
step in the plan whose dependencies are closed and takes it the same way as `pantheon step`: the same
step, the same gates, checks, reading and commit. There is no second execution path — both `step` and
`advance` call one function in `harness/runner.py`, so a manual step and a run cannot diverge in
behaviour. After a step the runner asks code whether another attempt is allowed (D20): allowed — the
step repeats, refused — the run stops and names the reason. A run is stopped by: a recorded stop,
exhausted attempts, a spent budget, a step that wrote nothing (`noop`), a gate refusal without a
verdict, the absence of a ready step, closed steps with unfulfilled acceptance or an unapproved frame.
The number of iterations is not a constant: it is the sum of attempts over the plan's steps
(`len(steps) * attempts`), that is, exactly what the owner declared; once it is exhausted, the run also
stops and says what remains. Before the start the run looks at the project's tree: if it has
uncommitted edits, `advance` does not begin work and lists the paths. The checks judge the whole tree,
so a run on top of someone else's draft would give a verdict not about its own change; a manual `step`
remains available — that is a person's deliberate choice, not an automatic one.

Every run writes its record `tabularium/expeditio/<id>/run-<time>.json` (steps in order, what closed,
the cost, the reason for the stop, the verdict) and one line in fasti — `campaign.completed` or
`campaign.stopped`. Exit code: 0 — the campaign is `complete`, 2 — the run stopped (the reason has
already been printed). `--json` adds a `run` object to the campaign verdict. A single task with
`mode = "auto"` still refuses: autonomy belongs to a campaign that someone drives, and nobody will
repeat a single `dispatch` — and this is said in the refusal, not left unsaid.

## How Augustus is constrained

The box's profile (the Hermes ACL) gives it:
- reading of the project and the box's files;
- the `pantheon` CLI as a tool;
- writing **only** through CLI commands that write the registry themselves;
- no native shell, editor or arbitrary file writing.

The check of this is a test: an attempt by Augustus to write a file outside the contract must be
rejected by the environment, not by persuasion. If a restriction is held only by an instruction in
`SOUL.md`, it does not exist.

## Formats

- Task and contract are TOML: human-readable, diffable, requiring no library.
- Run artifacts are a directory with `report.json` and `report.md` (the trajan format): the verdict is
  machine-readable, the render is for a person.
- The registry is `fasti/<date>.jsonl`: one line is one event with references to artifacts. Appended,
  not rewritten.
- Data schemas are versioned (`schema_version`), and a component must refuse to read a foreign version,
  not guess.

## Degradation

| What is missing | What still works |
|---|---|
| Augustus (the container is not up) | `pantheon verify`, `arch check`, `status` from the registry — by hand |
| Aurelius (no model) | Trajan checks by the policy; the architectural check is marked "did not run" |
| Caesar (no contract) | `verify` works on the change in the working tree; the attempt record is marked manual |
| Trajan (no policy) | `run` executes, but the result is marked "not checked", and there is no verdict |
| the personal Hermes | nothing changes: the box does not depend on it |

Rule: the absence of a component is a visible state (`not_applicable`, "did not run"), not a silent
skip.

## Link to the personal Hermes

Only `acta/`: one summary per closed task — what was done, what verdict, what decisions were made,
what remains. The personal Hermes reads it and accumulates its own context. There is no reverse flow:
the box does not request the assistant's memory and does not depend on its availability. Later a
summary across all boxes can be added, but that is the assistant's task, not Pantheon's.
