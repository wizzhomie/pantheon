# trajan — core design

Status: the evaluation core is built and covered by tests (phases 0–11 of the project's history). Where
the project goes next — the independent verification contour — is described in [roadmap.md](roadmap.md);
this document explains the decisions that the already working core stands on, and is not rewritten when
the direction changes.
In plain words: [how-it-works.md](how-it-works.md).

One sentence: **`trajan` is a QA layer for any step of an LLM pipeline that must return a
structured result.** You wrap your agent, bring your preset (schema, checks, rubric, dataset) — and get
the cycle «check → critique → fix feedback → retry → escalation», a trace with tokens and cost, and an
offline regression with metrics and a report for comparing versions.

---

## 1. What it is and what it is not

| It is | It is not |
|---|---|
| A library (`pip install -e .`, not on PyPI yet), embedded into someone else's project in 20 lines | An agent framework: it does not build graphs and does not manage tools |
| A wrapper over **any** `case → structured output` function | A tie to OpenAI/LangChain/a vendor |
| A constructor: core = mechanism, domain = preset | A ready-made library of prompts for a specific task |
| An offline harness: dataset, metrics, report, judge calibration | A SaaS evaluation platform and dashboard |
| Deterministic checks + an LLM critic + a correction loop in one place | Format validation without judging meaning, or judging without fixing |

The key scope limitation: **a step that returns a structure** (JSON/Pydantic). Chat answers, essays and
RAG answers are out of scope — there is no basis for comparison there and the correction loop loses its
meaning.

---

## 2. Product shape: one core, many presets

```mermaid
flowchart LR
    subgraph core["trajan (core, knows no domain)"]
        direction TB
        L[cycle: attempts / budget / escalation]
        C[built-in checks<br/>schema, formats, ranges, quotes, PII]
        J[judge: rubric → verdict]
        T[trace: tokens, cost, latency]
        E[offline: dataset, metrics, report, comparison, calibration]
    end
    subgraph preset["your preset (domain)"]
        direction TB
        S[output schema<br/>output_model]
        K[your own checks]
        R[rubric and judge prompt]
        P[agent prompt<br/>and feedback format]
        D[dataset and labels]
    end
    A[your agent<br/>any function] --> core
    preset --> core
```

An analogy for explaining it: a printer and a cartridge. The core is the printer: it prints, counts and
reports errors. The cartridge is the preset: it holds your ink. The printer does not know what it prints.

| Who owns | What |
|---|---|
| Core | contracts, the loop, built-in checks, trace, budget, metrics, report, CLI, replay |
| Preset | `output_model`, its own checks, the rubric and judge prompt, the agent prompt, feedback assembly, the scoring spec, the dataset |
| Shared | config (thresholds, limits, models) — the core provides defaults, the preset may override them |

A preset is **data plus a few hooks**, not a god object. The minimal preset: a Pydantic model, an empty
list of checks, the default rubric, a dataset. That already works and catches formats and truncations.

---

## 3. Public API

A facade and a few functions; everything beyond that is config. Everything else is internal.

```python
guarded = trajan.guard(
    agent=my_agent,              # Callable[[Case, Feedback | None], Awaitable[Attempt]]
    preset=LOGISTICS_PRESET,     # Preset
    llm=openai_compatible(...),  # LLMClient (for the judge); FakeClient in tests
    config=QAConfig(),           # limits, thresholds, mode
)

result = await guarded.run(case)                    # RunResult[Intake]
report = await trajan.evaluate(guarded, dataset)   # EvalReport (+ meta_eval with labels)
trajan.report.write_json(report, "reports/run.json")
trajan.report.write_markdown(report, "reports/run.md")
trajan.compare(baseline_json, guarded_json)        # ReportDiff
```

Separate judge calibration (`trajan.calibrate(judge, labelled)`) remains available, but it is not needed
in a normal run: if the dataset has `human_verdict`, `evaluate()` puts `meta_eval` into the report itself.

Why a facade rather than «assemble it yourself from five classes»: the usage scenario should read as one
line, otherwise the library does not take hold. The internal components remain available — the facade
composes, it does not hide.

### Contracts (Pydantic v2)

Shared base: `extra="forbid"`, `frozen=True`, `str_strip_whitespace=True`.

**Input**

```python
JsonValue = str | int | float | bool | None | list["JsonValue"] | dict[str, "JsonValue"]

class Case(StrictModel):
    case_id: str
    payload: JsonValue            # raw input: an email, a dialogue, a document, call arguments
    meta: dict[str, str] = {}
```

**The agent and its answer**

```python
class Feedback(StrictModel):
    attempt: int
    issues: list[Issue]
    judge: JudgeVerdict | None
    instructions: list[str]       # ready imperative instructions for the agent
    previous_output: str | None   # the rejected answer: without it a fix is a guess

Attempt = BaseModel | dict[str, JsonValue] | str   # the last one is text that will have to be parsed

@dataclass(frozen=True)
class AgentReply:
    attempt: Attempt
    usages: tuple[Usage, ...] = ()
    truncated: bool = False

AgentFn = Callable[[Case, Feedback | None], Awaitable[Attempt | AgentReply]]
```

`Feedback` is the only way the core talks to a user's agent, which is why the previous answer is part of
the contract: the agent is called as a function and would otherwise not see what exactly it broke.
`AgentReply` is needed only by agents that want to get into the trace and the budget with their own
tokens; a simple deterministic agent returns an `Attempt`.

**Preset**

```python
class Preset(Generic[TOut]):
    name: str
    output_model: type[TOut]
    rubric: Rubric
    checks: Sequence[Check] = ()
    judge: Judge | None = None            # may be omitted: the facade will build an LLMJudge from the policy
    scoring: ScoringSpec | None = None    # for an offline run
    agent_prompt: str = ""                # the preset gives it to its agent, the core does not read it
    judge_instructions: str = ""          # domain rules for the judge
    agent_model: str | None = None        # fallback for the judge model and report metadata
    build_retry: Callable[[Case, Feedback], Feedback] | None = None
    validate_input: Callable[[Case], list[Issue]] | None = None

    def fingerprint(self) -> str: ...     # sha256 of the schema, checks, rubric, prompts, scoring
```

A preset is a plain frozen dataclass, not a Pydantic model: two of its fields are unverifiable by nature
(the schema class and the hook functions), and verifying the outer layer while pretending the inner one
is verified too is worse than verifying what can be verified: a non-empty name, a `BaseModel` schema,
unique check ids.

`fingerprint()` hashes the checks' `id` and `tier`, not their settings: the check protocol does not
expose configuration. If a custom check changes behaviour under the same id, the preset overrides
`fingerprint`.

**Issues and verdicts**

```python
Severity = Literal["info", "warning", "error", "critical"]
IssueSource = Literal["input", "parse", "check", "judge", "budget"]

class Issue(StrictModel):
    code: str = Field(pattern=r"^[A-Z][A-Z0-9_]{2,40}$")   # G2_BAD_COUNTRY, C_EVIDENCE_MISSING
    severity: Severity
    source: IssueSource
    field_path: str | None = None
    message: str = Field(max_length=500)
    hint: str | None = Field(default=None, max_length=300)  # what to do instead
    details: dict[str, JsonValue] = {}

class CheckResult(StrictModel):
    check_id: str
    passed: bool
    issues: list[Issue]
    duration_ms: float

class GateResult(StrictModel):
    passed: bool
    results: list[CheckResult]        # one per check — it is visible who stayed silent
    issues: list[Issue]

class Criterion(StrictModel):
    id: str
    title: str
    description: str
    weight: float = Field(gt=0, le=1)

class Rubric(StrictModel):
    criteria: list[Criterion]
    pass_score: float = Field(default=0.75, ge=0, le=1)
    blocking: set[Severity] = {"error", "critical"}
    def weighted_score(self, scores: dict[str, int]) -> float: ...   # 1..5 → 0..1

class JudgeVerdict(StrictModel):
    passed: bool                      # the core ALWAYS recomputes this, not the model
    score: float
    criterion_scores: dict[str, int]  # by rubric id, 1..5
    issues: list[Issue]
    fix_instructions: list[str] = Field(max_length=5)
    must_escalate: bool = False
    confidence: float = Field(ge=0, le=1)
```

**Trace and result**

```python
Stage = Literal["input", "agent", "parse", "check", "judge", "retry", "escalate", "done"]

class Usage(StrictModel):
    model: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    latency_ms: float
    cached: bool = False

class TraceEvent(StrictModel):
    attempt: int
    stage: Stage
    ok: bool
    duration_ms: float
    usage: Usage | None = None
    payload_sha256: str | None = None   # the body is not stored: the trace must not grow
    notes: str | None = None

class Totals(StrictModel):
    latency_ms: float
    attempts: int                     # 0 if the input was rejected before the agent call
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    judge_calls: int

Status = Literal["passed", "passed_after_retry", "escalated", "failed"]

class RunResult(StrictModel, Generic[TOut]):
    case_id: str
    mode: Literal["baseline", "guarded", "shadow"]
    status: Status
    output: TOut | None               # the last version, even if escalation
    gate: GateResult | None
    verdict: JudgeVerdict | None
    escalation_reason: EscalationReason | None
    would_have_blocked: bool | None   # shadow only: what guarded would have done
    trace: list[TraceEvent]
    totals: Totals

    @property
    def blocking(self) -> bool: ...   # False in shadow, otherwise status ∈ {escalated, failed}
```

`RunResult[Intake]` is generic over the preset's output: typing works through the whole library, and the
user gets their own type, not a `dict`.

**Dataset and report**

```python
class FieldSpec(StrictModel):
    path: str                                        # "shipment.origin.country_code"
    comparator: Literal["exact","normalized","fuzzy","set","numeric"] = "normalized"
    weight: float = 1.0
    tolerance: float | None = None

class Trap(StrictModel):
    path: str
    forbidden: list[JsonValue]
    reason: str

class ScoringSpec(StrictModel):
    fields: list[FieldSpec]
    traps: list[Trap] = []
    min_field_accuracy: float | None = None   # a hard threshold for «the case did not pass»

class EvalCase(StrictModel):
    case_id: str
    category: Literal["happy_path", "edge_case", "adversarial"]
    tags: list[str] = []
    payload: JsonValue
    expected: dict[str, JsonValue]
    traps: list[Trap] = []
    human_verdict: bool | None = None         # for judge calibration
    notes: str | None = None

class Metrics(StrictModel):
    cases: int
    pass_rate_first_attempt: float
    pass_rate_final: float
    retry_rate: float
    retry_recovery_rate: float
    escalation_rate: float
    field_accuracy_macro: float
    hallucination_rate: float
    latency_p50_ms: float
    latency_p95_ms: float
    prompt_tokens: int
    completion_tokens: int
    cost_usd_total: float
    cost_usd_per_case: float
    cost_usd_per_passed_case: float
    by_category: dict[str, CategoryMetrics]

class EvalReport(StrictModel):
    run_id: str
    created_at: datetime
    git_sha: str
    mode: Literal["baseline", "guarded"]
    preset_name: str
    preset_hash: str          # schema + checks + rubric + prompts
    dataset_hash: str
    llm: dict[str, str]       # models, temperatures, limits
    metrics: Metrics
    meta_eval: MetaEval | None
    cases: list[CaseResult]
```

`preset_hash` is not decoration: without it there is no way to prove that two reports differ **only** in
the preset version, and comparing versions turns into small talk about the weather.

---

## 4. Execution loop

```mermaid
stateDiagram-v2
    [*] --> Input
    Input --> Agent: input is valid
    Input --> Escalate: empty / too long / broken
    Agent --> Parse: answer received
    Agent --> Budget: cost/time limit
    Parse --> Checks: schema matched
    Parse --> Retry: P1/P2/P3
    Checks --> Judge: no critical ones
    Checks --> Retry: critical/error
    Judge --> Retry: did not pass
    Judge --> Done: passed
    Retry --> Agent: attempt < max and budget ok
    Retry --> Escalate: attempts exhausted
    Budget --> Escalate
    Escalate --> [*]
    Done --> [*]
```

Rules baked into the core (not configurable, because that is the whole point of the library):

1. **Cheap before expensive.** Checks run by `tier`: `fast` (no network, milliseconds) up to `deep`. The
   judge is called only if the fast ones did not block — or according to the preset's policy.
2. **Critical stops the loop.** `critical` (unsafe PII, a truncated answer, a model refusal) is not cured
   by a retry: it is `escalated` immediately, saving money and time.
3. **A fixed budget.** `max_attempts` (2 by default), `max_cost_usd`, `max_latency_ms`. Exhausting the
   budget is `escalated` with the reason `budget_exhausted`, not an exception.
4. **No retries without new knowledge.** If the second answer matched the first (normalized comparison of
   `payload_sha256`), a third call is pointless → `escalated: no_progress`.
5. **The result is immutable.** `RunResult` is testimony: frozen, with per-step hashes.
6. **No silent failures.** Any exception from the agent/parser/provider turns into an `Issue` with a code
   and lands in the trace.

The order and the set of checks come from the preset, but the core sorts them by `tier` rather than in
declaration order: otherwise the user would accidentally put an expensive check before a cheap one.

### Modes

| Mode | What it does | Why |
|---|---|---|
| `guarded` | the full cycle | the working mode |
| `baseline` | one agent call, parsing, no checks and no judge | the comparison point for the report |
| `shadow` | the full cycle, but the result never blocks anyway (trace only) | a safe switch-on over live traffic |

`shadow` is what is usually missing during adoption: see what would have happened before blocking anyone.
It costs 20 lines and removes half of the objections «what if it starts rejecting normal requests».

Exact rules so that the modes do not diverge in reports:

- `baseline` is **exactly one** agent call plus parsing. The status is honest: `passed` if the answer
  parsed, otherwise `failed` with a gate built from `parse`-issues. It is the denominator for comparison,
  not a «quality-free mode».
- `shadow` goes through the same cycle and leaves the same status; only `blocking` (always `False`) and
  the `would_have_blocked` field differ. Replacing the status with `passed` is not allowed: then a shadow
  report could not be compared with a guarded report.

Three more rules of the loop:

- **The budget gates new spending.** Checked before every agent call and before the judge call. If an
  attempt has already produced a passing result, it is returned: throwing away a paid-for good answer
  because of a crossed limit is pointless.
- **`no_progress` comes before the judge.** A matching answer will pass the same checks with the same
  outcome, and the judge is extra money.
- **A broken judge does not let the result through.** Quality unknown → `escalated: judge_escalate`.
  A silent pass would make the library dangerous exactly at the moment of the failure.

---

## 5. Catalogue of built-in checks (domain-neutral)

The check contract:

```python
class Check(Protocol):
    @property
    def id(self) -> str: ...
    @property
    def tier(self) -> Literal["fast", "deep"]: ...
    def __call__(self, output: BaseModel, ctx: CheckContext) -> list[Issue]: ...
```

`id` and `tier` are read-only: the built-in checks are frozen, and a protocol with a setter would reject
the library's own classes (decision U27).

A pure function: no network, no state, no time (`now` arrives in `CheckContext` so that tests are
deterministic). `deep` may use the network, but there are no built-in `deep` checks — only user ones (for
example, a cross-check against a tariff database).

| id | Code(s) | What it catches | Configuration |
|---|---|---|---|
| `parse` | `P1_BAD_JSON`, `P2_SCHEMA`, `P3_TRUNCATED` | not JSON, schema mismatch, answer truncated by the limit | — (lives in `parsing.py`, before the gate: there is nothing to check yet) |
| `required` | `G1_REQUIRED_MISSING` | required fields, conditionally required ones (`required_when`) | a list of rules |
| `formats` | `G2_BAD_*` | country/currency/date/email/phone/URL/enum against ISO registries | which fields to check |
| `ranges` | `G3_OUT_OF_RANGE` | numbers outside bounds, dates in the past/future | bounds by path |
| `evidence` | `G4_NO_EVIDENCE`, `G4_FAKE_QUOTE` | a value without a quote; a quote not present in the source | `evidence_paths`, similarity threshold |
| `pii` | `G5_PII_LEAK` | email/phone/card/IBAN where policy forbids them; an ISO date is not counted as a phone | what is forbidden and where |
| `refusal` | `G6_REFUSAL` | the model refused to answer instead of returning a structure | refusal markers |
| `duplicates` | `G7_DUPLICATE_ITEMS` | duplicates in lists (double-counted cargo) | comparison key |
| `consistency` | its own code | cross-field predicates: `lambda o: o.a <= o.b` | a list of rules with a code and text |

Why exactly these: they are domain-neutral and cover most failures of structured output. Everything
domain-specific («a refrigerator requires a temperature mode») lives in the preset's `consistency` — one
lambda with a code and a hint, not a new class.

`evidence` is the only «smart» built-in check, and it is optional: it is enabled if the preset declares
`evidence_paths`. The rationale is in [how-it-works.md](how-it-works.md) (decision U7), briefly here: a
quote turns «the model probably did not invent it» into a verifiable fact for zero tokens.

---

## 6. The judge

```python
class JudgePolicy(StrictModel):
    enabled: bool = True
    mode: Literal["always", "on_gate_pass", "sampled", "gates_failed_only"] = "on_gate_pass"
    sample_rate: float = Field(default=1.0, gt=0, le=1)
    model: str | None = None          # None → preset.agent_model; there is no silent default
    max_input_chars: int = 20_000

class LLMJudge:
    def __init__(self, llm: LLMClient, rubric: Rubric, instructions: str): ...
    async def review(
        self, case: Case, output: BaseModel, gate: GateResult | None = None
    ) -> JudgeResult: ...
```

The decisions that make the judge predictable:

- **The rubric is data**, not a chunk of text in the prompt: criteria with weights and descriptions. Both
  the prompt and the scoring formula are generated from it. Change the rubric — `preset_hash` changes, and
  the report honestly shows that the version is different.
- **`passed` is computed by code** from the weights. The model only gives 1..5 per criterion and `issues`.
- **The judge does not see the agent's reasoning** — only the input and the result. Otherwise it agrees
  with the rationale instead of checking the fact.
- **Sampling** (`sampled`, `sample_rate`): on a stream one can have the judge check 10% of cases while
  leaving gates at 100%. This is the only way to make runtime QA cheap at volume, and it is a deliberate
  compromise, not a forgotten option. Case selection is deterministic — a hash of `case_id` — otherwise
  an offline run would change the judge's coverage from run to run and reports could not be compared.
- **A broken judge is a finding, not a pass.** `JudgeError` or a provider exception yields
  `escalated: judge_escalate`: when quality is unknown, a human decides, not optimism.
- **`FunctionJudge`** — the same interface without an LLM: for core tests and for deterministic «judges»
  (for example, a cross-check against a reference table).

---

## 7. Correction and escalation

```python
class RetryPolicy(StrictModel):
    max_attempts: int = Field(default=2, ge=1, le=3)
    retry_on: frozenset[Severity] = {"error", "critical"}
    include_previous_output: bool = True
    stop_on_no_progress: bool = True         # the same answer = do not retry

class EscalationPolicy(StrictModel):
    on_exhausted: Literal["escalate", "return_last"] = "escalate"
    on_critical: Literal["escalate", "retry_once"] = "escalate"
    on_budget: Literal["escalate", "return_last"] = "escalate"

EscalationReason = Literal[
    "max_attempts_exhausted", "critical_issue", "budget_exhausted",
    "no_progress", "input_invalid", "judge_escalate", "agent_error", "not_retryable",
]
```

The priority order in `runtime/escalation.py`: the judge's request for a human → `critical` → the judge
failing its threshold → attempts exhausted. A critical issue is not retried, although it formally belongs
to `retry_on`: a PII leak is not cured by a second request; the `on_critical="retry_once"` policy gives
exactly one attempt. If the preset narrowed `retry_on` so that an error is not retryable, the reason is
`not_retryable`, not «attempts ran out»: the report must distinguish «the policy forbade it» from «we tried».

Feedback is assembled by `runtime/correction.py`: up to 12 issues (blocking ones first), the judge's
instructions, three non-negotiable core rules («fix only what is listed», «do not add what is not in the
input; mark the unknown», «return a single JSON object») and field hints — no more than ten lines in
total. `render_feedback(feedback)` hands the agent ready text, and the agent builds the prompt itself.

`build_retry` in the preset is `(Case, Feedback) -> Feedback`, not a message generator: the core does not
know how the agent is built, and the only channel to it is the `Feedback` contract. The preset may filter
out extra issues and add domain rules, but not change the feedback format.

The default is deliberately «dry»: specifics («field `x` is not confirmed») work better than polite
reasoning («please check more carefully»). The same requirement applies to the preset: `fix_instructions`
must be imperative and narrow.

---

## 8. Offline evaluation

The flow: `dataset.jsonl` → `evaluate()` → `EvalReport` (JSON) → `report.write_markdown()` → we commit the
example into `reports/`. Comparing versions — `compare(two reports) → ReportDiff`: a table «baseline /
guarded / Δ» by metrics plus a list of cases that changed status, with reason codes.

### Dataset

`Dataset` is a list of `EvalCase` (case, category, tags, expected values, traps, manual verdict). The file
is JSONL, one case per line; an empty dataset and duplicate `case_id`s are rejected. `digest()` is the
sha256 of the canonical JSON, **without** `notes` and `human_verdict`: they document and calibrate but do
not change what the run measures. Case order does not affect the hash.

### Scoring

`ScoringSpec` is the only place that says what «correct» means: field paths with weights, comparators
(`exact` / `normalized` / `fuzzy` / `set` / `numeric`), traps and the hard threshold `min_field_accuracy`.
A trap (`Trap`) is a value that must never be there; hitting it fails the case even if the other fields
are correct: an invented value is not compensated.

`CaseScore.passed` is **truth against the gold values**, not «the gate let it through». This is
fundamental: otherwise the report measures the quality of the gate rather than the quality of the answer,
and a baseline with checks disabled would look worse or better for a reason unrelated to the model.

### Metrics

| Metric | What it means |
|---|---|
| `pass_rate_first_attempt` | the answer was right already on the first attempt |
| `pass_rate_final` | the answer is right after the cycle |
| `false_pass_rate` | the cycle accepted an answer while the gold values say «wrong» |
| `retry_rate` | the share of cases where there was a second attempt |
| `retry_recovery_rate` | among retried ones — the share that became right (an honest denominator) |
| `escalation_rate` | the share of escalations (a normal outcome, not «a reject») |
| `hallucination_rate` | the share of cases that hit a trap |
| `field_accuracy_macro` | the mean over cases of the weighted field accuracy |
| `latency_p50/p95` | nearest rank, no interpolation |
| `cost_usd_per_case` / `cost_usd_per_passed_case` | the second divides by **correct** cases; at zero — 0.0 and a warning in the report |

`RunResult` does not store the first answer, so «first attempt» is determined by the status
(`status == "passed"`) **and** correctness: a lucky first answer is not a pass yet.

### Report

`EvalReport` contains `run_id` (`20261122T170000-guarded-4c924ff`), `git_sha`, `preset_hash`,
`dataset_hash`, the models (`llm`), metrics, `meta_eval`, and per case: status, correctness, accuracy,
fields, codes, retries, cost. The Markdown version has separate blocks «quality against gold values» and
«the cycle», a breakdown by category, judge calibration and a case table. `Notes` holds honest caveats:
zero passing cases, a non-zero false pass, an unknown commit.

Judge calibration is part of the same run: if the cases have `human_verdict` and the judge was called,
`meta_eval` is computed automatically — no separate command is needed and it cannot diverge from the report.

### Comparison

`compare(a, b)` builds a `MetricDelta` per metric with a direction (`up` / `down` / `neutral`) and
`changed_cases` from status changes. A dataset change is a red flag: the numbers are not comparable. A
preset change is not an error but a subject of comparison, yet the report says outright that the delta is
the effect of the schema/checks/rubric, not only of the model.

### CLI

```
python -m trajan eval --spec examples.intake.runner:build_guarded \
    --dataset dataset.jsonl --out reports/guarded.json --markdown reports/guarded.md
python -m trajan compare reports/baseline.json reports/guarded.json --markdown reports/diff.md
```

`--spec` is `module:factory` returning a ready `GuardedAgent`. The library does not try to guess how a
project's clients, keys and replay are set up: that is the project's code. `--mode` overrides the mode,
which is what yields the baseline/guarded pair from a single build.

```python
class ReportDiff(StrictModel):
    a: str                              # run_id
    b: str
    metrics: dict[str, MetricDelta]     # a_value, b_value, delta, direction_is_good
    changed_cases: list[CaseChange]     # case_id, from_status, to_status, failure_codes
    preset_hash_changed: bool
    dataset_hash_changed: bool
```

`preset_hash_changed` / `dataset_hash_changed` are red flags in the report: if they went up, comparing the
metrics is incorrect (something other than code changed). The library must say this itself rather than
rely on the reader's attentiveness.

The metrics are the same as in §3, plus `meta_eval`:

```python
class MetaEval(StrictModel):
    n: int
    agreement: float
    cohens_kappa: float
    judge_precision: float
    judge_recall: float
    false_pass_ids: list[str]     # the judge missed a defect — the most expensive class of error
    false_fail_ids: list[str]
```

Calibration is not a separate ceremony: `evaluate()` computes `meta_eval` from the labels in the same run
as the metrics. The separate function `calibrate(judge, labelled)` remains for the case when labelled
pairs already exist as artifacts. This is not «trust in the model» but measurement.

---

## 9. Package, dependencies, compatibility

- `pydantic>=2.7` — the only mandatory dependency. Everything else is extras.
- `httpx` instead of vendor SDKs: one client for OpenAI-compatible APIs (OpenAI, DeepSeek, OpenRouter,
  local llama.cpp) and one for Anthropic. Fewer dependencies, full control over timeouts and retries, and
  it is visible what exactly goes over the network.
- CLI on `argparse` (stdlib), without `typer`/`click`: three commands, saving dependencies.
- Python ≥ 3.11 (`asyncio.TaskGroup`, `Self`, `tomllib`).
- SemVer; `contracts/` is the stable part, `runtime/` is internal. Any breaking contract change is a major.

```
trajan/
├── pyproject.toml            # hatchling, extras: openai, anthropic, dev
├── README.md                 # EN: problem → idea → quick start → example → report
├── README.ru.md              # Russian version of the showcase
├── LICENSE                   # MIT
├── Makefile                  # check / demo / sample / eval / baseline / diff
├── .github/workflows/ci.yml  # ruff + mypy + pytest, no secrets
├── src/trajan/
│   ├── __init__.py           # public API: guard, evaluate, compare, score_case, …
│   ├── __main__.py           # python -m trajan
│   ├── cli.py                # eval / compare, --spec module:factory
│   ├── config.py             # QAConfig, RunLimits, RetryPolicy, JudgePolicy, Pricing
│   ├── parsing.py            # P1_BAD_JSON / P2_SCHEMA / P3_TRUNCATED
│   ├── contracts/            # base, case, issues, agent, rubric, verdict, trace, evals
│   ├── checks/               # base, paths, required, formats, ranges, evidence, pii,
│   │                         # refusal, duplicates, consistency, runner
│   ├── judge/                # base, llm_judge, function_judge, prompt, report, calibration
│   ├── llm/                  # base, fake, replay, openai_compatible, anthropic, pricing, _http
│   ├── runtime/              # preset, budget, correction, escalation, loop, facade
│   └── evals/                # dataset, scoring, metrics, report, runner, compare
├── examples/
│   └── logistics_intake/     # the showcase: preset, agent, demo agent, dataset, reports
│       ├── schema.py         # ExtractedIntake
│       ├── checks.py         # 8 checks, 5 domain rules
│       ├── preset.py         # RUBRIC, SCORING, PRESET, build_retry
│       ├── agent.py          # (case, feedback) → AgentReply
│       ├── demo.py           # a deterministic stub with programmed defects
│       ├── runner.py         # build_guarded(): stub / replay / live
│       ├── build_dataset.py  # generator with quote and unresolved validation
│       ├── sample.py         # rebuilds the committed sample reports
│       └── dataset.jsonl     # 32 cases, 18 manual labels
├── tests/
│   ├── conftest.py           # issue, rubric, make_ctx
│   └── unit/                 # 39 files: checks, loop, judge, evals, CLI, example
├── reports/                  # sample_baseline.*, sample_guarded.*, sample_diff.md, README
└── docs/                     # design.md, how-it-works.md
```

Why a `src/` layout and a separate `examples/`: `examples/` is not installed into the package but lives in
the repository and in CI — otherwise the showcase would rot within a month.

---

## 10. Three levels of customization

| Level | What you do | Code | When it suffices |
|---|---|---|---|
| L1 | edit `QAConfig`: limits, thresholds, which checks are enabled, the judge model | zero | 80% of cases |
| L2 | write your own `Check`s and `consistency` rules, add `evidence_paths`, your own rubric | 10–50 lines | domain rules |
| L3 | your own `AgentFn`, your own `Judge`, your own `TraceSink`, a whole preset, your own metrics | however much | a non-standard pipeline |

The design rule: L1 does not require reading the source, L2 does not require a fork, L3 does not require
rewriting the core. If customization requires a fork — that is a core bug.

---

## 11. Testing without tokens

- `FakeClient`: answers from fixtures, including broken JSON, truncation and a refusal.
- `FunctionJudge` for integration tests of the loop.
- Cassettes: recording real answers (`--record`) and playback (`--replay`) — runs are reproducible without
  keys and money.
- Example regression: `test_example_logistics.py` runs the demo agent through the real cycle, scoring and
  report and fixes the statuses (two escalations, one false pass) and the metrics; the sample reports in
  `reports/` are rebuilt by `make sample` from the same code, so they do not diverge from the tests.
- JSON Schema snapshots of the contracts: a breaking change is visible in the PR diff.

---

## 12. Phases and acceptance

| Phase | Content | Acceptance |
|---|---|---|
| 0 | docs, README stub | this file is agreed |
| 1 | skeleton, `pyproject`, `contracts/`, `config`, CI | `pytest -q` green on the contracts, `ruff`/`mypy` clean |
| 2 | built-in checks + tests for every code | for every code: «catches» and «does not false-positive» |
| 3 | `llm/` (fake, replay, openai-compatible, anthropic) + pricing | integration with FakeClient without the network |
| 4 | judge, rubric, score computed by code, `calibrate` | test: the judge cannot «declare itself passed» |
| 5 | loop: attempts, budget, modes, escalations, trace | 4 scenarios: pass / recover / escalate / budget |
| 6 | evals: dataset, scoring, metrics, report, comparison | `eval` produces a report without the network on fake/replay |
| 7 | `examples/logistics_intake` + dataset + sample reports + `README.ru.md` | `make demo` without a key, the README is read in 2 minutes, the sample numbers are reproduced by a test |
| 8 | a real run, cassettes, numbers in the README, badges | the numbers are reproduced from the cassettes (`TRAJAN_LLM=replay`) |
| 9 | `trajan.toml`, the `init` and `check` commands, `eval --config` | `check` on the example config; test: the file and `preset.py` build a preset with the same fingerprint |
| 10 | `examples/code_review`: fixtures with bugs, quote checks, its own scoring | a live run of 24 cases, false passes 12.5% → 0%, a cassette in the repository |

Phases 0–10 are closed. The acceptance of phase 5 is `tests/unit/test_runtime_*.py`: pass / recover /
escalate / budget / no_progress / shadow / baseline, plus the escalation decision table. The acceptance of
phase 6 is `tests/unit/test_evals_*.py` and `test_cli.py`: JSONL and the hash, the comparator table, traps,
metrics on hand-computed numbers, a report with hashes, a diff with flags, the CLI without the network.
The acceptance of phase 7 is `examples/logistics_intake` (32 cases, 18 labels, five domain rules) and
`tests/unit/test_example_logistics.py`: the assembled dataset matches the committed JSONL, every scoring
path is present in every gold answer, and the demo run reproduces the statuses and numbers of the sample
report. The acceptance of phase 8 is a live run on DeepSeek with a cassette recorded: 32 cases, pass 59.4%
→ 81.2%, false passes 40.6% → 18.8%, $0.108 for the whole run; `reports/baseline.*`, `reports/guarded.*` and
`reports/diff.md` are reproduced from `examples/logistics_intake/cassettes/` without a key and without the
network (`make replay` gives the same metrics, only the latencies differ). The acceptance of phase 9 is
`test_project_config.py` and `trajan check` on both configs: the file is not a retelling of `preset.py`,
the fingerprints match, and a run through the file from the cassette gives the same 81.2%. The acceptance
of phase 10 is `test_example_code_review.py`: the committed dataset matches the builder, every fixture was
checked by a probe for bug observability, the checks catch an invented quote, a line outside the file and
someone else's quote, and the scoring counts what was found, what was missed and what was extra. The live
run: 24 cases, 87.5% correct, false passes 12.5% → 0%, five escalations, $0.0477. 388 tests, `ruff` and
`mypy --strict` clean (81 files, including `examples/`).

Phase 11 is two bugs found after the push, when checking that the published repository reproduces. The
preset fingerprint depended on the process hash seed: `Rubric.blocking` is a `frozenset`, and `model_dump`
returned it as a list in arbitrary order, so two runs of the same code produced different hashes, and
replay could declare «the preset changed». Now `blocking` is serialized as a sorted list, a test fixes the
order, and the fingerprints of the committed reports did not change. The second bug — a test called
`replay` without `--markdown`, the command took the path from the `[report]` config and every `make check`
replaced the live code review report with its replay version; the test now writes to a temporary directory,
and a new test verifies every committed pair: the markdown must be a rendering of the json next to it
(stub reports with a banner are the exception, their banner is added by hand).

---

## 13. Open questions

There are no open items: the last one was closed on 2026-11-23. Below are decisions recorded so that they
are not revisited without reason.

Decided 2026-11-23 (publication):

1. **The package name on PyPI.** `trajan` is taken (`aixiasang/trajan` 0.1.0, an unrelated project), so
   the distribution is called `pantheon-trajan` while the import stays `trajan`; the repository name does
   not change either. They may diverge because the distribution is what a person writes in `pip install`,
   while the package is what they write in `import`; renaming the package would mean rewriting all the
   code for a signboard, and renaming the repository would break the links that already point at it. For
   now the package is installed from the repository (`pip install -e .`), and the published one will be
   installed as `pip install pantheon-trajan` and launched as `python -m trajan`.

Decided in phase 5 (recorded so as not to revisit without reason):

2. **The judge model by default.** There is no silent default: `config.judge.model` or
   `preset.agent_model`, otherwise `guard()` fails with an explicit error. An error at build time is
   cheaper than a different judge quietly ending up in prod.
3. **`sample_rate`.** 1.0; `mode="sampled"` with `sample_rate=1.0` is rejected as meaningless. The sample
   is deterministic by `case_id`, so that the judge's coverage does not drift between runs.
4. **Prompt bodies in the trace.** Not stored: only `payload_sha256`. `capture_payloads=True` puts a
   preview of up to 300 characters into the event's `notes` (the field is capped at 500); there is no
   separate store of bodies.

Decided in phase 7 (the showcase):

5. **What keeps the example «alive» without a model.** `examples/logistics_intake/demo.py` repeats the
   gold answers with a programmed defect; in the report the model is recorded as `demo-stub`, not as a
   real one. The alternative — scripted `FakeClient` answers — would mix «model text» with agent answers
   and would not show escalations; the alternative «wait for phase 8» would leave the repository without
   a report.
6. **The dataset is generated, not written by hand.** `build_dataset.py` fails if a quote is not a
   substring of the email, if a path from `unresolved` is filled in, or if a gold answer does not pass
   the schema; `dataset.jsonl` is committed, and a test catches divergence. The price is 1000 lines for
   32 cases; the benefit is that quotes do not rot together with the emails.
7. **The example exposed two core bugs, both fixed with tests.** The phone regex caught ISO dates
   (`2026-12-03` = eight digits), so every case got a `G5_PII_LEAK` warning; the numeric comparator
   treated `null` against `null` as a miss, so any nullable numeric path could not pass. The rule: an
   example is also a test of the core, not just a showcase.
8. **`Check` in the protocol declares `id`/`tier` read-only.** Otherwise `mypy --strict` rejected the
   library's own frozen checks when building the preset in the example. An explicit policy is better than
   `# type: ignore` in the showcase.
9. **The price list in the example is the provider's peak rates** with a check date and a link: a single
   price per model cannot account for the time of day, so we take the worst one, so that the report does
   not flatter. The empty table stays in the core: the example is a project, not a library default.

Decided in phase 8 (the live run on DeepSeek):

10. **The example's model is a reasoning class, and budgets live in the example.** `deepseek-flash` and
    `deepseek-v4-pro` spend hidden tokens out of `max_tokens` and answer in tens of seconds, so the
    example sets `judge.max_tokens=8000`, `max_latency_ms=240000`, `max_cost_usd=0.20` per case. The
    core defaults (900 / 30 s / 5 cents) did not move: a safe default matters more than a convenient
    example.
11. **`structured_output` on the OpenAI-compatible client.** `json_schema` (the default),
    `json_object` (the schema goes into the prompt) and `none`. DeepSeek rejects `json_schema` with
    HTTP 400; the example sets `json_object`. Silently falling back on a 400 would be worse: the user
    would not learn that the provider no longer checks the schema.
12. **The judge's schema travels in the prompt, not only in `response_schema`.** With `json_object` the
    provider does not see it, and the model invents the shape (12 validation errors →
    `judge_escalate` on every case). On top of that, the prompt limits the report to five issues: a JSON
    truncated by `max_tokens` is worse than a short one.
13. **There is one timeout — on the client.** `LLMRequest.timeout_s` became optional (`None`): the
    previous default of `60.0` made the client's `timeout_s` a dead setting. The example sets 180 s.
14. **`unresolved` is not compared as a value.** A free form is a bad oracle: a perfect extraction
    honestly lists the fields missing from the email in different ways. The honesty of `unresolved` is
    checked by the gate (`G1_UNRESOLVED_BUT_PRESENT`), and `SCORING` looks only at values.
15. **Reasoning is disabled in the example, not in the core.** `OpenAICompatibleClient.extra_body` is
    merged into the request body; the example sets `{"reasoning_effort": "none"}` because hidden tokens
    cost about ten times the price of a run. The README numbers refer to the mode without reasoning;
    turning it back on means removing that line.
16. **`PiiCheck.allow_paths` understands a prefix.** `evidence` covers `evidence.0.quote`: a quote is a
    verbatim fragment of the input, not free text. The rule still catches PII in `notes` and any other
    field; a domain with several contacts will narrow the allow-list to specific paths.
