# 07. MVP Specification

## What the MVP proves

That the box works: the project is connected, a task has gone from text to verdict, the record is saved, and
a new session continues the work without explanations. Not "four agents start", but **one end-to-end
scenario, repeatable twice**.

## Scope

**Included:**

- `pantheon new <path>` — a box for one project: `castrum.toml`, compose, profile, empty fasti and
  tabularium, mounting of the repository.
- `pantheon up` / `down` / `status` — Augustus's container and the state from the registry.
- A task as a file: goal, declared scope (paths + kind), done criterion, budget.
- Execution contract: allowed paths, forbidden actions, timeout, budget, expected result.
- `pantheon run` — one executor, one attempt, artifacts and an event; refusal on going beyond the contract.
- `pantheon verify` — trajan as is: plan by paths, checks, review, verdict by code, report.
- One architectural check: the model from `architecture.toml` against the real dependencies of the project.
- Registry: events from which "what is done, what is decided, what is open" is reconstructed.
- Outbox: one summary per closed task.

**Not included:** several boxes at once, several executors and roles, automatic update of the Aurelius model,
an approvals interface, model comparison, dynamic check depth beyond the table, a "real box" with the project
inside, architecture export to notations.

## Acceptance scenario (the one that counts)

1. `pantheon new ~/trajan --name trajan-dev` — a box. `status` shows the project, the policy, the requirements.
2. A human writes: "add a check that the report does not reference a non-existent file". Augustus forms
   a task: scope — `src/trajan/verify/`, `tests/`, kind `feature`, criterion — the new test is green, the old
   ones green, budget — five cents.
3. The route table says: `feature` in `src/` → Aurelius (architectural constraints) + Caesar + Trajan.
4. `pantheon run` — Caesar checks the contract, starts the executor, writes the attempt and artifacts. An attempt
   to change a file outside the declared paths is rejected.
5. `pantheon verify` — Trajan issues a verdict; `hold` returns the task with findings, `pass` closes it.
6. Augustus updates the projection and writes a summary to `acta/`.
7. `pantheon down`, then `pantheon up` and `pantheon status` — the task, the verdict and the next step are in place,
   without a human retelling the project.

## Acceptance criteria

| № | Criterion | How it is checked |
|---|---|---|
| 1 | The box is created on a clean clone and comes up | `pantheon new` + `up` + `status` on a copy of the repository |
| 2 | A task declares its scope, and does not start without it | launch without kind/paths — refusal, code 1 |
| 3 | A write outside the contract is rejected by the environment, not by agreement | test: Augustus's attempt to write to a file outside the list |
| 4 | The verdict is issued by code, the report is machine-readable | report by schema; on `hold` there is a reason and evidence |
| 5 | The state survives a restart | `down`/`up`/`status`; the task and the verdict are in place |
| 6 | Re-checking the same change gives the same verdict | two runs, comparison of verdicts |
| 7 | The task cost is recorded | an event with tokens and money; the budget is visible in the task |
| 8 | The absence of a circuit is visible | without policy — "not checked"; without a model — "architecture was not checked" |

## What is reused and what is written

| Part | From where |
|---|---|
| Augustus, planning, session memory, tools | the Hermes image, the box profile |
| Trajan: checks, review, verdict, report | trajan, unchanged |
| Architectural check | a wrapper over the existing boundary tool |
| Box, contract, attempt, registry, acta | we write it; this is Pantheon's contribution |

## The executor in the MVP

The adapter is one by protocol: a command that receives a task on stdin and returns a patch and a bill on
stdout. Since 2026-11-24 there are two executions — via the model API (`bin/pantheon-executor`) and inside the container
through the box agent (`bin/pantheon-executor-container`); the harness does not distinguish them, and in tests, instead of
a live model, a recorded answer (a cassette) stands so the check costs no money and does not depend on the network.
A live run is separate and with a budget in cents.

## What must not be in the MVP

A demo "agent" that does nothing but looks nice; a second verification circuit;
our own analyzer; services and brokers; approvals in the interface; automatic routing
through an LLM. All of this either already exists or waits for its stage.
