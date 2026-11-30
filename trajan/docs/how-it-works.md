# trajan — how it works and why exactly like this

A document to read, not to run. Two tasks: explain the library in plain words and give
a ready justification for every decision — with alternatives, the price of the choice and the conditions
for revisiting it. The subject here is the evaluation core; the target system is the independent
verification contour, see [roadmap.md](roadmap.md).

How to read it: §1 — the problem. §2 — how it works in plain words. §3 — the decision log (the main part).
§4 — how it differs from existing tools. §5 — what we lose. §6 — how to fill it with your own context.
§7 — metrics. §8 — glossary. §9 — awkward questions.

---

## 1. The problem in general

Almost any project with an LLM has a step that must return **a structure**: extract fields from an email,
parse an invoice, recognize entities in a ticket, assemble the arguments of a tool call, fill in a request
card. That structure then goes into code: a CRM, a tariff engine, a database, billing.

Such a step breaks in four ways:

| Failure | What it looks like | Why it is dangerous |
|---|---|---|
| **Format** | not JSON, a truncated answer, an extra field, a string instead of a number | fails loudly — the most harmless case |
| **Invention** | a field filled with a value that is not in the input | does not fail at all; it quietly travels into business logic |
| **Incompleteness** | it was in the input, it is not in the output | does not fail; a human learns about it later |
| **Logic** | a date before today, loading after delivery, a weight of 300 t | does not fail; decisions are made on wrong data |

Schema validation (Pydantic, JSON Schema) covers only the first row. And this is the main thought:
**the most expensive thing is not «broken JSON» but a confident, beautifully formatted invention.** The
schema is happy, the fields are filled, the rate is computed — on wrong data.

Offline evaluations (run a dataset, look at metrics) cover the fourth part of the problem — they show what
happened yesterday, but they do not stop a specific bad answer from reaching prod today.

Hence the library's scope: **a step that returns a structure must be verified at execution time and
measured offline — with the same set of rules.**

That is why in this project the verdict is computed by code, not by the model.

---

## 2. How it works in plain words

### Analogy

The core is a printer: it prints, counts pages and reports «out of paper». The cartridge is your preset:
it holds your ink. The printer does not know what it prints; the cartridge cannot print.

The practical meaning: the same library serves logistics, support and invoice parsing alike — the only
difference is the cartridge.

### What you write (the preset)

| What | Example for request extraction |
|---|---|
| The result schema | `ExtractedIntake`: request type, contact, route, cargo, dates |
| Which fields are required | `origin`, `destination`, `request_type`; `email` — if the channel is «email» |
| Your own checks | «a refrigerator ⇒ a temperature mode is needed» |
| The rubric | how much more important accuracy is than completeness |
| The agent prompt + how to phrase feedback | role, citation rules, the style of instructions |
| The dataset | 20–40 cases with expectations and traps |

### What you get (the core)

A cycle of five steps, the same for any domain:

1. **The wrapper.** Your function is called as usual: `agent(case, feedback)`. The core does not dictate
   what is inside — a model call, two calls, LangGraph, a local model, not a model at all. The contract is
   one: return a structure (or text that I will parse).
2. **Checks by code.** Schema, required fields, formats, ranges, cross-fields, quotes, PII.
   Free, milliseconds, deterministic.
3. **The judge (by policy).** A model looks at the input and the result and fills in the rubric: is it
   confirmed by the text, was everything extracted, are there contradictions. The outcome is computed by
   **code** from the weights, not by the model.
4. **Feedback and retry.** The agent gets the original input, its own previous answer and specific
   instructions: «field `x` is not confirmed — remove it or mark it unknown». At most 2 attempts.
5. **The outcome.** `passed` / `passed_after_retry` / `escalated` (to a human, with a reason) / `failed`
   (a technical error — an alert).

Plus always: a trace (how many attempts, tokens, money, milliseconds), and an offline run that computes
the same checks on a dataset and builds a «before / after» report.

### Three modes

| Mode | What it does | When to enable it |
|---|---|---|
| `baseline` | one call, no checks | to get the «how it is now» number for comparison |
| `guarded` | the full cycle | the working mode |
| `shadow` | the full cycle, but nothing blocks — it only writes a trace | the first week on live traffic |

`shadow` is the most useful feature during adoption: you see what the system would have rejected, but you
block nobody. After a week you have **real** numbers instead of an argument about whether the filter will
reject normal requests. In code the difference is exactly two places: `result.blocking` is always `False`
in shadow, and `would_have_blocked` says what `guarded` would have done; the run status stays honest.

---

## 3. Decision log

Format: **problem → alternatives → choice → price → when to revisit**.

### U1. A library, not a framework and not a service

**Problem.** Where to put quality control: build an agent framework around it, wrap it in an HTTP service,
or make it a library?

**Alternatives.** (1) An «all-in-one» framework with agents and graphs. (2) A microservice with an API.
(3) A library installed as a dependency.

**Choice — a library.** Reasons:

- Quality control is a **layer**, not an application. A service forces data over the network and the
  deployment of infrastructure just to validate JSON.
- The project already has a pipeline, and it cannot be rewritten. A library is embedded into existing code
  with one wrapper; a framework demands a migration.
- Updates arrive as versions (`pip install -U`), not as «copy the new template».

**Price.** It does not work for non-Python projects — they need a service (left for later, see phase 8+).
There is no UI and no dashboard of its own.

**When to revisit.** Non-Python consumers (Go/Node) appear, or a shared dashboard for several teams is
needed — then a thin HTTP adapter on top of the same library, not a second product.

### U2. The preset is the only extension point

**Problem.** «Universal» usually means «knows nothing about your task»: the user starts from an empty
place and writes everything themself. That is how libraries die.

**Alternatives.** (1) A pure mechanism without defaults. (2) Many ready domain presets «out of the box».
(3) A mechanism + a minimal domain-neutral set of defaults + one showcase preset.

**Choice — 3.** The core provides what everyone has in common (schema, formats, required fields, quotes,
PII, truncations, refusals), the preset provides what is unique. The minimal preset = «a Pydantic model and
an empty list of checks» — already catches two thirds of the failures from §1.

**Price.** We must hold the line: as soon as a domain rule gets into the core, universality dies. In review
this is a separate criterion («does this check know about logistics? → into the preset»).

**When to revisit.** If three different users write the same check, it moves into the core as
domain-neutral (for example, «the sum of line items equals the total»).

### U3. A wrapper over a function, not an SDK integration

**Problem.** How does the core call the user's agent?

**Alternatives.** (1) The library builds its own mini-agent. (2) Adapters for LangChain / LangGraph /
OpenAI Agents. (3) A wrapper over any `(case, feedback) → structure` function.

**Choice — 3.** This is «universality» in the engineering sense: the library does not care what is inside.
One contract — and it works with a hand-written pipeline, with LangGraph, with two models in a row, with a
local llama.cpp, even with deterministic Python code.

**Price.** The core cannot «fix» a bad agent prompt and does not know its internals: all it can do is give
feedback and ask for another attempt. On top of that, the user is responsible for the agent understanding
`Feedback`.

**When to revisit.** If it turns out that 80% of users write the same adapter, add a ready adapter as an
optional module (`trajan.integrations.langgraph`) without breaking the contract.

### U4. Default checks — a minimal domain-neutral set

**Problem.** What to put in the box?

**Alternatives.** (1) Nothing — «maximum freedom». (2) Many checks for all occasions. (3) A set that covers
the failures from §1 and knows no domain.

**Choice — 3:** `parse`, `required`, `formats`, `ranges`, `evidence`, `pii`, `refusal`, `duplicates`,
`consistency`. Reasons:

- An empty box = everyone writes `email` validation and required-field checks anew. That pushes away
  exactly those who need the library.
- A big box = the library turns into a dump, and the user does not understand what is enabled.
- Our set is derived from §1: every item closes an observed class of failure, and this can be checked by
  tests («catches» + «does not false-positive»).

**Price.** Nine checks have to be maintained and versioned. The decision: each has its own `id` and stable
error codes; breaking a code = a major version.

**When to revisit.** If a check turns out to get in the way more often (false positives), it moves to the
`deep` tier or into the preset.

### U5. Checks are pure functions, sorted by cost

**Problem.** Checks like to grow into a «smart layer» with the network, a cache and state.

**Choice.** `check(output, ctx) → list[Issue]`: no network, no state, time comes from outside. The tier is
`fast` (microseconds) or `deep` (may go outside); the core sorts by tier, not by declaration order.

**Why.** A check test is a table «input → expected codes», without mocks and without a model. The order by
cost is because the user will certainly put an expensive check first, and it is their own money.

**Price.** Discipline: every new rule is code + two tests. That is not free, but that is exactly what
quality work is.

### U6. The judge separately, `passed` computed by code

**Problem.** Trust the model with the final «passed / did not pass»?

**Alternatives.** (1) The model itself says `passed`. (2) The model gives scores per criterion, the verdict
is computed by code. (3) Always go through a human.

**Choice — 2.** The model fills 1..5 per rubric criterion and lists problems; code recomputes the weighted
score and compares it with the threshold.

**Why.** A model that evaluates itself is systematically kind — a known effect, and it cannot be removed by
a prompt. When the threshold is a number in the config, strictness can be changed without rewriting the
prompt, and decisions can be explained with numbers. On top of that, the rubric becomes data: a change to it
lands in `preset_hash`, and the report honestly shows that the version is different.

**Price.** The rubric has to be written by hand, and everything depends on it. A bad rubric = a bad judge
(cured by calibration, §7.3).

### U7. Quotes as an optional but recommended mechanism

**Problem.** How to catch invention deterministically?

**Alternatives.** (1) Ask the model for `confidence` — poorly calibrated, almost always high.
(2) A second model checks «is this in the text?» — expensive and the same class of error. (3) Require a
verbatim quote and check its presence **by code**.

**Choice — 3**, but optional: it is enabled if the preset declares `evidence_paths`. The mechanics: for
every field there is a fragment of the source; the check normalizes case/spaces/hyphens/the letter yo and looks for the
fragment (for long ones — by similarity coefficient, to forgive OCR noise).

**Why.** This is the only cheap, explainable and non-probabilistic check of meaning: the report shows the
quote and its place in the text. It also reduces invention by itself — it is harder to invent a fact that
has to be confirmed verbatim.

**Price.** More output tokens, a bulkier JSON, and sometimes the model quotes in fragments → a false
`G4_FAKE_QUOTE` and an extra retry. That is why it is an option, not a requirement: for tasks without a
textual source (for example, classification) it is meaningless.

**When to revisit.** Derived fields appear (a sum, a rate, a normalization) — for them, a separate kind of
reference «derived from fields X, Y» and a check «the sources exist» rather than «the quote is in the text».

### U8. Escalation is a successful outcome, `shadow` is the way to sell it

**Problem.** What to do when two attempts did not help?

**Alternatives.** (1) `raise` and count it as a processing error. (2) Return the last result as is.
(3) `escalated` — a separate status with a reason.

**Choice — 3.** The reason is mandatory (`max_attempts_exhausted`, `critical_issue`, `budget_exhausted`,
`no_progress`, `input_invalid`, `judge_escalate`, `agent_error`).

**Why.** In prod this is routing to a human queue, that is, the system working. In metrics it is a rate that
is visible and can be discussed as a budget («18% goes to a human, the target is 10%»). If escalation is
counted as a failure, it will be hidden — and it will surface as customer complaints. `shadow` mode was
added by the same logic: people agree more easily to switch-on when they first see «what would have
happened» for a week.

### U9. The budget is a first-class notion

**Problem.** A retry cycle can double both cost and latency.

**Choice.** `max_attempts` (2), `max_cost_usd`, `max_latency_ms`, `max_judge_calls`. Exhaustion is
`escalated: budget_exhausted`, not an exception. Plus the «no progress» rule: if a repeated answer matched
the previous one (normalized comparison), a third attempt is pointless → `no_progress`.

**Why.** Without an explicit budget the library cannot be put into prod: it is unclear how much it can cost
in the worst case. The «no progress» rule saves money where a retry certainly will not help (the model ran
into the absence of data in the input).

**Price.** Some cases go to a human earlier than they could. Checked by the `retry_recovery_rate` metric:
if the second failure is almost always final, two attempts suffice.

### U10. Metrics with an honest denominator and hashes

**Problem.** It is easy to show «it got better» by accidentally comparing the incomparable.

**Choice.** Every metric is paired (`first_attempt` / `final`), cost is computed both per case and per
**successful** case; `preset_hash` and `dataset_hash` are written into the report, and `compare()` raises a
flag if they differ.

**Why.** `cost_per_passed_case` does not let «cheap lying» win: failures and escalations land in the
denominator. Hashes prevent comparing reports that also differ in the dataset — the most frequent silent
error in such reports.

**Price.** A little more code and mandatory versioning of the preset.

### U11. Minimum dependencies

**Choice.** Mandatory — only `pydantic`. `httpx` — in extras (`openai`, `anthropic`), the CLI on `argparse`
from stdlib.

**Why.** A library that pulls 40 transitive packages will not be installed by someone with a legacy project.
Vendor SDKs are not needed: the APIs are OpenAI-compatible, and one still needs one's own timeouts and
retries. A CLI of three commands does not justify `typer`.

**Price.** We have to maintain the HTTP client ourselves (retries, timeouts, no SSE streaming needed) —
about 150 lines, but it is visible what goes over the network.

### U12. Tests without tokens

**Choice.** `FakeClient` (answers from fixtures, including broken JSON, truncation, a refusal),
`FunctionJudge`, «recorded / played back» cassettes, a regression test on the report.

**Why.** The CI of someone else's project must be green without keys: otherwise the library will not be
adopted. Cassettes give reproducibility of real runs — one can show numbers in the README and not pay for
re-checking them.

**Price.** Cassettes have to be updated when the prompt changes, otherwise they lie. The decision: the test
fails if the cassette's `preset_hash` does not match the current one.

### U13. Judge calibration is a command, not faith

**Choice.** `trajan calibrate`: runs the judge over manually labelled cases, computes agreement,
Cohen's kappa, precision/recall and — the main thing — the `false_pass_ids` list.

**Why.** The judge is also a model, and its quality must be measured, otherwise the whole upper layer is
trust in a random prompt. The asymmetry of errors: missing a defect is worse than rejecting in vain, so
false passes are printed as a separate list.

**Price.** Manual labelling is needed (18 cases — a smoke test, not statistics; that is what it says).

### U14. Feedback is a structure, not prompt text

**Problem.** A retry is useless if the agent does not see what exactly it broke. Who turns remarks into
model messages?

**Alternatives.** (1) The core assembles ready messages — then it must know the agent's format. (2) The
agent gets only «try again». (3) A structured `Feedback` with the previous answer, issues, verdict and
instructions; the text is the agent's business.

**Choice — 3.** The previous answer is part of the contract (`previous_output`), `render_feedback()` is a
ready implementation for those who do not want to write their own.

**Why.** Otherwise the library becomes a wrapper over a specific SDK: LangGraph, bare OpenAI and a local
model have different message formats. The contract is one, the templates can be many.

**Price.** The agent has to decide once how feedback gets into the prompt. That is five lines, and they are
in the example; «out of the box» the retry will not work without them.

### U15. A broken judge does not let the result through

**Problem.** The judge is a network call: a timeout, a 500, garbage instead of JSON.

**Alternatives.** (1) Since the gate passed — let it through. (2) Retry the judge endlessly.
(3) `escalated: judge_escalate`, after the judge has itself fixed its answer with one attempt.

**Choice — 3.**

**Why.** «We could not verify» is not «we verified and it is fine». The worst kind of silence is a library
that broke and started letting everything through.

**Price.** A failure of the judge provider stops the flow into a human queue. Cured by a deliberate
`judge.enabled=False` for a while, recorded in the config, not by a silent fallback.

### U16. The budget forbids new spending but does not cancel a paid-for result

**Problem.** The cost limit was crossed on the very attempt that passed the checks.

**Alternatives.** (1) Escalate anyway: «a budget is a budget». (2) Return the passing result.

**Choice — 2.** The budget is checked before new calls; an already obtained passing answer is returned.

**Why.** The money is already spent, and throwing away a good answer is a double loss. The limit constrains
future spending, it does not punish for the past. Plus `no_progress`: a repeated answer that matched a
rejected one is not checked by the judge at all.

**Price.** A run may exceed the cost limit by the last attempt. For a hard guarantee, take the limit with
a margin of one call — that is the responsibility of the settings, not of hidden behaviour.

### U17. `shadow` keeps an honest status

**Problem.** In shadow one cannot block, but one needs to measure.

**Alternatives.** (1) Always return `passed` — the shadow report is incomparable with guarded. (2) Keep the
real status, add `would_have_blocked` and `blocking == False`.

**Choice — 2.**

**Why.** Observation metrics must be the same as prod metrics, otherwise a week of shadow does not transfer
to switch-on. And the decision «to block or not» is one property that cannot be forgotten to check.

**Price.** Calling code looks at `result.blocking`, not at `status`. The README shows only this way, but old
code that reads `status` will behave differently.

### U18. An explicit loop instead of a state graph

**Problem.** The loop is state: an attempt, the budget, the gate, the judge, the decision.

**Alternatives.** (1) A state machine / LangGraph. (2) An explicit `while` plus pure decision functions.

**Choice — 2.** The escalation decision is a separate pure function (`escalation.decide`), tested with the
table «issues × attempts → move».

**Why.** Debugging goes by the trace, not by a graph; a graph would add a dependency and a layer that would
have to be explained. A table test catches policy errors without running the agent.

**Price.** More lines in one file. When branching steps appear (tool-use, a planner), this will have to be
revisited — but by then the step contract will be different anyway.

### U19. «Passed» in the report means «correct against gold», not «the gate let it through»

**Problem.** The word «passed» has two meanings: the cycle accepted the answer, or the answer matched the
expected one. If they are mixed, a baseline without checks will «pass» almost everything and look better
than guarded.

**Alternatives.** (1) Count pass rate by the cycle status. (2) By the gold values. (3) Both, with different
metrics.

**Choice — 3.** `pass_rate_*` — by gold; separately `false_pass_rate` — the share of cases where the cycle
accepted a wrong answer. Plus `status` in the case table, to see the cycle's decision.

**Why.** The report must answer «did it become more correct», not «did the gate become kinder». A false pass
(fake pass) is the only error that reaches prod silently, which is why it has its own metric.

**Price.** `evaluate()` requires a `ScoringSpec` in the preset and refuses to work without it: a report
without gold values would measure only the gate. That is extra work at setup, and it is deliberate.

### U20. Honest denominators and no interpolation

**Problem.** Almost any metric can be improved by changing the denominator.

**Choice.** `retry_recovery_rate` is counted only among cases where there was a retry; cost — both per case
and per **correct** case; p50/p95 — by nearest rank; at a zero denominator — `0.0` plus a note in the report.

**Why.** «50% recovery» at two retries and at two thousand are different claims. Average time hides the
tail: 95 cases at 2 s and 5 at 60 s give an «average of 5 s» that will warn nobody. Cheap lying must not
look efficient.

**Price.** Zero passing cases gives `$0` in the «cost of a successful case» field; this is explicitly
labelled, but the reader has to read down to `Notes`.

### U21. The report is a file with hashes and two blocks of numbers

**Problem.** In a month nobody remembers what exactly was compared.

**Alternatives.** (1) A dashboard/SaaS. (2) JSON + Markdown in the repository.

**Choice — 2.** The report has `run_id`, the commit, `preset_hash`, `dataset_hash`, the models and two
blocks: «quality against gold» and «what the cycle did». Markdown is readable by diff, JSON is the input
for `compare`.

**Why.** A report that can be attached to a Pull Request is discussed; a report in someone else's panel is
not. Hashes turn «it got better» into a verifiable claim. If the dataset changed, the diff says the numbers
are incomparable — the most frequent silent error in such reports.

**Price.** No history and no charts: comparison is a separate command over two files. For a portfolio and a
team of three this is the right size; a department needs an external dashboard, and we do not pretend
otherwise.

### U22. The CLI does not guess the project's infrastructure

**Problem.** `python -m trajan eval` must get the agent, the model client, the keys and the cassette
directory from somewhere. Guessing by the preset name means starting a second, half-baked config.

**Alternatives.** (1) A YAML config with all paths and keys. (2) A convention on the file name.
(3) `--spec module:factory`: the project assembles the `GuardedAgent` itself.

**Choice — 3.** `--mode baseline --out ...` gives a second point from the same build.

**Why.** Keys, the base URL, the replay directory and the choice of agent are the project's code, not the
library's data. A ten-line function can be read and tested; a YAML schema over time grows branches that
nobody checks.

**Price.** The user writes a factory and knows how to build their client. For the showcase this is exactly
the code that shows the integration; for «press the button» in the future a separate template will be
needed.

### U23. Judge calibration in the same run, not a separate command

**Problem.** `meta_eval` is by definition computed over labelled cases that are already in the dataset.

**Choice.** If the cases have `human_verdict` and the judge was called, `evaluate()` fills in `meta_eval`
itself. The separate function `calibrate(judge, labelled)` remains for ready pairs.

**Why.** Two commands on the same data will sooner or later diverge: the report shows one thing, the
calibration another. One run — one set of numbers.

**Price.** Calibration is tied to the final verdict (as in prod); to calibrate the judge on «raw» answers
without the cycle, use the separate function only.

### U24. The showcase without a model: a deterministic demo agent

**Problem.** The repository needs a readable report and a working `make demo`, but there is no model key in
CI or in a fork; «an example that does not run» is not an example.

**Choice.** `examples/logistics_intake/demo.py` repeats the case's gold answer, replacing it with one
programmed defect. In the report the model is honestly recorded as `demo-stub`, not under the name of a real
model; the report header says «stub run — no model calls».

**Why.** This is how exactly the paths for which the library exists are tested: the normal pass, a retry,
escalation on a critical issue, `no_progress` and a false pass. Scripted `FakeClient` answers are not
suitable for this: one would have to write by hand «model text» that is really the agent's answer, and
escalations would not be reproduced at all.

**Price.** The demo measures the cycle, not the quality of the model. That is why the README and
`reports/README.md` say so outright, and the first real numbers appear only in phase 8.

### U25. The dataset is generated and checks itself

**Problem.** A proof quote must be a substring of the email. By hand this rule holds exactly until the
first edit: the email was changed, the quote was forgotten.

**Choice.** `build_dataset.py` builds 32 cases from Python literals and fails if a quote is not found, if a
path from `unresolved` is filled in, or if a gold answer does not pass the schema. `dataset.jsonl` is
committed as a readable artifact, and a test compares its digest with the assembled one.

**Why.** It is cheaper to catch a divergence when building the dataset than to catch `G4_FAKE_QUOTE` on every
case and think the agent is to blame.

**Price.** About 1000 lines for 32 cases and an obligation to rebuild the JSONL via `make` when a case is
edited. For 32 cases that is fine; for 300 one would need a separate editor, and then the generator would
become a hindrance.

### U26. Sample reports are generated, not rewritten

**Problem.** A report carefully written by hand looks beautiful and proves nothing; on top of that it will
diverge from the code on the first format change.

**Choice.** `make sample` runs the demo agent through the real `evaluate()` and `compare()` and rewrites
`reports/sample_baseline.*`, `sample_guarded.*`, `sample_diff.md`; a «stub run» banner is placed at the top
of every Markdown file.

**Why.** The numbers in the report are reproduced by a test (`test_example_logistics.py` fixes the same
statuses and metrics), and the link from the README leads to a file that someone really generated.

**Price.** Latencies in ms are not deterministic (the machine's clock), so there is no byte-for-byte match;
and the files have to be rebuilt when the prompt or the rubric changes — otherwise they become lies.

### U27. `Check` declares `id` and `tier` read-only

**Problem.** All built-in checks are frozen dataclasses, while the protocol declared `id: str` as a mutable
field. `mypy --strict` in the example rejected the library's own checks when building the preset.

**Choice.** In `Check` these are `@property`, not an attribute. Structural typing accepts both a plain
attribute and a property.

**Why.** The alternative is `# type: ignore` in the showcase, that is, showing the reader that types «sort
of work». The library's policy must be described in the protocol, not worked around in every project.

**Price.** Nothing: classes with a mutable attribute still fit. The protocol now formally forbids changing
`id` during a run — that was already a mistake anyway.

### U28. The price list in the example is the provider's peak rates

**Problem.** DeepSeek has two prices (peak/off-peak), while `ModelPrice` is one pair of numbers per model.

**Choice.** `runner.py` records the peak rates with a check date and a link to the provider's page. In the
core the price table stays empty.

**Why.** Erring towards overstating cost is safer than understating: the report does not look more
favourable than it is. The date and the link make it possible to notice that the price is stale instead of
believing the number.

**Price.** At off-peak hours the real cost is half the reported one. For a portfolio this is acceptable; for
production the price must come from billing, not from a constant.

### U29. Models with hidden reasoning: budgets belong to the example, not the core

**Problem.** `deepseek-flash` and `deepseek-v4-pro` are reasoning models: they print hidden «thoughts» that
are billed as output and eat `max_tokens` before the JSON begins. One case takes a minute or two, not seconds.

**Choice.** The example raises three budgets: `judge.max_tokens=8000`, `RunLimits.max_latency_ms=240000` and
`max_cost_usd=0.20` per case. The library defaults (900 tokens, 30 seconds, 5 cents) were not changed. Later
(U37) reasoning in the example was turned off, and the budgets stayed as a reserve: turning it back on is
one line, and the limits already fit.

**Why.** The default must be safe for a cheap non-reasoning judge; a project knows its model and overrides
the policy in its own place. The opposite — baking one model's budget into the core — would make the library
non-portable.

**Price.** The example's numbers are valid only for this class of models; the README says so explicitly.
The latency in the report is honestly huge — 30–160 seconds per case, and it is part of the result, not a
failure.

### U30. `structured_output`: three ways to ask for JSON

**Problem.** The client always sent `response_format: json_schema`. DeepSeek answers that with
`HTTP 400: This response_format type is unavailable now` — and the whole run turns into `agent_error`.

**Choice.** `OpenAICompatibleClient` gained a `structured_output` parameter: `json_schema` (the default),
`json_object` (the schema goes into the prompt) and `none`. The example sets `json_object` with a comment
explaining why.

**Why.** Provider capabilities are the project's seam, not the library's secret. Quietly falling back from
`json_schema` to `json_object` on error 400 would be worse: the user would not learn that nobody checks the
schema any more.

**Price.** `json_object` does not validate the shape: the model may return the wrong thing, and parsing with
a retry catches it, not the provider. But one client class also works with those that have rich structured
output.

### U31. The judge's schema travels in the prompt

**Problem.** The judge asked for JSON «according to the schema», but the schema was only in
`response_schema`. With `json_object` the provider does not see it, and the model invents the shape: 12
validation errors, `judge_escalate` on every case.

**Choice.** `build_messages` adds the response JSON Schema directly to the system message when the judge
passes it.

**Why.** The same prompt works both where the provider enforces the schema and where it does not. Removing
`response_schema` is not an option: with providers that fully support it, it is what guarantees the shape.

**Price.** The judge prompt is a couple of thousand characters longer — that is paid input on every call.
Cheaper than a retry that did not work.

### U32. The judge is limited to five remarks

**Problem.** Seeing twenty problems, the model wrote twenty long items and got truncated by `max_tokens` —
exactly when the report is needed most.

**Choice.** A rule in the prompt: at most five issues, the most serious ones, one sentence each, and up to
five instructions.

**Why.** A truncated report is useless, and a human fixes the five main defects anyway. The schema still
allows twenty — this is a prompt limitation, not a contract one.

**Price.** The judge may collapse several minor defects into one; the completeness of the report drops. This
is visible in `issues` in the trace — if more are needed, raise the limit together with `max_tokens`.

### U33. There is one timeout, on the client

**Problem.** `LLMRequest.timeout_s` defaulted to `60.0`, so the expression
`request.timeout_s or self.timeout_s` never reached `self`: the client timeout was a dead setting. A
reasoning call does not fit in 60 seconds.

**Choice.** In the request `timeout_s` became optional (`None`), while the client kept an explicit
parameter. The example sets `timeout_s=180`.

**Why.** One obvious source of truth — the client; the request may override it if really needed.

**Price.** There is no separate timeout for the judge: the agent and the judge go through one client. The
error «the judge thought for 181 seconds» becomes `judge_escalate`, not a separate code.

### U34. A cassette is recorded by a flag, not a separate command

**Problem.** `ReplayClient` could do `mode="record"`, but the example had no way to use it: a live run was
not recorded, and `TRAJAN_LLM=replay` had nothing to play back.

**Choice.** `TRAJAN_RECORD=1` with `TRAJAN_LLM=live` wraps the live client in
`ReplayClient(..., mode="record")`; every answer is appended to the committed cassette.

**Why.** A flag cannot «record» by accident (an explicit variable is needed), and the same run stays the
source of truth for the report: the cassette is a by-product, not a second run that may diverge.

**Price.** The cassette contains the answers of both models (the agent's and the judge's) — the file is
bigger than expected, but `replay` reproduces the whole cycle. The cassette key is a hash of the entire
request: a prompt edit honestly breaks `replay` with `CassetteMiss` instead of slipping in old answers.

### U35. `unresolved` is behaviour, not a value

**Problem.** In the first live run `unresolved` matched in almost no case: a perfect extraction may honestly
list an `origin.postcode` that is not in the email, or omit an optional field. Set comparison punished
style, not error, and zeroed the pass rate.

**Choice.** `unresolved` is removed from `SCORING`. Its honesty is checked by the gate
(`G1_UNRESOLVED_BUT_PRESENT`: a path from `unresolved` must be empty), not by value equality.

**Why.** The value of a free form is a bad oracle; the rule «do not lie about what you did not fill in» is
good and verifiable deterministically. A path missing from `unresolved` is not caught by this: required
fields are covered by checks, the rest is a matter of taste.

**Price.** The dataset no longer measures the completeness of `unresolved`. If that becomes important, it is
cured by a separate «subset» comparator, not by bringing back set equality.

### U36. PII in quotes is the voice of the source

**Problem.** The model quotes the email verbatim, and the email contains an email address and a phone
number. The PII check counted that as a leak and blocked half of the correct cases.

**Choice.** `allow_paths` in `PiiCheck` now understands a prefix: `evidence` covers `evidence.0.quote`. In
the example `contact.email`, `contact.phone` and `evidence` are allowed.

**Why.** A quote is not free text but a fragment of the input; the PII in it was already in the system. The
rule is meant against what travels into `notes` and other fields that nobody read.

**Price.** If the model quotes someone else's phone in evidence, the check stays silent. There is no such
field in this domain; in a domain with several contacts the allow-list will have to be narrowed to specific
paths.

### U37. Model reasoning is turned off at the project's seam

**Problem.** A full run on reasoning models cost a dollar for thirty-two cases: about nine thousand hidden
tokens per case against six hundred for the answer itself. For a showcase that is expensive and slow — `p50`
almost two minutes.

**Choice.** The client gained `extra_body`: a dictionary merged into the request body. The example passes
`{"reasoning_effort": "none"}` — answers arrive in seconds, a run costs cents. It is a single line with a
comment: to turn reasoning back on, remove it.

**Why.** The way to disable reasoning is different for every provider, and pretending it is part of the core
is not allowed. `extra_body` is an honest door for such switches: they stay visible in the project's code
instead of hiding in the library.

**Price.** We measure the quality of the model without reasoning — behaviourally a different model, and the
README says that the numbers refer to exactly this mode. If maximum quality is needed, `extra_body` is
removed and the run costs about ten times more.

### U38. The preset is described by a file, not by code

**Problem.** A «universal» library for which every new project starts with a copy of its scaffolding is
universal only in words: the user copies `preset.py` and edits the wiring instead of describing their task.

**Alternatives.** (1) Keep code only: complete freedom and complete copy-paste. (2) A fully declarative
format with the schema inside: then the agent too must be expressed as data, and it is a call to your model.
(3) A `trajan.toml` file for everything that is data, plus two `module:factory` factories for what is a
choice.

**Choice — 3.** The file holds the result schema, the rubric, comparison rules, checks, prompts, budgets and
prices. Exactly two places stay code: the agent and the judge client — that is where the provider, the key
and the cassette are. A check with a Python condition is called in `[checks] extra`, a domain hint for a
retry — in `retry_builder`.

**Why.** The boundary «data versus choice» explains why the file does not grow into a programming language:
as soon as a rule needs an `if`, it goes back into code, but stays named, not hidden.

**Price.** The file and the code may diverge — that is why the logistics example exists in two forms, and a
test compares their fingerprints: `trajan.toml` and `preset.py` must build the same preset. The order of
user checks in the file is fixed (after the common ones, before the structural ones), otherwise identical
rules would give different hashes.

**When to revisit.** If three projects ask for the same condition that is not in the file
(`required when ...` more complex than equality), the condition moves into the core as a new kind of rule.

### U39. The rule of «correct» may be a project's function

**Problem.** In logistics «correct» is a set of fields compared with a reference. In code review the correct
answer is not a field: one has to answer whether the review found the planted bug and whether it invented
anything extra. Comparison by paths does not express that.

**Alternatives.** (1) Make the project fit the task to field comparison — then either the meaning of the
metric is lost or a domain crutch leaks into the schema. (2) Bake «set comparison with tolerance» into the
core — a special case that will break on the next task. (3) Allow a `custom = "module:function"` reference
in the scoring spec, which receives the output and the reference and returns a score.

**Choice — 3.** The core still computes metrics, the report and comparability flags, but the decision «this
answer is correct» may come from a project function. It must return a `CaseScore`; any other type is a
preset error, not a score.

**Price.** The project is responsible for such a function: the core will not check that it is honest. Traps
(`traps`) do not apply in that case, and this is recorded in the docstring — if they are needed, the project
checks them itself. The report does not change: the same columns, the same hashes.

**When to revisit.** If three projects write similar «find a match with tolerance» functions, this special
case moves into the core as another comparator.

---

## 4. How this differs from what already exists

At the time of writing, the tools fall into two camps — and this is not criticism but a description of the
niche. Their details change; check the current documentation.

| Tool | Strength | What it lacks for our task |
|---|---|---|
| Guardrails AI | output validation with a repeated model request | offline regression and metrics as first-class |
| DeepEval | evaluation metrics in the pytest style, G-Eval | a built-in runtime cycle «caught → fixed → escalated» |
| promptfoo | CLI runs and prompt comparison, red-team | embedding into a prod pipeline as a library |
| LangSmith / Langfuse | tracing and datasets (often SaaS) | independence from a vendor and the same check logic offline |
| Ragas | metrics for RAG | steps that return a structure and proof quotes |

Our niche is narrow and honest: **a small library in which runtime control and offline regression use the
same preset**, and where escalation, budget and judge calibration are built-in notions. Not «better than
them» but «about something else»: they answer the question «how good is the model», we answer «what to do
when a specific answer is bad, and how much it costs».

---

## 5. What we lose for universality (and why it is worth it)

1. **The judge's rubric is universal and therefore average.** A prompt specialized for a domain will always
   be more precise. Cured: the rubric and additional instructions are part of the preset, the domain can
   override them.
2. **Metrics require a `ScoringSpec` from the preset.** The library cannot work out on its own what «almost
   right» means for your field. This is work that cannot be outsourced.
3. **The entry threshold is higher than with «just Pydantic».** One has to write a preset. We reduce it with
   the minimal preset and the showcase, but we do not remove it.
4. **One extra layer of abstraction** (~1 indirection per call). Invisible against a 2-second model call, but
   it has to be admitted.
5. **The library does not decide what is correct.** That is always a human in the preset. We provide a
   verification mechanism and measurement, not truth.
6. **Feedback is a structure, not text.** The core does not assemble messages for the model: the agent does
   that via `render_feedback` or its own template. The prompt format lives in the examples, not in the library.
7. **`fingerprint()` does not see inside its own check.** `id` and `tier` are hashed: if a custom check
   changes behaviour under the same id, the preset must override `fingerprint`, otherwise comparing reports
   will lie.
8. **The report is a file, not a service.** No run history, filters or charts; comparison is a separate
   command over two JSONs. For a portfolio and a team of three this is the right size; a department needs an
   external dashboard, and we do not pretend otherwise.

And symmetrically — what we gain: the same cycle for any domain, reproducibility, budget, escalation and a
report that otherwise get written anew in every project and usually not written at all.

---

## 6. How to fill it with your own context (checklist)

1. **Schema.** Describe the result with a Pydantic model — it is the contract for both the agent and the checks.
2. **Mandatory.** What cannot fail to be extracted; what is mandatory only under a certain condition.
3. **Domain rules.** `consistency` rules: one predicate per rule, with a code and a hint «what to do».
4. **Rubric.** What matters more — accuracy or completeness; which error is critical and which is tolerable.
5. **Prompt and feedback.** Role, citation rules, the style of instructions (imperative, narrow).
6. **Dataset.** 20–40 cases: happy, edge (noise, contradictions, incompleteness), adversarial (attempts to
   break the format, injections, traps). Plus 15–20 manual verdicts for calibration.

Then two runs — `baseline` and `guarded` — and a report that shows what the cycle gave and what it cost. If
the gain is smaller than the price, the honest conclusion is «keep only the gates without the judge»; the
library allows that with one setting.

---

## 7. Metrics in plain words

| Metric | Definition | Why | How it deceives |
|---|---|---|---|
| `pass_rate_first_attempt` | a correct answer on the first attempt | «how it is now», the reference point | — |
| `pass_rate_final` | correct after all attempts | how much will go to auto-processing | grows when the threshold is relaxed |
| `false_pass_rate` | the cycle accepted, gold says «wrong» | the only error that reaches prod silently | drops if the gate is harsher, not more precise |
| `retry_rate` | who needed a retry | the price of the cycle | — |
| `retry_recovery_rate` | among retries — the share that became correct | do retries work | the denominator is only «retried» |
| `escalation_rate` | went to a human | the cost of operations | drops if the system lies instead of escalating |
| `field_accuracy_macro` | the mean accuracy over fields | «how close» on failure | — |
| `hallucination_rate` | the share of cases that hit a trap | the main business metric | — |
| `latency_p50 / p95` | typical and bad time, nearest rank | the average hides the tail | — |
| `cost_usd_per_case` | the average price | the stream's budget | cheap lying looks better |
| `cost_usd_per_passed_case` | the price of a **correct** case | the honest denominator | at zero correct — 0.0 and a note |

Why p50/p95: 95 cases at 2 s and 5 at 60 s give an average of ~5 s that will warn nobody. p95 honestly says
«every twentieth waits a minute».

Why pass rate is counted by gold, not by the gate's decision: otherwise a baseline without checks «passes»
almost everything, and comparing modes turns into comparing the strictness of filters. The cycle's decision
is visible separately — in the `status` column and in `escalation_rate`; a false pass — in `false_pass_rate`.

### 7.3 Judge calibration

An analogy: we hired an examiner and are checking them against papers a human has already checked.

- **agreement** — the share of matches.
- **Cohen's kappa** — agreement corrected for chance. If 90% of cases «pass», then a judge that always says
  «pass» gives 90% agreement at zero kappa. Kappa exposes that.
- **`false_pass_ids`** — defects the judge missed. The most expensive class of error: it quietly reaches prod.
  The list goes into work on the rubric.

---

## 8. Glossary

- **Embedded QA** — checks inside execution, not after it.
- **Preset** — the «cartridge»: schema, checks, rubric, prompt, dataset for a specific domain.
- **Check** — a deterministic function «result → list of problems».
- **Gate** — the aggregate of checks that blocks a result.
- **Judge (LLM-as-a-judge)** — a model that scores a result against a rubric.
- **Rubric** — criteria with weights and a scale; data, not a prompt.
- **Feedback** — structured instructions to the agent for another attempt.
- **Escalation** — handing over to a human as a normal outcome.
- **Grounding / quotes** — tying a value to a fragment of the input.
- **Baseline / guarded / shadow** — three modes: without control, with control, with control without blocking.
- **Cassette** — a recorded real model answer for reproduction without the network.
- **Meta-eval** — checking the checker itself.
- **`preset_hash`** — the fingerprint of the preset version; without it comparing reports is invalid.
- **`dataset_hash`** — the fingerprint of the case set; if it is different, the numbers of the two reports
  are incomparable.
- **False pass** — the cycle accepted an answer that the gold values consider wrong.

---

## 9. Awkward questions

**«Is this not just a wrapper over a prompt?»**
A wrapper is one call and `json.loads`. Here: a contract with optional quotes, nine classes of checks, an
independent judge with a rubric made of data, a bounded correction loop, a budget, escalation as an outcome,
a trace with cost, an offline regression with metrics and judge calibration. The difference between «called
a model» and «operating a model» is exactly this.

**«Why not just structured output + a retry on a schema error?»**
Because the most expensive thing is valid JSON with an invented value. The schema knows nothing about that,
and the expensive customer learns about it a week later.

**«Why build your own wheel when promptfoo / DeepEval / Guardrails exist?»**
Each covers half: either offline evaluation or output validation. We need both halves on one preset plus
budget and escalation in prod. If a project needs only offline evaluation, it is more honest to take DeepEval,
and the README says so.

**«Why two attempts and not „until it passes“?»**
A loop without a limit is a token bill on cases where there is simply no data in the input. A limit makes the
cost predictable, and the remainder meaningfully goes to a human.

**«How do you know the judge is right?»**
There is no way a priori — that is why there is `calibrate` with kappa and the list of false passes. The judge
is a filter that reduces the flow of defects to a human, not an oracle.

**«Will this not slow down prod?»**
Yes: +1–2 model calls on problematic cases. That is why there is `sampled` (the judge on 10% of the stream,
gates on 100%), `shadow` for the first week and a time budget. Latency numbers in the report are there to
decide with numbers, not feelings.

**«Why not fine-tuning?»**
It changes the distribution of errors but gives no audit and does not remove inventions. Quotes and checks
give explainability that fine-tuning does not give at all; and it does not solve «the model confidently filled
an empty field» — that is solved by the policy «mark the unknown, do not guess».
