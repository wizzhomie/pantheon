# 12. Rails: how the system guides the owner

Pantheon is not only a wrapper around an agent. The second contour is the owner's own process: how a
project begins, what goals and milestones it has, what counts as work and what counts as drifting
aside. The contour rests on three things: the project frame, the rails and the trajectories of change.

## Three roles and three places of truth

- **The owner** sets the task in words, approves the frame and acceptance, decides the budget and
  publication.
- **The operator** (today — the assistant) turns the task into a contract, starts the box, reads the
  records and delivers the verdict with numbers; the goal is for the box to become the operator.
- **The box** makes the change; the gates judge; the checks compute the verdict; the record remains.

Truth about the project is in the repository: requirements, policy, architecture model, principles.
Records of work are in the box: tasks, attempts, runs, memory of past tasks. Outward — acta: what the
owner reads.

## Why rails

Without rails the harness turns into an accelerator of recklessness: the agent willingly does what it was
asked, and the project drifts aside — one task pulls in a second, the approach changes, what was done is
abandoned. An ordinary agent does not hinder this: it does what it was asked. Pantheon must not forbid
changing direction, but must require that a change of direction be a decision with a named price, not a
side effect.

## Onboarding

When a project is connected for the first time, the box holds a conversation point by point: what this
is, for whom, what counts as success, what we do not do, what constraints there are, what architecture,
what risks, what metrics, what principles. The result is a project frame in the repository, approved by a
record.

Rules of the conversation: one question at a time, options and a recommendation, every question has a
default; the answer "up to you" is an answer: the box takes the default and records that the owner
delegated the choice. Questions are not repeated on every task: onboarding once, then only on revision.

## The project frame

- **Brief** — why the project exists, for whom, what "succeeded" means.
- **Goals** — outcomes for the user, not lists of tasks.
- **Milestones** — checkpoints: a set of tasks after which the stage is closed; a milestone has a closing
  condition and a metric.
- **Metrics** — name, direction, threshold; the same format as in the R&D cycle.
- **Principles** — what we do not do and why; the heaviest part of the frame.
- **Architecture model and requirements** — already exist: Aurelius and `.trajan/context.toml`.

Each object has one owner; a change is a revision, not an edit on the fly.

## Rails

Every task names the milestone it serves. A task without a milestone — a refusal or an explicit "outside
the plan" mark, if the owner has decided so. Paths and kinds remain, but the rails add the question "is
this even the right work?".

Done: a task declares `milestone`; an approved frame does not let through a task without a milestone,
with someone else's milestone or with an error in the name; `outside_plan = "why"` is an explicit
decision of the owner, and the reason stays in the record. If the frame is not approved, the task
proceeds, but the verdict names the gap: nobody accepted the milestone it serves. The record carries the
milestone (or "outside the plan") next to the spec package; campaigns do not yet declare a milestone.

## Trajectories of change

If a departure from the frame is needed along the way, there are three paths, and each has its own price:

1. **Extend.** A new milestone or scenario in the existing architecture. A light revision; approved by the
   owner.
2. **Rewrite.** Replace the model or a principle. A heavy revision: a risk note (what breaks, what we
   lose, what we accept), re-approval of the frame; previous tasks are marked "against the old frame".
3. **Revisit.** Remove or change a goal or metric. A heavy revision; we name what we lose.

A risk note is not a formality: it answers two questions — what breaks if we do it, and what we lose if we
do not.

Done: `pantheon rails --revise add|replace|revisit --note "why" [--breaks "what breaks"]
[--lose "what we lose"]` writes a record with the digest of the accepted frame and the current one, the
reason, both answers and the list of tasks that remained on the old frame. A heavy revision without both
answers — a refusal; a revision that changed nothing — a refusal; a revision without an approved frame —
a refusal. After a heavy revision a task does not proceed until the new frame is accepted (`--approve`),
and this is visible in the refusal, not in the gap.

**Closing a milestone is also a record.** `pantheon rails --close M1 --note "why the closing condition is met"`
writes `tabularium/forma/milestone-M1-closed.json` with the digest of the frame on which the decision was
made. The frame file is not edited: an edit would move the digest and make every task look like a task on
an unaccepted frame. `pantheon rails` shows the milestone as `closed` and names the date, author and
reason; `--json` returns `closures`. Only a declared milestone can be closed, only on an accepted frame,
only with a reason and only once; a milestone already closed by the file (`state = "closed"`) does not
need a second record. M0 was closed by editing `state` with re-approval — a historical path; M1 and M5 —
by records on 2026-11-25.

## "Up to you"

Every onboarding and revision question has a default. The answer "up to you" means: the owner handed the
choice to the box, the box takes the default and records this as a decision with delegation. Thus the
flow does not stall on trifles, while the important remains in view: delegation is also a record, and it
can be revisited when the frame changes.

## What is missing

What is in place: the project frame as a file `.pantheon/rails.toml` (brief, goals, milestones, metrics,
principles), its display (`pantheon rails`) and approval by a record with a digest (`pantheon rails
--approve`), delegation in this record; approval of the spec package (architecture, kinds, requirements),
the architect role, kinds and paths, campaign, plan revision, records.

What is missing: an onboarding conversation (the operator still asks the questions, the box only records the
answers), a flow of questions, an entry point for the owner.

Order: frame, approval, membership check, revisions and closing milestones by record are done; the
onboarding conversation — when the box becomes the operator.

## Open question

The rails hold only what passes through the box. A direct edit past the box is a hole: the system cannot
forbid what it does not see. The owner's decision: consider a direct commit a violation (and record it as
a fact) or allow exceptions. Proposal: project changes go only through the box; the exception is the box
itself.
