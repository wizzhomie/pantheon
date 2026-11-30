# trajan — roadmap

Vision, principles and the order of work. Technical details of the core are in
[design.md](design.md); the same picture in plain words is in [how-it-works.md](how-it-works.md).

Status: phases 0–8 are closed. Phase 8 delivered the change plan, resource limits and a holdout bench
with the reviewer layer on the whole set (3 of 3 defects, 0 of 2 false alarms). Mutation testing is
declared out of the contour's scope (why — §8), there is no real isolation: there is nothing on this
machine to build it with, and the roadmap says so outright instead of postponing it to later.

---

## 1. Vision

**trajan is an independent verification contour for the results of AI development.**

It is handed a change (a commit, a diff, a release candidate, a dataset run), and it gathers the
available data itself, runs the project's verification tools itself, reasons about the change itself
and issues a conclusion — on the basis of the collected evidence, not of the coding agent's claims.

In one sentence: **verify an AI agent's work independently and show what the conclusion rests on.**

The contour does not write the code of the project under verification and does not change it. Its
product is evidence, findings and a verdict that a human (or the next step of the pipeline) can re-check.

## 2. Principle

> **AI claims are not verification evidence.**

«The tests pass», «the requirements are met», «there are no regressions» — that is text. Evidence is
tool output, a reproducible check, a finding with a file, a line and a quote that can be re-checked.
The absence of evidence is not success: «could not verify» is a separate outcome, and it must be visible.

## 3. What the contour must do

1. **Understand the task.** What we verify: a commit, a range, a diff, a release, a dataset, a manual audit.
2. **Gather context.** Project profile, requirements, invariants, milestones, past findings.
3. **Plan.** Which checks are mandatory, which are needed by this change specifically, what it costs.
4. **Run the tools.** Tests, build, linters, types, static analysis, dependency checks, its own
   scripts, a dataset run — with a timeout and output capture.
5. **Reason about the change.** An independent reviewer reads the diff and the evidence, and proposes findings.
6. **Verify the findings.** Every finding is anchored to a file, a line and a quote; one that fails
   anchoring is not evidence.
7. **Issue the verdict.** Code computes it from mandatory gates, evidence and policy.
8. **Write the report.** What was checked, what was found, what it rests on, what was not checked and
   why, what it cost.
9. **Learn from its own history.** Notice a check that failed and did not get in the way, propose
   making it mandatory and show which past verdicts that would have changed — but change the rule
   only on a human decision.

## 4. Two levels

### Universal core

Verification mechanics: the run lifecycle, the plan, tool execution, evidence collection, the finding
model, the verdict, the report, uncertainty control. The core knows no specific project and no «correct»
architectural pattern.

### Project context

Knowledge about a specific repository: stack, component boundaries, constraints, requirements, invariants,
baseline (what exists now), target (where we are going), milestones, known problems, regression risks,
project checks. It lives **in the project itself**, in the `.trajan/` directory, is committed together
with the code and reviewed like code: knowledge ages at the same rate as code.

Trajan remains a tool, not a store of knowledge about other people's projects.

### Verification modes

`pre-commit`, `change review`, `feature evaluation`, `architecture review`, `security audit`,
`regression`, `dataset evaluation`, `full audit` are **policy profiles**, not code branches. A profile
names the mandatory gates, the depth, the budget and the plan template. The code is one; there are as
many profiles as a project needs.

## 5. Selectively and with a budget

There is no «run everything» mode. A run starts with a request and a budget:

- every check declares a price (time and a money cap);
- the order goes from cheap to expensive: project commands first, the reviewer model last and only
  over changed files;
- if the budget runs out before the questions do — verdict `INCONCLUSIVE` or `HOLD`, but not a silent `PASS`;
- the report lists what was not run and why;
- a repeat run on the same inputs is taken from cache.

The plan is built from the change. If a check declares `when_paths` («I watch `migrations/**`»), it
enters the plan only when at least one such path is touched; an unselected check is a policy decision,
not a gap in evidence, and the report lists it in the «Plan» section with the reason. A run without a
change plans all checks: an unknown change can touch anything. If not a single mandatory check was
selected, the verdict is `INCONCLUSIVE`, not `PASS`: a change outside the net of checks is not verified.
If the diff is truncated by the size cap, the plan does not narrow the set: nobody has seen the files
after the cut, and counting them as untouched would be a lie.

## 6. Findings, verdict, uncertainty

A finding is a structure: what, where (file, line, quote), how important, by what evidence it is
confirmed, which requirement it is tied to, in what status. A confirmed defect, a deterministic failure,
a verified model finding, an unconfirmed concern, an ambiguous case, a false positive and a verification
gap are distinguished separately.

Tracing (phase 6) answers the question «why», not «may I»: for every approved requirement and invariant
the report has a row with its checks, the findings that reference it, and the state `covered` / `failed` /
`not-run` / `unchecked`. The reviewer is allowed to reference only approved ids: a reference to `proposed`
is dropped with a note.

The first live run of this mechanism (2026-11-23, the diff with resource limits): the model proposed
three findings, the anchor confirmed all three quotes, and none of them named a requirement id. The
analysis showed this was a correct answer, not a failure: those findings violated no approved promise,
and one of them argued with the wording of an invariant. The second live run — on the demo with a
planted defect (`examples/verification_demo`, 2026-11-23) — gave the opposite: finding `F1` named `R1`,
and the `R1` trace row became `failed` with that finding and with the failed `tests` check
(`reports/verification_demo_review/`). The «finding → promise» link works where the promise is actually
violated and stays silent where it is not; a reference to an unapproved id is dropped by code.

The verdict is computed by code from the mandatory gates — not from the score the model gave:

| Verdict | When |
|---|---|
| `PASS` | mandatory gates passed, evidence is sufficient |
| `PASS WITH CONDITIONS` | may ship, but with known limitations or a follow-up check |
| `HOLD` | a mandatory gate failed or there is a confirmed blocking defect |
| `INCONCLUSIVE` | not enough evidence: a check did not run, the budget ran out, there is no tool |

What of this already works (`trajan verify`, phases 4–5): a failed check becomes a `check-failure`
finding with a reference to the saved output; the diff reviewer proposes findings; each one goes through
the anchor — the file is part of the change, the line exists, the quote is verbatim on that line — and
otherwise it stays `unverified` and does not block. The verdict is computed by code from the statuses of
checks and findings; the report is the pair `report.json` and `report.md`, where the markdown is a
rendering of the json.

## 7. Evolution of checks

A set of checks ages: what caught yesterday's mistakes may tomorrow silently let new ones through.
Adding a rule «by eye» means believing it without evidence, exactly what the whole contour is built
against. So a rule is added the same way as everything else: on evidence and with a signature.

`trajan learn` reads the project's resolved runs (by default `.trajan/runs/`, the history directory can
be given with a flag) and looks for a recurring signal: an optional check that failed in runs that still
ended with `PASS` or `PASS WITH CONDITIONS`. It then takes each such run, changes one field of that
check — `optional = false` — and calls the same `decide()` again. The result is not an estimate but a
counterfactual: «this verdict would have been `HOLD`». The number of caught runs is the argument of the proposal.

The threshold is deliberately boring: at least two failures and at least one caught verdict. A rule that
caught nothing is not proposed; a single failure is an incident, not a pattern.

A proposal is data, not an action:

| Field | What it holds |
|---|---|
| `id` | `p-promote-<check>-<digest6>`: the name is derived from the change and the command, not chosen |
| `change` | what exactly changes: `before_optional` → `after_optional` and the command digest |
| `evidence` | every failed run: the verdict it had and the verdict it would have had |
| `retrospective` | how many runs were seen, how many failed, how many were caught, how many were already blocking |
| `status` | `proposed` / `approved` / `rejected` — only a human makes the decision |

A human accepts it, with a separate command and with a note: `trajan learn --approve <id> --note "…"`.
The decision is written as a file in `.trajan/proposals/` next to the policy and is reviewed like code
(ADR-002); `policy.toml` itself is not rewritten. A run applies the approved rules on top of the declared
policy and records in the report and `run.json` which rules were in effect.

Obsolescence is provided for separately: the id contains the command digest, so if a check was renamed,
reworked or deleted, the approval is not applied silently. The states are visible in `trajan learn`:
`stale` (the command is different), `satisfied` (already mandatory), `obsolete` (the check no longer
exists), `rejected` (declined). A rejection is recorded too, so that the contour does not propose the
same thing every week. After acceptance `learn` shows what the rule does next: how many runs there were,
how many failed, how many verdicts it stopped.

What is deliberately absent here: proposals for new commands (a human invents the command, the contour
counts the evidence), other kinds of rules (only `promote-check` for now) and automatic approval. The
demo — three real runs, a proposal, an approval and a `HOLD` — is in
[`examples/evolve_demo/`](../examples/evolve_demo/README.md).

Why there are so few kinds of rules is a design statement, not an unfinished part. A proposal is a
counterfactual: the contour takes a past run, changes one field and calls `decide()` again, so a new kind
is possible only where the run **already recorded** a field that the verdict reads. A new check did not
exist in the past — there is nothing to build a counterfactual from. Demoting a check can be recomputed,
but there is nothing to justify it with: the only honest justification is «the same check failed on the
same code», and there is no code fingerprint in the run record. Leaning on «a human overrode a `HOLD`»
is not allowed either: the contour does not store such a case and must not, because the verdict is
computed by code. The only second kind that recomputation would justify today is «a confirmed finding of
class X blocks»: findings in the report have a class, an importance and a status, so the verdict is
recomputed. It would have its own threshold: for a check, «two failures and one caught run» means two
independent events, while for a class two findings in one run are a single observation, so the kind would
have to require two **caught** runs.

Decided 2026-11-23 (ADR-011): the kind stays single. History has not earned it in any project, including
trajan itself — across its seventeen runs every class of findings was caught by the same run, that is, a
single observation. This is not a ban forever: the mechanism and its price are described above, and when
a project's history earns the second kind, it will appear together with its threshold, not instead of it.

## 8. How the contour measures itself

A verification contour must be measurable, otherwise it turns into a «claim» itself.

- A set of commits with planted defects, with clean changes and with ambiguous cases.
- Metrics: detection rate, false positives, false negatives, check coverage, quality of evidence,
  quality of the verdict, latency, cost.
- A holdout set that is not used when tuning prompts and rules.
- A dev set that tuning is allowed on — otherwise there is no way to fulfil the previous line.
- Mutation testing — as a separate tool of the project itself (`mutmut`, `cosmic-ray`), not as a check
  inside the contour: why is explained below.

The first half of this already works: `trajan bench` runs the contour over the
[`examples/holdout/`](../examples/holdout/README.md) set — twelve changes with the answer recorded in
`case.toml` before the run. Three planted defects (arithmetic, an annotation, a migration) must produce
`HOLD`, four clean changes must not produce `HOLD`, five cases await a confirmed finding from the
reviewer. A miss and a false alarm are counted separately: `PASS WITH CONDITIONS` on a planted defect is
a miss, because such a verdict does ship. The recorded result — 3 of 3 defects held, 0 of 4 clean changes
held, in seconds and without a model call (`reports/holdout/`).

The second half is the reviewer layer: five cases whose defect the project's own checks do not see
(SQL assembled from input; a discount subtracted as a percentage point; a migration check that swallows
any error; `if not quantity`, which turns an explicit zero into one unit; a function that promises not to
touch the caller's list and sorts it in place). The scripted reviewer scores 0 of 5 on them — that is the
baseline showing the defects really are invisible to checks. The live `deepseek-flash` run on 2026-11-23:
**5 of 5 found**; three were named blocking and produced `HOLD`, two were not, and that is visible
(`reports/holdout_all/`). That is why the reviewer layer is scored by «a confirmed finding exists», not by
the verdict: otherwise it would measure the calibration of importance rather than sight.

False alarms are measured by the same set: `--layer all` calls the reviewer on the four clean changes too.
The live `deepseek-flash` run with `--second-look` on 2026-11-23: **3 of 3 defects held, 5 of 5 reviewer
cases found, 0 of 4 clean changes held** — 11 of 12 cases, 54.1 s, 11 045 input tokens and 3 759 output
tokens (`reports/holdout_all/`). `control-rounding` came back `PASS WITH CONDITIONS` on two minor findings:
such a verdict does ship, so it is not a false alarm, but it is not the case's answer either — and the
`Result:` line says so outright. There was no error in the case, so it was not fixed: the contour was
changed, not the answer.

Repeatability was checked separately: the same run, launched three more times on the same day, gave the
same verdicts on all twelve cases — forty-eight verdicts out of forty-eight matched
(`reports/holdout_all_run2/`…`run4/`), — and only tokens (about three percent) and time (seven seconds)
diverged. That is variance within a single day: drift between days, models and a new fifth control was
not measured here, and twelve cases prove exactly as much as they prove.

Why a blocking claim stopped blocking is the work of the dev set
[`examples/devset/`](../examples/devset/README.md): thirteen changes that do not overlap with the holdout,
with pre-recorded answers, which tuning is allowed on. There turned out to be two classes. The first is
the «window»: the reviewer sees the lines of the diff, not the whole file, and declared `line_total`
undefined because the definition stayed outside the window. That is cured by one paragraph of the prompt,
and the dev set measured it: three such claims disappeared. The second is the «self-refuting claim»: the
model states that the test contradicts the code and in its own `detail` computes that it does not, after
which it still returns the finding. The rule «compute first» made things worse — there were more blocking
claims. This is cured not by wording but by a second reader: a separate call sees the change and the
claims and drops the ones it cannot vouch for (`--second-look`, ADR-009).

Extending the set from two clean cases to four was needed precisely to see the scale: the first run found
the opposite in the set itself — on `control-clean` the reviewer rightly noted that the new function had
uncovered edge cases and error paths, and the set was made genuinely clean rather than the scoring weakened.

What will not be here is mutation testing as a check inside the contour. A mutator rewrites the project's
code and measures whether its own suite notices; that is an audit of the sufficiency of checks across the
whole project, not a gate on a change: it changes the tree, takes minutes and fits neither the budget nor
the timeout of a single check. The role of mutants here is played by the planted cases — one per tool —
and they answer the same question at the scale of a change. If a real audit is needed, it is attached as
an external tool to the project itself, not written inside trajan: the roadmap forbids writing its own
equivalents of analysers (§11).

That role is played by the project's eval core: a run over a dataset, metrics, a report, a comparison of
two runs. It also becomes one of the kinds of check inside the contour.

## 9. Phases

Every phase ends with a verifiable result, not with the fact that code was written.

| Phase | What | Readiness criterion | Status |
|---|---|---|---|
| 0 | Architectural assessment: map, gap, decisions | a document and accepted decisions | done |
| 1 | Project context: profile, requirements, invariants, baseline | the profile is assembled deterministically and checked on different repositories | done: profile (`trajan inspect`) and project knowledge (`.trajan/context.toml`, `trajan context`) |
| 2 | Orchestrator: request, plan, run, persistence | a run can be restored and explained | done: request as a file, `trajan verify --request`, `trajan show` re-reads the run |
| 3 | Deterministic engine: tool execution | statuses, timeouts, exit codes, output as evidence | done: policy, plan, budget, statuses and artifacts (`trajan run`) |
| 4 | Independent reviewer: changes, architecture, tests, risks | findings pass anchoring | done: diff → model proposals → anchor → `confirmed`/`unverified` (`trajan verify --diff`) |
| 5 | Findings, verdict, verification report | four verdict statuses, a report with limitations | done: findings from checks, verdict by code, the `report.json`/`report.md` pair (`trajan verify`) |
| 6 | Architectural contracts and tracing | requirement → change → check → finding → verdict | done: a finding references an approved requirement, the report shows the chain |
| 7 | Evolution of checks | a rule proposal is checked against history and approved manually | done: `trajan learn` — a counterfactual over recorded runs, a decision as a file in `.trajan/proposals/`, overlay onto the policy |
| 8 | Risk, resource limits, holdout, mutation | explicit execution boundaries and a full assessment of the contour | done to the extent available: plan by paths (`when_paths`, `selected`, the «Plan» section), `[sandbox]` limits, a holdout bench (3 defects / 4 controls), a dev set for tuning, a second reader for self-refuting claims and a live reviewer layer on the whole set (3 of 3 defects, 5 of 5 cases, 0 false alarms on 4 clean changes, one came back with a condition); mutation testing is declared out of the contour's scope (an audit of the project, not a gate on a change); there is no network or filesystem isolation, and the report says so outright |

The order of work was 1 → 3 → 5 → 4 → 2 → 6 → 7 → 8, and the phases closed in that order:
the orchestrator was built around an already working engine and finding model, not the other way round,
and the evolution of checks rested on recorded runs that those had already accumulated. Phase 8 closes
the roadmap: risk, execution boundaries and the assessment of the contour are done to the extent
available, and what cannot be done is named outright — there is no isolation, and a general mutator
will not appear in the contour.

## 10. Accepted decisions

- **ADR-001. A universal core + project context + verification profiles.** The core is responsible for
  the methodology, knowledge about the project is the project's data, and verification modes are data too.
- **ADR-002. Project context lives in the project itself** (`.trajan/`), not in the trajan tree: freshness,
  review, no leaks.
- **ADR-003. Modes are data, not code.** Starting profiles: `change-review` and `dataset-eval`.
- **ADR-004. «Approved versus proposed».** Every requirement, constraint and milestone has a status
  `approved` / `proposed` / `superseded`; verification is only against the approved, otherwise the
  contour would start demanding what is not built yet.
- **ADR-005. Mandatory gates are deterministic.** The model may propose additional checks but cannot
  remove a mandatory one.
- **ADR-006. Absorption.** The new contour is not bolted on from the side: a dataset run becomes a kind
  of check, the judge becomes the reviewer, the loop becomes the way to measure a step. Nothing is
  thrown away or renamed for the sake of a vocabulary.
- **ADR-007. Selective runs and budget.** No «machine by default»: a plan, prices, a per-run budget, a
  visible list of what was skipped, a cache by inputs. The cache is live: a reviewer response is stored
  in `.trajan/cache/reviews/` under a key made of the prompt, model, temperature and token cap; a hit is
  marked in the report as `cached` and saves the tokens of the call that paid for it.
- **ADR-008. A rule changes by proposal and signature.** The contour may propose a change to its own
  checks but not apply it: the argument is a counterfactual over recorded runs, the decision is a file
  in `.trajan/proposals/` approved by a human. The policy remains a human file; the accepted rule is
  overlaid on top and recorded in the report.
- **ADR-009. A model's claim is verified twice, and that is a second call, not different wording in the
  prompt.** The reviewer sometimes returns a finding that its own `detail` refutes: the decision to
  include it is made before the reasoning. No wording in the same prompt cures this — checked on the dev
  set, it got worse. That is why the contour has `--second-look`: a separate reader receives the change
  and the claims and answers `keep`/`drop` for each with a reason. A dropped claim does not disappear: it
  remains a finding with the status `false-positive` and a reason, does not block and is not counted as
  evidence. This is a second paid call per review, so it is off by default; the report always says
  whether it ran and how many claims were dropped.
- **ADR-010. Distribution `pantheon-trajan`, import `trajan`.** On PyPI the name `trajan` is taken by an
  unrelated project (`aixiasang/trajan` 0.1.0), while `import trajan` already appears in this
  repository's documentation, tests and reports. Renaming the package for the sake of a free name means
  rewriting all the code for a signboard, so it is the names that diverge: `pip install pantheon-trajan`,
  but `import trajan` and `python -m trajan`; the repository name also stays `trajan`, because links
  already point at it. A rule for the future: `pip install` and `import` may be called differently, and
  this is recorded in `pyproject.toml` with the reason, so that the next session does not «fix» the mismatch.
- **ADR-011. A second kind of rule for `learn` is not built until history earns it.** A proposal is a
  counterfactual: one changed parameter of a recorded run and a repeated `decide()`. So a kind of rule is
  possible only for a field the run has already recorded, not for what would be convenient to propose.
  The only candidate that recomputation would justify today («a confirmed finding of class X blocks»)
  requires a field in the policy, its own threshold and a live reviewer history that projects do not have
  yet. The decision: one kind, the reason is visible in §7, and the next kind is added together with
  evidence, not earlier.

## 11. What we do not do

- We do not become a coding agent and do not change the project under verification.
- We do not replace an IDE and do not build our own CI platform.
- We do not write our own equivalents of linters, analysers and test runners: we plug in existing ones.
- We do not build a huge multi-agent hierarchy.
- We do not do uncontrolled self-improvement: new verification rules go through a proposal, a check and
  an approval.
- We do not apply the same standards to all projects: standards are a project's data.

## 12. Glossary

**Verification run** — one launch of the contour on a specific request, with a plan,
evidence and a verdict. **Plan** — which checks are launched, why, what they cost.
**Evidence** — a saved tool result or a quote that can be re-checked.
**Finding** — a statement about a problem with a location, evidence and a status. **Verdict** —
the outcome of a run out of four statuses. **Project profile** — a deterministic description of the repository.
**Policy** — a file with mandatory gates, prices and thresholds. **Milestone** — an intermediate
target state of the architecture with the status `approved` / `proposed`. **Proposal** —
a rule that the history of runs argues for but nobody has approved yet: it is stored with
evidence, the counterfactual and the human decision. **Resource limits (`[sandbox]`)** — caps on
memory and file size for a check; this is not isolation: the network and the filesystem remain
available, and the run report says so in the same section where it lists the limits.

## 13. How to follow progress

Phase statuses are updated in this table together with commits; every notable step ends with a report
«done / checked / left». The current state of the core and the examples is in
[README.md](../README.md), the history of decisions is in [design.md](design.md).
