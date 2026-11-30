# 10. The executor: the command that produces the change

**A declared command** produces the change — the executor: a task on stdin, a patch and a bill on stdout.
Its execution varies, and the harness does not distinguish between them: DeepSeek over the API,
`claude -p` on a subscription, your own script, or — since 2026-11-24 — the box's agent inside the
container (`bin/pantheon-executor-container`). In every case the rest is the same: the patch passes
through Caesar's gates, Trajan runs the checks, Augustus keeps the record.

The point is that the harness does not know who exactly answered: it knows only the format of the answer
and what to do with it.

There can be several answers. Since 2026-11-25 the box has two **engines**, and both speak the same
protocol: `one-shot` asks once and lives with the answer, `steps` applies the answer, runs the task's
visible check and asks again — up to the call ceiling, until the budget runs out or until the answer stops
moving the tree. The box chooses the engine by the kind of task, as it does the model, and this decision
is recorded.

## What the box declares

The file `persona/executor.toml` in the box:

```toml
schema_version = 1
command = "/home/ubuntu/pantheon/bin/pantheon-executor"
model = "deepseek-flash"   # optional: the default name
max_seconds = 300
max_cents = 5
max_output_tokens = 32768  # optional: the provider's default output ceiling
max_steps = 6              # optional: the ceiling on calls per task
engine = "one-shot"        # optional: the engine for kinds without a record of their own

# The model by task kind: the key is the `kind` of the task file. The rate (dollars per million
# tokens) is declared by the box, otherwise a second kind would be priced at somebody else's rate.
# `max_output_tokens` is the model's own ceiling, when it is lower than the common one.
[models.docs]
model = "deepseek-chat"
price_in = 0.15
price_out = 0.60
max_output_tokens = 32768

# The shape declares the size of the edit only. The box computes the room for a call from the
# task's money, not from the shape: one line may need more thinking than retyping a file, and on
# this endpoint thinking is charged in the same tokens.
[shapes.patch]
max_changed_lines = 40
max_files = 1

# The execution boundary: past it one-shot does not run. L1 is a patch shape, no self_check,
# no more files/lines than below; L2 has a self_check and a ceiling on calls; L3 is everything
# else, and it is a `needs-agent` refusal while there is no agent. Without the table the boundary
# is not enforced (legacy).
[execution]
one_shot_max_files = 2
one_shot_max_changed_lines = 30
steps_max_files = 3
steps_max_changed_lines = 100

# The engine by task kind: the key is the `kind` of the task file. A kind without a record gets `engine`.
[engines]
bugfix = "steps"
```

No file, no executor: the task must then carry its own patch, and the record says so.

A task's budget may **reduce** the box's limits, but not increase them: the ceiling is set by the box.
A task's `max_cents` is a **total for the whole task**, not a quota per attempt (ADR-037): the harness
sums the price of the calls already made from the records, and the next call gets only the remainder.
A task's `max_steps` and the box's also combine into a minimum: a task may ask for fewer calls than the
box allows, but not more.

**The model by kind of task.** The kind comes from the task, not guessed from its text: `[models.<kind>]`
names the model and, if needed, its price. The harness makes the choice before the call: if there is an
entry for the kind, that one; otherwise `model`; the chosen model goes into the request as the `model`
field, the price into the command's environment (`PANTHEON_MODEL_PRICE_IN`/`PANTHEON_MODEL_PRICE_OUT`),
and the decision is written to `proposal.json` in the `model_choice` field and to the `task.executed`
event with the same field. If no price is declared, the environment is not overridden and the price stays
with the command. One half of a price without the other is a profile refusal: half a price is not a
price.

**The engine by kind of task.** The kind decides not only the model but also the mode: `[engines.<kind>]`
names `one-shot` or `steps`, and a kind without an entry gets `engine` (`one-shot` by default). The
decision is written to `proposal.json` in the `engine` and `engine_choice` fields and to the record in
the `engine` field, so "why this task went in steps" is a fact, not a guess from the number of attempts.
The task says how many calls it is ready to pay for (`max_steps`); the box says how much rope this kind
of work gets.

**The one-shot boundary.** If the box has declared `[execution]`, the level is computed before the call:
`shape = "patch"`, no `self_check`, within `one_shot_max_files`/`one_shot_max_changed_lines` — L1, one
call. There is a `self_check`, within `steps_max_files`/`steps_max_changed_lines` and there is a call
ceiling — L2, `steps`. Everything else is L3, and that is a `needs-agent` refusal: the box does not
pretend that one call will cope. An explicit `[engines]` table may make execution heavier (`steps` on L1
is allowed) but not lighter: `one-shot` on L2 is raised to `steps`, L3 is not started. `explain` prints
the level and the reason before the call; `dispatch --json` writes `level` and `route`; `proposal.json`
keeps `engine` and `engine_choice`. Without `[execution]` the boundary is not enforced, and `explain`
names that as a gap.

The `steps` engine needs a **call ceiling**: the task's or the box's `max_steps`. Without it the task is
refused before the first call — a loop without a ceiling does not start. With `one-shot` the ceiling
remains what it was: how many times the task may be asked at all (retries and continuations).

`command` is not a "model" but an ordinary command. It can be replaced with any other that speaks this
protocol.

## Request: what the command gets

A task arrives as a JSON object on stdin and at the same time is stored in `tabularium/<task>/proposal-<n>/request.json`:

```json
{
  "schema_version": 1,
  "attempt": 1,
  "turn": 1,
  "turns": [],
  "task": {"id": "t-1", "goal": "…", "kind": "bugfix", "paths": ["src/**"],
           "expected": "…", "forbidden": [], "budget": {"max_cents": 5},
           "max_steps": 6},
  "project": {"path": "/home/ubuntu/pantheon/trajan"},
  "box": {"name": "trajan", "root": "/home/ubuntu/pantheon/castra/trajan"},
  "limits": {"max_seconds": 300, "max_cents": 5, "max_read_chars": null,
             "max_answer_tokens": 4096, "max_steps": 6},
  "record": {"directory": "/home/ubuntu/pantheon/castra/trajan/tabularium/t-1/proposal-1"},
  "model": "deepseek-flash",
  "engine": "steps",
  "engine_choice": "steps, declared for kind bugfix",
  "context": {"…": "the context package, if the box collected one"},
  "previous": null
}
```

`limits.max_answer_tokens` is the room the box computed from the task's remaining budget: the remainder
minus a reserve (for the prompt and the next step) is converted into tokens at the model's output price
and capped by the provider's ceiling (`max_output_tokens`). The shape of the change does not set the
room: it names only the scale of the edit (`max_changed_lines`, `max_files`). The same line of code may
require more thinking than a mechanical retyping of a file, and on this endpoint thinking is included in
the same tokens as the answer.

If there is no money left for a useful call, the box does not ask: the `insufficient-budget` record
names how much is left and how much is needed. `null` — only for a direct call without a box: then
`PANTHEON_MODEL_MAX_TOKENS` applies.

The shape is named both in `task` itself and in words in the prompt: the model may answer
`ERROR: <what is needed>` if the edit does not fit the declared scale, and the box records this as a
wrong estimate of size. `max_changed_lines` and `max_files` are the boundary of the answer: an answer
beyond them is called "out of shape", is not applied, and both numbers (what came and what was allowed)
go into the record and into the retry facts.

`limits.max_cents` is not the task's declared budget but what is left for **this** call: the harness
subtracts from the budget what has already been paid according to the task's records. The first call
sees the whole budget, the second — the remainder, and this call's `proposal.json` names the ceiling it
came with. The difference between `task.budget` and `limits` is not a defect but a fact: the task
declared one thing, the call got another.

**How the room is computed.** Money is the budget, room is a derivative. A reserve is subtracted from the
remainder: on steps — a quarter (the next step and its prompt), for `one-shot` — a tenth; the reserve
floor is 0.5 cents, because the prompt is paid before the answer. The remainder is converted into tokens
at the model's output price and trimmed by the provider's ceiling. If the model's price is not declared,
the room is the provider's ceiling, and the record says that the cost was not bounded before the call.
If there is not enough money for a useful call (less than 1 024 tokens), the box does not ask:
`insufficient-budget` with numbers.

Room is a **ceiling, not a plan**: a short answer costs less, and unused space costs nothing. A cut-off
at the room means the task's money bought exactly that much and the model spent it on thinking; a retry
within the same budget would give **less** space (the remainder is a reserve, not a new room), so the
box does not pretend to retry with a bigger room: it records `finish_reason`, how many tokens went into
thinking, and passes the budget decision to the owner (`resume` with a raised `max_cents` is already a
new budget, not a trick).

`limits.max_read_chars` is the read ceiling for the task: if the task has declared `max_read_chars` in
`[budget]`, the command must not read more, and must name in the answer everything that did not fit.
`null` — no ceiling declared, the command's own limit applies.

`turn` — the number of the call in the task (always 1 for `one-shot`), `turns` — a short history of the
past steps of the `steps` engine: what the gates did with each answer and what the visible check said.
These are facts from the box's records, not a retelling: an applied step names `check` (status, exit
code, tail), a refused one — `refused` and the reason, an answer without a change — `failed`. The model
reads the visible check (`self_check`), not the hidden one (`repro`); only the visible one gets into
`turns`. `limits.max_steps` — the ceiling that actually applies (the minimum of the task's and the
box's).

`previous` is not `null` only on a retry: it is the facts of the previous attempt (verdict, failed
checks, findings) assembled by code from the record; the executor must answer them rather than repeat
the task again. A single task (`resume --retry`) gets the same facts as a campaign step, and its draft is
rolled back before the retry — the executor reads files from disk and would otherwise read the rejected
work as the project (2026-11-25).

`repro` — the command by which the task is checked — is **not passed** in `task`: the model sees the
goal, the scope and the words of `expected`, but not the input itself. What is passed is `self_check` —
the visible check (D36, ADR-035): the box runs it after the change and writes the result next to the
verdict, but only `repro` delivers the verdict. A retry gets the words of the visible check, not the
hidden one: otherwise the second check would become the first, and overfitting would return on the second
attempt. A discrepancy ("visible green, hidden not") is written to `self_check`, to the `own check` line
of the report and as a separate note.

The command runs in the project directory and may **read** the project.

## The answer: what the command returns

A JSON object on stdout, nothing else. Keys:

| Key | Required | What it means |
|---|---|---|
| `patch` | one of the two | unified diff as text |
| `patch_file` | one of the two | path to the diff; a relative one is counted from `record.directory` |
| `usage` | no | `prompt_tokens`, `completion_tokens`, `cost_cents` — what was spent |
| `model` | no | model name as the vendor called it |
| `notes` | no | list of strings that will go into the record |
| `reading` | no | what the command read: `files`, `chars`, `tokens_estimate`, `cap_chars`, `declared_chars`, `left_out` (list of strings) |
| `duration_ms` | no | how long it took according to the command |
| `truncated` | no | `true` — the answer was cut off by the token ceiling; such a diff is not applied |
| `done` | no | `true` — the work is finished, there is no diff; for `steps` this is the end of the loop, the hidden check still computes the verdict. `done` and a patch together — a protocol defect |
| `error` | no | "I could not"; this is recorded as a refusal, not as an empty patch |

An unknown key is a protocol defect: the answer is considered failed, not "almost right". An empty
answer is also a failure: "returned nothing" does not equal "no change is needed".

## Why "one call" costs millions of tokens

The record `t-20261128-dedupe-formats` named "one call" with 3 796 811 input tokens. This is not one
request to the model and not a huge brief — it is the sum over forty-four requests the agent made inside
one `hermes -z` subprocess.

- 44 assistant answers and 62 tool results in one agent session.
- Fresh input 85 451 tokens, cache read 3 711 360, output 48 926, money 5.33 ¢ for 308 s.
- The harness brief — 7 291 characters (about two thousand tokens); tool results — 222 759 characters
  (about 56 thousand tokens), and they are replayed in every next request.
- The harness reads the session bill (`session_model_usage` in `cella/state.db`), so the record has one
  row per subprocess, while inside there are up to forty-four paid requests.

The consequence for the budget: trimming the brief is pointless (2 thousand out of ~84 thousand per
request), and `max_steps` counts subprocesses, not model calls. The levers are the number of agent turns
and the size of tool results.

## The steps loop

`steps` is the same protocol and the same gates, but the controller asks several times. One step is one
call; an applied answer is an attempt (`tabularium/<id>/<n>/` numbering); next to it the box writes the
result of the visible check (`self-check.json`) and a short step record (`proposal-<n>/step.json`). The
next request gets these facts in `turns`, not a story about them.

What the model sees at step N: the task, the context package, the list of past steps, the tail of the
last visible check and **the project's checks on the tree after the previous step**. What it does not
see: `repro` and the data it is run against. The tree by then already contains the applied steps — the
model reads the project as it is and edits its previous step.

The project's checks after a step are the same set by which the verdict decides (the project's
`.trajan/policy.toml`), but run immediately after applying and before the next call. The box runs it on
the host, writes `box-check.json` next to the attempt, and puts the failed checks and the end of their
output (up to 25 lines and 1 800 characters per check) into the next step's `turns`. This is not the
verdict and not the hidden check: these are the eyes with which the next step sees what it broke.
Without them, between calls the model has only the one check the task named — and an edit that satisfies
it and breaks the suite reaches the verdict. The project's checks are not run if the visible one has
already failed: the suite is red in that case too, and the turn would be spent on noise. Before the
verdict they decide nothing; the final word still belongs to the run behind the gates.

The loop ends only on facts from the box's records:

| Condition | When | What is recorded |
|---|---|---|
| an answer without a patch, `done` or `ERROR:` | after the answer | a step, then `verify` on the accumulated tree |
| the same diff as already in the tree | before the gates | step `repeated`, the loop stops |
| `max_steps` exhausted | before the call | `stop_reason`, then `verify` |
| task budget exhausted | before the call | `stop_reason`, then `verify` |
| two applied attempts in a row failed the visible check with the same words | before the call | `stop_reason`, then `verify` |
| two applied attempts in a row left the suite red on the same checks | before the call | `stop_reason`, then `verify` |
| the visible check and the project's suite on the tree passed | after the step | the loop stops; `repro` computes the verdict |
| the gates refused | after the answer | step `refused`; the next step reads the refusal as a fact |
| the command wrote to the project itself | after the answer | `unapproved-write`, the task is returned without checks |

A stop in the loop is not a verdict: if at least one step has been applied, `verify` is still computed on
the accumulated tree, and `stop_reason` stays in the record. `state = stopped` and code 2 — only when
there is nothing to pay for and nothing to change: before the first applied step. The commit after `pass`
is assembled from **all** applied steps in order — that is the same tree that was checked, not just the
last diff.

Continuation: `pantheon resume` without `--retry` continues an unfinished loop from the records (the last
step was applied and the visible check failed, or the gates refused), rather than checking half a tree as
finished. `resume --retry` first rolls back **all** applied steps of the last run (last one first) and
writes their numbers to `reverted.json`: a new run must not commit what was rolled back. An unfinished
call (the answer was recorded, the gates have not seen it) is not re-asked by the continuation — it is
applied, because it has already been paid for.

## What the harness does with the answer

0. **Checks whether there is still a right to a call.** Before the request it counts the calls made
   (by `proposal-<n>` directories, except `billing_status = not_billed`), their price (by
   `proposal.json`; a call without a named price is counted at the box's ceiling) and the price of
   reading from the records. If the task has exhausted `max_cents` or `max_steps` — no call, the record
   gets `stop_reason` and code 2. A retry that has failed the visible check with the same words for two
   attempts in a row is stopped the same way: this is not a verdict but a refusal to pay for an answer
   that does not move.
1. **Bounds the time.** Did not fit in `max_seconds` — the process is stopped, the attempt is recorded as
   failed.
2. **Checks that the command did not write itself.** `git status` and `HEAD` are taken before and after
   the call: if the tree changed, it is `unapproved-write` — the change is not applied, the task is
   returned. The command proposes, it does not write.
3. **Checks the price.** If the answer says `cost_cents` is more than allowed — the change is recorded
   but not applied (`over-budget`).
4. **Refuses a truncated answer.** If the answer is marked `truncated` (the model hit the room the
   task's money bought), the diff is recorded with its price but **not applied** (`incomplete`): a diff
   cut off at the room may apply and leave the suite green, while half the edit is missing. The record
   names `finish_reason`, the room and `reasoning_tokens`: "thought 8 192 out of 8 192" is a fact, not a
   guess. An empty answer due to length is the same `truncated`, not "the model is silent".
5. **Hands the patch to Caesar.** The same contract, the same gates, the same refusal by paths.
6. **Calls Trajan** after applying — as before.
7. **Records the reading.** If the answer named `reading`, the record, `pantheon dispatch` and `pantheon
   status` print how many files and characters went into the request, the token estimate and what stayed
   beyond the ceiling. If it did not — the record says "not reported" rather than drawing a zero.

Every call leaves a directory `tabularium/<task>/proposal-<n>/`: `request.json`, `stdout.txt`,
`stderr.txt`, `change.diff`, `proposal.json` (with status, price and tokens).

## Where the cost is visible

The MVP acceptance criterion is "the task's cost is recorded". It is recorded in three places:

- **the event** in `fasti/<date>.jsonl` of type `task.executed` with the fields `model`, `prompt_tokens`,
  `completion_tokens`, `cost_cents`, `seconds`;
- **the record** `dispatch-*.json`, the `executor` block, and `proposal.json`;
- **the summary** in `acta/`, section `## cost`: money, tokens, model, time and the task's budget.

Reading is a separate `reading` line in `dispatch-*.json`, in `proposal.json` and in the output of
`pantheon dispatch`: files, characters, token estimate, the declared ceiling and everything left beyond
it. Three rules of the record:

- **Tokens are not invented.** If the command did not report them — the record says "tokens not
  reported", not 0. If the provider named `reasoning_tokens`, the record separates thinking from the
  answer: "17 402 thinking, 326 answer" is a fact that shows where the room went.
- **Money is not invented.** No price — "cost not reported" (not "free").
- **Zero is a number.** "There was no model" is written in words, not as a zero in the cost column.

## The reference adapter

`bin/pantheon-executor` is a minimal implementation of the protocol over an OpenAI-compatible endpoint
(DeepSeek by default). It reads the task, puts the declared paths and the files from them into the
prompt, asks for one diff, extracts it from the answer and prints JSON with tokens and price.

Settings — only through the environment, the key never reaches the repository:

| Variable | What it sets |
|---|---|
| `PANTHEON_MODEL_KEY` or `DEEPSEEK_API_KEY` | the key |
| `PANTHEON_MODEL_URL` | endpoint, default `https://api.deepseek.com/chat/completions` |
| `PANTHEON_MODEL` | model, if the profile did not name it |
| `PANTHEON_MODEL_MAX_TOKENS` | ceiling when the box did not compute the room (direct call), default 4096 |
| `PANTHEON_MODEL_PRICE_IN`, `PANTHEON_MODEL_PRICE_OUT` | dollars per million tokens; without them the price is unknown |
| `PANTHEON_MODEL_THINKING` | `disabled` — ask the endpoint not to spend the room on thinking; by default the provider's behavior; measurement E showed that globally this does not help |

Prices for `deepseek-flash` in this project are already declared in trajan's examples: 0.30 $ per million
input and 1.20 $ per million output (peak, verified 2026-11-23,
`https://api-docs.deepseek.com/quick_start/pricing`). The same numbers suit the variables above.

Enabling in the box:

```bash
cp ~/pantheon/castra/trajan/persona/executor.toml.example \
   ~/pantheon/castra/trajan/persona/executor.toml
# in the file: command = "/home/ubuntu/pantheon/bin/pantheon-executor"
PANTHEON_MODEL_KEY=… PANTHEON_MODEL=deepseek-flash \
PANTHEON_MODEL_PRICE_IN=0.30 PANTHEON_MODEL_PRICE_OUT=1.20 \
./bin/pantheon dispatch trajan --task mandata/t-2.toml
```

## The executor inside the box

The box has its own agent: `pantheon up` starts `gateway run` in the container; the profile
(`persona/SOUL.md`, copied to `cella/` on first start) and the model are part of the box. Then the
executor becomes `bin/pantheon-executor-container`: it turns the task into one prompt, calls `hermes -z`
inside the container, takes the diff and **the agent's own bill** (`--usage-file`: input, output, cache,
cost estimate). The project inside the container is mounted read-only, so the agent physically cannot
write to it: edits go to a throwaway copy, and Caesar applies them on the machine.

The model key is the box's secret: `cella/.env`, mode 600, outside git; `up` writes it from the caller's
environment. The key does not get into the compose file (and cannot: `sudo` clears the environment).
`up` seeds the agent's first config as the owner of cella: a `config.yaml` written by root survives the
container start, and then the agent's backup fails with `Permission denied` on the first answer.

A live run on someone else's project (`click#2847`, 2026-11-26) added two things to the prompt. At first
only the box ran checks (tests, types) after the answer, not the agent: the container had no project venv
or pytest, and attempts to run someone else's suite burned the call's room — the first run was killed at
300 s, although the agent found the edit in a minute. **Since 2026-11-26 (ADR-051) self-checking is
allowed:** `up` installs the tools without which the project's suite is red for an environment reason
(`less`), the card names the working command, and the agent runs it in its copy of the project in
`/opt/data/work/` — the gates still decide by their own run. Measurement on the first two tasks of the
series: 1.47¢ and 0.43¢ from the first answer versus 2.58¢ (two attempts) and 0.74¢ without
self-checking.

**Working copy: git takes the diff, not the model** (ADR-080). Until 2026-11-28 the agent received the
project read-only and **dictated** the diff in its answer: it counted lines itself, escaped quotes
itself. A measurement on a complex task (`t-20261128-dedupe-formats`) showed the price: the first answer
at 4.05 ¢ did not apply (`uspacy.py: patch does not apply`), and in the run before it the diff was
truncated and corrupted by escaping (`\u2018` instead of a character). Now, before the call, the box
takes a **throwaway copy** of the project (`git clone` into `cella/work/<task>-<call>`, inside the
container — `/opt/data/work/...`), tells the agent its path and asks it to edit files rather than write a
diff. The copy is based not only on the commit but on **the tree as it is now**: applied steps of
previous calls sit in the project without a commit, and `git clone` does not carry them. Therefore the
box takes the project's change as a patch (`git diff HEAD --binary`), transfers new files by name,
applies it in the copy and commits it as its base — otherwise the second step would write a diff against
a file the project no longer has, and the gates would refuse with `patch does not apply` (exactly what
happened on `t-20261128-money-thousands-3`). After the answer the box does `git add -A` and
`git diff --cached HEAD` **in the copy**: only this call's edit gets into the diff — new files too
(otherwise a task with a new test would arrive as half), and git counts the line numbers. This diff is
the executor's answer; then everything is as before — Caesar's gates apply it to the real project,
checks, verdict. The copy is deleted after the change has been read, the project stays read-only, and
the gates are the only ones that write to it. The architect works without a copy and still answers with
a diff in the answer.

**The box's environment: three defects found by measurement.** A bare agent in the same container could
not get a green suite with any edit, and there were three reasons, each verified separately
(`pilot/bare-honest/`). The 512 MB memory ceiling killed the turn by OOM after 20 s: the gateway and the
agent CLI take ~370 MB, the kernel killed `hermes`, and the same "Gateway disconnected" broke calls in
the series; now the box declares the ceiling itself: `mem_limit` in `castrum.toml`, `1g` by default and
`3g` for `docflow` (ADR-050, ADR-079). The image has no `less`, so 24 pager tests are always red — the
box does not notice this, its gates run the suite on the host, while a measurement inside the container
does. And `.venv` in the profile copy is built on Python 3.12, while the system one in the container is
3.13: `.venv/bin/python -m pytest` says "No module named pytest"; you can work through
`PYTHONPATH=src:.venv/lib/python3.12/site-packages`.

**The bill of a failed call.** `--usage-file` is written when the turn ended normally; a killed or
truncated turn leaves no file, and previously such a call was charged at the box's ceiling — like the
most expensive task, not like what it cost. Now `bin/pantheon-executor-container`, on a non-zero exit
code, a timeout and an answer without a diff, reads the bill from the same usage file, and if there is
none — from the agent's own session database (`cella/state.db`, table `session_model_usage`; rows
started by this call are taken). The found price goes into the answer in the `usage` field with
`billing_status = billed`, and the guard counts the fact, not the ceiling; if nothing was found — still
`unknown`, and the ceiling remains an honest upper bound.

**The environment card.** `persona/environment.md` — stable facts about the project (paths, check
commands, interpreter, invariants) that do not change from task to task. The executor reads it from the
host and puts it at the start of the prompt, before the task; the first 12 characters of its hash go into
the record's notes (`environment card <hash>`), so it is visible which card a run went with. The point is
twofold: the agent does not have to obtain the same thing again (in the bare-agent measurement this cost
83 seconds), and the common prompt block is the same for all the box's tasks and can stay in the provider's
cache. The card is memory about the environment, not about the task: the history of edits lives in the
archive and comes as a separate block below. The card also reaches the architect (`role = "architect"`):
the project map — layers, entry points, invariants — lives in it too, so that analysis starts from
already named facts rather than from reading the tree.

**The context package.** Before the task the executor receives a block assembled by code, not by search:
the frame the task stands on, and **one line of consequence** — how many recorded changes concern these
paths, which of them is the latest (task, verdict, `subject`) and that canceling a recorded decision is the
owner's business. All this is limited to 600 characters: a long subject is cut by word, not dragged in
whole. Addresses, reasons and the whole selection — which records matched, which did not fit — remain in
the package JSON, where a human reads them; they do not go into the prompt.

Why a line, not a list. Until 2026-11-26 the block printed up to six record lines with each one's address
and file path. A measurement (`pilot/context-block/`) showed: over six live runs not one opened a single
record, and on a task canceling a recorded decision, the answer with this list and without the block
matched byte for byte. The list was a pointer into the void: the model reads git, and the commit message
already holds the task number, verdict and subject. Therefore the block now names the decision instead of
listing files, and costs about 110 tokens instead of 640. Second pass on the same task: the line was read
and named in the reasoning ("Context history: t-… (pass)"), the edit was the same as without the block,
and the price of the turn with 110 tokens differs from the price without the block within the model's
variance. The line's unique value is history that is not in git: stopped and returned attempts.

## Boundaries named explicitly

- **The port for the agent is not published**: the gateway listens on a loopback address inside the
  container, only `docker exec`/`docker compose exec` is exposed to the outside — that is enough for the
  executor, but not for a browser. Public access to the agent is a separate decision.
- **The "did not write itself" check is by git.** A project not under git — a warning in the record, not
  quiet confidence.
- **One diff per call.** There is no streaming output and no tools: the command reads the project and
  answers, and the box decides whether to ask again (`steps`) or live with the answer (`one-shot`).
  Arbitrary model commands are not allowed: we have no sandbox that would hold a write past the gates.
- **The command is trusted in one sense:** it may read the project. It may not write, and this is
  checked, not promised.
- **A CLI on a subscription** (`claude -p`, `codex exec`) is a separate adapter of the same protocol;
  then the budget is counted in attempts and minutes, and the record honestly says "the model is not
  ours, the vendor's limits". Decided after the MVP, stage 3 of the roadmap.

## Checking the check: `pantheon preflight`

A repair task is real when its `repro` fails on the base. `pantheon preflight <box> --task
<file> [--fix <ref>] [--json]` checks this before paying for the model: it runs the same command on the
working tree (must fail) and, if `--fix` is named, in a separate worktree of that commit (must pass). It
writes nothing: no record, no contract, no event — a criterion error must not cost money and leave a
trace that is later read as work.

- The base tree is the working one, not the commit: this is the tree the model will be asked about.
- `--fix` — the commit considered the correct fix (usually a fix from the tracker). The "fails before,
  passes after" check rejects a criterion that describes the wrong defect or cannot be satisfied.
- A worktree is the commit, not the working tree: there are no untracked files in it. The project's
  virtual environment is linked with a symlink so that the check runs with the project interpreter.
- Refusals: no `repro` or an unknown `--fix` — a call error (code 2); the check is green on the base or
  does not pass on the fix — a refusal (code 1) with a reason. Code 0 — the criterion is alive.
- Preflight does not replace `dispatch`: it checks the criterion, not the task, and writes nothing.

## Mutation audit: `pantheon mutate`

A check can be green and still not see what it must protect. `pantheon mutate <box> --file <audit>
[--json]` answers this question before a leaked bug answers it: a break is named by a human, applied to a
copy of the tree, and the check either turns red or admits its blindness. No model is called, no money is
spent.

- The declaration is a file: `check` (the check's argv), optional `task` and `why`, and `[[break]]` with
  `path`, `old`, `new`, `why`. An unknown key is an error: a declaration nobody will read is garbage.
- The tree is the same one `dispatch` would judge: HEAD, the working diff and untracked files not caught
  by ignore, in a throwaway worktree; the project's venv is linked with a symlink. The base check must
  first be green, otherwise the audit refuses: a red check cannot notice anything.
- Each break — its own copy of the tree. The answer: `noticed`, `blind`, `not-applied` (the line is not
  in the tree), `invalid` (the break does not compile — a red would be a lie), `timeout`.
- Bytecode and tool caches in the copy are wiped: otherwise a break of the same size in the same second
  of mtime leaves an old `.pyc`, and the check "passes" on broken code.
- This is an audit, not a gate (ADR-048): a surviving break does not return the task, does not change the
  verdict and is not run on every edit. Every run writes a record to `tabularium/mutatio/` — the break's
  address, outcome and reason; task records are not affected.
- Ceilings: up to 10 breaks and 300 s for the reading; what did not fit is named as a number, not lost.
