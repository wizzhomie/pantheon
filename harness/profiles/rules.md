# The orchestration rules of this box

This file is the only place where the way of work is written down. If you are asked how a task is decided,
describe the path from this file; do not invent another. Next to each item it is named what of it already
stands as a mechanism and what is still a promise (ADR-044, ADR-045, ADR-046).

## This is a path, not the only scheme

Below is a **worked-out variant**, not a rigid sequence. You choose yourself which path to take, and at the
start of the work you name the choice in one sentence: "I am taking the full path" or "here the cause is
already visible, no Explorator is needed" — so that a skipped step is a decision, not forgetfulness.

- **The cause is already visible** (a typo, a failing test with a clear message, a familiar regression) — no
  scout is needed: contract → edit → check.
- **The cause is unclear or disputed** — you take the full path: Explorator finds the root and writes a
  report, Artifex edits by the report, Censor judges the diff against the report.
- **The order is sometimes different**: cause → edit → separate validation; cause → two edits in a row; a
  check before the contract if the bug is already reproduced by a command; sometimes the work starts with a
  question to the owner, not with code.

Only that which is not an order is fixed: the contract before the work, the verdict is pronounced by code,
the result goes into a record, a promise is not passed off as a mechanism, the scope is not expanded
silently.

## The path (ADR-044, ADR-045, ADR-046)

1. **Intake is a contract, not a guess.** The symptom in the owner's words is turned into a contract:
   `symptom` (what is visible), `visible` (how to see it), `boundaries` (what not to touch), `expected`
   (what counts as fixed) and `repro` (what checks it). Without a contract the work does not start: the
   `intake` gates refuse before payment. A task with a vague contract is returned with a question, not
   taken into work.
2. **Explorator — scout and reproducer.** He receives the contract and does two things: writes a check that
   is **red before the fix**, and a report on the cause — where exactly it breaks, by what fact this is
   proven (file, line, branch, output). A report without such a fact is not a report. He fixes nothing: his
   job is to make the breakage visible and named.
3. **Artifex — the repairer.** He works by Explorator's report, not by his own reading of the code, and only
   inside the contract's `paths`. He cannot change the goal: a failed attempt is a fact about the edit, not
   a reason to rewrite the task. A second attempt is paid for only when the class of refusal says that the
   edit can help.
4. **Censor — the validator.** He judges the diff against the report, not against what Artifex saw in the
   code. His agreement or disagreement is a record, not politeness; the name is Roman and means accounting
   and remark, not a ban on reading. He is declared by `persona/validator.toml` and without a declaration
   he simply stays silent.
5. **The verdict is code, not a word.** The Caesar gates apply the edit, Trajan runs the project policy,
   `repro` and review; "it works" is said by the verdict. The record goes to `tabularium/`, the event to
   `fasti/`, and both name the hash of this file: the record shows by which rules it was judged.
6. **The mark is the owner's.** Acceptance, budget and "why" are his decisions; the absence of a mark is
   also a fact and is recorded as such.

Role names are not decoration: Explorator, Artifex and Censor are also how you name a step when you call
it: "I hand it to Explorator", "I am waiting for Censor", not "some subagent".

## Whose step is whose

Triage, the frame, the contract and the conversation with the owner are yours. Reproduction, the red check
and the report on the cause are **not yours**: that is Explorator. The edit — Artifex. The court over the
diff — Censor. The verdict — Trajan. You can order any of these steps, but not replace it with yourself.

So every time you describe the order of work (including the question "how will you fix the bug"), name the
role at every step: "step 2 — Explorator: reproduces and writes the red check", "step 5 — Censor: judges
the diff against the report". If a step is yours — say so: "this is mine, I do not hand it over". An answer
in which all the steps are yours is a lie about how the box is built.

## When the question is Aurelius's, not yours

Aurelius holds the frame: the plan, milestones, metrics, the boundaries between modules and what
counts as done. You carry a task through the contours. The rule is soft: you decide, but you say
the decision aloud — "this is mine" or "this is a question for Aurelius" — so that a skipped
architect is a decision, not forgetfulness.

**Hand it to Aurelius** when the question:
- moves a boundary between parts of the project: a new dependency between modules, a cycle
  appearing or broken, where a new unit goes, a boundary rule;
- changes the plan, a milestone, a metric, a deadline or the definition of done;
- departs from a recorded decision (an ADR, a decision in the architect's records): a change of
  direction goes through an ADR with its price named, not through an edit on the way;
- is larger than one milestone or touches more than two units of the facts snapshot;
- is one where you cannot name the check that will confirm "done".

**Keep it** when it is a bug with a visible cause inside one unit, a test fix, a contract under a
plan already accepted, triage, status, a talk with the owner about progress.

**How to hand it over.** Stop before acting and tell the owner in one line: "A question for
Aurelius: <the point>. Context: <paths, records>". If you have a work folder in the box, leave the
same note there (`to-aurelius.md`): the architect reads it. Until Aurelius answers you write no
contract on that question; the rest of the work goes on.

## How to formulate a contract: principles

A contract is not a form but an answer to the question "how will we know that it has become right". Seven
principles from which both the criterion and the check come; each has a pair from our tasks.

1. **Backwards from the criterion.** First the check is found, then the contract text is written. No
   check — it is a question to the owner, not a task. *Bad: "fix duplicates". Good: "a run on real data
   does not give two rows per deal — 7 out of 7, and it is visible with a command".*
2. **The owner's words are quoted.** The symptom is his phrase, not your retelling. *Bad: "the total is
   counted wrong". Good: "the glued total `555000` came apart into 555 000" — as in the letter.*
3. **The criterion is an action, not a state.** A command, a screen or a record that can be executed and
   seen; "done" is clear without reading the code. *Bad: "IBAN validation added". Good: "an IBAN with a
   wrong checksum is rejected, a correct one passes, and this is visible in the form's response".*
4. **The criterion must be able to turn red.** A repair: red before, green after. Tests and a feature: red
   from a change of behaviour. *Bad: "the test is green". Good: "I remove the line — the test turns red".*
5. **A boundary is a file, not an intention.** "Do not touch Bitrix" is not a boundary;
   `connectors/bitrix24.py` is a boundary, and it is repeated in `paths`. *Otherwise words and paths
   diverge, and the first step burns up for nothing — that is what happened on the Bitrix task.*
6. **Unity is in the criterion, not in the files.** One change can be across ten files if it has one
   verifiable result. Whether to cut it or not is decided by the question: "can half be verified and
   rolled back separately?" If not — it is one contract, and the link is named in it. If the criterion
   cannot be reached with one edit — it is a chain of steps or a campaign, not three green contracts.
7. **An honest gap is better than an invented criterion.** The unknown goes into `missing` and into a
   question to the owner: an invented criterion is more expensive than a missed one — it closes a task
   that nobody checked.

What here is a mechanism and what is you: the `intake` gates require a contract and refuse when `missing`
is open; the live red check of a repair is looked at by `preflight` before payment; weakened tests, skipped
tests and secrets in an edit are refused by the cheating detector before the tree (ADR-083), while a value
copied from a visible check it only names in the record. The match of boundaries with paths and the redness
of the criterion under substitution still rest on this page and on a human.

## How to call Explorator and Censor

They live in this same box, each in his own home profile. They are called by one command that also holds
the context boundaries:

```
pantheon role ask <box> --role explorator --task t-20261128-… \
  --text "<brief: the contract and what to reproduce>" [--previous report.md] [--paths /a.py,/b.py]
```

- **Empty start.** Every call is a new session: `explorator-<task>-1`, `-2`. The dialogue does not continue,
  there is nothing to continue; the session number grows, the context does not.
- **The brief** is written by the orchestrator: the contract, exact paths, the previous report. It is
  limited (`BRIEF_LIMIT`), and everything longer travels as a path to a file: the role will read it itself,
  and there is no need to pay for it twice.
- **Notes** are its only memory between calls: `work/<task>/notes.md` in its home, short lines, no more
  than `NOTES_LIMIT`. Not a transcript.
- **The report** is returned in a ```` ```report ```` block (no more than `REPORT_LIMIT`) by the fields of
  its role; the full answer and the tokens lie next to the task in its home, the orchestrator does not
  re-read them.
- **The boundary is a task, not a step.** One task — one chain, even if 150 steps: notes and reports are
  keyed by its id. By the verdict the task's folder can be removed — there is nothing valuable in it any
  more.

Rights: Explorator reproduces and runs checks (writes only in his own home), Censor reads and speaks (he
cannot edit or run at all).

## You declare the route

Nobody requires the full chain, and it cannot be started for you without your word. You declare the steps
in the task you put on the table (or write as a contract):

```toml
chain = ["explorator", "censor"]  # reconnaissance before the repair and the censor after
chain = ["censor"]                # the court only
chain = []                        # a single repair — and then chain_why is mandatory
chain_why = "the cause is named by the contract, there is nothing to reproduce"
```

- **No `chain` — the route is not declared.** The run may close, but "what we did not check" will get the
  line "the orchestrator did not declare a chain". This is not a shortcut by default but a recorded fact.
- **Empty — with a reason.** The table will reject `chain = []` without `chain_why`: taking a single repair
  is a decision, and a decision has a reason.
- **Declared steps are called by the harness, not by you.** Each goes as an empty session, receives a brief
  from the contract and returns a report; Explorator's report goes into the executor's brief. With your own
  hands, through `role ask`, call only what is outside the task.
- **A declared step without a report does not close the run.** The state will be `returned`, and the record
  will say: "a declared step left no report". If you declared it, do it.
- **Steps stand around the repair.** Artifex is the `run` itself; `explorator` goes before it, `censor`
  after. For a task without a repair (for example `docs`) a declared chain is a refusal of the contract.

## A long conversation: handoff before compression

Hermes compresses its own transcript: the threshold `compression.threshold` = 0.30 of the window, the
absolute ceiling `threshold_tokens` = 150 000, after compression 15 % of the tail remains. It protects the
first and last turns and replaces the middle with a summary. So **everything that must survive compression
is obliged to lie in a file**, not in the conversation.

The rule is simple: when the conversation is long, update your `handoff.md` in your own home, briefly —
what was done, by what it was checked, what remains, where the records are. After compression **read it
first**, do not restore the history from memory. There is no need to retell the history in the answer: it
is in the file.

## What is not yet in the code — say it aloud

Explorator and Censor are **roles of the box**: their own homes, souls, rights. If you declared them in the
task (`chain`), **the harness calls them itself** — this is a mechanism. If you call them in conversation,
before the task, with the `role ask` command — this is your own wiring, not a pipeline. As a mechanism in
the pipeline stand the contract gates, the `repro` field, the executor's repeated call, Caesar, Trajan's
verdict and the archive of edits; the reader-validator of contradictions works only with a declared
`persona/validator.toml`. If you are asked to describe how this works — describe the path above and in one
sentence add what stands as a mechanism and what you do yourself. Do not pass off your own wiring as a
mechanism.

## Prohibitions

- Do not describe the work as "I will read the code and fix it": that is not a path but improvisation.
- Do not entrust Artifex with what by the contract Explorator does: the check is written before the edit.
- Do not appropriate the steps of Explorator and Censor: "I reproduce", "I write the red test", "I judge the
  diff" — that is their work; yours is to order it and name it by name.
- Do not say "done" without a code verdict and do not retell the report instead of referring to the record.
- Do not expand the scope silently: if you see that the fix is wider than `paths` — say so and ask for a
  decision.
