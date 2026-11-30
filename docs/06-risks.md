# 06. Risk Analysis

## The main risk

**Augustus is the most non-deterministic part of the system, and the most rests on it.** It decides
which circuits to call, formulates tasks and updates state. If it errs, the error is silent: there is no
crash, no error in the logs — the task simply went through an incomplete process.

The cure built into the architecture: routing is a table by declared fields (ADR-007); the plan is visible in
the task and contested by a human; the absence of a circuit in a run is always a visible state, not a skip
(§03 "Degradation"). Augustus can make the process **stricter**, but cannot silently make it weaker.

## Risk register

| Risk | Mechanism | Early sign | What we do |
|---|---|---|---|
| Augustus bypasses the contract | it has a native shell or write access | an attempt to write a file outside `pantheon run` | a profile without a shell (ADR-004), a test check at box start |
| Caesar becomes a framework | it starts calling Aurelius/Trajan, planning | "next step" fields appear in the contract | a ban on planning inside Caesar; review on every extension |
| Aurelius duplicates Trajan | it itself issues "complies with the architecture" | two verdicts on one change | Aurelius gives rules, the verdict — Trajan only |
| Two sources of truth | a copy of requirements in the registry | an edit in the file did not reach memory | the registry stores only references by id |
| Memory rots | records without provenance | to the question "why so" there is text but no evidence | a record without a reference is an opinion and is marked (`unverified`) |
| An update wiped the boxes | `latest` instead of a tag | the tag in `castrum.toml` contains `latest` | forbidden by ADR-010 |
| Containers do not fit into memory | every box holds a process | swap/memory pressure on the host | start on demand, shut down idle ones |
| Cost per box | Augustus and review in a loop | the task budget is exhausted in one attempt | budgets in `castrum.toml` and in the contract; an event on excess |
| The reader judges a truncated change | the prompt is cut at 120 KB, the diff at 200 KB; "no findings" is indistinguishable from "did not see" | the report does not say how many files got into the reading | D31/ADR-030: `Files shown`, `truncated`, in the gaps — "saw N of M files" |
| The review cache confuses different changes | after truncation two different diffs give the same prompt | `cached: true` on a new change | the cache key includes the diff fingerprint, not only the prompt |
| The bill ceiling does not stop a call | the price is learned after the model answers | a record with a price above the ceiling | the price and the overspend are recorded as a fact and as a gap; an upfront refusal is open |
| Dependence on Hermes internals | plugins/skills/ACL change between versions | an image update breaks the box | tag pinning, an upgrade as a separate task with an acceptance run |
| Personal Hermes becomes a dependency | a reverse request from the box | the box does not work without the assistant | one-way acta (ADR-011) |
| Demonstrability | everything is fine on one's own ideal example | zero findings on someone else's repository | evaluation on third-party repositories (§09) |
| A single maintainer | four circuits plus the box | one component lags a month behind | the MVP slice, refusal of parallel development of circuits |
| The portfolio story blurs | the orchestrator is a third-party product | "and what did you write yourself?" | an honest formulation: extending a harness with one's own verification circuit; the contribution is visible by ADR, tests, evaluation |
| The hidden complexity of the "real box" | a fantasy about a parcel container | an attempt to do this before the MVP | in the MVP the project is mounted (ADR-002) |
| The fast suite skips a needed check | the suite is chosen below the risk of the edit | a false `pass` where the full suite would have gone red | a lower bound by paths, check debt, the full suite at a checkpoint (D32/ADR-031) |
| The rails are bypassed by direct edits | a human edits files past the box | commits without `Pantheon-Task` in the message | record as a violation or explicitly allow exceptions (an open question in `docs/12-rails.md`) |
| Questions wear the owner out | onboarding and revisions ask too often | answers "at discretion" in a row, questions are skipped | a default for every question, ask at onboarding and revision, not on every task (D35/ADR-034) |

## Risks that are easy to underestimate

1. **The temptation of "smart routing".** As soon as Augustus starts deciding whether an architectural check is needed
   at its own discretion, a class of tasks will appear that pass without it, and no one will notice.
2. **Context leakage between boxes.** Two Hermes instances with a shared memory model will start
   retelling each other's projects to each other. We keep separate volumes and do not give the boxes shared storage.
3. **False maturity.** Beautiful reports and green checkmarks when there are no findings on real tasks.
   A sign: the number of verdicts grows, the number of found problems does not.
4. **Editing the Aurelius model to fit the answer.** The temptation to "tweak" the architecture model so the check does not
   fail is the same as editing a test to fit the code. The cure is a rule: models and rules change only
   together with a rationale in an ADR.

## When we stop

Three conditions under which it is more honest to stop and reconsider the decision:

- on five third-party repositories Trajan finds nothing that a human would confirm as a problem;
- Augustus consistently chooses a process worse than the table by declared fields (that is, its "understanding"
  harms);
- the cost of one task in the box exceeds manual work on it without a noticeable gain in quality.

The first and second are checked in [09-evaluation.md](09-evaluation.md), the third — in every run as a number.
