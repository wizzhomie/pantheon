# 02. Agents: responsibility and boundaries

## Responsibility matrix

| Object | Augustus | Aurelius | Caesar | Trajan | Personal Hermes |
|---|---|---|---|---|---|
| Project (path, stack, box name) | owns | reads | reads | reads | no access |
| Requirements and invariants | reads, updates by human decision | reads | gets an excerpt in the contract | checks against them | no access |
| Architecture model (baseline / target) | reads | **owns** | gets constraints | reads as the source of rules | no access |
| Architectural decisions (ADR) | references by id | **owns** | not needed | reads the rationale | no access |
| Task: what and why | **owns** | no | gets | gets as a verification criterion | no access |
| Execution contract | formulates requirements | gives constraints | **owns and executes** | does not read | no access |
| Attempt: what happened | reads | no | **owns** | reads artifacts | no access |
| Findings and verdict | reads | reads | does not judge | **owns** | no access |
| Registry events | writes through a tool | writes check events | writes attempt events | writes run events | reads summaries from acta |
| Outward summaries | forms | no | no | no | reads |

Rule: **one owner per object.** The rest either read or get an excerpt. If two
components write one object, in a month there will be two versions of the truth.

## Two roles of one agent (decided 2026-11-24, the role is part of the box)

The box agent works in two sessions. The **architectural** one reads the project, including git history, and does not
write code or tests and does not push anything; its product is the brief, audit, ADRs, plan, architecture model and
requirements, and they get into the project only through the gates. The **operational** one runs tasks, the executor,
checks and records. The handoff between roles is files only; frame approval is a record of the environment with
a model fingerprint, not a field in a file the role can rewrite.

**Done 2026-11-24.** The role is declared in the task by the `role` field, and it is not separate from the kind:
`role = "architect"` requires `kind = "architecture"`, and vice versa — an architecture task cannot be
given to the executor, and the gates refuse a role without an architectural kind. The request to the agent is built by
role: for the architect it is "documents and the model, not code", scope, a ban on code and tests, and the answer is a diff
that will pass through the same gates. The record and the summary name the role explicitly. Frame approval checks the
package before the record: the existing model, path policy and requirements must parse with their own
format, otherwise there is nothing to approve.

## Checks against the §12 list

**Do they duplicate each other.** Duplication was in two places and is closed: architectural decisions
(were with Augustus and Aurelius) are now with Aurelius, Augustus references by id; task state (was with
Augustus and Caesar) is now with Caesar, Augustus keeps the projection "what is done". The residual duplication risk is
"who decides whether enough has been checked": Trajan decides, and only it.

**Is there too much on Augustus.** Yes, in the concept it has nine duties out of twelve — this is
the whole control plane. The decomposition inside the instance (not new components, but three roles of one process):
- *registry* — data: events, decisions, tasks, references to artifacts;
- *context assembly* — what to load for the task (a loading policy, not "all memory");
- *scheduler* — which process to start, by the table from the declared fields of the task.

If these roles are mixed together, the scheduler will have to be rewritten on every change of the registry format.

**Does Caesar turn into an orchestration framework.** It must not, and the boundary here is this: Caesar
**does not decide what to do**, it decides **whether and how** to do it. It has no task planning and
no choice of "which circuit is next" — that is Augustus. Caesar knows only the contract, the attempt, the limits,
the permissions and the artifacts. If it starts calling Aurelius or Trajan, it has become a framework — that is a signal
to stop.

**Does Aurelius intrude into Trajan.** It must not: Aurelius produces **rules** (the model, constraints,
allowed dependencies), Trajan **checks** their execution and issues the verdict. Aurelius that itself
issues the verdict "the change complies with the architecture" is a second judge, and it will diverge from
the first. The rule: Aurelius answers "which constraints apply", Trajan — "whether they are violated".

**How independent Trajan is.** Independence is not a declaration but input data: Trajan receives
the **change**, the declared requirements and the policy, but not Caesar's report and not the coding agent's opinion. Everything that
came from the executor is a claim for Trajan, not evidence. The second guarantee: the check plan is
data (paths → checks), not a model decision; the model can add a review, but cannot remove a check.

**Does strong coupling arise.** Coupling rests on three agreements: the file format in
the repository, the format of run artifacts, the CLI contract (argv → json + return code). No import
of code between components and no shared framework. The check: any circuit starts in an empty
environment without the others.

## What we reuse instead of write

| Needed | We take | We do not write |
|---|---|---|
| Orchestrator agent, planning, dialogue | Hermes-agent (MIT), an instance per box | our own agent loop |
| Verification, verdict, evidence | trajan (693 tests, 25 cases) | a second verification circuit |
| Layer and dependency boundaries | import-linter / tach / dependency-cruiser | our own import analyzer |
| Container and powers | docker, systemd, existing limits | our own sandbox |
| Models and providers | Hermes and trajan config | our own provider layer |

## What the MVP really needs and what can be postponed

**Needed:** a box with Augustus; a task as a file; an execution contract; one attempt with a record; a check
by the existing Trajan; a verdict in the registry; `status` and "continue" after a restart; one architectural
check.

**Can be postponed:** several executors and roles, several boxes at once, architecture
visualization, automatic update of the Aurelius model, learning rules from history, model comparison,
export to other notations.

## What can make the system excessively complex

Our own architecture model language; our own bus layer between boxes; a "universal" Augustus
profile that can do everything; an attempt to replace the environment with a sandbox; automatic routing through
an LLM; any two sources of truth for one fact. Each of these items looks useful on its own and
kills the project when assembled.
