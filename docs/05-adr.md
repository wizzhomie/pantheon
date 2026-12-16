# 05. Architecture Decision Records

*Directory names since 2026-11-25 are Roman: `outbox` → `acta`, `ledger` → `fasti`, `artifacts` →
`tabularium`, `profile` → `persona`, `state` → `cella`, `tasks` → `mandata`, box → `castrum`.
The decisions in the ADRs did not change because of this — the names of the objects they refer to changed.*

The decisions are recorded so that they are not revisited without a reason. Status: `accepted`
(2026-11-24), `proposed` (awaiting the owner's decision), `archive` (outdated, kept for history).

---

## ADR-001. Augustus — a separate Hermes-agent instance for each box

**Accepted.** The project orchestrator is not new code and not a personal assistant, but a second
instance of `nousresearch/hermes-agent` (MIT) with its own volume, profile, keys and budget. One box = one project.

**Why.** Writing the agent loop, planning and memory from scratch is months of work for something
that already exists and is updated by others. The personal Hermes stays outside: mixing "the context
of my work" and "the context of the project" is a sure way to ruin both.

**Consequence.** Pantheon depends on a third-party runtime: its tool API and data format may change.
This is handled by pinning the version (ADR-010) and by the fact that the project's data and work
records live outside the runtime.

---

## ADR-002. The box lives next to the project, the project is mounted

**Accepted.** `~/pantheon/castra/<project>` with a compose file and volumes; the repository is mounted
inside rather than copied. The "real box" (a container the project is put into) is separate future work.

**Why.** The project stays clean: its git does not contain the launch infrastructure. The box moves as
one directory. No reverse dependency arises: delete the box and the project is intact.

**Consequence.** Two places instead of one; the link between them is a path in `castrum.toml`. When
moving to another machine the path may need editing — this is the only place.

---

## ADR-003. The truth about the project is in the repository, the work records are in the box

**Accepted.** Requirements, policy, the architectural model and ADRs are files in the repository,
reviewed as code. Tasks, contracts, attempts, runs, events — in the box.

**Why.** The project's promises must survive any box and be reviewed together with the code; the
history of work belongs to a specific box. One owner per fact — otherwise verification and memory diverge.

**Consequence.** A repository clone without a box is a project without history; a box without a project
is history without an object. Both states are allowed and visible.

---

## ADR-004. Caesar is the only recording tool Augustus gets

**Accepted (needs verification in practice).** Augustus's profile has no native shell, editor or file
writes; recording goes only through `pantheon run`, that is, through the Caesar contract.

**Why.** Powers that are held by text in a prompt are not held at all. If Augustus has a native shell,
Caesar becomes a formality, and the concept of "execution under control" becomes a declaration.

**Consequence.** Augustus is forbidden what he could otherwise do. Reading (checks, architecture) is
allowed directly — the restriction applies only to writing and launching executors.

---

## ADR-005. Trajan is trajan, the code computes the verdict

**Accepted.** The verification contour is not rewritten: trajan is used as is, through the contract
"change + requirements + policy → report". The verdict remains a function of code; the model may add
findings but cannot change the verdict.

**Why.** This is the only part of the ecosystem with proven operability: 690 tests, 25 cases, live
runs, reproducibility 48 out of 48. Writing a second contour would mean losing the evidence.

**Consequence.** Trajan inherits trajan's limitations: Python-centric checks, policy in TOML, a
reviewer through an OpenAI-compatible client. Extension happens through policy and plugins, not a fork.

---

## ADR-006. Aurelius: a TOML model in the repository, verification is deterministic

**Accepted.** The architectural model is a file in the repository (modules, allowed dependencies,
layers, invariants, `baseline`/`target`). Verification is deterministic, on top of existing tools
(import-linter, tach, dependency-cruiser), not a home-grown analyzer. The LLM proposes a draft of the
model, a human accepts it.

**Why.** "Component responsibility" and "a good interface" are not machine-checkable; what reduces to a
rule is checkable. A home-grown analyzer would be reinventing the wheel, which the concept forbids.

**Consequence.** Aurelius answers "which constraints apply and whether they are violated", but the
verdict is issued by Trajan.

---

## ADR-007. Routing is a table over the task's declared fields

**Accepted.** A task declares its scope: paths and type (docs / bugfix / feature / architecture /
security). The "scope → contours" table is deterministic. The LLM may propose changing the plan, but
the plan is data.

**Why.** An LLM classifier errs silently: a skipped architectural check is discovered weeks later. An
explicit field is visible in the task and can be contested by a human.

**Consequence.** A task without a declared scope does not start — that is cheaper than guessing.

---

## ADR-008. No RPC, bus or services in the MVP

**Accepted.** Files, CLI, return codes, json. One container per box (Augustus). There is no local API.

**Why.** "We'll need it later" is the main source of over-engineering; a second user and parallel
executors will not appear before the first scenario works.

**Consequence.** "Online" coordination is impossible; for a single engineer it is not needed either.

---

## ADR-009. Verification depth is a risk table that widens but never narrows silently

**Accepted.** The mapping "paths/change type → minimum set of checks" lives in the policy. The history
of findings may **add** a check; removing one is up to a human only and only by a record.

**Why.** Dynamic planning of checks is a right idea with a bad default implementation: if the model
defines it, depth becomes a mood. The minimum floor is data.

**Consequence.** Trajan can always check more than the minimum, but not less without an explicit decision.

---

## ADR-010. The Hermes image is pinned by tag in every box

**Accepted.** `castrum.toml` stores the exact tag; `latest` is forbidden.

**Why.** An update "with one command" would take down all boxes at once, and reproducibility is a
requirement we intend to prove.

**Consequence.** An update is a deliberate per-box operation, with a record in the registry.

---

## ADR-011. The outward flow is one-way

**Accepted.** The box writes a summary to `acta/`; the personal Hermes reads it. There is no reverse
dependency.

**Why.** The assistant must not be mandatory for work on the project, otherwise its failure is a
failure of development, and its context is a leak between projects.

**Consequence.** The personal Hermes may lag behind the box; that is normal and visible from the summaries.

---

## ADR-012. Pantheon's usefulness is proven by a pre-recorded expectation

**Accepted.** Before a run, the tasks and the expected result (verdict, findings, constraints) are
fixed; after the run they are compared. The protocol is in [09-evaluation.md](09-evaluation.md).

**Why.** This is the only way to distinguish "the system is useful" from "the system starts"; in trajan
this principle produced 0 false alarms out of 4 instead of a confident "it works".

**Consequence.** Demonstrations of "look, everything is green" do not count as a result.

---

## ADR-013. The architect is an adviser in a separate session of the same agent, not a second instance

**Accepted 2026-11-24, to be implemented.** The architectural role is a second session of the same agent
in the box: the project is read-only (including git history), with its own instructions and tools. It
does not write code or tests and does not push; its product is documents (brief, audit, ADR, plan), the
architectural model and requirements, and they enter the project only through the gates, like any
change. Approval of the frame is an environment record with the model's fingerprint, not a field in a
file that this role can rewrite; a task built against an unapproved frame cannot close silently.

**Why.** Two instances give two memories, two keys and two states, while the boundary that protects is
write permissions and the exit contract, not the number of processes. A separate session at the same
time keeps the main thing: a conversation only about architecture, operational memory does not flow
into it.

**Consequence.** Architectural changes go the same way "task → gates → checks → record → approval" as
code; the task type and the path policy differ.

---

## ADR-014. The task type restricts paths in the gates

**Accepted 2026-11-24, to be implemented.** A task type has a table of allowed paths, and a task may
declare only a subset: code cannot touch `.pantheon/`, architecture cannot touch `src/` and `tests/`. A
refusal comes with a reason and a record, like any other gate refusal.

**Why.** Today the allowed paths are taken from the task itself, so any task could declare the
architectural model for itself, and the role boundary would rest on a promise.

**Consequence.** The type table lives in the project repository and is reviewed as code; a new role is a
row in the table, not new gate code.

---

## ADR-015. The commit comes after verification, and it is the only thing the gates leave in git

**Accepted 2026-11-24, to be implemented.** A change is applied, checked, and only then committed —
with the verdict and a reference to the report in the message. The commit includes only this task's
paths, the author is a service account, pushing only at the owner's request. A failed verdict is also a
commit with a note, not silence.

**Why.** History becomes evidence rather than a list of edits; after a task the tree is clean and there
is a rollback point. The retry fingerprint is computed from file contents, so commits do not break a retry.

**Consequence.** Every task's verdict is visible in git; a failure cannot be hidden.

---

## ADR-016. A campaign ties the frame to the work

**Accepted 2026-11-24, to be implemented.** A campaign is the promise "the project must become like
this": a brief, the frame's fingerprint, an acceptance criterion, a budget and ordered steps with
dependencies. A step declares intent and acceptance, not a diff. Augustus writes the steps himself
according to the approved architecture, the architect checks compliance with the frame. The campaign's
verdict is computed by code: all steps decided, the architectural check passes, the acceptance criterion
met, the budget not exceeded — otherwise the campaign is not closed. The plan has revisions: mechanical
changes (split a step, reorder independent ones, narrow paths, refine a step's budget) Augustus makes
himself with a record of the reason; semantic ones (a step's acceptance, the set of steps, the intent,
the frame's fingerprint, the campaign budget) — only with the owner.

**Why.** Without a campaign, twenty correct diffs produce an architecture nobody wanted: each task is
checked separately, and no one keeps consistency between them. A rigid plan that stops at any deviation
hits reality on the very first step.

**Consequence.** The final verdict refers to the plan revision that was executed; "we did the wrong
thing" is a diff between revisions, not a recollection.

---

## ADR-017. The brief is a promise, the audit is evidence

**Accepted 2026-11-24, to be implemented.** The brief (goals, non-goals, constraints, success criteria,
open questions) lives in the repository: it is a promise about the project, it must survive the box. The
audit (what the project is, what it consists of, where boundaries are violated, where documentation has
diverged from code) lives in the box: it is evidence about a specific tree on a specific date; in the
repository it would become aging documentation. The audit's conclusions enter the brief or the
architecture only through the owner.

**Why.** Approval and a date are different things. A promise is approved by a human and is valid until
it is replaced; evidence is not approved, it has a date and a fingerprint, and it ages.

**Consequence.** A project without a box loses the audit, but not the brief and the frame; a skipped
phase is recorded as a gap, not hushed up.


---

## ADR-018. Campaign mode — two ways to close a step, one commit rule

**Accepted 2026-11-24, to be implemented in parts.** A campaign has a `mode` field: `manual` (each step
waits for the owner after the verdict) and `auto` (steps close themselves). The commit rule is the same
for both: a local commit only after a `pass` or `pass_with_conditions` verdict, with the verdict and
report in the message, only the task's paths, a service author, push by hand. The difference between the
modes is not in verification but in who says "next". The auto mode's safeguards are part of the campaign
object from the very beginning, even while there is no executor: the campaign budget and the step
ceiling, the number of attempts, the loop detector, the frozen plan (mechanical edits are allowed,
semantic ones are not), the ban on pushing and the ban on meaningful changes to the frame. An unknown or
undeclared mode stops work instead of silently becoming manual.

**Why.** Autonomy is tempting to make a second, shorter path: "if no one is watching, we commit without
verification". Then manual and auto modes stop being one contour, and code appears that no one has
checked — exactly what the whole project defends against. A mode that is declared but cannot work is
also dangerous: it looks like working autonomy. Therefore `auto` honestly refuses while there is no
executor: the gap is visible rather than hushed up.

**Consequence.** Work order step 2 (commit after verification) is already the first piece of the auto
loop: the decision "to commit" is computed by code from the verdict and the mode, not by the caller.
Attaching the executor later will be an addition, not a rework.

**Update 2026-11-24.** The executor has appeared (ADR-022): `auto` executes `pantheon advance`; the
commit rule and the safeguards stayed the same, so the refusal "there is no runner yet" is lifted.

---

## ADR-019. A retry only when the verdict names a reason, and only if the change itself changed

**Accepted 2026-11-24, to be implemented together with the campaign.** In auto mode a retry after a
non-`pass` verdict is allowed when the reason is named by the verdict and lies inside the task's paths
(a finding in the code that can be fixed), and when the new change differs from the previous attempt.
The number of retries is limited by attempts and the step budget. A technical read failure (the reader
did not answer, the cost was not named) gives one repeat attempt, the second is a stop. Stop
immediately, without retries: the finding requires changing the set of allowed paths, the type, the
frame, acceptance or the set of steps; the same change fingerprint or the same findings; the budget is
exhausted; there is no reader.

**Why.** A retry is progress only if what the check pointed at has changed. Otherwise it is the same
attempt paid for twice, and the model "trying again" instead of code that said "no". A retry started by
code for a named reason and a retry started by the model on a mood are different things, and telling
them apart after the fact is impossible.

**Consequence.** A human gets not "it did not work" but "three attempts, the finding repeated twice,
stopped". Could not is a recorded stop with a reason, not silence.

## ADR-020. Context is assembled by code: a digest of records and a package for the task

**Accepted 2026-11-24.** The project's memory is the box's records: the task contract, the gate attempt,
the verification report, the commit. The model does not need the whole archive but the answer "what has
already happened around these paths". Code writes it: the digest
`tabularium/commentarii/digest.json` — one line per finished task (goal, type, verdict, touched paths,
address of the full record), deterministic and bounded, with named edges (how many records did not fit,
what is unreadable). Before a model call, code assembles the package
`tabularium/<task>/fascis-<at>.json`: the approved frame with its fingerprint, records whose paths fell
into the declared scope (with the selection reason), pointers to full records, a size ceiling and a
`left out` line about everything that did not make it in. The package goes into `request.json`, into the
dispatch record, into acta and is printed with `--json`; the model sees it before the first token.

**Why.** If the model looks for context itself, the cost of the search is invisible and "what it read"
is unverifiable. If the context is put into the prompt by hand, it drifts away from the records and
from the frame. Code assembles it from the same files it computes the verdict from: the selection can
be recomputed, and the run record says what exactly the model knew. A pointer instead of a copy is not
economy for economy's sake: the full record remains the single source, and the package is a table of
contents to it.

**Consequence.** The package is bigger than a prompt without context: this is a conscious price for the
model knowing the history. The saving should be shown by a campaign (the same verdicts, fewer calls and
tokens), so the read log and the read budget remain the next step rather than an invented number now.

## ADR-021. A retry is a decision of code, not a second launch

**Accepted 2026-11-24.** A campaign has `mode` and `attempts`; a step retry goes only through
`pantheon step --retry`, and code permits it, not a human and not the model. The decision is built like
this: the step is closed — there is nothing to retry; a recorded stop is not revisited; exhausted
attempts and a spent campaign budget — stop; there is no verdict (the gates refused) — stop, a second
identical refusal will achieve nothing; a finding with a location outside the declared paths — stop,
the plan or the frame must change; a finding inside the paths or a failed check of the declared change
— retry allowed. Before a retry, the failed attempt's draft is rolled back with its own diff, so that
the retry starts from the accepted tree and the commit remains "HEAD + change". If the model answered
with the same diff, it is not applied a second time: the fingerprint in the project's coordinates
matches, the step records a stop.

**Why.** A retry is the only place where autonomy can imperceptibly turn into a paid loop: the same
error, the same model, the same price. The permission "once more" sounds like an action, but it is a
decision, and it should be made by code for a named reason, not by the one who is tired of watching.
Rolling back the draft is not cleanup but a condition of honesty: the commit promises "the verdict
refers to this change on this tree", and the tree must not be stitched together from two attempts.

**Consequence.** Auto mode remains declared and blocked while there is no runner: the safeguards are
already written and tested, so the runner will execute a ready rule rather than invent it.

**Clarification 2026-11-28, after the first live run of the package-campaign.** "There is no verdict —
stop" was written about a change that the gates refused after the model. A refusal at the gates *before*
the first model call is different: nothing is spent, there is no change, there is nothing to retry, and
what needs fixing is the task or the gates. Therefore such a refusal is recorded with `attempts = 0`
(the attempt is not spent, even if the old record stored one), and `--retry` is allowed with the reason
"the gates refused before the model call"; the attempt ceiling and the budget are not spent on it.
Otherwise a typo in the plan burned the step's only attempt, and a fixed gate could not start the work
without rewriting the plan.

## ADR-022. The runner executes a ready rule, it does not start its own

**Accepted 2026-11-24.** The campaign runner is code that asks the plan "which step is ready", runs it
through the same function as `pantheon step`, and asks the retry rule (ADR-021) whether another attempt
is possible. It decides nothing itself: the order of steps is the order in the plan file, the verdict is
Trajan's, the commit comes after the verdict, a retry is for a named reason. The number of iterations is
derived from the plan (the sum of attempts over the steps), not set by a constant in code; therefore
"how much is allowed" is answered by the owner in the file, and the runner merely does not exceed it. A
run that stopped must name the reason, write it into `run-*.json` and into fasti, and exit with code 2;
a run without a stop — 0 only with the `complete` verdict. A single task with `mode = "auto"` refuses:
automation is a property of a campaign, which has a rule and accounting, not a flag on a single run.

**Why.** The runner's temptation is to become a second place where a decision lives: its own list of
conditions, its own ceiling, its own reading of "ready". Then the auto path and the manual step would
start to diverge, and the verdict would stop being the single source of truth. One path code and one
ceiling taken from the plan keep autonomy boring — and boring autonomy is the reliable kind.

**Consequence.** ADR-021 kept `auto` blocked while there was no runner; the runner has appeared and uses
the same rule, so the stub is removed, while the refusal for a single auto-task remains — now it says
where to go (`pantheon advance`), not "there is no executor".

## ADR-023. An auto-run starts only from an accepted tree

**Accepted 2026-11-24.** Before the first step `pantheon advance` asks git what is uncommitted in the
project; if there is something, the run does not start but names the paths. Manual `pantheon step` does
not require this: there a human who sees the tree makes the decision. The draft of a stopped campaign
deliberately stays in the tree — it is read before fixing; but the next automatic run must not judge
someone else's work as its own.

**Why.** The measurement of code steps (2026-11-24) gave a false `hold`: the tree still held a file from
a previous stopped campaign with an unclosed quote, and `ruff`/`mypy` judged it, not the new change.
Checks judge the tree, not only "HEAD plus change", so a dirty tree makes the verdict untrue — and the
verdict here is the product. A refusal is cheaper than trusting a false `hold`.

**Consequence.** An auto-run on a project with working edits is not "not yet allowed" but "first decide
what to do with them": commit, revert or remove. Pushing is still out, and the ban on pushing does not
depend on this decision.

## ADR-024. A retry gets the reason for the refusal

**Accepted 2026-11-24.** When a step is retried, the request to the executor carries a `previous` block:
the previous attempt's verdict, the failed checks (with their message) and findings with locations. The
first attempt gets `null`; a closed step has no reason. Both executors print these lines in the prompt
under their own heading rather than hiding them in the shared context. In passing, the prompt says that
every file ends with a newline: this is a project rule, not the model's guess.

**Why.** The measurement of 2026-11-24 (`c-b1`) showed: the second attempt wrote correct code and a
correct test, but without a trailing newline — and was stopped by the linter. The reason for the
previous refusal was not reported to the model, so the retry fixed something random. A retry under D20
is called for a reason; that reason must reach whoever will fix it.

**Consequence.** A retry stops being "the same request again" and becomes an answer to a specific
refusal. This does not weaken rule D20: the decision to retry is still made by code, and the model gets
only the facts of the record — verdict, checks and findings, without someone else's advice.

**Supplemented 2026-11-25.** The same for a single task: `pantheon resume --retry` assembles `previous`
with the same function as a campaign step, and before the retry rolls back the previous attempt's draft
(`caesar.revert`) — the executor reads files from disk and otherwise would read the rejected one as the
project. The pilot found this on `c-d4`: three retries of `c-d2` were blind (`previous` carried
`null`), because the seeing retry had been run only through a campaign.

## ADR-025. The gates recompute the patch header from the body

**Accepted 2026-11-24.** Before applying, the gates compare each hunk header with its body. If the count
does not match, the header is recomputed from the body, the body is applied in full, the model's
original diff is placed alongside (`change.source.diff`), and the attempt's reason names the fix.
`git apply --recount` is not used: the record must match the tree, so the recomputation is done by the
code itself and the result is written to `change.diff`.

**Why.** The measurement of 2026-11-24: the model regularly writes one line fewer in the header than in
the body. `git apply` trusts the header, silently drops the extra lines and returns 0; `--check` also
returns 0. So `c-b1` and `c-k3` got a truncated file and failed the checks, although the diff was
correct, and the measurement recorded it as "bad patch quality". Gates that apply something other than
what is written in the diff judge the wrong file — this is a silent pass, forbidden by the doctrine.

**Consequence.** A format error in the header no longer costs an attempt and does not distort the
verdict. The body counts as the change: the model is responsible for what it wrote, and the gates for
making what was applied match what was recorded. If the owner prefers that the model fix the format
through a retry, this is replaced by a refusal with a reason — the recomputation is then removed.

## ADR-026. The read log and the read ceiling per task

**Accepted 2026-11-24.** The executor answers with a `reading` block: how many files and characters it
read, the token estimate, the declared ceiling and everything left beyond it (file names, truncated
files, unreadable files). The box writes this block into `proposal.json`, into `dispatch-*.json`, into
the output of `pantheon dispatch`, into `pantheon status` and into acta. A task or campaign step may
declare `max_read_chars`; the ceiling moves into the request's `limits`, and the executor does not read
beyond it: a file that does not fit is not read halfway — reading stops and the remainder is named. If
the ceiling does not fit a single file of the scope, the adapter answers with an error before the model
call: an empty request is not sent.

**Why.** The measurement of 2026-11-24: a code step cost ~20k tokens, and from the record one could not
tell what exactly went into the request, while truncation at 60k characters was visible only in the
prompt. The step's price grew with the size of `src/**`, and "why is it expensive" remained a guess. The
log makes reading as much a fact as money: it can be counted and limited rather than discussed.

**Consequence.** A step gets an honest, verifiable read limit; everything left out is named, so the model
and the human see what the model did not see. Addressing records by digest (the next step 3.2) reduces
the volume itself: the log will show where reading is redundant and give numbers for that decision. The
container executor does not observe reading — its line says "not reported" rather than pretending to be
zero.

## ADR-027. A record's address is part of the memory protocol

**Accepted 2026-11-25.** Every record in the digest has an address `<task>/<time>`; it is printed in
`pantheon records`, in the package and in the run record. A task or campaign step may list addresses in
`records`; the box resolves them against the digest before the model's first token, an unknown address
is a refusal, a named record enters the package with the reason "named by the task" and takes one of the
six places.

**Why.** Selection by paths is a heuristic; a step often depends on a record whose paths are different
(format, decision, someone else's module), and until now the only way to say this was to edit the
heuristic. An address turns the digest from a list into an index: one can refer to it without explaining
a path. The check before the model call matters: a typo must not cost a call and must not silently
deprive the package of history — a silent skip here would be exactly the "silent pass" forbidden by the
doctrine.

**Consequence.** The project's memory becomes addressable for the plan: the plan's author can name the
record he considers decisive instead of hoping the path heuristic finds it. More than six named —
refusal; an address outside the digest (older than 200 records) is not addressable, and this is said. An
address is not a path: the record's file stays where it is, and reading it again is unnecessary until
the model decides that it decides the work.

## ADR-028. The reader reads only the declared paths

**Accepted 2026-11-25.** `persona/reviewer.toml` may declare `when_paths`. If the key is absent, all
changes are read, as before; if present, only a change that touches at least one of the declared paths
is read. The decision is made from the paths in the diff that the gates applied, before the reader is
called. A skip is not silent: the reason `not read by declaration (...)` goes into `dispatch` output,
into the record (`review_skipped`), into acta and into the "what we did not check" list, and
`dispatch --json` returns it as a field. `--review` for one run overrides the declaration.

**Why.** The reading measurement (2026-11-24): on a change that introduces behavior, the reader found
three confirmed findings for 0.095 cents; on a comment — zero for 0.16; on a note in `docs/` — zero for
0.016. Reading documentation is paying for zero, and switching the reader off entirely is losing
findings on code. Declared paths express this with one profile field, not a flag on every run and not a
human's memory.

**Consequence.** A saving does not look like reading: a skip has a reason, and it stands where the
reader's verdict would have stood. If a change did not touch the declared paths because of an error in
the profile's paths, this is visible as "not read by declaration", not as "no findings". No key — the
behavior is the same, so old profiles do not change; `status` prints which paths are read.

## ADR-029. The model is chosen by task type, the price is declared together with it

**Accepted 2026-11-25.** `persona/executor.toml` may declare `[models.<kind>]` with the fields `model`,
`price_in`, `price_out`. The harness chooses the model before the call by the task's `kind`: the record
for the type, otherwise the profile's `model`. The chosen model goes into the request as the `model`
field, the price into the command's environment, the decision into `proposal.json` (`model_choice`) and
into the `task.executed` event (`data.model_choice`). The price is optional: without it the environment
is not overridden and the price stays with the command. One half of the price without the other is a
profile refusal.

**Why.** The box already declares the task type and already runs paths and checks by it; the model is the
same kind of decision, and keeping it in the profile is more honest than keeping it in a human's memory.
The price goes with the model because our adapter computes the cost from the declared rates: pick a
cheap model with an expensive price and the record will lie about money, and the ceiling will be
compared with a foreign number.

**Consequence.** The decision is visible in the record, not only in behavior: `model_choice` says
whether the type's record or the default profile was taken. There is no value without a quality
measurement yet: the mechanism is made, and the numbers are a matter for the task set from §09; closing
3.1 on "cheaper without a quality drop" waits for it.

## ADR-030. Reading says what it did not see

**Accepted 2026-11-25.** Trajan renders the prompt from the diff under a ceiling (120 KB) and parses the
diff under a 200 KB ceiling; everything that did not fit it names in the prompt with a "not shown" line,
and in the report with the number of shown files and the `truncated` flag. The box reads these fields
and, if the number of shown files is less than the number of touched paths of the change, writes into
"what we did not check": "the reader saw N of M files"; if the diff was truncated during parsing — "the
change was truncated before reading". Both gaps are independent of the price gap: a truncated reading
whose count exceeded the ceiling names both.

**Why.** "No files found" and "files not shown" are different facts, and in the record they looked the
same. A live run: a 368 KB diff, the reader saw zero files, and the verdict would have closed as an
ordinary `pass` if the checks had not failed for another reason. The place for such a line already
existed — the "what we did not check" section — only the data from the report was missing.

**Consequence.** The gap became part of the reading contract: truncation is not "zero findings" but a
named reading boundary. The number of files in the report now means "shown", not "parsed"; old reports
are read as before, because the field appeared before the flag.

## ADR-031. Checks are chosen for the task, the path sets the lower bound

**Accepted 2026-11-25 (principle); the path mechanism and the debt counter are done, there are no named
sets.** A project's checks declare three sets — fast, normal, full; a task declares which one it needs;
the gates refuse if the set is below the lower bound by paths (core, public API, frame — full only). The
verdict names the set and what was not run. Fast verdicts accumulate debt: after N or after a change of
direction the next run is full. Done: `status` shows the debt, after five narrow verdicts the next
`dispatch` runs the full policy; a repeated verdict is not counted twice.

**Why.** A full set for a one-file edit is not reliability but noise. At Pantheon's root `make check`
runs 988 tests for any edit and takes about two and a half minutes, while a model call takes 12 seconds.
The gain comes not from "fewer checks" but from "only those relevant": other suites do not check this
edit, they just burn time.

**Consequence.** "Green" stops being one word: it gets an area. The full set remains the reference
point — before a push, after a change of direction, after accumulated debt. If a project declared only
the full set, the behavior is the same. The speed measurement is `pilot/speed.md`; while there are no
numbers, the mechanism is not considered proven.

## ADR-032. Continuous work is a stream, not a sum of tasks

**Accepted 2026-11-25 (principle); the brief, the feed and the queue are done, there is no daemon.**
Continuous work is conducted as a stream: a brief (what we are building and why) and a feed of
attempts. A discarded approach is a record with a reason; verdicts fall into a queue and are read
later. A campaign is a special case: plan, steps, revisions, runner; a stream is a plan that changes
along the way.

**Why.** In continuous work the direction changes: a feature is introduced on the fly, an approach is
discarded, an earlier one is partly returned to. If every attempt is a separate task, the history
crumbles, and the next agent (or the owner a week later) repeats experience that has already failed. A
chat remembers the conversation but not the maze; the box must remember the maze.

**Consequence.** The unit of record is the stream, not the task: verdicts remain, but are read in the
context of "what we are building and what we have already discarded". A synchronous `dispatch` is not
suitable for a stream — a queue is needed. The mechanics of revisions already exist (D16); a direction
record is added.

**Mechanism 2026-11-25.** The brief (`--brief` + `--why` + `--milestone`) is written to
`tabularium/fluxus/brief.toml` and checked against the approved frame; the queue is frozen copies of
tasks in `tabularium/fluxus/queue/`; `--next` runs the oldest with the same `dispatch` under a lock and
writes the verdict to the `feed.jsonl` feed; `--discard` writes the reason for a discarded approach;
`--mark-read` is an event. There is no background worker: the operator runs `--next`.

## ADR-033. The R&D loop is a universal scheme "question → experiment → run"

**Accepted 2026-11-25.** A research declares a question and a budget; an experiment — a hypothesis with
a prediction, an optional change, a matrix of runs (parameters × repeats), metrics with a unit,
direction and threshold, resources (tools, data, models, workers) and a budget; a run — a command whose
output the box stores and from which it extracts numbers. Code compares the numbers with the thresholds
and by a declared rule chooses the next experiment or closes the question. A change of the question,
threshold or graph is the owner's decision.

**Mechanism 2026-11-25.** A research is `.pantheon/studia/<id>.toml`; a run is `pantheon study --run`:
a matrix of parameters and repeats, commands in the declared cwd/environment, numbers are extracted by a
template, the aggregate is declared in advance, the threshold gives the verdict on the hypothesis, the
`on_confirmed`/`on_refuted` table — the next step. A run without a number is `failed`, not `refuted`. An
experiment does not yet declare a change, so the code's verdict is "not run"; money is only the number
printed by the command.

**Why.** A big task is not closed in one pass: first a hypothesis, then a run, then a number, and only
then a decision. The scheme is universal because it does not know the subject — only runs, numbers and
comparisons; the domain stays in the project as commands. This is not a separate evaluation corpus but
the same discipline of "expectation before the run", applied to another subject.

**Consequence.** An experiment has two verdicts: the code checks and the fate of the hypothesis. A
refuted hypothesis with green checks is a success of the loop. A discarded branch stays in the record.
Inside the loop every run is ordinary: the same executor, gates, checks and record; there is no new
executor.

## ADR-034. Pantheon is a harness for the owner: frame and rails

**Accepted 2026-11-25 (direction); the frame and approval are done.** The system guides not only the
agent's change but also the owner's process. Project onboarding is a conversation point by point; the
result is the frame: brief, goals, milestones, metrics, principles, the architectural model and
requirements — in the repository, approval — by a record in the box. A task names the milestone it
serves; work without a milestone is rejected. A departure from the frame is one of three revisions: add,
rewrite, revisit; the heavy ones require a risk note and a repeated approval. The answer "at your
discretion" is an answer: the box takes the default and records the delegation.

**Why.** Without rails a harness turns into an accelerator of whims: the agent willingly does what it
was asked, and the project drifts aside — one task pulls in the second, the approach changes, what was
done is abandoned. Rails do not forbid changing direction; they require that a change of direction be a
decision with a named price, not a side effect.

**Consequence.** A second contour appears — governance: frame, milestones, revisions, questions. It does
not cancel the first (task → verdict) and does not slow it down: the fast set lives inside the rails,
and the question is asked at onboarding and at revision, not on every task. Rails hold only what passes
through the box; direct edits past them are an open question recorded in `docs/12-rails.md`.

**Mechanism 2026-11-25.** The frame is `.pantheon/rails.toml` (brief, goals, milestones, metrics,
principles); `pantheon rails` shows it and names what is unfilled, `pantheon rails --approve` writes a
record with the fingerprint and the accepted delegations. Approval refuses while there is no brief,
goal, milestone or metric: there is nothing to approve. A task declares `milestone`; an approved frame
refuses a task without a milestone and a task with a milestone that is not in the frame; `outside_plan`
records the reason for leaving the plan. If the frame is not approved, the task proceeds, and the gap is
named in the record. A departure from the frame is a revision record: `add` (light), `replace` and
`revisit` (heavy, with answers to "what will break" and "what will we lose"); a heavy revision does not
admit tasks until the new frame is accepted, and the previous tasks are listed in the record.

## ADR-035. Rigidity without clipping: a task has two checks

**Accepted 2026-11-25.** The box holds three things at once and sacrifices none: rigidity (the verdict
is computed by code, not the model), verifiability (every edit has a check that judges it) and control
(the model does not fit its answer to what judges it). The fourth thing that must not be lost is room
for work: an agent that has no visible sign of "ready" writes blindly and spends attempts on guessing.

The decision was to split checks by role. A task has a hidden check (`repro`): it is run before the
change, attached to the policy and issues the verdict — the model does not see it. And there is a
visible one (`self_check`): it is shown to the executor in the request, the box runs it after the change
and records the result next to the verdict, but it never enters the verdict. Both check the same
behavior on different data: fitting to the visible dies on the hidden, and the sign of this — "visible
green, hidden red" — enters the record as a separate line and the retry facts.

In the executor's request the visible check stands with a direct explanation: it is visible, but another
one judges. A retry gets the words of the visible check, not the hidden one: otherwise the second check
would become the first, and the point of the split would vanish on the second attempt.

**Why.** The pilot of 2026-11-25 (`c-d4`, `c-d4b`, `c-d5`) showed: a model working with tools (the same
`deepseek-flash` that writes this repository) solves the task, while an executor with one shot and no
hands does not. The answers were correct in idea (331–495 tokens) and failed where the result needs to
be seen. At the same time, "just show the model the check that judges it" is exactly the fitting for
whose ban the checks are computed by code (D8, D25).

**Consequence.** A defect task now carries two checks, and this is the task author's work: the visible
one must be honest (an edit that passes the hidden one passes it too), and the hidden one stronger in
data (other values, another input), otherwise it will let fitting through. A divergence of the checks is
not a box error but a fact: it is recorded, named in the report and enters the next attempt's facts.

## ADR-036. The task's shape sets the budget, not one ceiling for everything

**Accepted 2026-11-25.** A task has gained a `shape` field: `patch` — a few lines in the named places,
`file` — one whole file, `multi` — several files. The box declares a table `[shapes.<shape>]` with an
answer ceiling and, if needed, a price; a task may ask for less only, and a shape the box does not have
is a refusal before the model call. The shape also goes into the request in words: the model knows what
size of answer is expected from it and may answer `ERROR:` if the edit does not fit that shape.

**Why.** The pilot of 2026-11-25 showed a failure not of knowledge but of scale: on a task that needs a
few lines, the model answered with an attempt to rewrite the whole file (24 and 44 copies of the first
hunk, 4,096 tokens into the ceiling). One answer ceiling for all tasks is either clipping (a small task
gets a small answer that does not fit) or waste (a big task gets a small ceiling and repeats). The
decision is to declare the size in advance, like a budget, and keep the answer within it.

**Consequence.** The complexity estimate becomes part of the task and is verified by the record: the
report contains the declared shape and its ceiling, and a cut-off answer and an `ERROR:` from the model
are two kinds of "the estimate was wrong". The answer ceiling no longer depends on an environment
variable: the shape has its own, the box has its own for the case when no shape is declared.

**Supplemented the same day (rigidity on the way out).** Words do not convince the model of the shape:
`c-d7` with `shape = "patch"` and the phrase "do not rewrite the file" still answered with a retelling
of the file. Therefore the shape gained boundaries — `max_changed_lines` and `max_files`, declared by the
box: an answer larger than declared is called "not in shape" by the gates, is not applied, and both
numbers are passed into the record and the retry facts. This is the second half of the scheme: the shape
is not only a ceiling on the answer size but also the rule by which the answer is accepted or not, and
only code can check it, not the model.

## ADR-037. The task budget is a sum, attempts are counted, a retry without progress stops

**Accepted 2026-11-25.** A task's `budget.max_cents` is a ceiling for the whole task, not per attempt.
The harness adds up the price of the calls made from `proposal.json` (a call that did not name a price
is counted by the box's ceiling, and if there is no ceiling, the sum is called a lower estimate), and
the next call gets only the remainder: `limits.max_cents` in the request is the remainder, not the
declared budget. The task gained `max_steps`, the box has the same key; the minimum applies. Before a
call the task may stop: `state = "stopped"`, `stop_reason` and exit code 2 — on an exhausted budget, on
the number of calls, or when two applied attempts in a row failed the visible check with one code and
the same words. The visible check's result is written next to the attempt
(`tabularium/<task>/<n>/self-check.json`), not only into the run record: the attempt has its own number,
and two records in one second will not overwrite it.

**Why.** The click pilot: eight attempts for one defect cost 12.3 cents with a ceiling of 2–3 per call.
Every attempt got the task budget anew because the budget lived in the attempt's contract, not in the
task; there was nothing to limit it with except the campaign's number of attempts, and a single task did
not have even that. "Stop on money" worked only for one call.

**Consequence.** Eight attempts on a task with a 3-cent budget now cost no more than 3 cents, and the
ninth does not start. A task that gets the same visible check failure stops by itself instead of waiting
for the budget to run out: "no progress" is a fact from two attempts, not the model's opinion. A stop is
not a verdict: the task is not closed and not returned, it is stopped with a reason, and `resume`
continues it from the artifacts. The acceptance rule has not changed: the verdict is still computed by
Trajan.

**What this does not change.** The ceiling of a single call stays with the box and the shape; a task may
ask for less. "How much is left" is not stored as a separate counter: it is computed from the records, so
a forgotten or forged counter cannot exist. The price of reading the change enters the task's sum per
the run record; a call without a price is not considered free — it is counted by the ceiling, and if
there is no ceiling, this is named in the stop reason.

**Found during implementation, not fixed.** Two `dispatch-<time>.json` records in one second are written
to one file: the second overwrites the first. On a real run this is rare, in tests it is routine;
therefore the "no progress" signal reads the attempt files, not the run records. The loss of a record
itself is a separate defect, it is recorded in the handoff and awaits a decision. The summary in `acta/`
is one per task per day — this is intentional: history lives in the records, acta is what the owner
reads.

## ADR-038. Two engines: one answer and steps, and both through the same gates

**Accepted 2026-11-25.** The box has two execution engines, declared by the `[engines.<kind>]` table in
`persona/executor.toml`: `one-shot` asks once and lives with the answer, `steps` applies the answer, runs
the task's visible check and asks again. The engine is chosen by the task's `kind`, like the model (D30),
and the decision is written to `proposal.json` (`engine`, `engine_choice`) and to the record (`engine`). A
step needs a call ceiling — the task's or the box's `max_steps`; without it `steps` refuses before the
first call. The protocol is the same plus `turn` and `turns`: the call number and a brief history of the
previous steps (what the gates did with the answer, what the visible check said). The answer may say
`done` — the work is finished, there is no diff.

**Why.** The click pilot showed the limit of one call: the model does not see what its edit did to
behavior, and eight attempts in a row hit the same failure. For a small task the cheap one-shot call
remains right; for a complex one an agent is needed that reads, tries, sees the result and corrects
itself. The second mode does not cancel the first and does not start a second writer: every step passes
through Caesar, and the verdict is still computed by Trajan over the accumulated tree.

**Why not a working copy with a final diff.** A copy would give the agent freedom but would turn control
from a ban into detection: the project changes in the copy, the gates see one big diff at the end, drift
is visible late, and a second tree appears to synchronize. Steps through the gates give the same property
more cheaply: a gate refusal is visible to the next step as a fact, not as a surprise at the end.

**Consequence.** Loop stops are deterministic and computed from the records: the call ceiling, the
remaining budget, two applied attempts with the same visible check failure, a repeat of an already
applied diff, an answer without a patch or `done`, a gate refusal, the visible check passed. A stop does
not cancel the verdict: if at least one step was applied, `verify` is computed over the accumulated tree,
and `stop_reason` stays in the record; `state = stopped` and code 2 — only when there is nothing to
change. The commit after `pass` is assembled from all applied steps in order, with the same `git apply`
into a temporary index. `resume` without `--retry` continues an unfinished loop from the records,
`resume --retry` rolls back all steps of the last run (last first) and writes `reverted.json`.

**What this does not give.** The model does not run its own commands and does not write to the project: a
step's tools are to read the project, propose a diff, see the tail of the declared check; everything else
is done by the box. The price grows with the number of steps — it is limited by ADR-037 budgets, not by
optimism. The live run c-d10 was made 2026-11-25 and failed: four calls, none applied, 4.03 cents —
`deepseek-flash` spent the answer ceiling on reasoning and returned no text, both in `steps` and in the
control `one-shot`. The cause was measured 2026-11-26 (see `docs/09-evaluation.md`): on this task the
model spends 17,402 reasoning tokens, and the ceiling was 8,192; with a room of 32,768 it finishes by
itself and gives a diff that passes both checks. After the move to a money room (ADR-039) the live
`c-d11` passed on 2026-11-26 in one step: 15,498 reasoning + 250 answer, 1.95 cents, pass on `repro`. The
loop mechanics are proven both by a live run and by tests; the next question is not the design of the loop.

## ADR-039. Money is the budget, the call room is a derivative

**Accepted 2026-11-26.** The only budget handle of a task is money (`max_cents`) and time; the answer
room is not declared by the change shape and not set by a constant. Before a call the box computes it
from the remainder: minus the reserve (a quarter on steps, a tenth for `one-shot`, not less than 0.5
cents and the prompt's cost), the remainder is converted to tokens at the model's output price and
clipped by the provider's ceiling (`max_output_tokens` in the model or box profile). If the price is not
declared, the room equals the provider's ceiling, and the record says the price is not limited before the
call; if there is not enough money for a useful call — the record `insufficient-budget` and no call. The
shape (`[shapes.<shape>]`) now declares only the scale of the change (`max_changed_lines`, `max_files`),
not the room and not the price.

**Why.** Live c-d10 showed that a technical token ceiling chosen in advance determines which tasks the
model can solve at all: on this endpoint reasoning is included in `max_tokens`, the model spends 17,402
tokens on the task, and the shape gave 8,192 — a cut in the middle of a thought, four empty answers,
4.03 cents. Tokens are money in another unit; the budget must be money, and the room its conversion,
otherwise every new model requires a new calibration of the same table.

**Why not "one adaptive retry on truncation".** With a money room, truncation means the room was spent
to the last token, and the budget remainder is the reserve, out of which only a smaller room can come. A
retry within the same budget cannot give more room; it will buy less and truncate again. Therefore the
box does not pretend to retry: it records `finish_reason`, the room and `reasoning_tokens` and says that
a bigger room is a budget decision (`resume` with a raised `max_cents` is already a new budget). This is
proven by arithmetic and by a test on the room.

**Consequence.** `proposal.json` gained `finish_reason`, `billing_status` (`billed`, `not_billed`,
`unknown`), `max_tokens` and `truncated`; `usage` gained `reasoning_tokens` and `answer_tokens`. `spent`
does not count `not_billed` as money or as a call: a call without a key no longer eats the budget.
`limits.max_answer_tokens` is the computed room, not the shape; `PANTHEON_MODEL_MAX_TOKENS` remains only
for a direct call without a box. The "at least two steps" acceptance is removed: one successful step is a
successful execution of `steps`, and the continuation of the loop is verified by a deterministic test,
not by forcing a live model to take an extra step.

**What this does not give.** The room does not guarantee that the model will finish: it guarantees that
the call will not spend more than is left, and that truncation will be visible with a reason. A big task
is still split into steps or tasks: the shape allows 4,000 lines, but the room is computed from money,
and if it is not enough — that is `insufficient-budget` or `truncated`, not a silent half-edit.

**Live check 2026-11-26.** `c-d11` is the same task as `c-d10`, with a budget of 6 cents and a profile
without a shape ceiling: one step, `finish_reason=stop`, 15,498 reasoning and 250 answer, 1.95 cents,
64.2 s; the gates applied the diff with a soft pass, the visible check and `repro` passed, commit
`2abb654`. Acceptance D is met, stage 4 is closed.

**Clarification 2026-11-26 (found by live acceptance B/C).** The box ceiling (`max_cents` in the
profile) is not just a line in the output: `_guard` takes the minimum of the task budget and the box
ceiling, so a task asking for more spends no more than the box, and a task without its own budget is
still limited by the box. The successor `c-d11-b` asked for 8 cents with a box of 6: `explain` showed
limit 6, a room from 6 and the line "the box's ceiling is what binds"; without this `dispatch` would have
computed the room from 8.

## ADR-040. The envelope is amended by a successor, explain reads the same functions

**Accepted 2026-11-26.** A task does not change under its own record. `pantheon amend --task <id> --why
"..." [--add-path ...] [--budget key=value ...] [--max-steps N]` writes a new task `<id>-b` (the next free
one), it has `parent`, `why`, and `tabularium/<id>-b/amendment.json` with the difference in paths, budget
and call ceiling. The parent gets the `task.amended` event, `amendments.json` with all successors and a
"replaced by …" line in `status` and acta; the successor's acta prints a "what changed from the parent"
section. The successor inherits the parent's declared patch, but not its attempts and not its verdict. An
empty difference is a refusal: a successor without a change is the same name for the same task.

`pantheon park --task <id> --why "..."` writes `parked.json`: the task remains readable, and `dispatch`
and `resume` refuse until a successor appears. Parking is not a pause: one can return only with a new
task (`amend`), and the old verdict and price stay in place.

`pantheon explain --task <file|id>` is a read-only resolver: frame, rails, route with the recording
gates, engine and model, limits (seconds, cents, calls), room from the remainder, policy checks, `repro`,
`self_check`, reader and gaps. It writes neither a record, nor a contract, nor an event; for this it
calls the same `route`, `_with_write_gate`, `engine_for`, `model_for`, `limits`, `_guard` and `room_for`
as `dispatch`, and the test "explain equals the record" holds them together.

**Why.** Extending a task lived only in the owner's head: a new task without a link to the previous one,
the reason nowhere, and `status` showed two unrelated traces. A parked task had no state at all: it could
be accidentally started, and then one wondered why it should not have gone. `explain` closes the reverse
side: before the call one sees what is allowed, what will be checked and what will remain unchecked — and
one sees it in the same words the record later speaks.

**What this does not give.** `explain` does not predict the price and the verdict: it reads rules, not
the model's answer; the room is an estimate from the remainder, not a guarantee. `park` does not delete
and does not cancel what was already spent; it is a record of a decision, not a rollback. The chain of
parents is data, not automatic merging: the successor inherits the parent's patch, but not its attempts
and not its verdict.

## ADR-041. The execution level is chosen before the call: one-shot is the exception

**Accepted 2026-11-26.** The box declares an `[execution]` table: `one_shot_max_files`,
`one_shot_max_changed_lines`, `steps_max_files`, `steps_max_changed_lines`. If the table is declared, a
task gets a level before the model call:

- **L1 — one-shot.** `shape = "patch"`, no `self_check`, no more than `one_shot_max_files` paths, and
  the shape allows no more than `one_shot_max_changed_lines` lines. One call: write right away, check
  afterwards.
- **L2 — steps.** There is a `self_check` — a visible check that fails before the edit; no more than
  `steps_max_files` paths; the shape allows no more than `steps_max_changed_lines` lines; there is a
  call ceiling (`max_steps` of the task or the profile). The loop: applied, ran, asked again.
- **L3 — agent.** Everything else: more files or lines, `file`/`multi` without a visible check, an
  unknown shape, steps without a ceiling. There is no agent in the box yet, so L3 is a `needs-agent`
  refusal, not a silent one-shot.

An explicit `[engines.<kind>]` table may make execution **heavier** but not lighter: `steps` at L1 is
allowed (the box so decided), `one-shot` at L2 is raised to `steps`, L3 never starts. A box without
`[execution]` keeps the old engine table; `explain` names this as a gap, because the boundary is not
enforced.

**Why.** E2 (2026-11-26) showed that one-shot solves the small `e-r1`, but on `e-r2`/`e-r3` (3 files,
about 100 lines) all three modes failed: C spent 32,768 tokens on reasoning and returned no patch, A/B
gave unapplicable diffs. Not a single failure of C reached the checks — it died on the model's answer.
This is not an argument against the box: it is an argument for not giving one call a task that needs the
loop "applied — ran — fixed". Turning reasoning off (E2b) made it worse: the control `e-r1` broke, the
model started writing a huge patch. So the lever is not "think / don't think" but the execution level and
the answer shape.

**Consequence.** `Dispatch` and `Explanation` gained `level` and `route_reason`; `explain` prints the
level before the call, `dispatch --json` records it. L3 refuses before creating the contract and the
call, with a reason naming the files/lines/absence of a check. The thresholds are starting ones and
change only by a record: the numbers in the table are not dogma, the dogma is "one-shot does not start
above L1". `self_check` remains the visible check: it chooses the loop, but the verdict still belongs to
`repro`.

**What this does not give.** L2 does not guarantee that steps will solve the task: the visible check may
be weak, and the model may not cope; then it is `returned` or L3. L3 is so far a refusal, not work: an
agent with tools is the next contour, and until then the boundary honestly says "needs-agent".

## ADR-042. Reasoning is not a lever, the level is not a lever; the agent starts through the same gates

**Accepted 2026-11-26.** The question "raise the ceiling and everything will move" is closed by three
measurements, and none of them gave a lever:

- `c-d10` (2026-11-25): the task required 17,402 reasoning tokens; in a room of 8,192 the model
  returned empty. When the room began to be computed from money (D40), the same task was solved in one
  step: 15,498 reasoning + 250 answer.
- E2b (2026-11-26): reasoning was turned off — the control `e-t1`, which had been solved, broke; the
  rest did not improve.
- L2 by a live run (2026-11-26): `e-r2` in `level 2`/`steps`, one call, 32,768 tokens went into
  reasoning, zero text; the step is `truncated`, the tree intact. Truncation is terminal, there was no
  second step.
- `deepseek-chat` (round 5): the request named a model without reasoning, the endpoint answered with
  the name `deepseek-flash` and without `reasoning_tokens`; three calls, 4.73¢: the first step was
  applied and failed the visible check, the second was a gate refusal (the patch did not apply), the
  third was cut off at 24,165 answer tokens. Not resolved. The model name in the record is what the
  endpoint answered; the divergence of request and answer is recorded as a fact, not smoothed over.

**Decision.**

1. Reasoning stays on by default. This is not "extra expense" but how this model plans a diff;
   turning it off does not cure and breaks what was already solved. `PANTHEON_MODEL_THINKING` remains
   a diagnostic switch and is not enabled in the product.
2. The call room is computed from money (D40) and clipped by the provider's ceiling. We do not tune or
   raise the ceilings: 32,768 is the limit, there is nowhere higher.
3. The L1/L2/L3 boundary remains **insurance, not a lever**: one-shot does not start above L1, L2 is
   not developed until an agent appears. `steps` stays in the code — declared, covered by tests, seen
   by a live loop — but we add no new thresholds or step heuristics.
4. The next executor is the **agent** (L3). It starts not as a new control plane but as the box's
   engine: the same task, the same contract, the same gates, the same verdict by code. The model gets
   a small set of tools — read, run the visible check, propose an edit — and each of its steps is
   executed by the **box**, not by an executor process. Therefore the agent does not own the tree and
   does not write past the gates: everything it did lands in `tabularium`, and a gate refusal in the
   middle of work is a normal fact, not a failure.
5. Containment is property and record, not the number of restrictions. Paths, shape and checks are
   declared by the task; the frame and rails hold the direction; money is the only hard limit that the
   box adds; the stop is by fact (the visible check passed, there is no progress, the budget ran out),
   not by "N steps". `max_steps` remains insurance against looping, not a work plan.

**What this does not give.** There is no agent yet: L3 is a refusal, not silent work. The decision fixes
how it will start, so that the next session does not reassemble the same arguments; building it is
separate work, and until then we do not move the boundaries and rooms. One live `deepseek-chat` run does
not prove "a model without reasoning solves": it did not solve, and the model name in the endpoint's
answer diverged from the request — this is a limitation of the measurement, recorded next to the number.

## ADR-043. The "repair" scenario: the criterion is a live failing check, and this is not the whole product

**Accepted 2026-11-26.** All live cases so far are repairs: the defect exists now, it can be reproduced
by a command that fails. For this scenario the criterion of done is fixed.

1. **The criterion is the task's `repro`**: a command that fails on the base and passes on a known fix.
   The scope (`paths`, `shape`) is only the boundary of the edit, not proof that the task is real.
   Policy checks over the touched paths are regression: "we did not break what worked". Verdict =
   `repro` + these checks.
2. **`repro` green on the base** — the task is not "already done" but "does not describe a live defect":
   it does not go into work (or the check is rewritten). The baseline must be green: a red suite for
   another reason does not prove that this is what was fixed.
3. **This rule is only for repairs.** Building on (a feature, a new capability) is a different scenario:
   there is no failing defect, there is a requirement and missing behavior. There the criterion is a
   specification written before the work and red because the behavior does not exist yet; plus the
   owner's acceptance that the specification is what is needed; plus the old suite. The task's
   "reality" is verified by a requirement, not by a failure.
4. **Do not mix them.** One set of rules for both scenarios would make both worse: features would start
   requiring an artificially failing test (and inventing a defect), and repair would take a "green
   test" as proof that the defect existed.

**Why.** In the pilot the reality criterion was exactly this: the hidden checks `e-r1`/`e-r2` failed on
the base and passed on the fix; `e-r4` without a failing check tested the gates, not the task. In
`explain` and acta this is already visible from the presence of `repro`: no check — "done rests on the
suite", not "the defect is fixed". No new field is needed; the scenario is read from the declared check.

**Consequence.** The "check of the check" (preflight) is part of the repair scenario: `repro` fails on
the base and passes on the reference fix. For building on there is no reference, and preflight will be
different — therefore the feature flow is described by a separate decision when we take the first
feature, not now.

## ADR-044. The task contract: the criterion is derived before the work, without it the task does not start

**Accepted 2026-11-26.** The rehearsal of three reports (2026-11-26) showed: execution is measured, and
the bottleneck is the criterion. A report may be vague, and the criterion may be substituted; while the
criterion is not fixed, any edit is "not the one", and the loop does not end.

1. **The task contract** is written before any tests and edits and consists of five points: symptom
   (what is visible, in the owner's words), expected behavior (observable), how it is seen (command,
   place, action), boundaries (what must not be changed), missing facts (questions to the owner). In
   the task file the expected behavior is the existing `expected` field; the other four points are the
   `[contract]` table with the fields `symptom`, `visible`, `boundaries`, `missing`. The contract is
   frozen with the task's snapshot together with it.
2. **The criterion is derived from words** — a conversation with the owner or a report. Reading the
   repository is allowed only to answer "how will we know it is fixed" (does the named thing exist, is
   it observable, where is it visible), not "why it broke"; the cause is the reproducer's work.
3. **The ladder of context**: conversation → the report's words → the map (an index of files, commands
   and tests, without content) → a slice of files → full reading for the criterion. Descent only for a
   named fact; no named fact — no reading. Full reading is the orchestrator's last level, and its goal
   is exactly the criterion, not research.
4. **Without a contract the task is not given into work.** If the criterion cannot be derived even after
   full reading — escalation to the owner with concrete questions; a guess does not go into work.
5. **The contract is frozen** before the work begins. Only the owner can change it with a separate
   record; a failed attempt is a fact about the edit, not a reason to change the goal.
6. **The reproducer gets the contract** and writes the check; if a check cannot be written from the
   contract — it returns "the contract is not falsifiable" instead of inventing a test. The validator
   judges the diff against the report, not against what the orchestrator saw in the code.

**Why.** In the first rehearsal case the code verdict accepted the edit "ADR-001…043 and beyond",
because the criterion checked only the numbers, while the requirement was "including the last one". In
the second the criterion passed both on the repairman's fix and on the historical reference, but the
validator found that `resume` again loses the level. In the third a vague report gave a refusal with a
list of missing facts. In all three the failure was not in execution but in the criterion and the
requirement having diverged.

**Consequence.** The task gains one call (the contract) and, when words are few, reading for the
criterion; there will be more escalations. The metric of the statement is the share of escalations: zero
means the orchestrator invents the criterion; too many — that the reports are bad. Rule D44 ("the
criterion is a live failing check") is not cancelled: the contract says **what** to check, `repro` —
**with what**.

Point 4 is now a gate, not an intention: `dispatch` asks the `intake` question before any contours and
refuses a task without a contract with the `task.refused` event — before payment and without recording
an attempt. The campaign plan carries the same contract at every step (`[step.contract]`), and a step
without it is called a plan problem before the start.

**The third mark.** Acceptance was called three marks, but only the first (code) was recorded and, with
a declared reader, the second (reason). `pantheon accept <box> <task>/<mark> [--note] [--reject]` writes
the owner's decision next to the archived edit: who, when, about which diff and commit. `history` shows
the mark, and without it — "the owner has not decided yet", because the absence of a decision is also a
fact. An address without a closed edit is rejected; the same mark twice does not become a second
decision; a later "no" follows an earlier "yes" — the file stores all marks in order, not the last
instead of all.

## ADR-045. The edit archive: a history of reasons, not a history of commits

**Accepted 2026-11-26.** A commit says what changed, but not why and with what it was checked. When
there are many edits, workarounds start to conflict, and the conflict cannot be disentangled from the
commit history: a commit has no contract, no failing check, no validator's remark and no discarded
variants. Besides, the commit history is rewritten, while the reasons remain.

1. **The archive unit is the edit with its reason:** contract and report, diff, both checks with
   hashes, verdict, validator's remark, rejected attempts (diff, refusal class, one phrase why), price
   and time, touched paths.
2. **The trigger is closing the edit (commit), not push:** a push may not happen, while the fact of
   closing already exists.
3. **A projection, not a journal.** The archive is assembled from the box's record at closing, not
   written by hand. The source of truth about the tree is the repository, about the reasons — the
   archive; it does not become a second truth about the code.
4. **It lives in the project's box**, not in the repository; the index is by paths and by time.
5. **There are three readers:** refactoring (a map of the module: which edits, why, which cancel each
   other), conflict analysis (which edits touched both sides and when), the reproducer (what has
   already been changed in these paths and why). The query is bounded: edits by the paths from the map,
   the contract and the verdict; the diff — on demand. Reading history obeys the same rule as reading
   code: paid for by a named fact.
6. **The contradiction rule:** a new contract is compared with the archive over its paths. A clear
   contradiction of a point of an old contract is an escalation to the owner: this is a change of
   decision, not a repair. An ordinary edit that merely touches the same file is not escalated. Built
   2026-11-26: the reader is declared in `persona/validator.toml` and called before paying the
   executor; it must name the address in the archive and the old point verbatim, and the code checks
   that both the address and the point exist in the archive — a reference that does not exist is worth
   nothing. The task is then refused rather than fixed, and in the record and in `fasti`
   (`contract.contradiction`) a phrase with both points remains. No archive on these paths — no
   comparison and no money; there is an archive but the reader is not declared — the record says the
   contracts were not compared: a named skip instead of a silent pass.

   A live run on the trajan box (2026-11-26) found two errors, both fixed. The first: the history is
   drawn with lines `ожидаемое: …`, and the reader quoted the line together with its label — the code
   considered the quote foreign, although the point was in place; the label is now stripped before
   comparison, and what is compared is still the verbatim point. The second: without a valid quote only
   the phrase "nothing came out" remained in the record, and there was nothing to parse it with; now the
   record stores what the reader said (as a snippet) and the price of the call, and
   `contract_comparison` in the record names the history, the quote and the price. The comparison is
   visible both in `status` (`contracts  on: …`) and in the `acta` summary.
7. **Built 2026-11-26 together with the first reader.** An archive without a query is a graveyard, so
   together with the unit record `pantheon history` was made: a list of closed edits and a selection by
   paths (`--path src/app/**`), the diff — on demand (`--diff <task>/<mark>`), not in the general
   answer. The record is made by `_finish`: from the same record that goes into `tabularium/`, not from
   the process that created that record. The check definition (from the frozen task) and its report are
   hashed, for the visible one — the command itself and its output; for rejected attempts — the class
   and the diff hash, the phrase "why" — the record's own words. The index by paths is rebuilt from the
   units at every record: an index that can diverge from the units is a second truth about the archive.
   The diff is copied into the unit so that the archive does not depend on a directory that will be
   cleaned one day. A record failure does not change the verdict and is not silent: the
   `archive.failed` event with a reason.

## ADR-046. Acceptance refusal: the class is computed by code, there are two attempts, the trace is not fed back

**Accepted 2026-11-26.** Acceptance may not pass, and the question is not what to do with the trace but
that it must not become a prompt: if the model is given the history of attempts, expense and drift grow.
What is processed is not the trace but the refusal class — which checks diverged. This is a fact, and
code computes it.

1. **Classes.** Both checks failed — the edit is incomplete: a retry to the repairman with the visible
   check's output. Visible passed, hidden did not — the edit is fitted to the visible one or the
   visible one is weak: a retry marked "the behavior is wrong", without the hidden one's text; on the
   retry — the class "weak criterion", and this is the reproducer's work. Hidden passed, visible did
   not — the check is broken, not the product: fix the check. Both passed, the validator is against —
   substitution of the requirement: the contract goes to the owner, no retry. A red base not for our
   reason — fix the stand, not the task.
2. **Two attempts** (for now). After the second failure the task is returned with a record, not
   closed. The same class twice in a row — stop earlier: a retry without progress is not bought. The
   ceiling can be raised to three — that is a number, not a principle.
3. **The trace is evidence, not a prompt.** The record keeps the contract, the map, the checks, the
   outputs, the diffs of attempts, the class and the price. The model gets the contract, the slice and
   the output of the failed check — not a history of conversations.
4. **The class is computed from facts** — which checks failed and what the validator said. This is a
   deterministic function, so the stop does not depend on the model's mood.

**Why.** The rehearsal of three reports: in the first the code verdict accepted a substitution of
wording; in the second the validator found that `resume` loses the level; in the third a vague report
gave a refusal. Not a single failure was a failure of execution — all were failures of the criterion or
of the wording.

**Consequence.** Acceptance is three-valued: passed, did not pass on the edit, did not pass on the
criterion. The validator does not issue a verdict — it names a counterexample; the counterexample
becomes a check, and code decides again.

**Consequence (2026-11-26, second attempt).** The box itself starts the retry: `dispatch` (and the
`flow` queue) after a repeatable class makes one `resume --retry` and returns the second attempt
already, so the owner has no separate "go and retry". The second attempt is paid from the same task
budget, so a refusal on money or on the call ceiling is visible as a stop, not as a free retry. The
`steps` engine and a campaign do not get a second attempt from `dispatch`: they have their own loops and
their own safeguards, and a second attempt on top would mean starting them anew. The stop is written
with the `retry.stopped` event: the attempt's record is already fixed, and appending its output would
mean changing the record under its own verdict. Two attempts in one second do not lose a record — the
label shifts, and the record says so; the second pass's summary gets the time in its name so as not to
overwrite the first's summary.

## ADR-047. Checking the check: roll back a piece of the edit and see whether it notices

**Accepted 2026-11-26.** A green check says that the result looks right, but does not say that it could
ever have turned red. The rehearsal showed exactly this: the test stayed green when the heading it
supposedly guarded was removed from the document. A fact about the check itself is needed, not about
the product.

1. **The method is rolling back a piece.** The applied edit is taken; each piece in turn is returned to
   its previous form in a disposable copy of the tree; the same check is run again. It turned red — the
   piece is noticed; it stayed green — the check does not see it. Deterministic, without a model.
2. **The piece depends on the type of edit.** A new file — delete it; a deleted file — restore it; a
   block of text (a paragraph, a table row) — replace with the previous one; a config value — return
   the previous value. Renaming, formatting and edits without semantic pieces are not tested.
3. **A rollback must leave the file valid.** If the rollback breaks the format, the check turns red
   from the broken input, not from the meaning: such a piece is skipped with a reason, not counted as
   "noticed". This is the main lie the method must exclude.
4. **Code is not tested yet.** Rolling back a line of code usually breaks the syntax, and the check
   fails from the crash, not from the behavior. A full-fledged mutation engine is needed; until then a
   piece of code is honestly marked "not tested" instead of giving a false alarm. YAML — for the same
   reason: the standard library has no parser, and a fake one would lie.
5. **The check must be green on the edit itself.** A check that is red on the edit cannot notice a
   rollback: the run refuses rather than producing noise.
6. **Ceilings are insurance against greed:** no more than five pieces and 120 seconds per run; what did
   not fit is named by a number, not lost.
7. **The result is shown, it does not issue a verdict.** The report says noticed/blind/skipped with a
   reason; the task is not returned because of it. Whether to return the task on a blind piece and with
   which class is a separate decision, when it is visible how often this happens.

**Why not a ready-made tool.** `pytest-gremlins` (MIT, 1.15.0) breaks only Python, is installed into the
project's environment and at the time of the decision has alpha status; our case is documents, configs
and new files, where rolling back a piece works without a parser and without installation. When it
comes to code, a mutation tool is a candidate; then rolling back lines will remain for text.

**Consequence.** `pantheon sensitivity <box> --task <file> [--base <ref>]` reads the edit from the task,
works in copies and writes nothing; `dispatch` calls it itself and writes the report next to the verdict.
The first live run on a documentation change showed exactly what it was made for: a `grep` check noticed
one piece out of five, the rest do not exist for it.

A live run of a task in the trajan box found an error: that box's project is a subdirectory of the
repository, and the patch was applied at the repository root, where the file from the edit does not
exist. Now the working tree is still built from the repository, but the edit and the check speak in the
project's paths within it; a run on the same edit gave "1 piece, noticed".

**The check in dispatch.** Point 7 is carried through: `dispatch` calls the same rehearsal when the edit
is applied and the task has its own check, and puts the report into the record next to the verdict. This
is a smaller run — three pieces and 90 s for the whole step, because the verdict is already paid for and
the rehearsal cannot outlive it; a check that is too slow or already red is called uncounted rather than
producing noise. The verdict, the state and the exit code do not depend on the rehearsal: a blind piece
is shown as a note in the record, but does not return the task. Returning is a separate decision, and it
is still up to the owner.

## ADR-048. The mutation engine: an audit of checks by trigger, not a gate

**Accepted 2026-11-26.** ADR-047 point 4 honestly leaves code without a rehearsal: rolling back a line
breaks the syntax, and the check turns red from the break, not from the meaning. Only a mutation engine
can close this, but it is expensive: the price ≈ mutants × suite time. Running it on every edit means
paying for an audit of checks in every bugfix and slowing the stream; refusing an edit on a surviving
mutant means mixing "the code is wrong" with "the check is weak".

1. **Mutations are an audit of checks, not a gate.** A task never waits for mutations, and a surviving
   mutant does not return the task and does not change the verdict. The record holds the mutant's
   number and address, not a sentence.
2. **Triggers, in descending value:** (a) after a false `pass` or a leaked bug — audit the touched
   module once, this is direct evidence of the check's blindness; (b) when a new check for a defect
   (`repro`) is written — one run of "does it kill mutants around the edit"; (c) a periodic report —
   once a month, read-only, dynamics by module; (d) before a release or a major turn — critical paths
   only.
3. **The scope is a piece of the edit or one module.** Never the whole repository: mutants over the
   changed lines, a ceiling by time and number; what did not fit is named by a number, not lost.
4. **An equivalent mutant is a candidate, not a hole.** Survival is recorded with the address and the
   line; a human or a test decides whether it is a hole or an equivalent. There is no automatic
   "return the task".
5. **The tool is swappable.** The first is Python (`pytest-gremlins`, MIT, alpha); the integration is
   at the level of sensitivity reports and records, not an environment dependency: the harness stays on
   the standard library.
6. **Not built yet.** Before the engine, code is honestly called "not tested" (ADR-047 point 4); the
   decision fixes the scenarios so that mutations are not run in every run and are not passed off as a
   verdict.

**Built 2026-11-27 — ADR-053.** The audit is assembled on named breakages and the standard library;
point 5 is changed deliberately: the mutant generator remains a swappable report tool, and the first
tool here is a breakage that a human names and explains. The verdict is untouched (point 1), the
triggers (point 2) remain the launch rule.

## ADR-049. The context package: one line of consequence instead of pointers

**Accepted 2026-11-26.** D21 ordered context to be assembled by code and put before the model past
tasks by paths with a reason and **pointers**: the record's address and the path of its file, "the model
opens the full record only if it decides the work". The measurement (`pilot/context-block/`) showed that
the second half of this rule is not fulfilled: across six combat runs not one opened a single record,
although the directory is mounted and readable. At the same time the pointers were not empty space for
the model: it read them and referred to them in its reasoning. And the answer with the full list and
without the block at all matched byte for byte — so the list did not change the work but cost 2,550
characters (~640 tokens) in every turn, resent on every model call.

1. **The block is one line of consequence.** How many recorded changes concern the declared paths,
   which of them is the latest (task, verdict, topic) and that cancelling a recorded decision is the
   owner's business: "if the task does not ask for it itself — do not cancel it". The line answers the
   question "what has already been decided here" instead of listing where it lies.
2. **The inventory stays in the record, not in the prompt.** Addresses, selection reasons ("touches
   src/click/core.py"), the count of displaced and unreadable records live in the package's JSON and in
   `pantheon records`; a human needs them, the model does not.
3. **The ceiling is 600 characters and one line.** A long topic is cut by word, not dragged in whole;
   if the block ever becomes a list again, that is a separate decision with a separate measurement.
4. **The line reminds, it does not lock.** It cannot refuse a task: cancelling a recorded decision
   remains with the contradiction validator (ADR-045 point 6) and with the owner, and the executor is
   not a second gate. An executor's refusal of a task the owner sent would be a gate at the wrong
   layer.
5. **What is bought and what is not.** Bought: a reminder six times cheaper (437 characters against
   2,550, ~110 tokens against 640; the tokens themselves are about 0.001¢ per turn). Not bought: a
   changed answer — on the cancellation task the edit is the same as without the block. For closed
   tasks the line duplicates the commit message (task number, verdict, topic), which the model reads
   itself; it is unique for a history without a commit — stopped and returned attempts.
6. **The review trigger.** If the box gets tasks where a decision is made only from uncommitted
   history, or if the model starts opening records itself, the block is revisited with a new
   measurement, not a guess.

## ADR-050. The box's memory ceiling: 1 GB, because 512 MB killed the turn

**Accepted 2026-11-26.** `MEMORY_LIMIT = "512m"` was set as insurance: the agent's container must not
eat the host. A measurement of an honest A/B (`pilot/bare-honest/`) showed that the insurance hit not the
host but the work itself: the gateway and the agent's CLI occupy ~370 MB of anonymous memory, and the
kernel killed `hermes` by OOM 20 s after the turn started. The first two turns died with exactly two
OOMs in the kernel log (20:22:48 and 20:23:52) and without a single edit. The same "Gateway disconnected;
turn outcome is unknown" ended all six bare turns in the series and one box call — it was the same OOM,
not a "gateway disconnect".

1. **The ceiling is 1 GB, not "remove it".** The host is shared (12 GB, a demo nearby), the ceiling
   remains the guard. 1 GB is with a margin: the turn's anonymous memory is ~370 MB, the rest is taken
   by the page cache, which the kernel gives up under pressure. Over five turns at 1 GB — zero OOMs.
2. **A guard below the agent's own appetite is not a guard but a breakage.** A boundary the agent hits
   at the 20th second protects the host from the work, not the work from the host: instead of a refusal
   at the entrance it kills the turn, loses the count and leaves an "unknown outcome".
3. **The price of the error is named in money.** Two killed turns — 0.62¢ and two trial calls — 0.01¢;
   in the series the same OOM cost 16¢ of phantom charges (the guard substituted the ceiling for the
   actual price; the cure is `fe7364d`).
4. **What is not resolved.** There is no `less` in the image: the suite inside the container is red on
   24 paginator tests at any code. This does not touch the box — its gates run the suite on the host —
   but any measurement inside the container is touched. This time `less` was installed in the live
   container and will disappear on re-creation.
5. **The review trigger.** If the turn's anonymous memory approaches 1 GB or the host starts sharing
   the box with other heavy processes, the ceiling is recomputed from `memory.peak` and `memory.stat`,
   not by eye.

## ADR-051. Self-check in the container: `up` installs the tools, the card names the command

**Accepted 2026-11-26.** Until this day the executor could not check itself, and this was a decision,
not an oversight: the project is mounted read-only, the project's venv is built for 3.12 while the
container's system Python is 3.13, and the prompt explicitly forbade running the suite — "you do not
have this environment". An honest A/B showed the price of this decision: an agent whose check works
gave 5/5 green for 0.26–0.81¢ per task, while the box pays 1.23¢ on average and gets red first answers,
because it learns about the breakage from the gates, not from itself.

1. **`up` installs what makes the check red for an environment reason.** `BOX_PACKAGES = ("less",)`:
   the image has no `less`, and 24 paginator tests in the example project are red at any edit. The
   installation is idempotent (`command -v` first, then `apt-get`), and a failure is an `up` error,
   not a note: a half-built environment is more dangerous than an unbuilt one.
2. **Self-check is allowed, the gates remain the judge.** The agent copies the project to
   `/opt/data/work/` and runs the command named by the card; it still gives the answer as a diff, and
   the verdict is issued by the box's run. Self-check is a way not to spend the call room on something
   obviously red, not a second acceptance.
3. **The card names a working command, not an intention.** The project's `.venv` is built for 3.12,
   while the system interpreter in the container is 3.13, so `.venv/bin/python -m pytest` does not see
   pytest although it is installed; the working form is `PYTHONPATH=src:.venv/lib/python3.12/site-packages
   /usr/bin/python3 -m pytest -q`. A card that names a non-working command is worse than no card.
4. **The measurement was made the same day, on two tasks of the series.** With self-check: task 1
   (the one where the first answer used to be red and the gates refused) — **1 attempt, 1.47¢, 117 s**
   instead of 2 attempts, 2.58¢ and 186 s; task 2 — **0.43¢ and 52 s** instead of 0.74¢ and 56 s. Both
   green from the first answer, verdict `pass`. In total on these two tasks 3.32¢ → 1.90¢, time 242 s →
   170 s. This is a signal, not proof: two tasks, one run, and part of the difference may have been
   given by the card with the command itself (the old run did not have it).
5. **The review trigger.** If turns become noticeably longer and more expensive (the agent runs the
   suite out of curiosity), the ban returns to the prompt, and the package list shrinks to what is
   needed.


## ADR-052. Building on in a live project: a specification before the work, and a named breakage for the test

**Accepted 2026-11-27.** The first task not on a demo project but on DocFlow: not a feature but tests —
"tests for now", yet the scenario is the same as building on (D44/ADR-043 point 3), and along the way it
gave a criterion for a whole class of tasks. The task: `crm.py` assembles what goes to the CRM (the
document title and the deal comment), and these two functions have zero tests; the file's coverage is
56%.

1. **Building on goes the same way as a feature.** The task `kind = "feature"`, `repro` is the
   specification written before the work and red because the behavior (or the test file) does not exist
   yet; the owner accepts the specification in words before the run; the verdict is `repro` plus both
   project suites (DocFlow's policy: the product suite with a coverage gate and the assistant suite),
   the commit is in a branch. Preflight remains the same and has already paid for itself: it caught a
   broken specification (`SyntaxError` in the tail) before paying the model — this is exactly "red for
   the wrong reason", visible in the tail.
2. **The criterion of a "write a test" task is a test that turns red from a named breakage.** `repro`:
   (a) requires the named test file; (b) runs it on a clean copy `git archive HEAD` plus this file from
   the working tree — it must be green; (c) introduces one named breakage into the copy (here — the
   line `Phone:` removed from the comment) and requires red. A copy, not the working tree: the product
   is not mutated for a second. The check promises no more: it proves that the test notices one named
   breakage, not that it covers everything.
3. **Why not "the file exists and is green".** A green test on the current code says "nothing broke",
   not "the test checks something": `assert True` would pass. A named breakage is mechanical, and it is
   noticed by code, not by a reader of the report. This is the same move as `repro` in a repair, except
   that the breakage is introduced by the check, not by the defect.
4. **Self-check in the container on DocFlow is impossible.** The image has python 3.13/3.14, the
   project's venv is 3.12 with built extensions (flask, pydantic), there is no pytest in the image;
   running the suite there fails for an environment reason. The project card says this directly, and
   the general prompt is fixed: one may check oneself only when the card names a working command,
   otherwise — answer immediately. D52/ADR-051 remains for projects where the command works.
5. **The live run.** The first attempt: the agent copied the project and looked for pytest in the
   container, the call ceiling of 300 s killed the turn, the price was not reported, and the task closed
   by the 8¢ ceiling — the second attempt was stopped by the budget, not by the matter. The successor
   (in the file — `parent` and `why`) raised the call ceiling to 600 s, removed the visible check (there
   is nothing to run it with in the container) and named the reason. The second run: **89.5 s, 0.55¢**
   (176,616 input tokens, 166,144 from cache), verify 143.6 s, 3 of 3 checks, `crm.py` 56% → 87%,
   project coverage 74.31% → 75.25%, commit `6f3fcef` in the branch `pantheon/crm-tests`. The
   specification matched the answer: eight tests, all fields, currency, route, empty fields.
6. **A box defect found by this run.** `up` seeded `config.yaml` through
   `docker compose run -u <uid>`, and the image refuses to start with an arbitrary UID: a fresh box
   remained without a config and did not come up, `up` printed a warning and exited. Fixed: seeding
   without `-u`, ownership is set by `HERMES_UID`/`HERMES_GID` from compose; the test requires that the
   seeding command contain no `-u`, and that compose contain both UIDs.

**Consequence.** The branch `pantheon/crm-tests` is not main: merging and pushing remain the owner's
word. A "test" task now costs one call and ~0.5¢ on this project, and its verdict does not depend on how
nicely the test is named. The limitation to remember: the named breakage is one; a test may be green on
it and blind to other behavior, and this is visible from the record, not hidden.

## ADR-053. The mutation audit: a named breakage, not a mutant generator

**Accepted 2026-11-27.** ADR-048 left the mutation engine unbuilt and named the first tool
(`pytest-gremlins`). A live run on DocFlow showed that the unit here is different: in a "write a test"
task the breakage is named by a human — remove the `Phone:` line from the deal comment — not by a
mutant generator. Therefore the audit is built on the standard library and named breakages.

1. **What is declared.** The audit file: `schema_version`, `check` (argv — the check whose sharpness we
   measure), optional `task` and `why`, and `[[break]]` with the fields `path`, `old`, `new`, `why`. The
   declaration is data, not a command: it is read and reviewed before the run.
2. **What is run.** The tree — HEAD plus `git diff HEAD` plus untracked files not caught by ignore, that
   is exactly what `dispatch` would judge — in a disposable worktree; each breakage gets its own copy.
   First the base check must be green: a red check proves nothing. Then the old line is replaced by the
   new one, the file is compiled, the check is run in the copy. The project is not touched: the copy is
   mutated.
3. **What the answer means.** `noticed` — the check turned red; `blind` — it stayed green;
   `not-applied` — the line is no longer in the tree (the breakage is stale); `invalid` — the breakage
   does not compile, and a red would have been a lie; `timeout` — the check did not finish. There is no
   verdict (ADR-048 point 1): a surviving breakage does not return the task and does not change the
   verdict.
4. **Why not a generator.** A mutant generator is a swappable tool (ADR-048 point 5), and its place is
   the sensitivities report: volume and dynamics by module. Here a breakage is needed that a human can
   explain in words and defend before the owner: a generator gives volume, a named breakage gives
   meaning. The generator will arrive by a separate decision if needed; the harness stays on stdlib.
5. **The live run (2026-11-27, DocFlow).** An audit against the eight tests from the task
   `t-20261127-crm-tests-2`: the breakage "the deal comment stops naming the phone" — `noticed`
   (1 failed, 7 passed); the breakage "the supplier card stops carrying the IBAN" — `blind` (8 passed):
   the test looks only at the deal comment. 2.5 s, 0¢ (no model), a record in `tabularium/mutatio/`.
   What was found is not a test defect but the boundary of its scope, named by an address.
6. **Two traps found on the same run.** The first: the copy carried `__pycache__`, and a breakage
   leaving a file of the same size could land in the same mtime second — Python trusted the old
   bytecode and the check stayed green. Caches (`__pycache__`, `.pytest_cache`, `.mypy_cache`,
   `.ruff_cache`) are wiped in the copy. The second: the worktree has no project venv, and the check
   failed on dependencies (`No module named 'fastapi'`); `.venv` is connected by a symlink, as in
   preflight.
7. **The boundary to remember.** A named breakage proves sharpness exactly toward it and does not prove
   coverage. The audit is not run on every edit and does not enter the verdict; its triggers are the
   same as in ADR-048 point 2.

## ADR-054. The spec is a package and a record: Spec Kit as a supplier of documents, not an executor

**Accepted 2026-11-27.** The owner decided to take GitHub Spec Kit into the contour, but as an external
process that writes documents before the work, not as a new foundation: control remains with Pantheon.
It lands at the architect's desk, not inside the `arch` contour: there one paid call, while Spec Kit is
an interactive session with a human in the agent's chat.

1. **The hierarchy already exists, and it holds by references.** The owner accepts the rails
   (`.pantheon/rails.toml`: brief, goals, milestones, metrics, principles); the frame
   (`architecture.toml` — Aurelius's map, `kinds.toml` — the path policy, `.trajan/context.toml` — the
   requirements of the checks) — the foundation; the campaign (`.pantheon/expeditiones/<id>.toml`) —
   the feature's plan; the task (`mandata/<id>.toml`) — a step with a criterion. Spec Kit is not a new
   level: it produces documents from which the **spec package** is assembled between the frame and the
   task.
2. **The package is our format, not theirs.** The directory: `manifest.toml`, `spec.md` and, if the
   process produced it, `tasks.md` as evidence. The manifest names `id`, `milestone`, `source` (the
   process and version), `why` and `[[task]]` with `id`, `kind`, `goal`, `paths`, `expected`, `repro`
   and `contract` (symptom, what is visible, boundaries — the owner's words). A task without `repro` or
   without a contract is an import refusal: the criterion is not guessed, and a package that cannot be
   given away is not a package. The package is copied into the box (`tabularium/spec/<id>/`) and does
   not change further — frozen by copy, not by a reference to someone else's folder.
3. **Acceptance is a record.** `pantheon spec <id> --accept --note "the owner's words"` writes
   `tabularium/spec/<id>.json`: the fingerprint of the package's tree, the files, the tasks, who, when,
   the words, and the `spec.accepted` event into the feed (`fasti`) — the feed and the record hold
   together. An edit of the copy is a fact with two fingerprints (`changed`), and `dispatch` sees it.
4. **The gates.** After the contract and before payment, `dispatch` requires from a task of the `feature`
   kind: `spec = "<id>"`, the package imported, accepted, the fingerprint matching, the task present in
   the package. An `architecture` task writes the frame itself, so it does not require a package: its
   intent is the frame. Narrow kinds (`bugfix`, `hotfix`, `docs`, `security`) go as today, and a refusal
   names both the kind and the command. A package with a task of an unknown kind is an import refusal,
   not silence.
5. **Quarantine.** The process runs in a separate folder; `.specify/` and `specs/` do not enter the
   project, the project is written only by Caesar. The package lives in the box; a separate
   documentation edit brings it into the repository if needed.
6. **An optional dependency.** The core does not know their format: the adapter is one module, `source`
   fixes the process version. No Spec Kit — the package is written by hand, the path is the same.
7. **What we do not build.** An abstraction "Process Provider" with a single implementation; parsing
   `tasks.md` with regexes; running the implementation and convergence inside a run; installing Spec Kit
   as a dependency. The process's checklist is material, the verdict is given by Trajan.
8. **Two kinds of drift.** Intent is protected by the frozen package (a spec with non-goals does not
   drift), code — by Aurelius (the model against the tree) and Trajan (the checks). Therefore by the
   hierarchy Spec Kit is subordinate to Aurelius, not the other way around.
9. **Continuous work is the next decision.** A feature as a campaign (steps from the package,
   `pantheon advance`, a verdict at each step) is a separate step: the package fixes the intent, the
   campaign executes. This decision builds the package, the record and the gates; the link between the
   package and the campaign is the next ADR, when the first package becomes a campaign. A campaign step
   already carries `spec = "<id>"` (2026-11-27): without it the gates would have refused a feature step
   born from a plan.

**Consequence.** One verb, one record, one check in `dispatch`; the core, Caesar, Trajan and the box do
not change. The size guideline is 3–4% of the harness, the size of the mutation audit.

## ADR-055. Rails are accepted by two marks: proposal and acceptance

**Accepted 2026-11-27.** The owner said he does not accept the roadmap alone — only in a dialogue with
the architect. So the rails must have two marks: proposal (the architect) and acceptance (the owner),
and the record stores both, not one.

1. **Today there is one.** `pantheon rails --approve` writes a record with the rails' fingerprint, who
   accepted and the words; there is no proposal in the contour. An edit of the rails after acceptance
   is a fact with two fingerprints, but who proposed what is not visible from the record.
2. **The proposal is a record.** `pantheon rails --propose --note "what and why"` freezes the current
   `.pantheon/rails.toml` into the box (`tabularium/forma/rails-proposal-<at>.json`): fingerprint,
   author, words, time and, if asked, questions with answers. An edit of the file after the proposal is
   a new proposal, the old one remains evidence.
3. **Acceptance requires a proposal.** `--approve` refuses if there is no proposal for the current
   fingerprint: a signature under something no one formulated is not acceptance. The acceptance record
   names the path and the proposal's fingerprint; the dialogue becomes two references instead of memory.
4. **Who proposes is a claim, not proof.** `--proposer` names the author, the fingerprint and the time —
   evidence; the code does not check authorship and does not pretend to.
5. **The dialogue is not parsed.** Questions and answers stay in the conversation; in the contour —
   two facts: proposal and acceptance. `--delegate` (question and default) remains at acceptance, but
   the dialogue's questions belong to the proposal: the architect asked, the owner answered.
6. **Heavy revisions.** `--revise` already requires a reason and a price; it remains, but a new frame is
   accepted by a new pair of marks: edit, proposal, acceptance.
7. **The frame is the next application of the same technique.** The frame (`pantheon approve`) has one
   mark today; its hole is named here so as not to be reopened, and it is closed by the same technique
   with a separate decision.

**Consequence.** Two small things: `--propose` and the requirement of a proposal for `--approve`; the
acceptance record gets a reference to the proposal. The rails cannot be accepted without being
formulated — and this is the dialogue with the architect.

## ADR-056. The package becomes a campaign: the plan is written once, at acceptance

**Accepted 2026-11-28.** ADR-054 point 9 named the link between the package and the campaign as the next
decision. It is here: a feature from a package is executed not by one task but by a campaign, and the
link holds by references, not by the order of calls.

1. **The package declares the campaign.** The manifest gains `[campaign]`: `goal`, `acceptance` (the
   owner's statements and the step whose verdict covers each), `mode`, `attempts`, `budget`. The steps
   are the package's tasks; the task that acceptance references must be in the package, otherwise the
   import refuses.
2. **The plan is a project file, but not a product edit.** After the package is accepted,
   `.pantheon/expeditiones/<id>.toml` is written — once: an existing plan is not overwritten, and a
   changed feature is a new package. The plan is the architect's desk, like the rails; the product is
   still written only by Caesar, because a step is executed within its own paths.
3. **A step carries `spec = "<id>"`.** Without this the spec gates would have refused a feature step
   born from the plan; the field was added 2026-11-27 and passed through `task_for`.
4. **"The feature is done" is the campaign's verdict,** not checkmarks from someone else's checklist:
   all steps are closed with a strict pass, each has its own Trajan verdict, and the campaign's record
   stores the plan's fingerprint.
5. **What we do not build.** Auto-running `advance` from acceptance (acceptance is a mark, not a
   trigger); campaigns without a package (ordinary campaigns remain as they are); overwriting the plan.
6. **The boundary to remember.** The package fixes the intent, the campaign — the execution; the
   package's fingerprint in the acceptance record and the plan's fingerprint in the campaign record are
   two pieces of evidence, and neither is a verdict.
7. **A step also carries the task's id inside the package.** (after the first live run 2026-11-28) The
   campaign sends a step under the name `<campaign>-<step>` so that two plans do not collide in the
   box's records; the package names the step itself. Therefore a task gets `spec_task`, and the spec
   gates compare it, not the assembled name. Without this the first live step refused at the gates
   without ever reaching the model (0¢): "the task `s-…-t-…` is not in the package `s-…`". The field is
   written into the task's snapshot, so it survives `amend`; a task that names `spec_task` without
   `spec` refuses.
8. **A step carries the package task's `repro`.** (there as well, the second break) The plan wrote goal,
   paths, contract and spec, but not the package's hidden check, so the step closed on the verdict of the
   project's checks: the criterion "the test turns red without the IBAN line" was checked by no one,
   although the acceptance was considered closed. Now `repro` is written into the plan, `task_for` passes
   it to the task, and `campaign.problems` refuses a feature step that references a package and does not
   declare `repro`.

**Consequence.** The link between the two worlds is one block in the manifest, one `spec` reference in
the step and one verdict; `pantheon advance` runs the steps one by one, as before.

## ADR-057. Spec Kit is a plugin at the port, not part of the core

**Accepted 2026-11-28.** The owner set a requirement: the boundary must be a device, not an intention,
and Spec Kit must not dare become a full-fledged part of the core.

1. **The port is our format.** The core knows only the package: `manifest.toml`, `spec.md` and tasks
   with a contract and `repro`. It reads neither `tasks.md`, nor `.specify/`, nor the process's
   commands: the test `test_the_core_does_not_name_an_outside_process` fails the build if the process's
   name or its directory appears in `harness/`.
2. **The adapter is outside.** The process writes documents in quarantine, a human at the architect's
   desk assembles the manifest from them, the core imports it. The adapter is optional: without it the
   package is written by hand, and the path is the same.
3. **The only trace is `source`.** The package names the process and version as a string; the core
   stores it but does not parse it. Evidence, not a dependency.
4. **What counts as a violation.** Reading `.specify/`, parsing `tasks.md`, calling `specify` from
   `dispatch`, importing their templates into the code — any of these is a new decision, not an edit on
   the fly.
5. **Changing the tool.** Another process is another manifest of the same format; removing Spec Kit
   does not change a single line of the core. This is the boundary check: remove the adapter and the
   system still works.

**Consequence.** The boundary holds by a test, a format and a quarantine; the process's name remains in
the documentation and in `source`, but not in the core.

## ADR-058. A frame can be accepted without an architectural model if the tool does not read it

**Accepted 2026-11-28.** The first attempt to set up DocFlow's frame ran into the tool: Aurelius
compiles the model into `import-linter`, and it (2.17, via grimp) refuses to see a flat repository —
"`app` is a module, not a package". Almost all of DocFlow's product is top-level files (`app.py`,
`crm.py`, `intake.py`), so there is nothing to check a boundary model with.

1. **The frame is three named files, but not all three are mandatory.** The owner accepted DocFlow's
   frame from a single `.trajan/context.toml`; the acceptance record names the missing
   `.pantheon/architecture.toml` and `.pantheon/kinds.toml`.
2. **The absence of a model is a named hole, not a silent pass.** Every act keeps "architecture not
   checked", the acceptance has a `missing` list; a campaign can become `complete`, but that means "the
   steps passed the checks", not "the boundaries came together".
3. **The boundary check works only for package repositories.** Flat modules are read by neither
   `import-linter` nor `grimp`; a second backend (`tach`) or packaging the project are separate
   decisions, not a side effect of acceptance.

**Consequence.** DocFlow's frame was accepted 2026-11-28 (`sha256:89e36d7…`); further steps are a
separate decision.

---

## ADR-059. The box screen: one page, two conversations, no edits

**Accepted 2026-11-28.** The owner worked on the project and on Pantheon itself in one chat, and the
streams began to mix: developing the machine and working on the product in the box are different
occupations with different records. He needs a screen where the box is visible and a conversation about
it takes place, while the machine stays outside.

1. **The screen is the command `pantheon ui <box>`, not a service.** One local page on the Python
   standard library: no dependencies, no build, no installation. It listens only on the address named
   (`--host`, `--port`), by default `127.0.0.1`; the page does not look at the internet.
2. **The entrance is the box's token.** The token is created once and lives in the box's volume
   (`ui/token`, 600); without it the page does not answer. This is needed because a conversation spends
   money: "whoever reached the port" is not the same as "the owner".
3. **The page only reads.** State is assembled by the same functions as `pantheon status` and
   `pantheon campaign`: frame, plan (milestones, metrics, principles), campaigns and steps, tasks, the
   event feed, the digest of records, money. The page has no copies and no cache of its own: every
   refresh re-reads the disk, so the screen cannot diverge from what the gates read.
4. **Two sessions — the orchestrator and the architect.** Different roles, the same mechanism: answers
   are built from the box's facts, every answer names the number of tokens, and the price only when a
   rate is declared in the box (otherwise the price is not invented). The model key is taken the same
   way as by the executor and is never printed. The conversation threads lie in the box's volume
   (`ui/chat/<role>.json`), not in the repository and not in the model's memory.
5. **The conversation does not act.** The first slice starts nothing and edits nothing: a proposed step
   is executed by a button through the same gates as in the CLI — this is the next slice, not a property
   of the page. Buttons and voice input are named as next, but are not made.
6. **The look follows the owner's mockup.** The screen is built according to the mockup the owner made
   with Claude (light theme, two sessions on the left, steps and milestones on the right); the mockup is
   reproduced without a build and without external CDNs — the fonts (Cinzel, Inter, JetBrains Mono) lie
   in `harness/ui/static/fonts/`.

**Why so.** An agent loop with tools is a separate large work (sessions, stream, permissions, budget),
and starting with it would mean mixing the levels again. A screen that reads and talks gives the owner
control over the progress of work already now and does not open a second path of writing into the
project.

**Consequence.** `harness/ui/` and the command `pantheon ui` have appeared; the page does not
participate in verdicts and cannot change the project. A live run on DocFlow: the state is read from the
box; the conversation was checked with a stand with a substitute endpoint, the first real answer is the
owner's to give.

---

## ADR-060. Buttons on the screen: the same gates, one lane, two clicks

**Accepted 2026-11-28.** The screen showed the box and talked about it, but every act ended with the
words "run `pantheon rails --approve` in the terminal". The owner does not work in a terminal: to say
"yes" he had to leave the screen, and afterwards the screen did not know what had happened.

1. **A button is not a gate.** `harness/ui/actions.py` decides nothing of its own: accepting the plan is
   `rails.approve`, accepting the package is `spec.accept`, running a step is `runner.step`, running an
   auto-campaign is `runner.run`. A refusal comes with the same phrase as in the CLI and is shown as it
   is, without retelling and without "oops".
2. **One lane.** The server holds one execution lane: while an act is running, a second click gets 409
   and the name of what is already running. A step is a long act and spends money, so it runs in a
   separate thread, and the page polls `/api/action?id=…`; a reloaded page picks up the running act.
3. **Two clicks.** The first only names the act: what will happen, whether it is money or a record, and
   what it stands on. The second does it. For the plan and the package, in the same place the owner
   writes "why": the words go into the record like `--note`, and empty words are also words (the record
   does not invent a reason).
4. **What is offered comes from facts.** The plan button appears when there is a proposal for the
   current fingerprint; the package button — for each unaccepted package; `▸` at a step — only when the
   record says the step is possible (dependencies closed, retry allowed, budget not used up, the plan
   not changed silently); one auto-campaign button — when the mode is `auto` and the campaign is not
   closed. "Possible" is not a permission but what follows from the record: the real answer is given by
   `runner.step`.
5. **The answer is visible.** The result is a card in the thread: one Russian phrase and the gate lines
   as they are (state, attempt, record, refusal reason). A refusal is a red card; the page immediately
   re-reads the box, so "the plan is accepted" is visible both in the plan line and in the session
   caption.
6. **One door.** Writing into the project goes only through `actions.py`; everything else in the package
   is reading. The conversation still does not act (ADR-059 point 5): it explains, the button does.

**Why so.** The owner must be able to say "yes" where he looks at the work, otherwise the screen remains
a display window. But a second path of writing into the project must not be opened: as soon as the page
starts doing something of its own, the gates stop being the only ones, and the verdict in `fasti` stops
being the truth about the project. Therefore the buttons have no rules of their own — only their own
words before the click.

**Consequence.** `pantheon ui` prints at startup that the page reads the box and acts only through the
gates. A live check on the demo box: the plan was accepted by a button (the record
`tabularium/forma/rails-approval-…json` with the owner's reason and a reference to the proposal), a step
was run by a button and refused by the gates — the gates' reason is shown on the screen and recorded in
`expeditiones`. Voice input remains the next slice.

---

## ADR-061. Voice on the screen: recording in the browser, recognition on the machine

**Accepted 2026-11-28.** The owner said the microphone button "does not work, actually": it could not —
it stood disabled with the caption "the next slice".

1. **The browser records, and in the service's format.** The microphone is recorded through
   `getUserMedia`, not `MediaRecorder`: the latter gives webm/opus, while local recognition accepts WAV
   16 kHz mono PCM16. Transcoding lives on the page (AudioContext at 16 kHz + a PCM16 header), so not a
   single new dependency appeared on the server.
2. **The machine recognizes, not the page's cloud.** One POST `/api/transcribe` (the box's token, the
   body is WAV, ≤8 MB) goes to `docflow-voice` at `127.0.0.1:8081` — the same service as DSH's; the page
   does not see the model key and cannot.
3. **The text goes into the field, not into sending.** What is recognized goes into the input line, the
   owner edits and sends it himself: voice is a way to type, not permission to speak for him.
4. **Silence is also an answer.** A recording shorter than a second is not sent; an empty recognition
   answer is a phrase; an unavailable service is 503 with the address and the unit's name; a format the
   service did not accept — its own words.
5. **The browser requires a secure context.** There is no microphone over `http://`: checked in a live
   browser at a tailnet address — `isSecureContext = false`, `navigator.mediaDevices` is absent. The
   button says this directly instead of pretending. So the page must be opened over `https://`; on this
   machine this is given by a tailnet certificate (`tailscale serve --https=<port>`), and this is a
   separate action of the owner — not a property of the page.

**Why so.** Voice is the only input that does not require the owner to be at the keyboard; but it is
also the noisiest, so recognition stays local, the text stays editable, and everything that could go
outside stays on the machine.

**Consequence.** `harness/ui/voice.py`, the route `POST /api/transcribe` and recording in the browser
have appeared; tests: a recognition stand, a service refusal, an empty recording, 403 without a token,
503 when the service is unavailable. Checked live with a substitute microphone: 81,964 bytes of WAV,
RIFF in place, the text landed in the field; on the real service (`docflow-voice`, Groq) — as well, and
this also showed that on silence and tone Whisper invents a phrase, so a short recording is cut off, and
the text always remains editable.

**Addition (2026-11-28).** The owner chose the tail: `sudo tailscale serve --bg --https=8445
http://100.66.9.103:8793` — the screen opens at `https://docflow-demo.tail5bc03a.ts.net:8445/`, only
inside the tail, the certificate is real, `funnel` was not enabled for this port. Checked in a live
browser: `isSecureContext = true`, the microphone is available, the recording goes and the text comes
back. The `tailscale serve` function lives in `tailscaled` and survives a reboot; the screen's process
does not.

**Addition (2026-11-28): the live draft.** The owner asked that the text appear in the field as it goes,
not after stopping. It is done like this: while recording, every 1.8 s the whole recording is recognized,
and the field shows the result; on stop the recording goes once more in one clean pass and replaces the
draft. The alternative — cutting the recording into pieces and appending what is recognized — is
cheaper but tears words at the boundaries; a whole-phrase draft does not do this, because every draft
reads the phrase from the beginning. Boundaries: drafts fall silent after ~55 s, when the field is edited
during recording the draft stops writing, the final pass remains one and the main one. The price was
named to the owner: at Groq's rates a twenty-second phrase with eleven drafts costs about 0.12 cents.

---

## ADR-062. The orchestrator is the box's agent, not the page's adviser

**Accepted 2026-11-28.** The owner looked at the screen and said the orchestrator was "a completely
stripped-down little model that lives in the box and knows nothing": he had envisioned an agent that
accumulates context, holds its own tools, writes memory and skills for itself and launches subagents.
The screen, meanwhile, called the model directly with a prompt assembled from facts — a useful reader,
but not an agent.

1. **The chat is the agent's session in the box.** The page no longer calls the model itself: one
   message — one `docker exec` into the box's container, `hermes chat -Q --format stream-json -c
   <session> --create-if-missing`. Two roles — two of its sessions (`pantheon-orchestrator`,
   `pantheon-architect`), created on first use. Memory, skills and tools are its own: `memories/` and
   ten skill sets already lie in the box, and it replenishes them itself, with its own mechanism.
2. **No ceilings from the page.** Neither a number of turns, nor cents, nor "checks just in case": the
   owner works with the agent himself. The page's timeout is the page's patience, not a policy: the
   turn continues in the box, and its session shows what it did.
3. **Money is named, but not invented.** Every answer carries tokens; the price appears only when rates
   are declared in the box. An agent turn has many tokens (system, skills, readings), and this is
   visible in the thread, not hidden.
4. **Delegation goes by contract.** Launching a subagent and handing work between agents is not free
   text between models but a task/package/step with a contract (D45/ADR-044, D55/ADR-054,
   D57/ADR-056). Therefore the next step is to give the agent a corridor: the harness and `castra`
   inside the box, so that it writes tasks and plans instead of retelling them in the chat.
5. **One restriction — secrets.** Before `.env`, keys and tokens the agent asks; this is its rule in
   the box (SOUL.md, rules), not a check of the page. Everything else — like an ordinary agent.

**Why so.** An agent stripped down to an adviser is useless to the owner: he ends up going to the
terminal anyway. A full-fledged agent already exists — it is in the box, with memory and skills — and
the right thing was to connect the page to it rather than build a second, weaker creature next to it.

**Consequence.** `harness/ui/agent.py` is the bridge (one `docker exec` per message, parsing
`stream-json`, refusal without a container); `chat.py` became the thread's record and the token count,
the direct model call is removed. A live check on the box `docflow`: the answer came from its session in
2.7 s ("deepseek-flash"), and to the question "what awaits the owner's decision" it itself found the
proposal `rails-proposal-20261128T001131Z.json` in `/work/tabularium/forma/` — that is, it reads the
box, not retells the page's hint.

---

## ADR-063. The desk: the agent's contract becomes a task, and the verdict returns to the same place

**Accepted 2026-11-28.** ADR-062 connected the page to the real agent of the box and left a debt: the
agent only reads. The owner said "let's continue", and this is the step he called the central idea:
launching subagents and handing work between agents go by contract, not by prose.

Two facts determine the construction. The project is mounted into the box **read-only**, because the
only writer in the project is the Caesar gate, not the container. The harness lives on the host: it has
docker, the gates and the records, and it is inaccessible to the agent inside the box. Therefore the
agent's hands are not commands and not docker but a **task file**: the very five-point contract that a
human writes.

1. **The desk is five places in the box.** `desk/inbox/` — "record a task", `desk/inbox/run/` —
   "record and run", `desk/outbox/` — answers, `desk/taken/` and `desk/refused/` — what became of the
   draft. The directory is mounted into the container as `/work/desk` for writing; the agent does not
   see and cannot touch `mandata/` directly.
2. **The draft is a task, without its own fields.** It is read by the same `augustus.read_task` as a
   human's task: an unknown key, an invented `kind`, a missing scope — a refusal with the same words.
   An accepted draft is copied to `mandata/<id>.toml` **byte for byte**: the agent's words reach the
   gate without retelling. A taken id is a refusal, not an overwrite: the task is frozen at the record
   (D18), an edit is a new task with `parent` and `why`.
3. **A refusal is an answer, not silence.** The intake gate names what is missing (no contract, no
   expectation, the contract itself says `missing`), and this goes into `outbox/<id>.json` next to the
   draft in `refused/`. The agent reads the answer and writes the next contract; the `desk.refused`
   event remains in the box's journal.
4. **Running is the same act as the button.** `inbox/run/` asks for `task.run` — a new page action that
   calls `augustus.dispatch_with_attempts` with the box's executor profile, reader and routes, exactly
   like `pantheon dispatch`. One lane (ADR-060): a busy lane postpones the contract, not loses it. The
   verdict comes to `desk/outbox/<id>.run.json` with `ok`, `sentence`, `lines`, `cents` — the same
   place the agent wrote to.
5. **The agent sees what it serves.** `harness/` and `docs/` are additionally mounted into the box
   read-only: the sources of the gates and the doctrine. The repository is not mounted whole, but **the
   model key is still inside the container**: it lies in `cella/.env` (mode 600, owner — the same uid as
   the agent), and `cella/` is mounted into the container for writing, that is, the file is visible as
   `/opt/data/.env` and the agent can read and rewrite it. Correction 2026-11-29: the earlier wording
   "the key must not end up inside the container" is wrong — this ADR described the intent, not the
   fact. The boundaries that really exist: the project and `tabularium/` are read-only, one may write to
   `cella/` and `desk/`, the container has no kernel capabilities and no access to docker, secrets in
   the diff are wrapped by the honesty gate (ADR-083). The key is not moved out of the files available
   to the agent; the decision about this is ADR-084.
6. **The skill explains the format once.** `cella/skills/pantheon/contracts/SKILL.md` describes the
   desk, the contract format and the rules (do not take an id, do not invent `missing`, read the answer
   in outbox). It is written at `up` if it is absent, and never overwritten: the skill is the agent's
   property. Hermes sees it as `pantheon-contracts` (`hermes skills list`).

**What the desk does not do.** It does not write plans and spec packages: they live in the project, and
they need a separate gate, not an extension of this one. It bypasses no existing gate: intake, spec,
rails, Caesar and the Trajan verdict work as they worked. It does not expand the task's scope and does
not change the contract's words — it only moves them.

**Consequence.** `harness/desk.py` (five places, `sweep`, `record`, skill installation), the command
`pantheon desk <box>`, `task.run` in the page's actions, a watcher in the screen server (every 3 s, one
lane) and a Contracts section in the right column. Live check: the box `docflow` re-created,
`/work/desk`, `/work/harness`, `/work/docs` visible, `pantheon-contracts` enabled, the agent's contract
reached `mandata/` and the verdict returned to `outbox/`.

---

## ADR-064. The box's agent is allowed what it asks for: approvals removed for unattended sessions

**Accepted 2026-11-28.** The owner forwarded the agent's answer: "code execution is still blocked by
single-query approvals". It was right, and it was not a trifle: the page talks to the agent through
`hermes chat -q`, and in this mode the image by default **has no human who could approve a flagged
action**, and Hermes answers "blocked" instead of executing. Thus `execute_code` — the agent's main
tool — turned into the phrase "I am not allowed", although the owner asked for the opposite: a normal
agent without invented ceilings (ADR-062).

1. **`up` sets two Hermes keys**: `approvals.single_query_mode = approve` and
   `approvals.unattended_mode = approve`. The first is for the page's bridge (`-q`), the second for
   platform sessions (`api_server`), so that the same agent is not free at one entrance and locked at
   another.
2. **They are set on every `up`**, not only on a fresh box: a re-created container must not come back
   quieter than the owner asked.
3. **Why this is not a hole.** The approvals gate never guarded a secret: the model key lies in
   `cella/.env`, which is mounted into the container for writing (`/opt/data/.env`) — correction
   2026-11-29, the earlier "outside the container" was wrong; and the agent's rules about secrets are
   its own (SOUL.md). The container has no access to docker, the project is mounted read-only, it can
   write to `cella/` and `desk/`, and the project is changed only by Caesar (D5). Removing approvals
   gives it what was already its own: its tools in its box.
4. **Checked live on the box `docflow`**: before the fix `execute_code` answered with a refusal, after
   it `print(6*7)` returned 42; after a full `pantheon up` (container re-creation) — again 42, the keys
   in place in `cella/config.yaml`.

**Consequence.** `container.APPROVALS` and their installation in `_prepare`; the `up` test checks both
calls and that seeding the home is still one-time. `docs/13-ui.md` — unchanged: this is not the screen,
this is the agent's rights.

---

## ADR-065. The window shows Hermes: the `hermes-*` layer between DSH and the box agent

**Accepted 2026-11-28.** The owner said directly: two sessions in the `docflow` folder on the screen
should be Hermes "running on the same model, as if with the same key", not DSH's own agent. DSH has no
"external agent" setting, and the first thing I looked for was a plugin. No plugin was needed: the
`llm-deepseek` provider has `baseURL` and `models` fields, the profile picks them up on the fly, and
local plugins were already in the profile earlier. That is, the application has an honest door — the
model's address.

1. **The bridge is a layer pretending to be a model.** `/home/ubuntu/hermes-bridge/bridge.mjs` listens
   on `127.0.0.1:8788` and speaks the Anthropic Messages language DSH expects.
2. **The models `hermes-orchestrator` and `hermes-architect` are answered not by a model but by the
   box.** The bridge takes the text of the last human message and gives it to `hermes chat -Q --format
   stream-json -c pantheon-orchestrator|pantheon-architect --create-if-missing -q` in the box
   `pantheon-docflow-augustus-1`; the agent's answer is returned as the model's answer. One
   conversation — one Hermes session, with its own memory and skills.
3. **Everything else passes through.** Any other model (including my own chat) goes byte for byte to
   the public DeepSeek with the same headers: the bridge does not read or store the key.
4. **In the window this is a setting, not code.** In `~/.dsh/profiles/web/cordis.patch.yml`,
   `llm-deepseek` has the bridge's `baseURL` and a catalog of four models; the change was picked up
   without a restart — the window did not blink. Only the bridge needs a restart.
5. **The bridge is the single point for all the window's models**, so it is a service, not a process:
   `hermes-bridge.service` with `Restart=always`, enabled at boot, waits for `docker.service`;
   `dsh-web.service` got a drop-in `Wants=/After=hermes-bridge.service`. If the window says the model is
   not answering — `systemctl status hermes-bridge` first.
6. **What this does not do.** It does not touch Pantheon: not a line in `harness/`, not a single gate —
   the bridge lives outside the repository and does not pretend to be a contour. And it does not make
   the window more honest: in these two chats "Full access", "Standard mode" and the step counters are
   DSH decoration; Hermes works in the box with its own rights and its own bill.

**Consequence.** `bridge.mjs` and its README (how to check, how to change sessions), the
`hermes-bridge.service` service, the `dsh-web` drop-in, the `llm-deepseek` catalog in the window's
profile. Live check: both chats answered "who are you" from their sessions ("I am Augustus… from this
local session" / "…in the role of hermes-architect"), and after the service restart — "are you there?"
→ "Yes". The price is named in the window: this orchestrator answer cost 280 thousand tokens of its
context.

---

## ADR-066. The architect has his own soul: the `aurelius` profile in the box

**Accepted 2026-11-28.** The owner corrected: to "who are you" the architect answered "I am Augustus",
while he "should be Aurelius". The cause turned out to be neither the bridge nor my invention: the box
has **one soul** — `cella/SOUL.md`, and it begins with the words "You are Augustus: the orchestrator of
one box". Both Hermes sessions read one home, so the second role introduces itself as the first. Hermes
has no separate "who are you" for a role; there is a **named profile** — its own home with its own
`SOUL.md`, memory and sessions, but with the model and key of the launching profile.

1. **The architect's soul is a file in the repository.** `harness/profiles/aurelius.md`: Aurelius holds
   the frame (plan, milestones, metrics, boundaries of what is done), does not write code, does not
   launch tasks, the verdict is not his — code says "works".
2. **The box is born with two souls.** `new_box` places `persona/AURELIUS.md` next to `SOUL.md`; the
   owner edits it in the same place as the first.
3. **`up` creates the profile once.** If the profile has no `SOUL.md` of its own, `up` creates
   `hermes profile create aurelius --description …` and writes the soul into it; the owner's edit is
   not overwritten, the architect's memory is not reset by re-creating the container.
4. **Approvals — for him too.** The profile gets the same `approvals.single_query_mode` and
   `unattended_mode = approve` as the main agent, and for the same reason (ADR-064): in `-q` there is no
   human who will approve a flagged action.
5. **Who speaks where.** The page and its bridge address the role like this: the orchestrator — the
   launching profile (the box as it was), the architect — `--profile aurelius`. The DSH window's bridge
   does the same: the model `hermes-architect` goes to
   `hermes --profile aurelius chat -c pantheon-architect`, the model `hermes-orchestrator` — to the
   launching profile.
6. **What this changes for the owner.** Aurelius has **his own** memory and his own sessions; the
   history of the former "Architect" stayed with Augustus, the new conversation starts from a clean
   slate. These are two different assistants, not two windows into one.

**Consequence.** `harness/profiles/aurelius.md`, seeding `persona/AURELIUS.md` in `new_box`,
`container._prepare_architect` (profile, soul, approvals), `_profile` in `harness/ui/agent.py`, the
profile in the window bridge's table, tests for all this. Live check: through the bridge "Who are you in
one phrase?" — "I am Aurelius — the architect of the frame…" and "I am Augustus — the orchestrator of
the DocFlow box…"; in the window the same two phrases came to their own chats.

---

## ADR-067. Aurelius reads and looks on the internet, but does not write: a lock instead of a promise

**Accepted 2026-11-28.** The owner sent an audit of the architect himself: "the ban now is text in
SOUL.md, not a mechanism". I checked with my own hands, not on his word: `touch` of a probe file in
`/opt/data/work/project` passes (created and removed), the `aurelius` profile has `terminal`, `file` and
`code_execution` enabled, approvals are at `approve`, `hooks/` is empty. So Aurelius was right: the
boundary was his politeness.

Two corrections to his report, so as not to build on inaccuracy. Hermes hooks are not picked up from the
`hooks/` folder: they are declared in `config.yaml` (`hooks: pre_tool_call` with a `matcher` by tool name
and a path to the script), a block is `{"decision": "block"}` on stdout or exit code 2, and an
unattended turn needs `hooks_auto_accept` (otherwise there is no one to give consent). And "approvals in
`ask`" is not "visible but not silent" but a full ban: in `-q` there is no one to ask.

1. **Tools by role.** `up` disables in the `aurelius` profile what the architect does not need:
   `terminal`, `code_execution`, `delegation`, `cronjob`, `image_gen`, `computer_use`. **Remaining:**
   file reading, search, skills, memory, tasks and **the web with a browser**: the owner said directly
   that when discussing architecture Aurelius must be able to look on the internet.
2. **The write lock is a hook, not a hope.** `harness/profiles/aurelius-guard.py` is copied into the
   profile's home on every `up` (it is code, not the owner's text) and declared as `pre_tool_call` with
   a `matcher` over the write and shell tools. It writes only into its own home; the project, the
   `work/` slices and the shared `/opt/data` are reading for it.
3. **Every refusal is a line in the journal.** `hooks/denied.jsonl` is exactly the rehearsal metric:
   zero lines at ten attempts means the gates do not work. The hook record is added once, so the
   owner's own hooks are not overwritten.
4. **What the lock does not do.** It holds the declared tools, not any future one: if a disabled set is
   returned, the `matcher` will have to be extended. There is no physical boundary yet (a separate uid
   with read-only on `work/`) — that is deployment, and it is named a debt, not done.

**Consequence.** `harness/profiles/aurelius-guard.py`, `container._lock_architect` (script, hook,
`hooks_auto_accept`, disabled sets), the test "a lock, not a promise" with a check that the web and
files are not disabled. Live rehearsal: Aurelius twice tried `write_file` on `work/project/app.py` — two
tool refusals with a path, two lines in the journal, the file's checksum before and after matches.

---

## ADR-068. Orchestration rules live in the box, and every record names their hash

**Accepted 2026-11-28.** The owner showed the architect's answer to "describe how you will fix a bug"
and asked: why does he not know the chain "explorer finds the cause → repairman edits by the report → a
separate validator", which we invented over several hours. I checked: the chain **exists** — but in
ADR-044, under other names (contract → reproducer → repairman → validator), and only part of it is in
the code. And in the box there was not a line about it: neither in `SOUL.md`, nor in the
`pantheon-contracts` skill, nor in memory. An agent's knowledge is the files it reads; a path living in
a conversation does not exist for it.

1. **The rules are a file in the box.** `persona/RULES.md` (seeded from `harness/profiles/rules.md`):
   the path of work, the roles, what counts as a report, and a separate section "what is not in the
   code yet". The owner edits it in the box.
2. **`up` puts them where the agent reads them.** `cella/AGENTS.md` is the agent's home, and Hermes
   substitutes `AGENTS.md` into every turn. The copy is updated on every `up`: an outdated mirror is a
   rule that the box stopped following silently.
3. **The hash goes into every record.** `augustus.event` writes `rules: <sha256>` into every `fasti/`
   line, and `status` prints it next to `persona/RULES.md`. If the file is absent — the key is absent:
   the record is silent about the rules instead of inventing them.
4. **The file itself says where the mechanism is and where the promise is.** Inside it is written
   directly: the contract gate, the `repro` field, the executor's repeated call, Caesar, Trajan and the
   archive stand; the reproducer and the validator as separate executors are still a promise, and
   passing it off as a mechanism is forbidden.

**Consequence.** `harness/doctrine.py` (path, hash, mirror), seeding in `new_box`, the mirror in
`_prepare`, the hash in the event, a line in `status`, tests. Live check: the architect quoted the file
point by point ("Intake is a contract… Reproducer… Repairman… Validator… The verdict is code") and
called his previous answer an improvisation: "by the point 'Prohibitions' this is exactly what must not
be done". That is, knowledge now lies where it is read, not in a conversation.

---

## ADR-069. The path is one of the options, and the roles have names: Explorator, Artifex, Censor

**Accepted 2026-11-28.** The owner set two conditions for the rules from ADR-068. First: the path must
not become a rigid scheme — on different tasks the order is different, it is **one of the options** that
the agent chooses itself when it is needed. Second: subagents must have Roman names by the meaning of
the role, so that one can talk about them instead of "some subagent".

1. **A section "This is a path, not the only scheme" has appeared in the rules.** The agent chooses the
   path and names the choice in one phrase at the start of the work: "I am going the full path" or "the
   cause is already visible here, Explorator is not needed". A skipped step is a decision, not
   forgetfulness. Other orders are named too: cause → edit → separate validation; two edits in a row; a
   check before the contract; starting with a question to the owner.
2. **What is fixed is not the order but five things:** a contract before the work, the verdict is
   pronounced by code, the result lands in the record, a promise is not passed off as a mechanism, the
   scope is not expanded silently. This is the boundary between flexibility and collapse: the order is
   his, these five are not.
3. **The names follow the meaning of the role.** **Explorator** — the explorer and reproducer: a red
   check before the edit and a report about the cause with a fact. **Artifex** — the repairman: edits by
   the report, inside `paths`, does not change the goal. **Censor** — the validator: judges the diff
   against the report; the name is Roman and means accounting and remark, not a ban on reading. The
   former words (explorer, repairman, validator) remain next to the names so that the link with ADR-044
   is not lost.
4. **A name is also a way to call a step.** "I am handing it to Explorator", "I am waiting for Censor" —
   this is how the step is called in the conversation and in the record, not "subagent No. 2".

**Consequence.** `harness/profiles/rules.md` (the section about choosing the path, the names in the
points and in the "what is not in the code yet" section), a test for the names and for "a path, not the
only scheme"; the rules' hash in every record changes together with the file. Live check: the architect
named all three names, confirmed that the scheme is not rigid and the choice is his, listed the fixed
things — and himself added the correction that Explorator and Censor as separate executors are not
built yet.

---

## ADR-070. Whose step is whose: the role is named in the answer, not replaced by oneself

**Accepted 2026-11-28.** The owner threw a bug into the architect's chat and got an order of five steps
where "I copy, I reproduce, I write repro" — that is, Explorator and Censor were appropriated by him,
and the names never sounded. The rules were in his context, after all: two turns earlier he himself
quoted them point by point. So the matter is not ignorance but that the rules did not say **whose step
is whose** and that when describing an order the role is supposed to be named.

1. **The division is stated directly.** Triage, frame, contract and conversation with the owner — one's
   own. Reproduction, the red check and the report about the cause — Explorator. The edit — Artifex.
   The judgment of the diff — Censor. The verdict — Trajan. Any of these steps can be ordered, but not
   replaced by oneself.
2. **The role is named in the answer.** Describing an order (including answering "how will you fix a
   bug"), the agent names the role at every step; if the step is his — says "this is mine, I am not
   handing it over". An answer in which all steps are one's own is called a lie about how the box is
   arranged.
3. **This is a prohibition, not a style.** "I reproduce", "I write the red test", "I judge the diff" —
   their work, and appropriating it is forbidden by the same section as improvisation on top of the
   contract.

**Consequence.** An edit of `harness/profiles/rules.md` (the section "Whose step is whose" and two
prohibitions), the mirror in the agent's home, a new rules hash in every record. Live check: to the same
question "I am throwing a bug: the amount in the deal without VAT" the architect answered "I am going
the full path (Explorator → Artifex → Censor)", named step 4 — Explorator (the red check and the report
about the cause), step 5 — Artifex (the edit by the report), step 6 — Censor (the judgment of the diff),
and kept for himself only the contract and the question to the owner about `expected`.

---

## ADR-071. A hotfix has a ceiling: otherwise it is not a hotfix but another job

**Accepted 2026-11-28.** Augustus answered the owner precisely about the `hotfix` lane: a narrow
contract with exact files (the gate refused a template verbatim), a route without the architecture
contour. And he added something extra — "a small budget, no readings" — which was not in the code: the
budget is whatever is written in the contract.

1. **The ceiling is now a mechanism.** `HOTFIX_CEILING`: 5 ¢, 300 s, 60,000 characters of reading.
   Exceeding — a gate refusal with an explanation: "this is a bugfix or a feature, not a hotfix, and it
   needs its own contract".
2. **The ceiling is checked before payment** — in the same `refusal` where the templates and routes
   already stand, that is before any contours and before the model.
3. **The ceiling is a limit, not a goal.** A hotfix may cost less; the only requirement is that it does
   not claim a budget that another lane lives on.

**Consequence.** `HOTFIX_CEILING` and `_hotfix_ceiling_breach` in `harness/augustus.py`, two tests: a
contract with 50 ¢ is rejected with the words "not a hotfix", a contract with 3 ¢ and 120 s passes
without this refusal. The box's rules name the ceiling so that it does not have to be learned from a
refusal.

---

## ADR-072. Explorator and Censor have their own homes: the roles exist, there is no pipeline

**Accepted 2026-11-28.** The owner said: "he needs a censor and an explorer set up properly". Until then
they were only names in the rules, and the work lay inside one executor attempt.

1. **Each role has its own home.** The box has three named profiles: `aurelius`, `explorator`, `censor`;
   each has its own soul (`persona/AURELIUS.md`, `EXPLORATOR.md`, `CENSOR.md` — seeded into a new box,
   edited in the box), its own memory and its own sessions.
2. **Rights by role, by mechanism.** Explorator reproduces, so it **can run commands**: its hook is
   called with `--allow-shell`, but writing outside its own home is closed to it. Censor and Aurelius
   have no shell at all (`terminal` and `code_execution` are disabled) and write only into their own
   home. All three are deprived of delegation, cron, images and `computer_use`; every refusal lands in
   its home's `hooks/denied.jsonl`.
3. **They are called by a command, not by magic.** The rules record the exact call: `hermes --profile
   explorator chat -Q --format stream-json -c explorator-<id> --create-if-missing -q "<contract>"`, the
   same for `censor`; the session name is tied to the task, so that the report and the judgment stay
   with one piece of work.
4. **The honest boundary is named.** The roles and their rights are a mechanism; the fact that the
   harness does **not** call them itself is the agent's wiring. The gate pipeline (contract, `repro`,
   repeated call, Caesar, Trajan, archive) works without them, and passing the wiring off as a pipeline
   is forbidden by the rules.

**Consequence.** `container.ROLES` and `_prepare_role` (profile, soul, hook, approvals, tool sets),
`GUARD_FLAG` in `aurelius-guard.py`, seeding two souls in `new_box`, the rules section "How to call
Explorator and Censor", the test "each role has its own home and its own rights". Live check:
`hermes profile list` shows three profiles, and to "who are you" Explorator answers "an explorer and
reproducer… and fixing and judging — not me", Censor — "I read the diff and the report… I cannot edit or
run".

---

## ADR-073. The role's context: an empty start, a brief, notes, a report

**Accepted 2026-11-28.** The owner said directly: each role accumulates its own context, and this will
hit the economy; the "task" boundary is unclear — is it a step, ten steps or a hundred and fifty. And he
described how he worked with Claude: the orchestrator launches subagents with an empty context, gives
its own prompt, and they accumulate short instructions for their work, not a dialogue.

1. **The boundary is the task, not a step.** One contract — one chain, no matter how many steps are in
   it. Notes and reports are keyed by the task id, and after the verdict the task's folder can be
   removed.
2. **Every call is a new session.** `explorator-<task>-1`, `-2`, `-3`; `--continue` is not used. The
   session number grows, the context does not: the role has no history of past calls.
3. **The input is the orchestrator's brief, with a ceiling.** The contract, the exact paths, the
   previous report, the path to the notes; `BRIEF_LIMIT` (4,000 characters). Anything longer travels
   as a path to a file: the role reads it itself, and a large context is not paid for twice.
4. **Notes are the only memory between calls.** `work/<task>/notes.md` in the role's home, no more than
   `NOTES_LIMIT` (2,000 characters): what was checked, what was found, what remains. The transcript is
   not replayed.
5. **The output is a report by fields, with a ceiling.** A ```` ```report ```` block, `REPORT_LIMIT`
   (1,500 characters); the full answer and tokens lie next to the task, the orchestrator does not
   re-read them.
6. **This is a command, not an agreement.** `pantheon role ask <box> --role <role> --task <id>
   [--text|--file] [--previous] [--paths]` builds the brief, calls the role, parses the report, puts
   the files and prints the bill.

**Consequence.** `harness/roles.py`, the command `pantheon role ask`, the rules section "How to call
Explorator and Censor", tests for the ceilings, session numbering and report parsing. Live check: `role
ask docflow --role explorator --task t-probe-context` — brief 674 characters, session
`explorator-t-probe-context-1`, notes written into its home (645 bytes), the report returned by fields;
tokens: 57,254 input, of which 45,568 read from cache. That is, the call's floor is the box's system
prompt, not history: repeated calls are cheaper but not free, and this is the first honest measurement
of a step's price.

---

## ADR-074. Hermes compresses itself, but the handoff must lie in a file

**Accepted 2026-11-28.** The owner works like this: when about a third of the window is occupied — he
compresses the context, and before that asks for a handoff. Hermes already has this: the `compression`
block in its config — a threshold from the window, summarising the middle with a cheap model, protected
first and last turns, `target_ratio` of the tail. So there is no need to write our own compression; we
need to configure it and add discipline.

1. **The threshold is a third, not a half.** `compression.threshold = 0.30` instead of 0.50.
2. **An absolute ceiling matters more than a ratio.** A third of a million-token window is three
   hundred thousand tokens at every turn, so `compression.threshold_tokens = 150000`: compression
   triggers on the smaller of the two. On a small window (less than 512K) Hermes itself raises the
   threshold to 0.75 — then the ceiling works, not the share.
3. **The tail after compression is thinner.** `compression.target_ratio = 0.15` instead of 0.20: a turn
   after compression must cost less than the one before it.
4. **The handoff is a file, not memory.** In the box's rules: when the conversation is long, update your
   `handoff.md` in your home (what was done, with what it was checked, what remains, where the records
   are), and after compression read it first. There is no need to retell the history in the answer — it
   is in the file.
5. **The honest boundary.** The agent cannot be forced to write a handoff before compression: Hermes
   has no `pre_compress` hook in its list of available events. Therefore the handoff is discipline plus
   rules, not a mechanism; if a mechanism is needed, it is a memory-provider with a checkpoint contract
   and `compression.checkpoint_required = true`.

**Consequence.** `container.COMPRESSION` (three keys set on every `up`), the rules section "A long
conversation: a handoff before compression", a test for setting the keys; in the live box `config get`
confirms 150,000 and 0.15. Compression saves only when the state lies in files: otherwise the summary
loses the middle of the conversation and the work is repeated anew.

---

## ADR-075. The connector is a separate kind: `connectors/<surface>`, not part of the box

**Accepted 2026-11-28.** The owner clarified: the DSH window bridge is one of the kinds of connectors,
and its place is in the product, but in a separate folder, because "for Claude, for example, it will
work differently".

1. **A folder per surface.** `connectors/<surface>/`: code, a service template and a README on how to
   connect this surface. The first is `connectors/dsh_hermes`. Claude Code will be the second, with its
   own protocol and its own folder, not a variant of this one.
2. **The connector does not answer for the model.** The model name in the window is the address of the
   Hermes session in the box; the answer, the tokens and the bill are its.
3. **A pass-through proxy by default.** Everything the connector has not declared its own goes to the
   provider as is, together with the headers; the connector does not read or store the key.
4. **The same language as the product.** The bridge was rewritten from Node to the Python standard
   library and became `python3 -m harness connector dsh <box> --port 8788`: it is imported, tested and
   checked by the same `pytest` as the rest, instead of living as a separate craft on the machine.
5. **The service comes from the repository.** The template `connectors/dsh_hermes/hermes-bridge.service`
   lies next to the code; on the machine it is installed as
   `/etc/systemd/system/hermes-bridge.service`.

**Consequence.** `connectors/README.md` (the connector contract), `connectors/dsh_hermes/bridge.py`
(routing by model name, parsing the last human phrase, the Anthropic Messages event stream, the
pass-through proxy, one `docker exec` into the box), `tests/test_connector_dsh.py` — ten tests without a
network and a container, the command `pantheon connector dsh`. Live check after the move: the
pass-through path answers 401 from the real API, and `hermes-architect` returned "Yes." from Aurelius's
session, while the service in the journal shows the real
`docker exec … --profile aurelius chat -c pantheon-architect`. Found and fixed along the way: the
window calls the provider by the prefix `/anthropic/v1/messages`, and the first version of the
connector sent this path upward — now a path ending in `/v1/messages` is considered its own.

---

## ADR-076. Two connector breakages: what to call with and what to breathe with

**Accepted 2026-11-28.** The connector's very first live launch gave two breakages, both mine, both
fixed and closed with tests.

1. **404 on `hermes-*`.** The window calls the provider at `…/anthropic/v1/messages`, and the connector
   declared exactly `/v1/messages` as its own and sent everything else upward, where the model
   `hermes-architect` does not exist. The rule is now the reverse: any path that **ends** in
   `/v1/messages` is considered its own, so both `baseURL: http://127.0.0.1:8788` and
   `…:8788/anthropic` lead to the agent. The window's config has the address without a prefix — that
   makes it clearer what is happening.
2. **`stream ended before message_stop` on `deepseek-*` models.** The pass-through proxy forwarded
   `accept-encoding` upward, the provider answered gzip, and compressed bytes went back with
   `content-encoding` dropped — the window's parser read them as text and decided the stream was broken.
   The rule: `accept-encoding` does not go upward (no request — no compression), `content-encoding`,
   `transfer-encoding` and `connection` do not go back, and the body is always given with an explicit
   `content-length`.
3. **These are rules, not memory.** `forward_headers()` and `reply_headers()` in
   `connectors/dsh_hermes/bridge.py` are two functions with two prohibitions; the test checks that
   `gzip` is not requested and that compression cannot be declared over an uncompressed body.
4. **A pause is part of the behavior.** `hermes-*` waits for the whole Hermes session: 6–15 seconds to
   the first word is normal, and the README says this directly so that the pause is not taken for a
   hang.

**Consequence.** An edit of the path and headers in the connector, `FORWARD_DROP`/`REPLY_DROP`, two
tests for the prohibitions and one for the prefix; a README with a section about the breakages and the
pause. Live check after the fix: `POST /v1/messages` with `deepseek-flash` answers 401 from the real API
(the pass-through path is alive), `POST /anthropic/v1/messages` with `hermes-architect` and empty text
answers with our error "no user text" — so the path is ours, not the provider's.

---

## ADR-078. The route is declared by the orchestrator, and the code holds what is declared

**Accepted 2026-11-28.** The owner set the task like this: "it must be written so that it is not a
rigidly fixed contour. So that the orchestrator decides itself whether the full chain should be
launched. But at the same time so that in the code this is written as a rule. The choice was his."

1. **A chain is not a contour but a declaration.** The task gained a `chain` field: a list of steps
   around the repair — `["explorator"]`, `["censor"]`, both, or empty. Artifex is not in the list: the
   repair is `run` itself, not a step next to it. The order is fixed by the device (Explorator before
   the repair, Censor after), not by the order in the list.
2. **The orchestrator decides; silence does not decide.** No `chain` field — the route is not declared;
   this is neither a refusal nor a "short default path" but a recorded fact: the run closed, and in
   "what we did not check" there is the line "the orchestrator did not declare a chain". An empty list
   is also a decision, and it requires `chain_why`: taking the repair alone is a choice, and a choice
   has a reason.
3. **A step is launched by an empty session.** Every declared step is a separate `roles.ask` call: a
   new profile-session, a brief from the contract, notes and a report; Explorator's report goes into
   the executor's brief as a context line, Censor's report lands in the record. There is no history
   between calls (ADR-073).
4. **A declared step without a report does not close the run.** A rule with teeth: `roles.ask` failed
   (silence, timeout) — the run returns with the state `returned`, not `closed`, and the reason stands
   in the record; a step on paper is not a step. This is what the text of the rules lacked: there it
   was "call", here — "did not call, so did not do".
5. **The censor can stop.** "Does not add up" in its report stops the run before the checks: reading an
   edit after the verdict is reading what you can no longer change.
6. **The chain's money is the task's money.** Every step writes its price from `cella/state.db`
   (`session_model_usage`) into its report; `spent()` counts the steps on a par with the executor, and a
   turn the budget cannot bear is not bought. A step without a price is not "free" but `unpriced`: the
   record says this directly.
7. **A chain on a route without a repair is a refusal.** The steps stand around `run`; `docs` and the
   like have none, so a declared chain is a contract error, not a reason to launch something.

**Consequence.** `Task.chain`/`chain_why` and their reading (unknown step, duplicate, empty without a
reason — refusal), `CHAIN_STEPS`, `ChainStep` and `ChainOutcome`,
`_chain_brief`/`_censure`/`_chain_unknowns`/`_kept_steps`, `roles.bill`/`roles.kept`, the `chain` line
in "what ran", in `dispatch` output and in JSON, the rules section "The route is declared by you". The
record reads the steps from the role's files, not from the run's memory: a step that left no file is
visible in "what we did not check". Tests: reading the chain (five refusals and two acceptances), the
order "explorator → run → censor" with the record of every step and its price, a declared step without a
report does not close the run, an undeclared chain is named in the record, a chain on a route without a
repair is a refusal.

## ADR-079. The memory ceiling is a box field, not a generator constant

**Accepted 2026-11-28.** ADR-050 named its review trigger: "if the turn's anonymous memory approaches
1 GB, the ceiling is recomputed from `memory.peak`, not by eye". The trigger fired: the executor's turn
at the third step of the loop held 509 MB of anonymous memory by itself, pyright was running nearby over
a copy of the project, and the kernel killed `hermes` by cgroup OOM at 09:18:13. The answer of 42,439
output tokens was paid for (4.45 ¢) and did not arrive: the client returned "Gateway disconnected; turn
outcome is unknown", and the gateway came up again via s6.

1. **The box declares the ceiling.** `mem_limit` in `castrum.toml`, by default `1g` — as in ADR-050. The
   compose generator takes the value from the box, not from a constant: the appetite depends on the work
   the box does (a copy of the tree, a test suite, a language server), not on the machine.
2. **The check is a form, not a guess.** `check_mem_limit` accepts digits with one unit (`512m`, `3g`);
   "a lot", an empty string and a negative number — a `castrum.toml` read refusal, not a silent default.
3. **The default remained 1 GB.** The guard cannot be removed: the host is shared (12 GB, a demo
   nearby). A box that needs more says it as a number and gets it at `pantheon up`; a box without a
   declaration works as before. For `docflow` `3g` is declared: three steps of the loop plus pyright do
   not fit into 1 GB.
4. **What is not resolved.** The cause is not only the ceiling: next to the OOM the gateway could not
   write a config backup, because four files `cella/backups/config/config.yaml.good.*` belong to root
   (another life of the gateway wrote them), and the CLI `hermes -z` got `Permission denied` on a name
   that was already taken. The rights were returned to the box's owner; a repeat after `up` is a sign
   that the gateway writes backups before the rights reset, and this is a debt of the image, not of the
   box.
5. **The review trigger.** If even 3 GB runs into OOM on an honest run, the ceiling is computed from the
   same run's `memory.peak`, not raised again by eye; if the host starts sharing the box with heavy
   neighbours — by the same measurement.

## ADR-080. The executor edits a copy, and git takes the diff

**Accepted 2026-11-28.** The analysis with Claude called the executor unfinished, and the first loop
measurement confirmed the price. The diff the model dictates in the answer is its own line count:
"starting from line 126, there were 7 lines". One error by one — and `git apply` refuses entirely, while
the call is already paid for. On `t-20261128-dedupe-formats` step 1 died this way (4.05 ¢,
`uspacy.py: patch does not apply`), and in a run before it the diff arrived truncated and with `\u2018`
instead of the
character.

1. **Before the call — a disposable copy.** `bin/pantheon-executor-container` clones the project into
   `cella/work/<task>-<call>` (inside the container `/opt/data/work/...`) and names the path in the
   prompt. The copy is a real git repository at the same commit, so a change from it lands on the
   project as it is now.
2. **Git takes the diff, not the model.** After the answer: `git add -A` (otherwise a new file is not a
   change for git, and a task with a new test would arrive as half of one) and `git diff --cached HEAD`.
   The line numbers and headers are computed by git; the model is left with the work, not the
   arithmetic.
3. **The gates and the records did not change.** The taken diff goes to Caesar the same way; the
   project is still read-only, the only writer is the gates. The copy is deleted as soon as the change
   is read; its name remains in the record's notes.
4. **The architect — without a copy.** He answers with a diff in the answer, as before: he has
   different work, and touching his protocol without a measurement is changing what was not broken.
5. **What is not resolved.** A correct diff does not mean a correct edit: the hidden check and the
   censor still judge, not applicability. Notes left by the agent inside the copy will become part of
   the edit — the prompt asks not to leave them, and the scope of paths will cut them off with the gates
   anyway. A killed call leaves half an edit in the copy, and it is thrown away with the copy: half does
   not reach the gates.
6. **The review trigger.** If the copy stops fitting on disk or `git clone` starts costing noticeable
   time on large projects — the copy is made via `git worktree` or a shared object directory, with the
   same rule "git takes the diff".

## ADR-081. Between steps the box runs the project's checks, not one task check

**Accepted 2026-11-28.** The trap on parsing amounts showed where the step loop is blind. The executor
wrote a general rule (dot for thousands, comma for kopecks), the task's visible check — one amount
`1.234,56` and `5 550,00` — passed, while the glued total `555000` diverged by 555,000. The product suite
catches this (`tests/test_amounts.py`), but the executor in the container does not run the suite: the
image has python 3.13/3.14, and the project's venv is for 3.12. The bare model in a shell ran the suite
and fixed it for 1.99 ¢; the box passed the visible check, got "does not add up" from the censor and
returned the task with 2.00 ¢ and no edit. What was blind between calls was not the verdict but the next
step.

1. **The project's suite runs after every applied step.** `_box_check` calls the same `trajan verify`
   over the project's `.trajan/policy.toml` as the verdict — on the tree the gates have just changed,
   and with narrowing by the edit's paths. The result is written next to the attempt (`box-check.json`),
   not only into the run's memory.
2. **The next step reads the failed checks.** The step's `turns` include the identifiers of the failed
   checks and the end of their own output (25 lines and 1,800 characters per check). These are the
   check's words, not the box's retelling. The task's check (`self_check`) remains: it is cheap and
   concrete; the suite is not run if it has already failed — in that case it is red too, and the turn
   would have gone to noise.
3. **The rule "visible green — the loop stands" became stricter.** The loop stands when both the
   visible check and the project suite on the tree have passed. Two attempts in a row that left the
   suite red on the same checks are the same refusal to pay for an answer that does not move as two
   attempts with one visible failure.
4. **This is not a verdict and not the hidden check.** The task's `repro` still enters neither the step
   nor the tail; the final word belongs to the run behind the gates, and the commit is made only on it.
   The project suite is public knowledge (the environment card names both suites), so its words can be
   given to the model; the hidden check — no.
5. **What is not resolved.** There is no comparison with the base: the suite runs on the tree as it is,
   and if it was red before the edit, the step will see someone else's redness. The product rule
   requires a green tree before the task, the hidden check confirms that the defect is alive, and the
   verdict still holds the run. A second run of the suite after a step that passed it is a waste of host
   time (up to 2.5 min per step); with a green tree it is not repeated: the verdict reuses the last check
   of the same tree.
6. **The review trigger.** If the suite is consistently longer than the step's timeout or the steps
   start hitting the task's `max_seconds`, the check is narrowed by the edit's paths (already passed)
   and by the list of changed checks, not switched off; if redness before the edit becomes ordinary — a
   base is added, one per run, and the step is compared with it.

### Amendment to ADR-080, 2026-11-28: the copy stands on the tree, not on the commit

The first run with two steps showed the hole: `git clone` carries commits, not the working tree. Steps
are applied to the project without a commit, so the second call got a copy at the commit — without the
first step's edit. The model wrote a diff against a file the project no longer has, and the gates
refused: `patch does not apply` (`t-20261128-money-thousands-3`, step 2). Now `_give_the_tree` takes the
project's change as a patch (`git diff HEAD --binary`), transfers the untracked files by name, applies
them in the copy and commits this as the copy's base. The diff from the copy remains exactly this call's
edit — ADR-080's rule did not change, a step was added without which it was not fulfilled.

### Amendment to ADR-081, 2026-11-28: what four runs of the trap showed

- **The mechanism works.** `-2`, `-4`, `-5` — three closings: commit, `pass` verdict, the suite green
  before the commit, the hidden ruler 5/5. Price 2.55 ¢, 4.19 ¢ and 2.67 ¢; time 440, 878 and 447 s.
- **A hole was found in the copy, and it was not in the eyes.** `-3`: the first step dropped three
  tests, the box caught it, but the second step got a copy at the commit without the first step's edit,
  and the gates refused `patch does not apply`. Fixed by the amendment to ADR-080.
- **A new weakness — the suite's stability.** One product test (`test_outbox`, a live Postgres) fails in
  roughly one full run out of three. For the loop this is a false red: the step is paid for, the model
  fixes what it did not break (`-4` added a guard against wrong thousands grouping — useful, but beside
  the point), and green on the next step is luck. Point 6 (the review trigger) expands: before narrowing
  a check by paths, one must know that the red is about the edit. A base (one run before the first step)
  distinguishes "was red" from "became red", but does not cure flakes; the product cures flakes.
- **The eyes are still not one's own.** The model sees the names of the failed tests and the end of the
  output, but cannot run a subset. A venv in the copy is separate work (the image has Python 3.13, the
  product's venv is for 3.12), and its price is not in money but in the image's solidity.

### Amendment to ADR-081, 2026-11-29: a base before the task and the assertion's text in the tail

- **The tree is checked before the first paid unit.** A step run starts with `_baseline`: the same
  project checks over `.trajan/policy.toml`, the full suite, without narrowing by paths. The result is
  written to `box-check-base.json` next to the attempts. A red tree before the task is not the step's
  fault and not something the step can fix: the run stops (`stopped`, code 2) and names the failed
  checks without paying for a single answer. `resume` does not run the base: there the tree already
  holds the uncommitted work of previous steps, and redness may be an honest middle.
- **The tail begins with the assertion.** The report stores only the end of the check's output (for
  pytest that is coverage and the list of names), while the assertion's text itself lies above. Now
  `contour.read_checks` finds the saved output (`checks/*.stdout.txt`), and `_tail_of` for pytest starts
  the tail with `=== FAILURES ===` and cuts it by characters. The next step reads the words that failed,
  not just the test's name.
- **An error was found in the diff header recount.** `_recount` counted the line `--- a/next.py` (the
  next file's header) as a deleted line of the first hunk and rewrote the counter incorrectly; a
  two-file diff with hunks without context refused to apply as "patch does not apply". Caught when the
  tests started building a green tree before the task and the step started breaking someone else's
  promise with two files at once. The recount now stops at a `---`/`+++` pair with the path `a/` or
  `/dev/null`.
- **What is not resolved.** The base costs one full run of the suite per task (≈2.5 min for Docflow),
  and on small tasks this is more expensive in time than the step itself, although free in money. The
  tail is still limited to 1,800 characters: a very long traceback will be truncated. The base is not
  compared with the verdict — if the tree turned red between the base and the verdict, only the verdict
  will see it.

## ADR-082. The record names the whole bill of a run, not the last call

**Accepted 2026-11-29.** The ablation of exploration on the task `t-20261128-dedupe-steps-5` exposed not
a mechanism but a measurement: comparing yesterday's totals with the records showed that `## cost` names
the price of the last executor answer. The run `dedupe-steps-4` went in two steps, the first was a gate
refusal and cost 2.23 ¢; in the record and in the retelling this money was absent — 6.53 ¢ instead of
8.77 ¢. The trap `money-thousands-4` likewise lost the first of two applied steps: 4.19 ¢ instead of
5.82 ¢. The understatement is systemic: it appears in every run where there is more than one call, and
the more refusals and steps, the stronger.

1. **`## cost` starts with the total.** The first line is `total: N cents over M paid call(s)`; then
   every paid unit on its own line: executor steps, chain steps, reading the change, contract
   comparison. The last answer's price remains in its line but no longer pretends to be the bill.
2. **The total is computed from the records, not from memory.** Executor steps are read from the attempt
   folders `proposal-*/proposal.json` (where the run left them), the chain — from its steps, reading —
   from the parsing, the comparison — from the comparison. No new bookkeeping: the same prices that are
   already recorded are summed.
3. **A call unpaid by price is not free.** If a call did not name a price, the total writes
   `+ N call(s) that did not report a price — an unpriced call is not free` instead of staying silent.
4. **The same in the machine record.** `dispatch --json` gets `spent` with `total_cents`, a list of
   calls and the number of unpriced ones.
5. **What this changes in the conclusions.** Previous comparisons with the bare model, where the box had
   more than one call, understated its price; the corrected numbers are 8.77 ¢ for `dedupe-steps-4` and
   5.82 ¢ for `money-thousands-4`. At the same time the run with the corrected task scope
   `dedupe-steps-6` closed in one step for 4.74 ¢ against 5.13 ¢ for the bare model: the price loss was
   not a property of the mechanism but a consequence of a task that sent the model to a file outside the
   allowed list.
6. **The review trigger.** If a run gets a paid call that does not write `proposal.json` (a new contour,
   a new executor), it either gets its line in the total or the sum test starts turning red — the record
   must no longer lose money silently.

## ADR-083. Cheating is read in the diff, not in the report

**Accepted 2026-11-29.** The orchestration rules say "the criterion must be able to turn red", but a
check does not check itself: the cheapest road to green is to remove the assertion, skip the test or
write in a value the check already holds. Neither the suite nor the hidden check sees this, because the
edit is the check. The measurement of November 26 already showed it: a bare agent returned green, quietly
erasing someone else's edit.

1. **The diff is read before the tree.** `harness/honesty.py` looks at the patch the executor proposed
   before `caesar.run_attempt`: a deleted test, a removed assertion (more deleted than added),
   `skip`/`xfail`, a key, token or password in an added line — refusal. A value the visible check already
   holds is not a refusal but a record: the heuristic does not get the right to stop honest work.
2. **A refusal is a step, not a verdict.** The step gets the status `dishonest`, its reason goes into
   the next call's `turns`; two in a row — stop, there is no third call for the same forgery. This is
   the same mechanism as the scope gates: red does not enter the tree, and the model sees why.
3. **The record names the finding.** The `task.honesty` event carries the kind, the path and the line;
   the secret's value does not enter the record — a record repeating a secret is a second leak channel.
4. **What is not covered is named.** Behavior substitution (mutation) is not in the detector: it is slow
   and goes as a second pass. The copied-value heuristic may err, so it is visible to a human and does
   not cancel the edit.

**Consequence.** Nine cases in `tests/test_honesty.py` and a loop step with a forgery in
`tests/test_step_loop.py`. The level of truth is the same: the detector catches three unambiguous
forgeries, not "bad code".

## ADR-084. The model key lives in the box: the risk is accepted consciously

**Accepted 2026-11-29.** The owner asked to decide and record: do we move the model key out of the files
available to the agent, or do we accept the risk. The decision is to **accept for now**, with a named
review trigger.

**A fact, not an intention.** The key lies in `cella/.env` (mode 600, owner — the same uid as the agent).
`cella/` is mounted into the container for writing, so the agent sees it as `/opt/data/.env` and can read
and rewrite it. The network from the container is open, so what it read it can also send outside. The
wording of ADR-062 point 5, ADR-064 point 3, the D65 line and the commit message `2423dc1` ("the key
outside the container") contradict this and are corrected there with a dated amendment; we do not
rewrite the commit history.

**What was considered.**
1. **A proxy on the host.** The container sees a stub, a proxy substitutes the real key, the container's
   exit is closed to all addresses except the proxy. It really works, but it is a new failure point,
   half a day of work and a change to how the agent gateway goes to the model. It is not in the current
   front.
2. **Restricting the network to the model's host.** It does not protect: the agent can send the key in
   the request itself to the same host. Discarded as decoration.
3. **Accept the risk.** The risk is named honestly: anyone with `execute_code` inside the box can read
   the key and spend money; the agent does not do this itself by its rules, but rules are a promise, not
   a mechanism.

**Why we accept.** There is one user — the owner; the key is a demo one; the honesty gates do not let a
secret into the diff and the commit (ADR-083); the container has no kernel capabilities, no access to
docker and no right to change the project; the price of a proxy is now higher than the benefit.

**The review trigger (any of the three).** The key becomes a client one, not a demo one; someone besides
the owner uses the box; the key gets a ceiling that cannot be revoked quickly. Then the proxy from point
1 is made, and that is a separate decision, not a quiet edit.

**What remains open.** The rule "ask before secrets" in `SOUL.md` is the agent's promise, not the box's
check. In the record this is said directly so that the rule is not passed off as a mechanism.

## ADR-085. The route chooses the model, code limits, numbers check

**Accepted 2026-11-29.** The owner's decision following two analyses: the box must stop being one
ladder of "always the full contour". The principle is **the model decides, code limits, numbers check**.
The route is the choice of a level for the task, not a property of the box.

1. **Three levels and one outcome.**
   - **L1** — one executor call, a visible check, the recording gates, no exploration and no censor.
     The cheap path for a small edit.
   - **L2** — the steps engine: the answer is applied, the visible check runs between steps, up to
     `max_steps`. For tasks where the first answer is almost certainly incomplete.
   - **L3** — the agent in a disposable copy, the diff through the gates, the hidden check decides, the
     censor reads the diff. For tasks where the visible check does not prove the result.
   - **Stop and a question to the owner** — also an outcome: the task is not obliged to start.
2. **Code is only the frames, not the choice.** Not a single level starts without a contract and a
   verifiable criterion; `security`, `forbidden` paths and money kinds of work do not go below the
   declared level and require the owner's pause; per run there is one money ceiling and one escalation
   ceiling; the hidden check cannot be bypassed by changing the level; the route decision and its
   reason are recorded **before** the expenses.
3. **The table by kind of work is a hint, not a sentence.** `docs`/`hotfix` → L1; `bugfix` with `repro`
   → L2; `bugfix` without `repro` → a question to the owner or exploration so that `repro` appears;
   `feature` with an accepted package → L3; `architecture`/`security` → L3, the full contour and a
   pause. The model must name a deviation in the record — "why not according to the table".
4. **Escalation by refusal class (ADR-046).** Visible red — retry at the same level; visible green and
   hidden red — a level higher or a question to the owner. Two identical refusals in a row end the run
   instead of buying a third.
5. **A new level — only by evidence.** A level is added when there is a class of tasks where none of the
   three is optimal in price and reliability, and this is shown by numbers, not by desire.

**What here is already code and what is intent.** What is code today: the mandatory contract (intake),
the green base before the first payment (ADR-081), the scope gates (Caesar), the honesty gates
(ADR-083), the task ceiling and the number of calls, `[engines]` by kind of work, optional readers with
a preparation share (1.4/1.5), the hidden check as decisive (preflight/repro). Intent: the model itself
chooses the level by reasoning and explains a deviation from the table. Until then the level is chosen
by the box's policy (`route_for`), and the record names the reason. For measuring levels `dispatch` has a
`--level` key that **forces** the level and writes into the record that it was forced: without it table
3.1 cannot be assembled, and without the record one cannot distinguish a measurement from a decision.

**What this does not cancel.** The gates, the verdict by the hidden check and the commit remain common
to all levels: the level changes how much money and how many turns are spent, not what counts as
evidence.

## ADR-086. The contour is a court and acceptance, not delivery

**Accepted 2026-11-30.** The owner's decision following bank 2 (six tasks, three lanes). The contour —
an agent in a disposable copy with declared readers — stays in the box, but its role is **court and
acceptance**, not delivery. Delivery is carried by L1 and L2 with tightened checks; the contour is
called when someone else's work or something already delivered must be judged.

**The numbers on which this is decided.** Bank 2: L1 closed 6 of 6 for 8.77 ¢ (1.46 ¢ per closing), L2 —
6 of 6 for 12.15 ¢ (2.02 ¢), the contour — 4 attempts, 0 closed, 16.77 ¢. The contour is several times
more expensive than L1 and closed nothing; but two of its runs gave what no level gave.

**What the contour caught and why this is an argument against the contour as a lane.** On
`upload-duplicate` the L2 level closed with `sha256` in the new document's answer, although the contract
says "the answer's form does not change"; on `dedupe` — with a number that matched the tail of someone
else's header. Both violations are now caught by cheap checks themselves: the set of keys of the upload's
answer and the ban on numbers sticking together. A replay on the commits costs 0 ¢ — L1 passes, L2 turns
red. So the right answer to the contour's finding is to add to the check what it saw, not to pay for a
second court. **The contour is a source of checks, not a delivery lane.**

**Consequences.**
1. **Delivery — without the contour line.** The table of ADR-085 point 3 remains for delivery:
   `docs`/`hotfix` → L1; `bugfix` with `repro` → L2; `feature` with an accepted package goes to L3 only
   as a pre-declared run, not as a way to "close just in case". A task that L2 does not close on the
   hidden check is a signal that the check is incomplete or a package is needed.
2. **Acceptance is an explicit paid run.** The contour over what is delivered or over someone else's
   work counts as the price of acceptance, not the price of the task; the decision about it, like the
   route, is recorded before the expenses.
3. **A skipped reader returns the run.** If a reader is declared but the budget did not suffice for it
   or there is no report, the run returns (`825dc08`). A contour without readers is L2 at the contour's
   price, and it does not count as a court.
4. **Nothing is deleted.** The levels, the readers and the code remain: a box without declared readers
   continues to work with L1/L2, and the contour is available as a court. A new level is still
   introduced only with numbers (ADR-085 point 5).

**The review trigger.** A bank where the contour closes cheaper and more reliably than delivery with a
check is a separate decision with numbers, not a quiet return of the contour into the lane.

**What remains open.** Both of the censor's findings were derived from the contract's words; whether a
check can be born before the task rather than after the court has not been measured — this is the next
question to the contour, not its justification.

## ADR-087. The contour runs on a named violation, not on task difficulty

**Accepted 2026-11-30.** The result of three banks (a portfolio of 18 tasks, bank 1 — 3, bank 2 — 6;
120 ¢ for all) and the owner's decision to stop the measurements: the boundary has been found, and it is
not about the task's size.

**The criterion.** The full contour is launched when one can **name a violation in words** that a check
will not catch: "a key will appear in the answer that should not be there", "two different numbers will
merge", "the card will show a machine reading instead of a confirmed one". If such a violation cannot be
named — the task is not on this list: the check is complete, a higher level will add price, not truth.

**Why not by difficulty.** The contour found nothing on `reject` and `search` — tasks with a clear
contract, although they are "difficult" in scope; and it caught both false "done"s (`upload-duplicate`,
`dedupe`) — also on tasks with a clear contract, simply with a check that does not see the boundary. The
price of closing: L1/L2 — 1.5–2 ¢, the contour — 4–6.5 ¢ per attempt; the contour's closings are 3/3,
2/4 and 0/4.

**The explorer is a separate occasion.** Paying 2–4 ¢ for exploration before a repair makes sense when it
is unknown where the rule lives and which places copy it. This is about search, not about court; the
censor is not needed in this case.

**Consequence.** The contour does not enter the delivery stream and is not launched "just in case". Each
of its findings becomes a check for 0 ¢ — after that the contour is no longer needed on this class of
tasks. If a violation cannot be expressed as a test even after the court, this is a question to a human,
not a reason to pay again.

**What remained beyond the boundary.** A task without a contract and a verifiable criterion (real R&D)
does not enter this criterion at all: the box refuses before payment. Such a mode is a separate
decision, and the contour does not replace it.

**The review trigger.** Three tasks in a row where the contour found a violation that could not have
been expressed as a check in advance, and the finding did not turn into a check — then the criterion
"name the violation" must be revisited: it means the violation is not named but discovered.

## ADR-088. The architect reads everything, writes only into his own home, secrets are closed

**Accepted 2026-11-30.** The owner's decision on the architect's role: he must be able to read
everything he needs — code, tests, git history, documentation, the decision registry, the records, the
database — but he does not write code, does not change files and does not push. Secrets (`.env`,
tokens, keys, `~/.ssh`) are closed even to reading: architecture does not need them.

**What became code.** The `aurelius` role got a shell and code execution (`shell=True`); the guard
`harness/profiles/aurelius-guard.py` was rewritten: everything can be read, writing only into one's own
home; secrets, `git push`/`commit`/`reset`/`checkout`/`clean`/`apply`, `docker`, `sudo`, package
installation — a block with a reason; every attempt lands in `hooks/denied.jsonl`. `up` now not only sets
the lock but also removes the previous one: allowed tools are enabled again, and the hook line is
updated when the rights change (otherwise the lock would outlive the decision that changed it).

**What was broken along the way.** `up` hung for 300 s: the image keeps the gateway under s6, so a
one-shot `compose run` finished the command while the container stayed alive. Now `run` goes with the
CLI's own `--entrypoint` and the supervisor is not raised; launching the service is still through the
image's entrypoint.

**The live check (1.16 ¢, two role calls).** Reading `docstore.py` and the git history — passed;
writing into one's own home — passed; writing into the project — refused; `git push` — refused;
`/opt/data/.env` — refused. There are no false permissions.

**Honest boundaries.** The project, the documentation, the decision registry and the records are mounted
read-only — there the lock is held by the filesystem. The shared `/opt/data` (the homes of other roles)
is protected by a hook, not by a mount: another shell wrapper would silently remove the ban. Two
refusals are deliberately crude and safe: `git push --dry-run` is cut together with push, and a refusal
on `.env` kills the whole compound command, which is why it has to be split.

**The review trigger.** If the hook proves insufficient (or the role starts splitting commands to bypass
refusals), the architect's home is moved to a separate volume with rights only to itself — this is a
separate decision, not a quiet edit of the hook.

## ADR-089. The frame of the conversation with the architect: a snapshot, a living document, acceptance

**Accepted 2026-11-30.** The owner: the architect is not a one-off model call about the project but a
permanent channel to which he returns to discuss turns and ask advice. Therefore a frame of conversation
is needed, from which the architecture comes out accepted and recorded.

**What became code.**
1. **A snapshot of facts** — `pantheon arch <box> --facts`: units, who imports whom, cycles, scope and
   the boundary verdict by the model, if there is one. It is written into the architect's home
   (`ARCHITECTURE-FACTS.md`), does not touch the project, costs 0 ¢. The facts are given by code, not by
   the role's impression.
2. **A living document** — `ARCHITECTURE.md` in the architect's home: what we are building, the floors,
   decisions, open questions, what is checked by code, what is postponed. Seeded with a template once;
   `up` does not overwrite it, because it is the role's text, not a form of the box.
3. **The check** remains `pantheon arch` — by the accepted model, not by the conversation.

**What remained text.** The order of the conversation (five questions: where we are, what hurts, what we
want, what we will pay, what we fix), the rule "an option — with a price", and acceptance: memorandum →
the owner's "accepted" → transfer to the project (`.pantheon/architecture.md` and `architecture.toml`) →
a decision record with the memorandum's hash → `arch`. The whole frame is `docs/architecture-dialogue.md`.

**Why so.** A project model invented in one go ages silently; a conversation without artifacts leaves
only an opinion. The snapshot makes the conversation about facts, the living document stores the
conversation, and the model and acceptance separate "we decided" from "code checks".

**What the frame does not do.** It does not replace verification: the model checks only imports and
boundaries, while behavior, the database schema and the quality of decisions remain with tests and ADRs.
And it does not make the conversation free: the role's answer is a paid call, the snapshot and the
check — 0 ¢.

**Open.** There is no "accept the memorandum" command yet: the transfer is made by the orchestrator on
the owner's word. If conversations become more than three a month or the transfer starts diverging from
the memo, this will become a command — a separate decision.

**The review trigger.** The memorandum and the model in the project diverged twice; or the architect
says "check", and there is nothing to check because the rules live only in the text.

## ADR-090. The repository speaks English

**Accepted 2026-11-30.** The owner's decision: everything that lands in the repository is written
in English — documentation, ADRs, the decision table, role briefs and templates, connector READMEs.
A public MIT project that mixes two languages reads as a private notebook; the portfolio purpose
needs one public language.

**What is translated.** `docs/` (twelve chapters and the ADR file), `harness/profiles/*.md` (the
role briefs and the architecture template), `connectors/*/README.md`. Code, commit messages and
docstrings are already English.

**What is not translated.** `memory/` — the shift handoff and the bank reports — is working notes
and never enters the repository. `docs/concept.md` is the owner's verbatim baseline text and stays
word for word in Russian; it is the source of the project, not our prose.

**One exception, named by the owner.** `README.ru.md` at the root and `trajan/README.ru.md` stay as
Russian translations of their English originals, cross-linked both ways: the repository is public and
these two are its shop window for Russian readers. They are maintained, not abandoned — a change to
the English README that a Russian reader would need is carried over in the same change. Everything
else in the repository follows the rule without exceptions, so a new `*.ru.md` needs a decision here
first.

**What is not touched now.** Russian runtime messages inside the code (227 lines) and Russian test
data (140 lines) stay as they are: they are what the owner and the roles read while the box works,
and changing them is a separate decision with its own evidence.

**Mechanical rules.** ADR and D numbers do not change; anchors, links and code blocks stay as they
are; after each batch `make check` stays green; a term keeps one translation everywhere (box,
gates, frame, rails, level, reader, record, spec package, shift).

**Trigger for review.** If a new repository file arrives in Russian, or if the English text starts
disagreeing with the Russian handoff on a decision, the rule is checked in review rather than
rewritten here.

## ADR-091. The architect knows the whole system, and reads it once

**Accepted 2026-11-30.** The owner's decision on what the architect's world contains: he must speak
about Pantheon itself — the box, the roles, the gates, the acceptance, Trajan — and not only about the
product inside the box. So the system is mounted into his container read-only: `/work/docs` (the
chapters and these records), `/work/harness` (the code: `caesar.py`, `augustus.py`, `container.py`,
`aurelius.py`) and `/work/trajan` (the verdict's own checks and policy). The decision files and the
homes of other roles remain untouched by him.

**Why the code and not a summary.** A summary of Trajan would be a claim about code nobody read. The
owner's words: "give him access so he reads it once at the start, and that's all — he does not need to
dig there".

**The reading discipline.** Read once, at the first question that needs the code, and write what
matters into `ARCHITECTURE.md`; answer from that record afterwards. The session's context is re-sent on
every message, so a second pass costs money for a fact already written down (ADR-089, the frame).

**What stays out.** The `pantheon` CLI is not in his container: he does not run tasks, apply patches or
call roles, and a check he asks for is run by the orchestrator and brought back as an answer. Secrets
stay closed (ADR-088).

**Trigger for review.** If the architect starts answering about the system from memory instead of the
mounted code, or if the mount becomes a way around the lock (a path he writes to), the discipline is
checked and the mount is narrowed.

## ADR-092. The counter asks two questions: money and tokens

**Accepted 2026-11-30.** The owner's decision: a spend counter must answer both questions, because
they stop being the same question. A route paid per call has money and tokens; a route paid by
subscription has tokens only, and a counter that insists on dollars would then lie or stay silent.

**What it reads.** `pantheon spend` merges two meters. The **box's own ledger** — every call inside a
box goes through Hermes, which writes `session_model_usage` into the profile's `state.db` with tokens,
the provider's cost estimate and the source of the prices. The **harness that runs these words** — the
owner's session and its subagents are not inside a box, so their usage is read from the session log,
and a model named `hermes-*` is skipped there because it is the same call the box already recorded.

**The price table is the box's own.** Three numbers were fitted to 250 recorded rows — median error
1e-17 dollars: 0.15 dollars per million fresh input, 0.60 per million output, 0.003 per million
cache-read tokens. A counter with its own private price list would disagree with the records it is
meant to explain.

**What it refuses to do.** A route with no price says "no price yet" and shows tokens: the ledger not
having priced a call is not the same fact as the call being free. A subscription is named as a
subscription (`--subscription`, or `PANTHEON_SPEND_SUBSCRIPTION=1`), not as zero money.

**The ceiling.** `--ceiling CENTS` prints how far past the line the window is and exits 2 — so a run
can stop instead of asking permission after the bill.

**What it is not.** It is not a budget gate in the dispatch path: it reports, it does not refuse a
task. Making it a gate is a separate decision with its own numbers.

## ADR-093. The knowledge index: named things in two homes, and nothing promoted by a sentence

**Accepted 2026-12-01.** The box keeps a great deal of evidence — a verification report per run, an
archive of closed changes with its reason and commit, a digest of records — and none of it is named.
A record says `crm.py` was touched; nothing says what `crm.py` is, which promise it serves, or what
else moves when it moves. So "what does this change reach" is answered by a model reading text, not
by the box reading relations.

**The prior that shaped the answer.** In the context-block pilot a model was given a list of pointers
to past records on the same paths, and its answer came back byte for byte the same as without them.
A graph that hands over an inventory of nodes is therefore a decoration. What a model is given here
is one line of consequence — how often an entity moved, when last, why, what checks it, what is
missing — and the full selection stays in the JSON for a person.

**Two homes, because the project already has two levels.** The project **declares** what it is in
`.pantheon/knowledge.toml`: entities, relations, paths. It is reviewed like code and enters the
frame's approval, so "the model of this project was accepted" is the same ceremony the owner already
knows. The box keeps **why that is believable** — sources, addresses, digests, commits — under
`tabularium/knowledge/`, rebuilt from scratch and safe to delete. One file would either put machine
churn into git or make the project lose its relations when the box moves.

**Three kinds of statement, never one field.** A **fact** is re-readable at a commit: an import, a
declared layer, a closed change. An **intent** is declared and accepted, and binds only while it is
approved. A **claim** is prose with an address, and binds nothing — which is the whole point, because
the way to a fact is a check with a commit behind it, not a sentence that sounds confident. Status is
computed, never stored: `stale` is a source whose bytes no longer hash the same, and a missing
relation is not a status but an object — a gap — so that what is absent can be listed and counted
instead of passing for a pass. The declared model reuses the vocabulary the project already has
(`approved` / `proposed` / `superseded`, ADR-004) rather than inventing six new words.

**What it reads, and what it does not.** Today: the project's own modules and their imports
(`ast`), the declared architecture model, `.trajan/context.toml` with its requirement → check links,
and the archive of closed changes. It does **not** read verification reports, prose chapters, ADRs,
role notes or coverage yet; each is a later source, and a source that is not read is reported as a
warning, never as a silently empty graph. Two builds over one tree produce one digest, so a change
of the graph means a change of the project.

**Cost.** Building DocFlow from the code and the archive: 1.5 s, no model call, 91 entities and 329
claims. Nothing here needs a server, an embedding or a reasoner; the shape chosen is the smallest
that can answer "what else moves", and the report of what it cannot answer is a gap.

**What it is not.** It is not a gate: nothing refuses a task because of a relation yet. It does not
replace the agent's memory — prose stays prose, and it is exactly a claim. And it is not a graph
database: if a project ever outgrows one file, that is a separate decision with its own numbers.

## ADR-094. The knowledge line goes into the pack, and the pack keeps one consequence

**Accepted 2026-12-01.** The index is worth nothing until an agent reads it while working, so the
context pack gained one line: the entity a task's paths belong to, how often it moved, the promise
it serves, and the gap over it. It is assembled by code, from sources code can re-read, and the
pack's JSON records both the line and the digest of the build it came from, so a run can say
exactly what the model was told.

**It shares the block instead of growing it.** The block stays at 600 characters — the number that
was measured as one consequence line. The knowledge line takes at most 220 of them, and when it
speaks the history line stops quoting the goal, because the goal is already in the knowledge line:
two lines saying the same thing in different words would spend a third of the block on repetition.
The instruction that undoing a recorded decision is the owner's call survives both branches — it is
the one sentence in the block that is not a fact but a rule.

**Silence is a statement.** No built index means no line: the block then says nothing about
knowledge rather than looking like a project with nothing to say. An index that knows these paths
only as names says nothing either, unless it can name a promise or a gap. `brief` remains the full
answer for a person and for the architect; the pack gets the one line a model can use.

## ADR-095. A box may ask a role through one door, and the door is not the daemon

**Accepted 2026-12-02.** A box is built to work under the desk: it mounts the project read-only,
writes its own home, and the host starts its roles. An agent living in a box asked to start roles
itself, which needs two things it must not have — the Docker daemon, and write access to the fort.

**What is refused, and why.** The socket is root on the host, and the host is where the evidence
lives: `tabularium` (verdicts), `archivum` (what was accepted), the digest of the accepted frame.
A box that can reach the socket can write its own verdicts, and a verdict written by the judged is
not a verdict. A fort mounted read-write is the same hole with better manners. Neither is opened.

**What is opened instead.** One ssh key whose `command=` is `bin/pantheon-remote`, with no pty, no
port forwarding, no agent forwarding. What the box gets is not a shell, but it is no longer a list
of phrases either: it names any `pantheon` command and the door runs it with the box's own flags.
The orchestrator decides the route — dispatch or a gated run, a reader or not, one level or
another; the door holds the frame around that decision.

**The frame, and why it is the same boundary.** Four edges, and none of them is a route. Files are
named as the box sees them (`/opt/data/…`, `/work/project/…`) and must land inside the box's two
trees; `ui`, `connector`, `--watch` and `new` never return and are not run; the owner's marks are
still his act; the day has a ceiling. The contour was never in the door to begin with — `run`,
`verify`, `dispatch`, `step` and `advance` judge on the host, the write gate is added by code when
a task declares a change, and the commit is written on the host. What the door was doing instead
was choosing the route for the box, refusing `--review`, `--routes` and `--level`; that is the
orchestrator's decision, and refusing it made the door a bottleneck instead of a boundary.

**The work step travels too.** A box that may ask a role but not read its own desk had to be
driven by hand for every contract, so the door also carries `desk` (read what waits) and `run`
(gate a patch by its contract). The boundary does not move: `run` still judges on the host, the
patch and the contract are files inside the box, and the day's ceiling counts the archive as well
as the role reports. A box may propose and be judged; it may not grade itself.

**One act of the owner's travels through it.** Accepting a spec package, accepting the frame, or
marking a closed change is his act, and the door carries it because at his word it *is* his act:
`accept`, `approve`, `spec --accept` and `rails --approve` are stamped with "at the owner's word,
through the box door", so the record says how the acceptance arrived and no one has to pretend a
terminal was used. Nothing else about acceptance moves: the package is still the one a task can be
cut from, and the by-line still names the owner.

**The money has a ceiling of its own.** A role step is a model call, so the door refuses above
`PANTHEON_REMOTE_DAILY_CENTS` (50 by default), counted from the role reports the box already keeps.
The ceiling is the door's, not the model's: raising it is the owner's decision, and a refusal says
so. Roles are still billed and recorded by the host, so the record of who spent what does not move.

**What it is not.** It is not a second orchestrator inside the box: the box asks for a step and
reads its answer, and the answer is written by the host into the box's home. It does not widen what
a role may do — the brief, the report format and the fence are the same ones the host uses.

---

## ADR-096. The box's persistent agents are adapters: Claude on a subscription, as its own OS user

**Accepted 2026-12-06** at the owner's word ("давай", after reading it). The owner's aim: Pantheon is a box that
works with whichever model the person has — Claude, Codex, DeepSeek — on a subscription or on an
API key, and a person installs it, picks a model and connects it as simply as possible. Hermes is a
means, not the aim: if it needs props, it can be replaced by scripts and hooks made universal.

**What the code already says.** The executor protocol (a task on stdin, a patch and a bill on
stdout) never named a model; `claude -p` on a subscription is one of the executors it lists. What
is bound to Hermes is a narrower layer: the *conversational* agents — the orchestrator and the
architect, who live as persistent sessions — and the roles. In code that is `container.py`
(the image, the profiles, the key, the config, the architect's lock), `roles.py`, the page chat
and agent, the doctrine mirror, the spend meter and the DSH bridge.

**What the live box showed (DocFlow, 2026-12-06).** The two agents are the default profile
(orchestrator, one session of 3 462 messages over four days) and the `aurelius` profile
(architect, 120 messages). Their memory files are tiny (349 and 488 bytes); their life is the
transcript, which Hermes already compresses at 150 000 tokens, so what they carry is already a
summary plus a tail. `claude` 2.1.337 is installed on the host and logged in; no Anthropic API key
exists anywhere in the environment, the compose files or the containers.

**Decision.**

1. **An agent adapter is the interface.** One call: *ask* a named role a message, optionally in a
   named session; the answer is a stream and a bill. `hermes` is the first adapter and stays;
   `claude` is the second; `codex` and a direct-API adapter follow only when the first two pass the
   same checks. A box declares its adapter per role in `persona/agents.toml`.
2. **Two kinds of role.** *Persistent* roles (orchestrator, architect) keep a session id and
   continue it. *Brief* roles (Explorator, Artifex, Censor) stay as ADR-073 made them: an empty
   start, a brief, notes, a report. This ADR does not touch the second kind.
3. **The Claude adapter runs the unmodified `claude` binary with the owner's subscription login.**
   It never sets or passes `ANTHROPIC_API_KEY` and refuses to start if one is in its environment
   (a key outranks the subscription and would bill the API without a word); it never uses
   `--bare`, which skips the login. The auth mode is declared (`subscription` or `api`), and the
   spend meter marks a subscription route as unpriced, with tokens, as it already does.
4. **The agents run as their own OS user,** not as the owner's. That user cannot read the
   owner's `.ssh`, `.env` files, other boxes or `~/.claude`; it has its own login of the same
   account, its own home per box and role, and the project mounted read-only by permissions. It
   reaches the host only through the door of ADR-095. The architect's lock (ADR-067) is ported as
   a Claude `PreToolUse` hook, with the same journal of refusals; the lock is the second line, the
   user boundary is the first.
5. **The role's instructions come from one source,** `persona/`: the soul, the doctrine and the
   handoff are rendered into the file each agent reads (`SOUL.md`, `CLAUDE.md`, later `AGENTS.md`).
6. **The window gets a second bridge,** next to the Hermes one, on its own port, answering to its
   own model names. Nothing is switched off: the DeepSeek agents keep working until the Claude
   ones pass acceptance, and going back costs a setting.
7. **Continuity is a file, not a transcript.** A persistent agent leaves a `handoff.md` (ADR-074)
   and the box's records are its memory. A Hermes session cannot be continued by Claude; the move
   is a handoff plus the records, and it is said so.

**The price, named.**

- The two agents spend the subscription's usage limits, shared with the owner's own interactive
  work. What happens at the limit for `claude -p` is not stated in the pages read; it is measured
  before any cutover, not assumed.
- Anthropic asks for "ordinary, individual usage" of a subscription and gives no number. Own
  server, own scripts, the unmodified binary, no one else's requests routed through it: the pages
  read do not forbid it. The terms have changed several times in 2026, so the auth mode is declared
  and visible, and the day this stops holding the adapter is one setting away from an API key.
- The agents lose the verbatim transcript. The cost is the quality of the handoff.
- A second OS user, its permissions and its login are one more thing to keep right.
- Each adapter needs its own bridge and its own conformance run. Two adapters before any third.

**Acceptance before the cutover** (a record, not a feeling):

1. A probe call under the agent user shows a subscription route and its token count.
2. The Claude orchestrator and architect answer questions whose answers are only in the handoff
   and the records (the open findings, the memory ceiling of the embedding model).
3. One real task goes contract → Caesar → Trajan through the Claude orchestrator with a verdict
   the code computed.
4. A leak check: from the agent user, the owner's secrets and other boxes are unreadable and the
   project is unwritable; the architect's refused attempts land in the journal.

**Open, not decided here.** Codex: its subscription terms, headless mode and usage report are not
yet read. Whether the agents should also run in a container. How the door names paths for an agent
that is not in a box.

**Outcome (2026-12-07).** The containers were the wrong place for the agents: ADR-097 moved the
fence to the project's side and ADR-098 made the box a service that agents connect to. Both Claude
agents of the DocFlow box now run on the host as their own OS users (`pantheon-agent`,
`pantheon-aurelius`), each in the same pinned chat as before, under its own systemd unit in
`deploy/host/`; the agent containers were removed. The subscription route and the per-role users
of this ADR stand; the container half of it does not.

## ADR-097. The fence is on the project's side: agents are free on the host, and only the door writes

**Accepted 2026-12-07** at the owner's word ("да"). It settles what ADR-096 left open — whether the
agents also run in a container — and reverses the direction of ADR-095's walls.

**The owner's point.** The fences were put on the wrong side. An agent in a near-empty container
cannot use a browser, Docker or the internet unless each tool is pushed through the door as a
command written into Pantheon's code; every new tool is a change to the harness. What the box
exists to guarantee is narrower: *the project changes only by the box's algorithm* (contract,
gates, checks, commit). Everything else an agent does — read the server, run tools, use the
internet — is ordinary work and should be as free as for any agent.

**Decision.**

1. **The agents run on the host, not in containers,** each role as its own OS user (the
   orchestrator, the architect, the executors), all in the group `pantheon-agents`. One user per
   role keeps their desks and homes apart by ownership, not by mounts.
2. **Free by default.** A shell, the internet, every tool installed on the server, and read access
   to the projects they serve.
3. **The fence is the write side of the project.** The project tree belongs to the owner's user;
   an agent user cannot write it. The only way a change reaches the project is the door
   (ADR-095), and behind the door is the algorithm. Write access to a box's records (facts,
   archive, tabularium) is closed the same way.
4. **What stays closed, by the kernel, not by a promise:**
   - the owner's secrets: `.env` files, tokens, keys, credentials — mode 600, the owner's;
   - the owner's home as a whole: a project is opened to the group by ACL, read-only, tree by
     tree; the rest of the home stays closed;
   - Docker and sudo: membership in `docker` is root by another name, so container work stays
     behind the door;
   - the cloud's metadata service: from it a process can read the instance's data and, with
     instance principals, cloud credentials. `pantheon-agent-fence.service` rejects it for the
     group `pantheon-agents` and for containers (`DOCKER-USER`).
5. **The architect's lock (ADR-067) stays** as the second line until the leak check below passes
   in the new layout; then it is narrowed to what the OS does not already hold.

**Audit before the decision (2026-12-07).** As the agent user: every real secret on the server is
600 or under a closed directory; the agent user is in neither `docker` nor `sudo`; PostgreSQL
admits local users by peer or password only. Two findings, both closed the same day: the cloud
metadata service answered any local process (now fenced as above), and GlitchTip's compose file
held its database password in a file readable by anyone who could enter the owner's home (now
600). The owner's home is closed (750), which is why the project must be opened by ACL and not by
opening the home.

**The price, named.**

- An agent with the internet can send out anything it can read. The projects it reads are public
  on GitHub, and the secrets are closed by the kernel; what remains is the box's own records.
- Local services on the loopback (the demo, the assistant, the model server) are reachable by an
  agent like by any local user. Those that need it carry their own tokens.
- Each new role is a new OS user, its ACLs and its login: more to keep right than one container.
- The containers' isolation of processes and memory is lost; a runaway agent shares the host.
  Limits move to systemd (`MemoryMax`, `TasksMax`) on the agent's unit.

**Acceptance for each role moved,** as a record: from the role's user, the project and the box's
records are unwritable, the owner's secrets and other homes are unreadable, the metadata service
is refused, the internet and the installed tools answer, and one task goes through the door with a
verdict the code computed.

## ADR-098. The box is a service with a socket: any agent connects to it through MCP

**Accepted 2026-12-07** at the owner's word ("давай"). The owner's aim: the box stays as it is, on
its own, and an agent does not live inside it; the agent works on the box from its own chat, and it
can be any agent from any provider.

**Decision.**

1. **The box is the service, the agent is a guest.** The box keeps its records, its memory, its
   door and its algorithm. An agent connects from wherever it runs: Claude Code on the host or in
   a cloud session, Codex, Gemini CLI, anything that speaks MCP.
2. **The socket is MCP over the door's ssh channel.** `ssh -i <key> <host> mcp` makes
   `pantheon-remote` serve MCP on stdio (`harness/mcp.py`, standard library only). No new port and
   no new power: every command goes through the same `parse`, the same money ceiling and the same
   reads-only rule as a plain door call (ADR-095, ADR-097).
3. **The key is the role.** The key's `authorized_keys` line sets the frame: plain for the
   orchestrator, `--reads-only` for the architect, `--role <name>` for any other. The guest does not
   choose its power.
4. **The rules come from the box.** The `initialize` answer tells the guest where it is; the
   `read_rules` tool returns the role's soul (`persona/CLAUDE-<ROLE>.md`), the box's rules
   (doctrine) and the last handoff in the role. Nothing role-specific is baked into an agent's image.
5. **The desk is in the box.** A guest that is not on the host has no files in the box, so each
   role has a desk inside it (`claude/mcp/<role>/`): tasks and drafts are written there and named to
   the door by their box path. `handoff.md` on that desk is the role's memory across guests: the
   chat belongs to the agent, the memory to the box.
6. **Containers with agents go away** once a guest of two different providers passes the same
   acceptance: one real task through the socket with a verdict the code computed, and the leak
   check of ADR-097 for an agent on the host.

**The price, named.** A change of agent loses the chat; what passes is the handoff and the
records. A command that runs long (a dispatch) holds the tool call open for minutes, and a client
with a short tool timeout gives up before the verdict — the record is still written, and `records`
reads it afterwards. The socket's desk is the owner's files written on the guest's word; it is
bounded to the role's folder and to 200 000 characters a file.

**Outcome (2026-12-07).** The containers went away before a second provider passed, at the
owner's word ("пока других не подключаем, мы заканчиваем с тем, что есть"): point 6 is met for
Claude only, and a guest of another provider is still to pass the same acceptance. What passed:

- Both roles run on the host as guests (`deploy/host/`), each with its MCP server `pantheon`
  configured as its own user; the leak check of ADR-097 holds for both — the project, the box's
  records, the mirror, the owner's secrets, other homes, docker, sudo and the metadata service are
  closed, the internet and the mirror are open; a dispatch from the architect's key is refused at
  the door's far end.
- One real task through the socket, as the orchestrator's user: `read_rules`, `desk_write` of the
  task, `pantheon dispatch click --task claude/mcp/orchestrator/t-20261207-socket-accept.toml`.
  The executor's patch passed the gate, the verdict was `pass` (exit 0), the change was committed
  in the test project, for 0.46 cents (`castra/click/acta/2026-12-07-t-20261207-socket-accept.md`).
  The test box `click` was used so that the live project was not touched.
- The run found a gap, closed in the same change: dispatch's `--task` and `--routes` were read
  relative to the harness, so a guest could not name a task on its desk. They are now resolved in
  the box like every other file the door opens.

## ADR-099. Which checks a task runs is the orchestrator's call, said out loud

**Accepted 2026-12-07** at the owner's word ("2", choosing full freedom over a map the owner
approves or a skip only at the owner's word). The owner's aim: Pantheon is one environment any
project stands in, and which of a project's checks a change needs is decided inside the box — by
the owner or the orchestrator — not tuned per project in this repository.

**The problem.** A project declares its checks once (`.trajan/policy.toml`), and every task ran
all of them unless a check's `when_paths` narrowed it. For DocFlow that meant the assistant's
suite on a change to one page template: minutes of waiting on each round of design work, and the
only remedy was editing the project's own policy for a decision that belongs to one task.

**Decision.**

1. A task may carry `skip_checks` (check ids of the project's policy) and must then carry
   `skip_why`: what the change cannot reach. Both freeze with the task.
2. The box refuses, before anything is paid for, a skip of a check the policy does not declare
   and a skip of every check it declares: a verdict with nothing run is not a verdict.
3. The verdict and the checks between steps run a copy of the policy without the skipped checks,
   written beside the run (`policy-task.toml`, or `policy-repro.toml` with the task's own
   reproduction); the project's file is never changed.
4. Every skip is named in "what we did not check" with the orchestrator's reason, so a green
   verdict reads exactly as wide as what ran.
5. The rule for the orchestrator: skip what the change cannot touch, never what might fail.

**The price, named.** The honesty of a skip rests on the record, not on a mechanism: an
orchestrator that wants green can leave out the check that would hold it, and only the line in
the verdict shows it. The owner chose this over a map of checks to paths he approves, for speed.
If a skip is found to have hidden a failure, the fallback is that map (`when_paths` declared once
per project and approved), not a ban on skipping.


## ADR-100. A draft runs before the gate, as a user that owns nothing

**Accepted 2026-12-07** at the owner's word ("давай"). The owner's aim: design work is a loop —
change, look, change again — and waiting for the project's checks on every turn of it is the
wrong price; yet the project still changes only through the gate, once, when the draft is taken.

**What was found on the way (a fact, not a guess).** Trajan runs a project's checks as the
owner's user, limited only by memory and file size. A patch that passes Caesar's paths can carry
any code, and the tests run it: an agent that cannot write the project can still run code with
the owner's rights, secrets included. ADR-097's "only the door writes" does not close this — the
door also executes. A preview would widen it: it starts the project with the draft's code.

**Decision.**

1. **The runner user** `pantheon-run`: a system user with no login, no sudo, no docker, in the
   group `pantheon-agents` so the metadata fence holds for it. Its tools (the project's Python
   environment, a headless browser) are copies in the root-owned `/srv/pantheon/tools`; its home
   `/srv/pantheon/run` is the only place it writes. Set up by `deploy/host/runner-setup.sh`.
2. **`pantheon preview <box> [--patch <draft>]`**: the project's committed tree (`git archive
   HEAD`, so no untracked file and no secret) is unpacked as the runner, the draft applied on top,
   and the project started as a transient systemd unit under the runner with memory and task
   limits; then the declared pages are photographed as the runner, desktop and phone, into the
   box's `previews/shots/`. `--stop` stops it. A draft that does not apply starts nothing.
3. **The box declares how its project starts** in `persona/preview.toml` (argv, host, port, url,
   env, pages, memory); the harness knows nothing about any project. DocFlow's declaration starts
   it without its database and without background jobs, on the tailnet address only.
4. **Taking the draft** is an ordinary `dispatch` whose task carries the same patch: one pass
   through Caesar and Trajan, with the checks the orchestrator chose (ADR-099).
5. **Every place that runs a change's code runs it as the runner** when the box declares
   `persona/runner.toml` (the user, directories put first on `PATH`, links made inside the copy
   to the runner's tool copies, environment variables): Trajan's checks (the policy is rewritten
   beside the run so each check is `sudo -u pantheon-run env -i -C <copy> ...`), the visible
   check, the reproduction, the rehearsal and the preflight. The copy is the files git shows in
   the tree under test — the change included, ignored files and anything named like a secret
   never. The runner in force is set once where a command finds its box. A box that declares no
   runner runs as before, and every verdict says so in "what we did not check".
6. **The runner's own database.** DocFlow's suites that need PostgreSQL ran against the demo's
   database `docflow_dev` as the owner — every task's tests wrote into what the demo shows. The
   runner has its own role (`pantheon-run`: not a superuser, no `BYPASSRLS`) and its own database
   `pantheon_run_docflow`, migrated with the project's own tool; `CONNECT` on `docflow_dev` is
   revoked from `PUBLIC` and kept for `ubuntu` alone.

**Measured on DocFlow (2026-12-07).** `pantheon verify docflow` as the runner: both suites
passed, 350 and 392 tests, none skipped, coverage 76.92 % and 96.41 % — the same as under the
owner — in 2 min 43 s; the database suites wrote into the runner's database.

**The price, named.** The runner's tools are copies: when the project's dependencies change, the
copy is refreshed by the setup script, or the preview runs the old ones. The browser is a copy of
a cache, not an installed package. The preview has no database, so a page that needs one shows
its empty or unavailable state.

## ADR-101. Fewer fences: the agents read the box, the orchestrator decides small things, the box releases

**Context.** An audit of every fence on 2026-12-08 against the docflow box's journal (143 tasks,
27.11–06.12) and the agents' own notes. Protection — secrets, the host, the live site, the
runner — never stood in the way of honest work. What did: 10 of 13 admission refusals were "a
feature without an accepted spec package" (eight in a row on 29.11); the agents wrote contracts
without seeing the task format or the harness, because both were closed to them though neither
holds a secret; and the project had two roads into `main` — the box's commits on its branch and
other sessions' pull requests — so a change could reach GitHub past the gate and could not reach
the site at all, because no agent can release.

**Decision.**

1. **The agents read the harness and the box's records** through copies refreshed every minute
   (`deploy/host/mirror.sh`): `/srv/pantheon/mirror/pantheon` (the harness, tracked files only)
   and `/srv/pantheon/mirror/castra/<box>` (tasks, verdicts, acts, journal, persona; never
   `cella`, `ui`, `claude` or `compose.yaml`). The records copy is readable by the group
   `pantheon-readers` — the two agents, not `pantheon-run`: a change's code runs as the runner
   and must not read the hidden check of its own task.
2. **Whether a feature needs a spec package is the orchestrator's call**, as the checks are
   (ADR-099): a feature runs without one when the task says why (`spec_why`), and the verdict
   names it in "what we did not check". `spec` and `spec_why` together are refused.
3. **A run inside the task's budget and the box's daily ceiling is the orchestrator's to start**;
   money above either stays the owner's word. The rule lives in his instructions; the ceiling
   already lives in the door.
4. **`pantheon release <box>`** runs the project's own release (`persona/release.toml`: `argv`,
   `check`, `rule`, `timeout`) as the owner, through the door. It refuses a tree holding changes
   no verdict passed, and any commit since the last release that the box did not make — the box
   commits only after a green verdict, so "made by the box" is "passed". `rule = "owner"` (the
   default) needs the owner's word as `--note`, and the door never supplies one; `rule =
   "verdict"` lets the orchestrator release what the box passed. `--check` runs the release's
   own check and restarts nothing. The journal gets `release.made` or `release.failed`.

5. **A big file reaches the desk without the chat** (added the same day, after the landing's
   95 KB patch had to be fetched by the owner's own session). Each guest has a drop folder on
   the host, `/srv/pantheon/drop/<box>/<role>/`, owned by the agent and readable by the door
   (group `ubuntu`, setgid), not by the other agent or the runner; `desk_take` copies a file from
   it to the desk byte for byte and returns its sha256.

**Kept, with the reason.** Secrets closed; the agents as their own users without `sudo`; the
metadata-service block; the runner; the patch-only path through Caesar; the honesty gate (it
caught a deleted test and a secret in a test); the milestone rule (one refusal, and it already
has a one-line way out); the attempt limits; the daily ceiling; the owner's acceptance of specs,
frames and plans; the live CRM. "Architecture goes through the architect" stays an instruction:
a lock for it would be one more fence.

**Already gone.** The architect's write hook (it closed his own `/tmp` and memory) left with the
container; on the host he is his own user and the OS is the fence.

**The price, named.** The agents now read the hidden checks of the tasks they write — they
write them, so nothing is lost; the executor never sees the copies. A small feature without a
spec has nobody's agreement on what it should do before it is built: the verdict says so every
time. The release trusts the journal: a `commit.made` event someone wrote by hand would pass.

## ADR-102. Tokens beside cents: the subscription is measured, and a budget may be tokens

**Context.** Every limit and every bill in the box was in cents — the box was built on an API
executor, where cents are the bill. But the orchestrator and the architect are Claude sessions on
the owner's subscription: no money is charged, their tokens are the box's biggest spend, and the
records called them "unmeasured". Worse, a call that reported no price was charged at the cents
ceiling, so a subscription executor would have burnt a task's money budget on calls that cost
no money.

**Decision.**

1. **A meter for the guests.** Claude Code writes each answer's usage into the session
   transcript in the agent's home, readable by the agent alone. `harness/usage.py`, installed as
   a root-owned copy and run as root every minute, writes only the numbers — id, time, model,
   session, input, output, cache read, cache write; never a word — to
   `/srv/pantheon/usage/<box>/<role>.jsonl`, where the agent cannot correct its own meter.
   `pantheon spend` reads these as subscription rows: tokens, no price, worded "subscription, no
   money charged" with fresh tokens and cache reads apart.
2. **A budget in tokens.** A task's budget may declare `max_tokens`, the box's `executor.toml`
   may declare `max_tokens` as the ceiling a task can only lower; tokens in and out over every
   call of the task are counted from its records (cache reads left out), and the lower limit stops
   the next call, as the cents do. Whichever limit is reached first stops it.
3. **`billing = "subscription"`** in `executor.toml`: an unpriced call is no longer charged at
   the cents ceiling — on a subscription a missing price is not an unknown price.
4. **A daily ceiling in tokens at the door**, `PANTHEON_REMOTE_DAILY_TOKENS`, beside the one in
   cents: unset, there is none.
5. **The record says tokens.** The cost total names tokens in and out beside the cents, and an
   executor that reported tokens and no money is named as such, not as "no cost".

**The price, named.** The guests' tokens are counted per window, not per task: an orchestrator's
session spans tasks, and splitting it by task would be a guess. Cache reads are shown but not
budgeted. The meter trusts the transcript format of Claude Code; a format change shows as an
empty meter, not a wrong one.

## ADR-103. Executor routes: the box declares them, the orchestrator picks one per task

**Context.** A box had one executor command and one model, chosen by the kind of task at most.
The docflow box ran every change on the DeepSeek API through the old container, while the owner
pays for a Claude subscription that already runs the orchestrator and the architect. The
orchestrator could not say "this one needs the heavier model" or "this one is cheap enough for
the API", and nobody could run an executor on the subscription at all.

**Decision.**

1. `persona/executor.toml` declares `[routes.<name>]`: a command, a model, a payment (`api` or
   `subscription`), an optional rate and a one-line note. `route = "<name>"` names the default.
2. A task names its route with `route = "<name>"`; without one it takes the default. A name the
   box does not declare is a refusal that lists the declared ones, never a silent default. The
   record says which route ran and why ("named by the task" or "the box's default").
3. A route replaces the profile's command, model and payment for that task, so the budget of a
   subscription route is tokens (ADR-102) and an API route is still bounded by cents.
4. `pantheon-executor-claude` runs `claude -p` on the subscription, as the agent user that holds
   the login, through its one sudo rule. It works in a throwaway clone under
   `/srv/pantheon/exec/<box>` (setgid to the agent's group, swept by tmpfiles), with five tools:
   Read, Glob, Grep, Edit, Write. Edits are allowed inside the clone and nowhere else; there is no
   shell, no web, no MCP server. The change is read from the clone with `git diff`, as the
   container executor does, and goes through Caesar like any other. A call whose key source is
   not the login is refused, because a key may have paid for it.
5. The orchestrator chooses (rule 9 of his profile) and asks the owner when the choice is a
   matter of principle: money, or the heaviest model on a big task.

**The price, named.** The executor runs as the orchestrator's OS user, because that user holds
the subscription login; a separate user would need its own login. The tool list and the path
rule are what keep it inside its copy, and that was checked against a real call (an edit
outside the copy was denied). The prompt is English, unlike the container's.

## ADR-104. Keys reach the env files through a one-time link, never through a chat

**Context.** The owner works with the orchestrator in a chat, and everything said there is read
by the model and kept in its transcript. A key pasted into the chat is a key shown to the model
and stored by the provider. The owner does not want to edit env files by hand either.

**Decision.**

1. A box declares the env files it may fill in `persona/secrets.toml` (`url` of the page and
   `[targets]`, name → absolute path). The agents can read this file and cannot write it.
2. The orchestrator calls `secret_ask(box, target, name, purpose)` on its socket. The box writes
   a one-time request into the owner's user's state and returns a link; the orchestrator sends
   the link to the owner. The architect's read-only key cannot ask.
3. `pantheon-secrets serve` (service `pantheon-secrets`, as ubuntu, on the tailnet address only)
   shows the request's name and purpose, takes the value in a password field, writes
   `NAME='value'` into the declared file atomically with mode 600, and deletes the request. The
   link works once and for 15 minutes; the path is resolved again from the box's file at write
   time, so a request names a target and never a path.
4. `secret_list(box)` shows each file's names and when a link last set them, read from the text
   left of `=`. No tool returns a value; the journal holds names, targets and times only.
5. The env files stay where the agents cannot read them (the owner's home, mode 600), and the
   project mirror does not copy them.

**The price, named.** A value with a newline, a single quote or a backslash is refused rather
than written: `NAME='value'` must read the same in bash and in systemd. The page is plain HTTP
inside the tailnet, which WireGuard already encrypts; it is not reachable from the internet.
A service that reads a new key still needs a restart (a release) to see it.

## ADR-105. A committed script runs with named keys, as the runner, and no value leaves the box

**Context.** ADR-104 put keys into the box's env files; only the project's own services could
use them. A probe of a paid API (Parsewise) needs a script with its key, the orchestrator never
sees the key, and the owner does not run scripts by hand.

**Decision.** `pantheon run-script <box> --script <path> --env-target <target> --names K[,K]
[--arg A ...] [--note ...]`:

1. runs only a script tracked at the project's HEAD and unchanged in the tree: it came through
   the gates. Its sha256 and the commit are recorded;
2. runs it as the runner (ADR-100), in the runner's copy of the tree, which never holds `.env`;
3. hands over only the named keys of a declared target, through a file only the runner reads,
   sourced and removed before the script starts; a value is never on a command line;
4. masks each value, and its base64 and hex forms, as `[NAME]` in the output it prints and keeps
   (`tabularium/scripts/`); the `script.ran` event holds the names, the exit code and the sha256
   of the raw output, never a value;
5. stops a script at 10 minutes and records every run; there is no daily count (keys are regular
   work, owner's decision of 2026-12-09). Money is the task's and the script's: the box cannot
   see what an API charges, so the cap is written in the task and the script holds it.

6. **Checks get keys too.** `persona/runner.toml` may declare `[keys]`: `target` (a target of
   secrets.toml) and `[keys.checks]`, a check id → the key names it gets. At every prepare the
   runner writes each such check's keys into a file under its own home (mode 600), and the check
   runs as `bash -c` that sources the file, keeps the check's exit code, and pipes its output
   through a mask (`secrets.MASKER`) before trajan reads it. A check without an entry runs as
   before. A name the target does not hold stops the run with the name and where to get it.
7. **Open keys.** `persona/secrets.toml` may declare `[open]` targets beside `[targets]`: files
   in `/srv/pantheon/keys/<box>/` (setgid to the agents' readers group), written mode 640. The
   agents read them directly. This is for cheap keys only (a free test API): a key an agent reads
   is in its transcript. `secret_list` marks each target open or closed.

**The price, named.** The script is written by an agent, so it can send a key where no mask
looks (the network, another encoding). The gates and `--review` reading the script before it
runs are what stand against that; the mask catches the honest mistake, not the attack. Probe
keys with a small cap, not production keys.

## ADR-106. A new task does not build on a draft; a failed commit does not close a task

**Context.** The Parsewise probe went wrong in three steps (2026-12-09). Task `run` failed its
box check and left its draft in the tree, as a failed verdict does. Task `run-2`, a new task on
the same paths, got a copy of that tree, so its change was a diff against the draft; the checks
passed on the whole tree, and the commit, built on HEAD from `run-2`'s own patches, could not
apply them. The record said `closed`. Tasks `run-3` and `run-4` then saw the fix already in the
tree and answered "done" without a change. The orchestrator could not see the tree and could
only guess.

**Decision.**

1. A new task whose executor will write (no `change` of its own) refuses to start when tracked
   files in its paths differ from HEAD. The refusal names the files and the two ways out. A
   continuing steps run and a task that carries its own patch are not affected: a hand edit
   elsewhere still never rides into a commit.
2. `pantheon clean <box>` saves the tracked difference from HEAD into
   `tabularium/drafts/<time>.diff`, restores those files to HEAD, and writes `tree.cleaned`.
   Untracked files are named and left alone. A task may carry the saved draft as its `change`,
   so nothing is lost and it still goes through the gates.
3. A passed verdict whose commit failed makes the task `returned`, not `closed`, with a note
   that the change is in the tree and not in HEAD.

**The price, named.** A task may now be refused for a draft its author forgot; the refusal says
what to run. `dispatch --retry` of the task that left the draft is still the other way: it
reverts that task's own drafts.

## ADR-107. GitHub is the orchestrator's, the project's code goes out through the box

**Context.** The owner asked the orchestrator to put the demo's address into the repository's
About field, and it could not: the guests run as their own users (ADR-097), and no GitHub
access was ever given to them. The owner's other Claude agents use GitHub freely, and he does
not want a fence where none is needed, nor a token per project.

**Decision.**

1. The orchestrator's user gets the owner's existing GitHub token in its own `gh` config (mode
   600, its home only) and git over https through `gh`. It may do anything on GitHub: settings,
   issues, pull requests, releases, other repositories.
2. One corridor stays: the box's project code. It changes only through tasks and the gates, and
   it reaches GitHub only through `pantheon push <box> [--branch B]`, which runs on the host
   with the project's own remote (`github`, else `origin`, whose URL is on github.com). It
   refuses a dirty tree, since only commits go out, and refuses a branch the remote moved past:
   history is never rewritten. Each push is a `git.pushed` event.

**The price, named.** The corridor is a rule, not a wall: with the owner's token the
orchestrator could push to the project around the box. Branch protection on GitHub would make
it a wall, and is the owner's choice to add.
