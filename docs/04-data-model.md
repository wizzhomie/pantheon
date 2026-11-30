# 04. Shared Data Model

## Rules

1. **One owner per object.** The owner is the one who creates and changes; the rest read or get
   an excerpt.
2. **Identifiers are derived, not chosen.** A change to an object produces a new id, not "the same
   one but different"; an id is never reused.
3. **Every claim references evidence.** A record without a reference is either marked as an opinion or
   not accepted.
4. **Schemas are versioned.** A component refuses to read someone else's version instead of guessing.
5. **Files in the repository are the project's truth; records in the box are the history of work.** No copies between
   them: only references.

## Entities

| Object | Key fields | Owner | Where it lives |
|---|---|---|---|
| `Box` | name, repository path, image tag, budgets, created | human | `castrum.toml` |
| `Requirement` / `Invariant` | id (`R1`, `I2`), title, status (`approved`/`proposed`/`superseded`), checks | project (file), checked by Trajan | `.trajan/context.toml` |
| `ArchModel` | modules, allowed dependencies, layers, invariants, `baseline`/`target` | Aurelius (by human decision) | `.pantheon/architecture.toml` |
| `ArchViolation` | rule, path, evidence, date | Aurelius | registry event |
| `Decision` | `ADR-NNN`, title, status, alternatives, consequences | Aurelius | `docs/adr/` in the repository |
| `Campaign` | id, intent, frame, mode (`manual`/`auto`), attempt ceiling, acceptance, budget, steps; file fingerprint | Augustus | `.pantheon/expeditiones/<id>.toml` |
| `Step` | id, goal, kind, role, paths, expected result, dependencies, cents ceiling | Augustus (plan) | inside the campaign |
| `Acceptance` | id, wording, step, whose verdict covers it | owner and Augustus | inside the campaign |
| `CampaignState` | which steps are closed, verdicts, cost, attempts and stop of each step, plan fingerprint | Augustus (writes), code (reads) | `tabularium/expeditio/<id>/state.json` |
| `Retry` | allowed/stop and one reason: verdict reason, attempt ceiling, budget, recorded stop | code | computed for `pantheon campaign` and `step --retry` |
| `Run` | a campaign run by the runner: attempts in order, what closed, cost, stop reason, verdict, plan fingerprint | code (writes), human reads | `tabularium/expeditio/<id>/run-<time>.json` |
| `CampaignVerdict` | `ready` / `in progress` / `incomplete` / `complete` / `over budget`, reasons | code | computed from the plan and state |
| `Task` | `t-<date>-<slug>`, goal, short line for the commit (`subject`), declared scope (paths + kind), done criterion, budget (`max_cents` — a sum for the whole task, not per attempt; `max_seconds` — per call), call ceiling (`max_steps`), named records (`records`), reproduction (`repro` — the task's input as a separate check, the model does not see it), visible check (`self_check` — what the model reads; issues no verdict), change shape (`shape` — patch/file/multi, sets the scale of the edit: `max_changed_lines`, `max_files`; the box computes the call room from the budget), `parent` and `why` — for a successor: whom it replaces and why | Augustus | `mandata/<id>.toml` |
| `Amendment` | parent, successor, reason and the difference in paths, budget and call ceiling; the parent has a list of successors | Augustus (`pantheon amend`) | `tabularium/<id>/amendment.json` + `amendments.json` at the parent |
| `Parked` | task, reason and time; the task remains readable but is not started | Augustus (`pantheon park`) | `tabularium/<id>/parked.json` |
| `Contract` | task id, allowed paths, forbidden actions, tools, timeout, budget, expected result, whether approval is needed | Caesar | `mandata/<id>.contract.toml` |
| `Attempt` | `<task>/<n>`, executor, start/finish, code, cost, artifacts; `self-check.json` — the result of the visible check next to the attempt | Caesar | `tabularium/<task>/<n>/` |
| `Step` (engine) | `turn` (call number in the task), status (`applied`/`refused`/`done`/`failed`/`out-of-shape`/`repeated`), attempt number, `check` (status, code, tail of the visible check), refusal reason | Augustus | `tabularium/<task>/proposal-<n>/step.json` |
| `Call` (executor's answer) | `status` (`ok`/`failed`/`truncated`/`incomplete`/`insufficient-budget`/`over-budget`/`done`), `finish_reason`, `billing_status` (`billed`/`not_billed`/`unknown`), `max_tokens` (call room), `truncated`, `usage` (`prompt_tokens`, `completion_tokens`, `reasoning_tokens`, `answer_tokens`, `cost_cents`, `seconds`) | executor (adapter), Augustus | `tabularium/<task>/proposal-<n>/proposal.json` |
| `Reverted` | numbers of attempts rolled back before a `resume --retry`, and the number of the last step (`after_turn`): below them attempts are not committed or checked, and steps do not get into the new run's history | Augustus | `tabularium/<task>/reverted.json` |
| `Change` | diff digest, base commit, touched paths | Caesar (from the attempt) | `tabularium/<task>/<n>/change.json` |
| `VerificationRun` | run id, plan, checks, findings, verdict, digests of policy/context/model | Trajan (trajan) | `tabularium/<task>/verify-<id>/` |
| `Finding` | `F1`, status (`confirmed`/`unverified`/`ambiguous`/`false-positive`), importance, evidence, requirement | Trajan | inside `report.json` |
| `Verdict` | `pass`/`pass_with_conditions`/`hold`/`inconclusive`, reasons | Trajan | inside `report.json` |
| `Frame` | model, path policy and requirements as one fingerprint; what is missing | code (reads) | `.pantheon/`, `.trajan/context.toml` |
| `Approval` | frame fingerprint, files, who accepted and why, base commit | human | `tabularium/forma/approval-<at>.json` + `frame.approved` event |
| `RecordDigest` | fingerprint, count, records (task, address `<task>/<time>`, kind, verdict, touched paths), what did not enter | code (writes), human reads | `tabularium/commentarii/digest.json` |
| `ContextPack` | frame with fingerprint, selected records and reasons (paths or address), pointers, character budget, what remained overboard | code (writes), executor reads | `tabularium/<task>/fascis-<at>.json` |
| `Budget` | task/box ceiling (`max_cents` — sum, `max_seconds`), spent by records; call room is derived from the remainder and the model price | Augustus | `castrum.toml` + events |
| `Event` | `e-<date>-<number>`, type, time, references, actor | all (write), Augustus reads | `fasti/<date>.jsonl` |
| `OutboxEntry` | task, verdict, decisions, open questions, cost | Augustus | `acta/<date>-<task>.md` |

## Identifiers

| Object | Format | Why so |
|---|---|---|
| box | project slug | matches the directory, moves without edits |
| task | `t-20261124-fix-vat-rounding` | the date and the meaning are visible in the registry without decoding |
| attempt | `t-…/2` | the attempt number is part of the budget and the history |
| verification run | as trajan issues it: `<timestamp>-<policy>` | matches the reports that already exist |
| event | `e-20261124-0042` | monotonic within a day, glues into history |
| decision | `ADR-012` | a number once, it cannot be reused |
| finding | `F1` | already accepted in trajan; requirements — `R1` |

## Relations

```
Task 1—1 Contract 1—n Attempt 1—1 Change 1—n VerificationRun 1—n Finding
  │                    │                          │
  └────────── Event ───┴──────── Budget ──────────┘
Decision ── ссылается на Requirement и ArchModel
OutboxEntry ── ссылается на Task, VerificationRun, Decision
```

## What is not stored

- Threads of correspondence with the agent. The registry has the task, contract, attempt and result; the conversation stays in the
  component that conducted it (with Augustus — its sessions), and it can be referenced, but not copied.
- The bodies of prompts and model answers. Hashes and metadata — yes, bodies — no: otherwise the box turns into a
  warehouse of someone else's data.
- Duplicate copies of requirements and ADRs. Only id and path.
