# trajan

[![ci](https://github.com/wizzhomie/pantheon/actions/workflows/ci.yml/badge.svg)](https://github.com/wizzhomie/pantheon/actions/workflows/ci.yml)

**Independent verification for AI-assisted development.** You hand it a change — a commit, a diff,
a dataset run — and it returns findings and a verdict backed by evidence it collected itself, not
by what the coding agent said about its own work.

*[Читать по-русски →](README.ru.md)*

> **Where the project is right now.** The verification contour is built and measured: deterministic
> checks with statuses and artifacts, a reviewer whose claims are anchored to the code they name, a
> verdict computed by code, and a held-out benchmark of 25 cases, run live and repeated four times.
> What it refuses to do is claim safety it cannot prove: an unchecked claim stays `unverified`, and
> "no evidence" is `INCONCLUSIVE`, never `PASS`.

---

## Start in three commands

```sh
pip install "git+https://github.com/wizzhomie/pantheon@main#subdirectory=trajan"
trajan init
trajan verify
```

`init` reads the repository and writes `.trajan/policy.toml` from the checks it already has
(pytest, ruff, mypy, black, flake8, and their Node, Go and Cargo equivalents). `verify` runs
those checks and decides a verdict in code. No model, no API key, no network of its own.

The real output on a small repository with one pytest test — the whole run, not a cleaned-up
excerpt:

```text
$ trajan init
wrote .trajan/policy.toml from the tools it found: pytest
next: trajan verify --repo .

$ trajan verify --repo .
20261205T062840-trajan-default: 1 checks in 0.3s -> <repo>/.trajan/runs/20261205T062840-trajan-default
  passed         tests
verdict: PASS
  checks-passed: every required check passed and nothing was left unresolved
report: <repo>/.trajan/runs/20261205T062840-trajan-default/report.json
        and <repo>/.trajan/runs/20261205T062840-trajan-default/report.md
```

> **Warning.** `trajan verify` runs the commands the policy declares, which means it executes
> code from the repository under test: its tests, its linter, its type checker. Run it where you
> would run those anyway, in the environment where they are installed, and read the policy
> before the first run — it is the project's file, not trajan's.

## Why

An AI agent finishes a task and reports: done, tests pass, requirements met, no regressions.
None of that is evidence. The failure modes are boring and expensive:

| Claim | What actually happens | Cost |
|---|---|---|
| "Tests pass" | they pass on a subset, or were weakened to pass | a regression ships |
| "Done" | the happy path is done, the edge cases are not | found by a user |
| "Requirements met" | something plausible was built, not the requested thing | rework |
| "No regressions" | nobody ran the paths that regressed | incident |
| "Architecture respected" | the layer was imported directly, tomorrow it is load-bearing | slow rot |

The principle this project is built around:

> **AI-generated claims are not verification evidence.**

Tool output, reproducible checks and findings that can be re-derived are evidence. Text is not. A
verification system has to get its own access to the data, run the available tools itself, and
conclude from what it saw — including saying "I could not check this".

## What it is / isn't

| It is | It isn't |
|---|---|
| An independent verification loop around a project: context → plan → evidence → findings → verdict | A coding agent, an IDE, or a CI platform |
| A library and a CLI (`pip install` from git today; the distribution is `pantheon-trajan`, not on PyPI yet) | A service, a dashboard, or a multi-tenant platform |
| A universal core: the same mechanics for any repository | A collection of hardcoded rules about specific projects |
| Measured against planted defects, with its own evaluation loop | A prompt library, or a wrapper around one vendor SDK |

Deliberately out of scope: writing or changing the verified project, autonomous self-improvement,
reimplementing static analyzers that already exist, and any "run everything by default" mode —
verification is selective and budgeted by design ([why](docs/roadmap.md)).

## How it works (target)

```mermaid
flowchart LR
    R[request<br/>commit · diff · dataset] --> P[plan<br/>what to check and what it costs]
    P --> D[deterministic tools<br/>tests · lint · types · custom]
    D --> C[context<br/>requirements · invariants · milestones]
    C --> V[independent reviewer<br/>diff + evidence]
    V --> F[findings<br/>file · line · quote · severity]
    F --> D2{verdict by code}
    D2 -->|PASS| OK[ship]
    D2 -->|WITH CONDITIONS · HOLD · INCONCLUSIVE| HU[human decides]
    OK --> REP[report: what ran, what it cost, what was not checked]
    HU --> REP
```

1. **Context.** What this project is, how it is built, what it promises, what must not break.
2. **Plan.** Cheap deterministic checks first, money spent only where they leave a question.
3. **Evidence.** Every check produces a structured result with captured output; a check that did
   not run is `error` or `not applicable`, never `ok`. Checks run under the resource ceilings the
   policy declares, and the report calls those ceilings — not isolation.
4. **Review.** A model reads the diff and the evidence and proposes findings — but each finding
   must be anchored: the file exists, the line is in range, the quote is verbatim on that line.
   A finding that fails the anchor is reported as unverified, not silently dropped. An optional
   second reader (`--second-look`) reads the claims before the anchor and drops the ones it cannot
   stand behind; a dropped claim stays in the report as `false-positive` and cannot block.
5. **Verdict.** The code computes it from gates, evidence and policy — never from a score the
   model produced: `PASS`, `PASS WITH CONDITIONS`, `HOLD`, `INCONCLUSIVE`.
6. **Report.** Scope, checks, findings, evidence, limitations, what was skipped and why, what it
   cost.

## Two levels: core and project

The core knows how to verify; it knows nothing about your project. Knowledge about the project
lives in the project itself, in `.trajan/`: profile, architecture baseline and target, milestones,
requirements, invariants, verification policies. It is committed with the code and reviewed like
the code, because it goes stale at the same speed. Trajan stays a tool, not a store of other
people's projects.

Verification modes (`pre-commit`, `change review`, `feature evaluation`, `architecture review`,
`security audit`, `regression`, `dataset evaluation`, `full audit`) are **data**: each is a policy
file naming mandatory gates, depth and cost ceiling. The code path is one.

## Selective and budgeted

There is no mode that runs everything. A run starts from a request and a budget, and the plan
orders work from cheap to expensive: project commands (tests, lint, types) cost seconds and no
tokens; the reviewer costs money, so it gets the changed files and the evidence, after the
deterministic tools have spoken, and only if there is still a question. When the budget runs out
before the questions do, the verdict says `INCONCLUSIVE` — never a quiet `PASS`. The report lists
what was not checked and why; a second run on the same inputs is cached.

A check can also say what it guards: `when_paths` makes it a gate for part of the repository, so a
change to `app.py` does not pay for the migration guard. The plan is built from the change, every
check that was not selected is listed with its reason, and a run with **no** change plans
everything — an unknown change may touch anything, and a cheap plan that drops a gate is not cheap.

## What runs today

The table below is the honest part: what is built, what it does, and how to see it work. The
evaluation core provides the evidence and the ability to measure the loop itself; the verification
engine turns that evidence into a verdict.

| Piece | What it does | Proof |
|---|---|---|
| Deterministic checks | required fields, formats, ranges, cross-field rules, quoted evidence, PII, refusals, duplicates | 9 built-in checks, extendable by config or code |
| Independent judge | a model scores a data-driven rubric; **the code** recomputes pass/score from weights | judge cannot grade itself |
| Bounded loop | structured feedback, at most N attempts, cost and latency budget, escalation with a reason | every step recorded in the trace |
| Preset as a file | schema, checks, rubric, prompts, limits, prices, report — one `trajan.toml` | config and code build the same preset, fingerprint-tested |
| Offline regression | dataset → run → scoring → metrics → report → diff of two runs | comparable only with matching hashes |
| Reproducibility | committed cassettes replay a live run with no key and no bill | `make replay` |
| Project profile | reads a repository from disk — languages, package managers, test/lint/type commands, entry points — with no model and no network | `trajan inspect`, deterministic and digest-stable |
| Command execution | runs the project's own checks — argv only, whitelisted environment, timeout, budget — and keeps stdout/stderr as artifacts | `trajan run`; a missing tool is `not_applicable`, not a pass |
| Resource limits | every check runs under a memory and file-size ceiling from `[sandbox]`, and the report states in the same breath what is *not* isolated: the network and the file system | `make verify` on this repo; a check over the ceiling is named as that, and a platform that cannot apply limits refuses to run the check ungated |
| Independent reviewer | a model reads the diff and proposes findings; the anchor confirms only a file in the change, a line that exists, and a verbatim quote | `trajan verify --diff ... --reviewer ...`; an unverified finding never blocks |
| Second reader | one more call checks every claim against the change and drops the ones its own reasoning refutes — the failure mode prompt wording cannot fix; a dropped claim becomes `false-positive`, stays in the report, and is counted in the tokens | `--second-look`; off by default because it doubles the review call; `make verify` and the demo runs stay one call per review |
| Dev set | a second suite of thirteen changes, disjoint from the holdout, where tuning is allowed: prompt rules and pipeline steps are changed because of what it shows, and the holdout is measured afterwards | `make bench-dev` and [`examples/devset`](examples/devset/README.md); the second reader was born here — the holdout's one false alarm became a condition |
| Review cache | a review already paid for is reused only when the question is byte-identical — prompt, model, temperature, token ceiling — and the report says the answer is cached | a second run on the same change calls no model; `--no-cache` forces a fresh one |
| Project knowledge | requirements, invariants, milestones and the architecture baseline/target in `.trajan/context.toml`, each with `approved` / `proposed` / `superseded` | `trajan context --check`; only approved items bind |
| Orchestrator | one request (policy, change, reviewer, budget) becomes one stored run, and the run can be read back and explained | `trajan verify --request request.toml`, `trajan show <run>` |
| Traceability | each approved requirement or invariant is traced to its checks, the findings that cite it, and one of four states: covered, failed, not-run, unchecked | a `## Traceability` section in every report; the reviewer may only cite approved ids; the demo's live run has finding `F1` citing `R1`, and the row is `failed` for both reasons |
| Plan under the change | a check can declare the paths it guards; a run plans it only when the change touches them, and the report says why it did not run | `make plan-demo`: the SQL gate is not selected for an `app.py` change |
| Findings and verdict | failures become structured findings; four verdicts computed by code from the checks, with the reason for each | `trajan verify`; `HOLD` is exit 1, `INCONCLUSIVE` is exit 2 |
| Verification report | verdict, reasons, every check with its evidence, findings, and the list of what was **not** checked | `report.md`, rendered from `report.json` |
| Evolution of the rules | reads the decided runs, proposes making an optional check required, and re-decides past verdicts with the same `decide()`; an accepted rule is a file in the project, the policy is not rewritten | `make evolve-demo`: three runs, a proposal, `HOLD` after approval |
| Holdout bench | a fixed suite of changes whose verdict is written down before the run: planted defects must be held, clean changes must not be, and a miss is counted apart from a false alarm; five cases carry defects only a reviewer can see, and four carry changes with nothing wrong | `make bench`: 3 of 3 checks-layer defects held, 0 of 4 clean changes held, no model call; live `--layer all --second-look`: 3 of 3 held, 5 of 5 reviewer cases detected, 0 of 4 clean changes held, one of them with a condition the `Result:` line names |

```bash
trajan inspect --repo . --write            # describe the repository: stack, checks, layout
trajan context --repo . --check            # what the project promises, and the links to checks
trajan run --repo . --policy .trajan/policy.toml   # run its checks, keep the evidence
trajan verify --repo .                     # run, decide a verdict, write the report pair
trajan verify --repo . --diff change.diff --reviewer trajan.review.factory:from_env  # + review
trajan verify --repo . --diff change.diff --reviewer ... --second-look  # + a reader for the claims
trajan verify --repo . --request request.toml      # the same, described in a file
trajan show .trajan/runs/<run id>                  # explain a stored run, run nothing
trajan bench --suite examples/holdout --reviewer trajan.review.scripted:from_env  # holdout the contour is graded on
trajan bench --suite examples/devset --reviewer ...        # the suite tuning is allowed on
trajan learn --repo .                      # what the recorded runs argue should change, and why
trajan learn --repo . --approve <id> --note "why"     # record the decision on a proposal
trajan init                                # write .trajan/policy.toml from the tools it finds
trajan init --dir ./qa --eval              # also the eval starter, config plus a one-case dataset
trajan check --config trajan.toml          # validate config and dataset, run nothing
trajan eval  --config trajan.toml --out reports/guarded.json --markdown reports/guarded.md
trajan record --config trajan.toml         # live model, answers written to the cassette
trajan replay --config trajan.toml         # same numbers from the cassette, free
trajan compare a.json b.json               # what changed between two runs
```

`trajan run` and `trajan verify` execute the commands exactly as the policy writes them. The
policy in this repo expects the checkout's `.venv/bin` on `PATH`, the same assumption the Makefile
makes with `PYTHON=.venv/bin/python`.

`trajan verify` is the first end-to-end pass of the loop: it runs the policy, turns failures into
findings, computes the verdict in code, and writes `report.json` + `report.md` into the run
directory. The exit code is `0` for `PASS` / `PASS WITH CONDITIONS`, `1` for `HOLD`, `2` for
`INCONCLUSIVE` — a pipeline can stop on it without parsing prose. On this repository, `make verify`
gives `PASS` with three checks in a few seconds, under the limits its own policy declares, and
without a model call.

## The exit code is the contract

| Verdict | Exit | What a pipeline does |
|---|---|---|
| `PASS` | `0` | green |
| `PASS WITH CONDITIONS` | `0`, plus a warning on stderr | green with a follow-up; the report names it |
| `HOLD` | `1` | red: a required check failed |
| `INCONCLUSIVE` | `2` | red by default: the run could not answer |

`INCONCLUSIVE` is not green on purpose. A run whose required checks did not run — a missing tool,
a budget that ran out, a reviewer that failed — has no evidence, and a green badge would be the
claim this project exists to refuse. `--allow-inconclusive` exists for the pipeline that wants that
trade knowingly, and the command says so in its warning.

## In CI and in the editor

Three surfaces, one CLI: each of them only calls `trajan verify` and reads its exit code. None of
them carries a verification rule of its own.

### GitHub Actions

[`action.yml`](action.yml) is a composite action: it installs the package, writes a starter policy
when the repository has none, runs `trajan verify`, and puts the verdict and the report into the
job summary. No secrets — the deterministic layer only.

```yaml
name: trajan
on: pull_request
permissions:
  contents: read
jobs:
  verify:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: wizzhomie/pantheon/trajan@main
```

`allow-inconclusive: "true"` and `paths:` (the changed files, so `when_paths` gates are planned
against the change) are the two inputs worth passing.

The action uses the Python the job already has: it does not run `actions/setup-python` itself,
because switching interpreters after the project's dependencies were installed is how a check
ends up in an environment where its own test runner is missing. Set up Python and install the
project's deps first, then use the action.

A real run — a temporary public repository, the workflow above, then one commit with a broken
assertion on purpose:

```text
20261205T064521: 1 checks in 0.0s -> .trajan/runs/20261205T064521-trajan-default
  passed         tests
verdict: PASS
  checks-passed: every required check passed and nothing was left unresolved

# the next commit, one assertion changed from == 4 to == 5:
  failed         tests  (exit 1, expected 0)
verdict: HOLD
  check-failed: required check tests failed: exit 1, expected 0
```

### Claude Code — a stop gate

The plugin in [`claude-plugin/`](claude-plugin/) registers one `Stop` hook: when the agent tries to
finish its turn, the hook runs `trajan verify` in the project and reads the exit code. On `HOLD` or
`INCONCLUSIVE` the turn continues with the verdict as the reason; on `PASS` it ends.

```sh
claude --plugin-dir /path/to/pantheon/trajan/claude-plugin
```

Without the plugin, the same hook is a fragment of `.claude/settings.json`:

```json
{
  "hooks": {
    "Stop": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python3 /path/to/pantheon/trajan/claude-plugin/scripts/stop.py",
            "timeout": 900
          }
        ]
      }
    ]
  }
}
```

The hook returns at most three times (`TRAJAN_HOOK_MAX_RETURNS`), then lets the turn end and says
so in the transcript: a defect the agent cannot fix must not become an infinite loop. The counter
lives in the user's cache, keyed by project and session, and resets when `trajan verify` passes.
This is a **soft barrier**: it happens after the model has already spent the tokens, it can be
bypassed, and it does not replace the gate in CI.

Run live on 2026-12-05 (Claude Code 2.1.337, haiku, a project whose test fails on purpose): the
agent reported the failure and tried to finish, and the turn did not end — the transcript carries
`Stop hook feedback: trajan verify says HOLD … 1 checks … failed tests`, with the run directory it
can open. It tried once more, was returned once more, and after the second return the hook let the
turn end and said so (`trajan: HOLD after 2 returns; allowing the turn to end`). The agent read the
report and quoted it back: the block is a verdict with evidence, not a blind refusal. The session
cost 0.8 ¢.

### pre-commit

The hook at the repository root runs `trajan verify` through the project's own environment
(`language: system` on purpose: the project's pytest and linter are the ones the policy names):

```yaml
repos:
  - repo: https://github.com/wizzhomie/pantheon
    rev: <commit sha>          # pin it; a moving ref is not a gate
    hooks:
      - id: trajan
```

The hook writes its evidence into `.trajan/runs/`; add that directory to `.gitignore` (or commit
the reports deliberately, as this repository does), otherwise pre-commit reports the new files as
a modification the hook made.

`trajan learn` is the other half: the loop not only verifies, it proposes **what** to verify. It
reads the decided runs, finds an optional check that failed in runs that shipped anyway, and
re-decides those same runs with that check required — same verdict code, same recorded evidence.
Nothing is executed and nothing is spent. The proposal is data: what would change, which runs
justify it, how many verdicts it would have stopped. Only a human can accept it: `--approve`
writes a file in the project, and `policy.toml` stays as its author wrote it. Details in
[`docs/roadmap.md`](docs/roadmap.md), and the demo is
[`examples/evolve_demo/`](examples/evolve_demo/README.md).

### Example 0 — a claim the verdict does not believe (HOLD)

A tiny invoice module with a planted defect: it ignores `Item.quantity`, so the happy path looks
right and one of the project's own tests fails. `make verify-demo` runs the policy, gets exit 1 from
the test suite, and produces [`reports/verification_demo/report.md`](reports/verification_demo/report.md)
— verdict `HOLD`, one reason, one blocking finding, and the failing assertion kept as an artifact.
No model was asked whether the tests pass: the exit code is the evidence. The project also states
its own requirement, so the same report carries a traceability row: `R1` is `failed`, with the check
that failed and — in the live run of the same demo — the finding that cites it. The demo project is
[`examples/verification_demo/`](examples/verification_demo/README.md).

### Example 0b — the reviewer on its own commit

On 2026-11-23 the reviewer read the diff of the commit that introduced it: four proposals, all
four quotes confirmed by the anchor, and three of the four were real problems in code written
minutes earlier — a byte ceiling counted in characters, a path comparison without normalisation,
and an anchor that read the working tree without asking whether the diff had shown that line. The
report is [`reports/review_self/report.md`](reports/review_self/report.md), and
[its README](reports/review_self/README.md) says what happened to each finding. A real model call,
8 827 input tokens, 4.1 s.

### Example 0c — a rule the history earned

[`examples/evolve_demo/`](examples/evolve_demo/README.md) is a project with a real defect: the
annotation promises an `int`, the function returns a `float`, the tests are green, and the type
check sees it — but that check is optional in the policy. Three real runs in `history/` all look the
same: `PASS WITH CONDITIONS`, the type check failed, the change shipped. `make evolve-demo` proposes
making it required and says which three verdicts that would have stopped. After `--approve`, the
next run over the same defect is `HOLD` — same evidence, a different rule, and the report's header
names the rule that was in force.

### Example 1 — logistics intake (32 cases)

An email → structured fields step, guarded: 59.4% correct on the first attempt, **81.2% after the
loop**, false passes 40.6% → 18.8%, $0.108 for the run. The report, the diff against the baseline
run and the cassette are committed in [`reports/`](reports/README.md) and
[`examples/logistics_intake/`](examples/logistics_intake/README.md).

### Example 2 — code review on seeded bugs (24 cases)

A reviewer that must point at the planted bug by line and verbatim quote. Cheap anchor checks
reject an invented quote, a line outside the file and a verdict that contradicts the findings, for
free, before any judge is asked. Live run: **87.5% final, 0 false passes** (12.5% before), $0.0477
for 24 cases, p50 2.9 s. This example is also the template the verification loop now uses to
validate findings: [`examples/code_review/`](examples/code_review/README.md).

### A request is a file

A run is one request: which policy, which change, which reviewer, how many tokens. The command
line can name those, or a file can:

```toml
name = "review the checkout fix"
policy = ".trajan/policy.toml"
since = "HEAD~1"                                  # or: diff = "change.patch"
reviewer = "trajan.review.factory:from_env"
instructions = ".trajan/review.md"
max_tokens = 1500
```

`trajan verify --repo . --request request.toml` stores the request inside the report, so
`trajan show` can answer "what was asked, what happened, what does it mean" months later —
without running a check or calling a model. That is the whole point of the orchestrator: a
verdict you cannot reconstruct is a sentence, not a record.

## How the two halves fit

The evaluation core does not sit beside the verification loop — it gets absorbed into it. Concrete
plan, in order:

1. A dataset run becomes a **check type** inside the verification engine: the policy names a
   dataset and a config, the engine runs it as a tool with a timeout and attaches its report as
   evidence.
2. The rubric judge becomes one of the **reviewers** — it can read a change, not only a single
   answer.
3. The loop's checks and retries become how the behaviour of a step is **measured**, which is what
   makes the verification loop itself measurable.

Nothing already built is deleted or renamed for elegance; the old modules change only when their
new role is actually used.

## Roadmap

| Phase | What | Status |
|---|---|---|
| 0 | Architecture assessment: what exists, what the gap is, decisions | done — [`docs/roadmap.md`](docs/roadmap.md) |
| 1 | Project context: profile, requirements, invariants, baseline | done — `trajan inspect` and `trajan context` |
| 2 | Verification orchestrator: request, plan, run, persistence | done — `--request` and `trajan show` |
| 3 | Deterministic engine: run project tools, capture evidence, statuses | done — `trajan run` |
| 4 | Independent reviewer: change analysis, architecture, tests, risk | done — `trajan verify --diff` with a reviewer |
| 5 | Findings, verdict, verification report | done — `trajan verify` |
| 6 | Architecture contracts and traceability | done — requirement → check → finding → verdict in the report |
| 7 | Verification evolution: proposed rules, validation, promotion | done — `trajan learn`, decisions in `.trajan/proposals/` |
| 8 | Risk-based plans, resource limits, holdout bench, mutation testing | done — plan under the change, `[sandbox]` limits, the holdout bench and its live reviewer layer, a dev set for tuning, and a second reader for claims the first one refutes (the live run's one false alarm became a condition, and the `Result:` line names it); a general mutator is deliberately outside the contour: it rewrites the tree and takes minutes, so it is a project audit, not a gate on a change; real isolation needs an environment this machine does not have, and the contour says so instead of pretending |

## Docs

- [`docs/roadmap.md`](docs/roadmap.md) — vision, principles, phases, decisions, non-goals.
- [`docs/design.md`](docs/design.md) — why the core is built the way it is, with the alternatives.
- [`docs/how-it-works.md`](docs/how-it-works.md) — the same, in plain language, step by step.
- [`reports/README.md`](reports/README.md) — the committed runs and how to read them.

## License

MIT.
