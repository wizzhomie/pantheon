# Pantheon — a personal AI engineering harness

![Pantheon — agentic harness](docs/assets/pantheon-banner.jpg)


Pantheon is one person's engineering environment for working with coding agents: a box per project,
three contours around it, and a rule that a claim is not evidence.

Everything the agents produce passes a gate that computes its own answer. Verification is not an
afterthought here; it is the part that already works, and it is where the project started.

The design rule is **rigid in control, flexible in execution**: a small task may be one bounded model
call, a complex one needs an agent that reads, runs the check and changes its approach — and both
answer to the same gate, budget and verdict.

![The whole pipeline: from a task to a checked, recorded change](docs/assets/pipeline.png)

*The whole way on one plate: the frame the owner and the architect fix once, the free gates that run
before any model is paid, what the executor produces, the gates a change passes before it exists in
the tree, and how a run is closed and kept. Every station writes to the record.*

![The box: one project inside three rings](docs/assets/pantheon-01-box.jpg)

*The project sits in the middle. **Caesar** decides who may write where, **Aurelius** asks whether the
design still holds, **Trajan** asks whether it actually works. **Augustus** conducts the run, the
executor only proposes a change, and every station leaves a record.*

## Two ways to run a task

A small task does not need an agent: one bounded call, one diff, one verdict. A complex task does: the
agent has to read the code, run the check, see the failure and change its approach. Pantheon holds
both without changing its control surface. A small enough task is a single executor call; a task that
needs investigation is an agent taking step after step, with every step passing the same gate. The
verdict, the gate and the records do not need to know which one produced the change.

Both now run, and the box chooses per kind of task with a table (`[engines.<kind>]` in
`persona/executor.toml`): `one-shot` or `steps`. In `steps` the same protocol carries the place of the
call (`turn`) and what the box did with the previous ones (`turns`) — the gate's answer and the words
of the check the task shows the model. Every step still passes the same gate, the hidden check still
computes the verdict, a stop is a fact from the records rather than an opinion, and a commit is built
from every applied step in order. What the box enforces for both is the boundary — no change reaches
the project without the gate, whichever mode proposed it.

## The repair scenario

All live cases so far are repairs: a defect exists now, and someone can write a command that fails
because of it. The criterion of done is that command — not a sentence and not a scope. `repro` is
the task's own check; the paths are only the boundary of the edit, and the project's policy checks
are regression. `pantheon preflight` checks the check before any model is paid for: it must fail on
the base tree and, when a known fix is named, pass on that commit. A reproduction that is already
green does not describe a live defect, and the preflight says so instead of letting the box spend a
call and record a failure.

The task's reproduction is the criterion inside the task; a **ruler** sits outside it. After a run the
same acceptance probe is executed against the resulting tree — the agent never sees it, and a probe
that fails on a green suite is a false green. Today that probe is run by hand, not by the harness, so
it is evidence a person gathered, and it is named as such.

Building features is a different scenario and this rule deliberately does not cover it: there is no
failing defect, the criterion is a specification written before the work and the owner's acceptance.
Mixing the two would make features invent a defect and repairs accept a green test as proof.

## The task comes first

A change starts with a **task contract**, written before any test or edit: the symptom in the owner's
words, the expected behaviour (observable, at the same place as the symptom, after the fix), how it
is visible (command, file, screen), the boundaries (what must not change) and the missing facts
(questions only the owner can answer). In the task file the expected behaviour is the existing
`expected`; the other four points are a `[contract]` table. The contract is frozen with the task, and
a task without one is not handed on — `dispatch` refuses it before any call: if the criterion cannot be derived — reading the repository is
allowed for that question only, never for the cause — the owner is asked instead of guessing.

![Life of a task: eight stations, red stops the line](docs/assets/pantheon-02-task.jpg)

*One change, eight stations: contract, preflight, executor, Caesar, Aurelius, Trajan, you, archive.
A refusal before any model is paid for costs nothing; a red verdict stops the change before it
reaches the project.*

Acceptance has three marks, not one: the check passed (code), the cause is confirmed (the validator's
counterexample, which is evidence and not a verdict), the requirement is accepted (the owner). The
box asks twice by itself: after a retryable failure class `dispatch` pays for one more attempt, then
the task returns with its record; the same class twice stops it earlier, and the trace stays in the
record instead of being fed back to the model.

Every closed change is archived with its reason — contract, diff, both checks with their hashes, the
verdict, the validator's note, the rejected attempts and the cost — and indexed by path. The archive
is not a second truth about the code; the repository is. It is read by refactoring (a module's map),
by a conflict (which changes touched both sides) and by the reproducer (what was changed here
before, and why). A contract that contradicts a clause of an old one is a change of decision and goes
to the owner before any work.

These are decided and recorded (D45, D46, D47) and built: the two attempts, the archive, and the
comparison of a new contract with the decisions kept on its paths. The comparison needs a declared
reader (`persona/validator.toml`); it must cite an address and a clause the archive holds, and a
contradiction stops the task before the executor is paid — a reversed decision is the owner's.

## What runs today

| Part | State |
|---|---|
| **Trajan** — independent verification (`trajan/`) | **works**, covered by tests and measured on a held-out set: 693 tests, 25 benchmark cases, verdicts computed by code, 3 of 3 planted defects held and 0 of 4 clean changes held on the live run |
| **Box** — one project, one directory, one record | **works up to the agent**: `pantheon new` creates the box, `status` describes project, policy and requirements, `verify` runs trajan and keeps the report (a settled verdict about an unchanged tree is reused, with `reused from` in the record), `run` gates a patch by a contract, `dispatch` takes a task through its contours, and `up`/`down` start and stop the box's container — the image pinned by digest, the project mounted read-only, the state writable, 1 GB. The container runs the agent (`gateway run` under the image's own supervisor), and `status` asks it how it is instead of assuming |
| **Caesar** — execution gates: contracts, permissions, attempts | **works**: `pantheon run` reads `mandata/<id>.contract.toml` and applies a patch only when every path it touches is inside the declared scope; a delete the contract forbids is refused, `.git/` can never be authorised, and the attempt, its paths and the refusal land in the box either way |
| **Aurelius** — architecture model and deterministic drift check | **works**: `.pantheon/architecture.toml` compiles into one `import-linter` layers contract plus a forbidden contract per rule, and `pantheon arch` runs it. Two models are in the repository (trajan, the harness) and both hold; a third project was checked by hand. Without the tool the answer is `unchecked` with exit 2, never a silent pass |
| **Augustus** — orchestration inside the box | **works with a declared executor**: `pantheon dispatch` validates a task, routes it by its declared kind through a table, has the box's executor produce the change when the task carries none, forces every change through the write gate, calls the contours, and writes the record, the events in `fasti/`, one `acta/` summary and the task's state in `status` — including what the run did not check. A run that stopped before its verdict — the executor killed, the budget spent, the machine rebooted — is continued by `pantheon resume`, which reuses the recorded change instead of asking the model again and refuses to verify a tree that no longer holds it |
| **Executor** — the command that produces the change | **works**: the box declares `persona/executor.toml` — a command, a model name, a time and a cent limit. The harness hands it the task as JSON, checks the project was not written behind the gate, applies the returned diff through Caesar, and records tokens and money in the event, the dispatch record and the `acta/` summary. The budget a task declares is a total for the task, not a per-attempt quota: the next call gets only what is left, `max_steps` counts the calls, and a task that spent its money, used its calls, or failed the same visible check twice is stopped with a reason and exit code 2. `one-shot` asks once; `steps` applies the answer, runs the visible check and asks again, up to the call ceiling, handing the model what the last answer did. `bin/pantheon-executor-container` asks the agent inside the box; `bin/pantheon-executor` is the host adapter for an OpenAI-compatible endpoint, kept as a fallback for a box without an agent |
| **Hermes as the orchestrator** — the box's agent, not a model behind a prompt | **works**: `up` starts the pinned image's own gateway and asks it how it is; the page's conversation is one `docker exec` into a named session (`pantheon-orchestrator`, `pantheon-architect`), so the agent keeps its own memories, skills and tools; `up` sets the image's approval mode to approve for one-shot and unattended sessions on every start, because nobody is there to press the flag; the model key lives in `cella/.env`, mounted into the container (ADR-084) |
| **Screen** — the page that drives the box (`pantheon ui`) | **works**: one local page and a small JSON API over the box's own state; a token made once and kept in the box (`ui/token`, mode 600) gates every read and is compared in constant time; voice input is one POST to the recogniser named by `PANTHEON_STT_URL`; the page's run button takes a contract the agent wrote and reports the verdict — the same act as `pantheon dispatch`, one lane, a busy lane postpones the contract instead of losing it |
| **Desk** — the agent's own inbox and outbox (`pantheon desk`) | **works**: the agent writes a contract to `desk/inbox/run/<id>.toml`, the page or `dispatch` takes it, and the verdict lands in `desk/outbox/<id>.run.json` with `ok`, a sentence and the lines; a refused contract leaves a receipt and a `desk.refused` event; the skill `pantheon-contracts` is written once and never overwritten, because it is the agent's to change |
| **Honesty** — the diff read for shortcuts (`harness/honesty.py`) | **works**: before Caesar applies a change the box reads the patch itself — a deleted test, an assertion lost on the way, a `skip`/`xfail`, a credential — and refuses it, while a value the visible check already holds is recorded as a note rather than a refusal. The refusal is a step: its reason travels into the next request, and the same shortcut twice ends the loop instead of buying a third identical answer |
| **Preflight** — the check before the check | **works**: `pantheon preflight <box> --task <file> [--fix <ref>]` runs the task's own reproduction on the working tree (it must fail) and, when a known fix is named, in a worktree of that commit (it must pass) — and writes nothing. A reproduction that already passes is refused before any model is paid for; a check that does not pass on the fix names the disagreement. Files git does not track are not in the fix worktree, and the project's venv is linked in, so the check runs with the project's interpreter |
| **Spec package** — a feature's basis before work | **works**: `pantheon spec <box> --from <dir>` imports a package (a manifest, `spec.md`, and tasks that carry their own contract and `repro`) into the box, frozen by a copy; `pantheon spec <id>` shows `never`, `changed` or `accepted`; `pantheon spec <id> --accept --note "..."` writes the owner's mark — the tree digest, the files, the tasks and the words — plus a `spec.accepted` event. A feature task declares `spec = "<id>"`, and `dispatch` refuses it before any model is paid for unless the package is imported, accepted, unchanged and names that task. The outside process (Spec Kit and any other) runs in quarantine: its `.specify/` never enters the project, and the project is written only by Caesar (ADR-054) |
| **Intake** — the contract before the work | **works, and it is a gate**: `pantheon intake <box> --task <file>` reads the task's five points — symptom, expected, visible, boundaries, missing — and refuses a task with no contract, a point left out, no expected behaviour, or a question still open for the owner, naming what is missing; `dispatch` asks the same question before anything runs, so a task without a contract is refused with a `task.refused` event and no model is paid for. `intake` itself reads only and writes nothing |
| **Sensitivity** — does the check notice the change? | **works**: `pantheon sensitivity <box> --task <file> [--base <ref>]` reverses one piece of the change at a time in a throwaway copy and runs the same check: a new file is removed, a deleted one restored, a text block replaced by the old block, a config value put back — and a revert that breaks the file's format is refused, because the check would then fail for the wrong reason. Code, renames and YAML are named as not tested instead of producing false alarms; the check must be green on the change itself, five pieces and 120 seconds are the ceiling, and the report shows blind pieces without returning the task. `dispatch` records the same rehearsal beside the verdict as the smaller run — three pieces and ninety seconds, a check too slow or already red is named as not measured — and a blind piece is shown, never turned into a return |
| **Mutation audit** — does the check notice a break? | **works**: `pantheon mutate <box> --file <audit>` applies breaks a person named (a file, the line as it is, the line as it becomes) to a copy of the tree a dispatch would judge — HEAD plus the working diff plus untracked files — and runs the check: it must be green before anything is broken, and each break is reported as `noticed`, `blind`, `not-applied` (the line is gone), `invalid` (the break does not compile, so a red check would be a lie) or `timeout`. Caches are dropped in the copy, because a break of the same size in the same second leaves stale bytecode and a green check on broken code; the project's venv is linked in. It is an audit, not a gate (ADR-048): a blind break is recorded with its address in `tabularium/mutatio/` and never returns the task |
| **Archive** — closed changes with their reasons (`harness/archivum.py`) | **works**: when a change is committed, `_finish` projects the dispatch record into the box's `archivum/` — one folder per task, one entry per closed change: the contract, the diff (copied, hashed), both checks with the hash of the check itself and of its report, the validator's note, the rejected attempts with their classes, the cost and the paths. `pantheon history <box> [--path src/app/**]` answers the refactoring and reproducer question, `--diff <task>/<stamp>` prints the stored change on demand. A new contract is compared with the entries on its paths when the box declares a validator (`persona/validator.toml`): the reader names the address and the old clause, code checks both exist, and a contradiction refuses the task before the executor is paid. The record keeps what the reader said and what the call cost — a citation that copies the label the history is rendered with still counts, because the label is our formatting, not the clause. The index by path is rebuilt from the entries on every write; a failed archive write does not touch the verdict and leaves an `archive.failed` event |
| **Acceptance** — the owner's third mark (`pantheon accept`) | **works**: `pantheon accept <box> <task>/<stamp> [--note "why"] [--reject]` writes the owner's decision beside the archived change — the diff it is about, the commit, who and when — and `history` shows it, or says plainly that the owner has not decided. The box cannot compute this mark: the check passing and the reason being confirmed are the first two; this one says the requirement is the one that was wanted. An address with no closed change is refused, the same mark twice is not a second decision, and a later "no" follows an earlier "yes" instead of erasing it |
| **Rails** — the owner's frame: brief, goals, milestones, metrics, principles | **works**: `.pantheon/rails.toml` says what the project serves, `pantheon rails` shows it and names every part that is not filled, and `pantheon rails --propose --note "what and why"` writes the architect's offer with the digest it is about, and `pantheon rails --approve` writes the owner's record — the digest, the words and the questions he left to the box — and refuses when no proposal names the same digest, so the road map has two marks instead of one. Once the frame is approved, a task names the milestone it serves: no milestone and an unknown one are refused before anything runs, `outside_plan = "why"` records a decision to stand out, and the dispatch record and `acta/` carry the answer. A departure from the frame is also a record: `add`, `replace` or `revisit`, with the two risk answers for the heavy ones; a heavy revision refuses tasks until the new frame is accepted, and the record names the tasks still on the old one. Closing a milestone is a record too: `rails --close M1 --note "why"` writes the closure with the frame's digest and leaves the frame file alone, so the digest does not move; `rails` shows the milestone as closed and names who closed it and why. A project that never wrote rails still runs — the verdict names that no milestone holds it |
| **Flow** — the stream: brief, attempts, queue | **works without a daemon**: `pantheon flow` shows the brief (what is being built and why, serving a milestone the accepted frame declares), the queue of frozen task copies and the feed of attempts; `--enqueue` puts a task down, `--next` runs the oldest through the same dispatch under a lock, `--discard` keeps the reason an approach was abandoned, and `--mark-read` says the verdicts were read. The operator drives `--next`; there is no background worker yet |
| **Study** — the R&D cycle: question, experiments, numbers | **works for command runs**: a study is `.pantheon/studia/<id>.toml` — one question, when it counts as closed, and experiments with a hypothesis, metrics (unit, direction, threshold, expected number, extraction pattern, aggregate) and runs (command, parameter matrix, repeats, cwd, env, time limit). `pantheon study --run` expands the matrix, runs the commands, pulls the numbers, aggregates them, gives the hypothesis a verdict against the thresholds and follows the declared `on_confirmed` / `on_refuted` table. A run without a number is `failed`, not `refuted`. An experiment cannot declare a change yet, so the code verdict says no gate ran |

The table is the honest status, not a roadmap promise: twenty rows are running code today, and both
engines run. The steps loop now starts from a green tree: before the first paid call the box runs the
project's own suite and stops on a red one for free, and after every applied step it runs that suite
again, handing the failing assertion to the next step (ADR-081). The record names the whole bill —
every paid call in one total, not the price of the last answer (ADR-082). The steps engine fixed live
defect `c-d11` in one step: 15 498 thinking tokens, 1.95 cents, a pass by the hidden check. The rails
are new: the frame is
recorded and accepted, and a task now names the milestone it serves; revisions with a risk note
are recorded. The flow is new too: a brief, a queue and a feed exist, but no background worker
drives them yet. The change is still produced as a proposal and applied on the host through
Caesar: the project is read-only inside the container, so the boundary is a mount, not an
instruction.

## Using the box

```console
$ ./bin/pantheon new trajan          # a box next to the project, project mounted by path
$ ./bin/pantheon status              # what the project promises, read, never executed
$ ./bin/pantheon verify               # trajan runs the project's checks, report stays in the box
$ ./bin/pantheon spend --window today  # what the work cost: cents where priced, tokens always
$ ./bin/pantheon run <box> --contract mandata/T1.contract.toml --patch change.diff
$ ./bin/pantheon dispatch <box> --task mandata/t-1.toml   # the whole path: arch, gate, verdict, acta
$ ./bin/pantheon dispatch <box> --task mandata/t-2.toml   # with persona/executor.toml: it produces the patch
$ ./bin/pantheon resume <box> --task t-2                # continue a run that stopped before its verdict
$ ./bin/pantheon preflight <box> --task mandata/t-1.toml --fix <known-fix>  # the check, checked before any call
$ ./bin/pantheon mutate <box> --file mandata/audit.toml   # break it on purpose: does the check notice?
$ ./bin/pantheon spec <box> --from specs/001-supplier-card   # import a package; no project file is touched
$ ./bin/pantheon spec <id> --accept --note "the words the owner said"   # the mark a feature needs
$ ./bin/pantheon up <box> --image <pinned-digest>   # starts the box's container (mount only)
$ ./bin/pantheon down <box>          # stops it; the box's tasks and reports stay
$ ./bin/pantheon rails               # the owner's frame: brief, milestones, metrics, principles
$ ./bin/pantheon rails --propose --note "what and why"   # the architect offers the frame
$ ./bin/pantheon rails --approve     # accept it; refuses without a proposal for this digest
$ ./bin/pantheon rails --revise replace --note "why" --breaks "what breaks" --lose "what we lose"
$ ./bin/pantheon rails --close M1 --note "why the closing condition is met"
$ ./bin/pantheon flow                # the brief, the queue and the feed
$ ./bin/pantheon flow --enqueue mandata/t-3.toml --next   # put a task down, run the oldest
$ ./bin/pantheon study               # the research files and where their last verdict left them
$ ./bin/pantheon study --run q-cost  # run the next experiment, numbers decide the hypothesis
```

`run` is Caesar, the gate: the contract declares which paths the change may touch and what it
must not do, and a patch that steps outside them is never applied — the attempt, its paths and
the refusal land in `tabularium/<task>/<n>/` and one event in `fasti/`. A refusal that is only
printed is a refusal nobody can audit.

A task can carry its own patch or let the box produce one: `persona/executor.toml` names a command
that gets the task as JSON and answers with a diff and what it spent. The harness stops it at its
deadline, catches it writing to the project behind the gate, and does not apply a change that cost
more than its budget. The protocol and the reference adapter are in [docs/10-executor.md](docs/10-executor.md);
without a profile the task must carry its patch, and the `acta/` summary says so.

`verify` runs the checks by default and costs nothing; a change is read only when someone is
asked to read it, because trajan refuses a change that nobody does. When the change is read, the
policy's `when_paths` decide which checks a change can even affect: a docs-only change is not
made to wait for the suite, and the report names the checks the plan passed over. `--review` asks the box's own
agent (`bin/pantheon-review`, the same container as the executor), `persona/reviewer.toml` declares
that every dispatch reads its change, and `--reviewer MODULE:FACTORY` names your own reader. What the reading cost is kept next to the run, and `dispatch` reports it in the
`acta/` summary next to the executor's bill. The exit code is trajan's own — 0 pass, 1 hold, 2 inconclusive —
and a test compares the two runs instead of trusting the wiring.

The harness is standard library only and needs no install: `bin/pantheon` runs from the checkout on
the system Python. Its tests are the other half of `make check`.

## Connecting an agent to the box

The box is a service; an agent is a guest that connects to it (ADR-098). The socket is MCP on
stdio, reached through the box's ssh door: any agent that can start an MCP server by a command
can use it, whatever its provider.

```console
$ ssh -i <the role's key> ubuntu@<host> mcp        # the MCP server: the key decides the role
$ claude mcp add --scope user pantheon -- ssh -i ~/.ssh/id_box -o BatchMode=yes ubuntu@localhost mcp
```

- **The key is the role.** Each key is a line in the host's `authorized_keys` with
  `command="…/bin/pantheon-remote"`; the architect's line adds `--reads-only`, and the door's far
  end then refuses anything that writes (`dispatch`, a plain `know build`). The rule is on the
  box's side, so a guest calling ssh itself meets it too.
- **The tools.** `read_rules(box)` returns the role's soul, the box's rules and the role's
  `handoff.md`: call it first and after every compaction. `pantheon(command)` runs one box command
  through the door (`status docflow`, `dispatch docflow --task claude/mcp/orchestrator/t-1.toml`).
  `desk_write`, `desk_read` and `desk_list` work on the role's desk inside the box,
  `castra/<box>/claude/mcp/<role>/`: tasks, contracts and drafts go there, and so does the handoff
  the next guest in this role reads.
- **The fence is the project's, not the agent's** (ADR-097). On the host each role is its own OS
  user in the group `pantheon-agents`: free to use a shell, the internet and the installed tools,
  with the owner's secrets, the project's tree and the box's records closed to it by the system.
  It reads the project through a mirror that follows the box's branch, and changes it only through
  the door. The host units are in `deploy/host/`.

## Why a box

A project gets its own box — a directory with its own container, its own records (`fasti/`) and its own memory —
so project context never mixes with another project's, and a box can be tarred up and reopened on
another machine. Your personal assistant agent stays outside every box and only reads summaries.
## Why trust the verdict

The verifier does not ask the agent how it went. It runs the project's own checks, reads the change
itself, and computes one of four answers:

| Verdict | Meaning |
|---|---|
| `PASS` | every required gate ran and passed, nothing was left unresolved |
| `PASS WITH CONDITIONS` | ships, but something is known and unresolved |
| `HOLD` | a required gate failed, or a defect is confirmed. Do not ship |
| `INCONCLUSIVE` | the run cannot answer: a gate did not run, the budget ran out, the run broke |

A model may propose findings; it cannot change the verdict. That is the whole point of the project.

![A claim is not evidence](docs/assets/pantheon-03-verdict.jpg)

*"Done. All tests pass" is a claim, checked by nobody; the four answers are computed from evidence the
box gathered itself. The numbers at the bottom are the 26 November run — 3 of 3 planted defects held,
0 of 4 clean changes blocked, and the price of that guarantee 45%, about 0.4¢ a task. Later runs put
the box within a few percent of a bare agent on a correctly scoped repair, and the spread between
runs is wider than the gap — the price is not the claim.*

Fresh measurements name the price of that trust. On 26 November, five click tasks: the box matched a
bare agent given the same check (5/5) and cost 45% more — about 0.4¢ a task. On 29 November, the
dedupe repair with a correctly scoped contract: one step, 4.74¢ and 614 s, the hidden acceptance
probe 7 of 7, 318 project tests — the bare agent spent 5.13¢ and 657 s on the same task and left no
commit. On the money trap it was the other way round: bare 1.99¢ against the box's 2.55–5.82¢ over
three runs. An earlier "+25–27%" turned out to be an undercount — the record named only the last
call (ADR-082) — so what the box buys is not the price but a guarantee (red never enters the tree), a
record (who, what, why, how much) and bounds; the archive and the context pack have not paid for
themselves yet — see [docs/09-evaluation.md](docs/09-evaluation.md).

![Why use it: six things a bare agent does not give you](docs/assets/pantheon-04-why.jpg)

*Rigid in control, flexible in execution: red stays out, the verdict is computed by code, every change
carries its reason, spend has a ceiling, contexts never mix, and the frame and the final "OK" stay
the owner's.*

## Documents

- [Concept](docs/concept.md) — the master context, in Russian, as written by the owner.
- [Architecture discovery](docs/README.md) — overview, responsibilities, integration, data model,
  ADRs, risks, MVP, roadmap, evaluation (Russian).
- [Trajan](trajan/README.md) — the verification contour: how it works, what it measures, what it
  refuses to claim.

## Layout

```
pantheon/
├── harness/     the box: create it, describe it; standard library only
├── bin/pantheon the command a person types
├── tests/       the harness's own tests
├── trajan/      the verification contour (Python, installable, runs on its own)
├── docs/        architecture discovery for the harness
├── pilot/       the evaluation protocol: cases, predictions, the bare run
└── castra/       one per project, created by `pantheon new` (git-ignored)
```

`trajan/` is deliberately a self-contained package: it can be installed and run without the harness,
and nothing inside it imports the harness. A test enforces that boundary; independence is a property
of the tree, not a promise in a document.

## Licence

MIT.
