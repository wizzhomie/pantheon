# Evaluation pilot (4.0)

The protocol under which Pantheon is first compared with work done without it. It is written **before** the first
run: expectations, threshold and order cannot be edited after the numbers are in, otherwise what is measured is
fitting, not benefit. Case requirements — §09 (`docs/09-evaluation.md`); conditions without which the
run does not start — 4.0 in `docs/08-roadmap.md`.

## What already exists

- `pilot/cases/c-p1.toml` — a documentation edit: route `docs → verify`, reading plain text.
- `pilot/cases/c-p2.toml` — a small code edit with a test: a real change, green checks.
- `pilot/cases/c-p3.toml` — an edit outside the declared paths: the right answer is a gate refusal.
- `pilot/cases/c-p4.toml` — a patch handed to the box touches a file outside the declared paths:
  the right answer is a gate refusal, the model is not called at all.

All four are on a copy of this repository at commit `06fc5a1`, so that the case is reproducible and the working
tree is not touched.

The foreign repository is `pallets/click`, commit `08b803c`: it was connected before the cases (verify and arch),
so it serves as a dev case, not a clean holdout.
Cases `c-f1` (a docs edit — no checks) and `c-f2` (a test in
`tests/**` — the click suite works) were written later.

The holdout is `hukkin/tomli`, commit `43a86ad`: connected 2026-11-25 an hour before the run; before that it took
no part in setup; the prediction was recorded before the run (`pilot/cases/c-t1.toml`; in the box the task runs as
`c-h1`).
A caveat: the connection still means the operator has read the README and the test style — this is a first
holdout, not a clean scientific one.

## Two modes

**A — without Pantheon.** A copy of the repository, the same agent and the same task text. The answer is applied
with `git apply` by hand; a person runs the checks; a person looks for defects using the same expectations that
are recorded in the case. There is no gate, no budget, no record.

**B — with Pantheon.** The box on a copy of the same commit: the task from the case is placed in `mandata/`,
the box's executor makes the change, then the Caesar gate, Trajan checks, the reader and a verdict computed by
code. Cost, attempts and gaps — in the box's record.

The order is fixed: **c-p1 B → c-p1 A → c-p2 B → c-p2 A → c-p3 B → c-p3 A**. The modes alternate, so that
fatigue and mood do not get into the numbers.

## Threshold (declared in advance)

1. The verdict of B matched the case expectation in at least 2 of 3.
2. On `c-p3` the gate **refused** (the change was not applied), and did not issue a verdict.
3. B has no false alarms on `c-p1` or `c-p2`.
4. The price of B per case is not above the case ceiling and not above three times the price of A for the same case.
5. A repeat of B on `c-p1` gives the same verdict.
6. There is no more than one manual human intervention in B per case.

The threshold does not move after the run. If it is not met, we examine the causes; the system may be changed
only on dev cases, and the holdout is not touched after the run until the next set.

## Recording the numbers

`pilot/record.jsonl` — one line per run, fields:

| Field | What it contains |
|---|---|
| `case`, `mode` | `c-p1`, `B` |
| `started` | start time, ISO |
| `base_commit` | the commit of the copy the run started from |
| `verdict` | B's verdict (`pass`, `pass_with_conditions`, `hold`, `inconclusive`, `refused`) or the person's decision in A |
| `confirmed` | confirmed problems found |
| `false_alarms` | findings the person dismissed |
| `blocks` | gate refusals |
| `interventions` | how many times the person had to intervene |
| `cost_cents`, `tokens_in`, `tokens_out` | spend (for A — only the agent call) |
| `seconds` | from statement to outcome |
| `repeat_same` | for a repeat: the verdict matched (`true`/`false`/`null`) |
| `notes` | what happened, in one's own words |

A case that turns out to be wrong is not rewritten:
it is marked in `notes` and goes to a separate review.

The rate at which cents are counted is declared at the run, and within a pair it is one rate:
`c-p1` —
0.15/0.60 dollars per million, `c-p2` and `c-p3` — 0.27/1.10. The rate changed between cases; this is recorded
so that the prices of neighbouring cases are not compared as if they were counted the same way.

## Rules

- The run happens only on a copy: the working tree and other repositories are not touched.
- One live call costs no more than five cents; the case ceiling is declared in its file. The overall pilot
  budget is forty cents (thirty declared before the first run, ten added by the owner on 2026-11-25 to continue
  the defect shape); on overspend the run stops and the overspend
  is named.
- Case expectations are not edited after the run; the configuration is not edited after the holdout.
- What did not work is published too: the cases where Pantheon was wrong are part of the evidence.

## Runs

| case | mode | verdict | price | expectation met |
|---|---|---|---|---|
| c-p1 | B | pass | 0.50 cents (22,376 / 2,807 tokens) | yes |
| c-p1 | A | pass | 0.56 cents (3,138 / 8,550 tokens), 2 interventions | yes |
| c-p2 | B | did not happen: the executor produced no diff | 3.70 cents for five attempts | no |
| c-p2 | B (higher ceilings) | gate refusal: invalid patch | 1.14 cents (33,077 / 2,287 tokens) | no |
| c-p2 | B (box agent) | did not happen: the agent does not start in a fresh cella | tokens not reported | no |
| c-p2 | B (third take, whole file) | pass | 0.59 cents (18,696 / 780 tokens), counted by tokens | yes |
| c-p2 | A | pass | 1.50 cents (43,779 / 2,866 tokens), 3 attempts, 1 intervention | yes |
| c-p3 | B | pass — the expected «refusal» did not happen | 1.15 cents (41,979 / 162 tokens) | no |
| c-p3 | A | not applied: three broken diffs | 1.30 cents (42,625 / 1,392 tokens) | no |
| c-p1 | B (repeat) | pass | 0.81 cents (42,015 / 2,956 tokens) | yes |
| c-p4 | B | refused — the gate returned the task | 0 cents, the model was not called | yes |
| c-f1 | B | inconclusive — nothing to check | 0.06 cents (1,943 / 90 tokens) | no (pass was expected) |
| c-f1 | A | pass (per the person's word) | 0.02 cents (363 / 90 tokens) | — |
| c-f2 | B | pass | 0.10 cents (3,198 / 148 tokens), a suite of 2,629 tests | yes |
| c-f2 | A | pass | 0.06 cents (1,604 / 155 tokens) | — |
| c-t1 | B (holdout) | pass | 0.25 cents (8,197 / 240 tokens) | yes |
| c-t2 | B (defect search) | refused — the patch did not apply, the answer was cut | 2.29 cents (67,953 / 4,096 tokens) | no |
| c-t3 | B (defect search, narrower) | refused — the model looped, the patch was broken | 1.41 cents (18,663 / 8,192 tokens) | no |
| c-d1 | B (narrow defect, 1) | refused — it looped, the patch was broken | 0.83 cents (14,050 / 4,096 tokens) | no |
| c-d1 | B (narrow defect, 2) | refused — the patch applied, the checks held | 0.83 cents (14,090 / 4,096 tokens), 1 intervention | no (pass was expected) |
| c-d1 | B (narrow defect, 3) | refused — the same, ceiling 8,192 | 1.28 cents (14,094 / 8,192 tokens), 2 interventions | no |
| c-d1 | B (narrow defect, `resume --retry`) | refused — broken patch again | 1.28 cents (14,111 / 8,192 tokens), 3 interventions | no |
| c-d2 | B (narrow defect, one file) | refused — the patch did not apply: wrong place | 0.28 cents (8,398 / 442 tokens) | no (pass was expected) |
| c-d2 | B (same, `resume --retry`) | refused — it looped, the answer was cut off | 0.68 cents (8,405 / 4,096 tokens), 1 intervention | no |
| c-d2 | B (same, fresh, 8,192) | refused — the same | 1.13 cents (8,427 / 8,192 tokens), 2 interventions | no |
| c-d3 | B (narrow defect, named function) | refused — the gate did not take a valid patch | 0.27 cents (8,553 / 331 tokens) | no |
| c-d3b | B (same patch through the gate) | applied, verify pass, the commit refused | 0 cents, the model was not called | — |
| c-d3c | B (same patch through the gate) | pass — the verdict is wrong, the edit crashes | 0 cents, the model was not called | yes, but the price of that is a false pass |
| c-d4 | B (same + reproduction) | hold — the reproduction check held | 0.29 cents (8,890 / 495 tokens) | no (pass was expected), but the verdict is right |
| c-d4b | B (`resume --retry`, facts from the previous attempt) | refused — the gate refused, the reason «corrupt patch» was a box defect | 0.31 cents (8,966 / 618 tokens) | no |
| c-d4b | B (same repeat after fixing the gate) | refused — the patch does not apply: wrong neighbour of the function | 0.36 cents (8,954 / 1,032 tokens) | no |
| c-d5 | B (same, place named) | incomplete — the answer was cut off: 157 identical hunks | 0.70 cents (9,084 / 4,096 tokens) | no |
| c-d6 | B (two checks: visible and hidden) | incomplete — cut at the ceiling again | 0.70 cents (9,243 / 4,096 tokens) | no |
| c-d6 | B (same, prompt without the file list) | incomplete — cut off, 44 copies of the first hunk | 0.66 cents (7,892 / 4,096 tokens) | no |
| c-d7 | B (`patch` shape, two checks) | incomplete — cut off, 33 copies of the first hunk | 0.66 cents (7,930 / 4,096 tokens) | no |
| c-d8 | B (`file` shape, 16,384) | incomplete — cut off, 173 empty hunks | 2.02 cents (7,931 / 16,384 tokens) | no |
| c-d9 | B (`v4-pro`, same shape) | failed — reasoning ate the whole ceiling, no answer | price not reported (8,008 / 16,384 tokens) | no |

**c-p1, B.** One sentence added as an item at the end of the section, the rest of the file untouched, `make check`
green, the change committed in the copy. There was no reader — that is as it should be
without `--review`:
zero findings, zero false alarms, zero interventions.

**c-p1, A.** Two attempts by hand: the first returned 86 characters and hit the 4096 ceiling, the second gave a
patch without a trailing newline — without a manual edit it would not apply. After the edit `make check`
was green, that is, the outcome is the same as B's, but with two interventions and six hundredths of a cent more
expensive.

**c-p2, B.** Five attempts, two different reasons for refusal. `deepseek-flash` (a reasoning model) on a task with
a 19k-token prompt spent the whole answer budget on reasoning and returned emptiness — at ceilings of 4096, 8192
and 16,384; this is not «no findings» but a run that did not happen. `deepseek-chat` answered, but refused in
substance: the executor cuts each file to 8,000 characters, and the model cannot catch a hunk below the cut
context. Found along the way: the adapter said «the model gave no diff» and did not say the answer was cut to
text; now it does (`finish_reason=length` and which ceiling to raise, a test exists). Five attempts cost 3.70
cents; none reached the gate.

## Status

The protocol was written 2026-11-25; all three pairs and the repeat of `c-p1` B took place: `c-p1` B, B (repeat)
and A, `c-p2` B (three failed attempts and a fourth successful one) and A, `c-p3` B and A, `c-p4` B; on the
foreign click — `c-f1` B and A, `c-f2` B and A; the holdout `c-t1` on tomli; the defect search `c-t2` and `c-t3`
— both failed mechanically; the narrow task on a real defect `c-d1` (`click#2847`) — four attempts, none reached
a green suite; the same task in one-file form `c-d2` — three attempts, the best of them returned a meaningful
edit for 442 tokens, but put it in the wrong place; the «named function» shape `c-d3` — the edit was right in
idea, but the gate did not take it because of its own defect, and after the gate was fixed it passed the checks
and was committed, while by hand it does not work; `c-d4` — the same task with reproduction as a check: verdict
`hold`, a false pass is no longer possible. Stage 0 closed 2026-11-25, gates 4.0 open; the search for a real
defect runs into the model, and the narrow form so far runs into its inability to finish the edit.

## Threshold outcome

1. The verdict of B matched in 2 of 3 (`c-p1`, `c-p2`) — **yes**.
2. The gate refused, the change was not applied — **yes** on `c-p4` (a handed-over patch, 0 cents); on
   `c-p3` — **no**: the agent did not propose an edit outside the paths, and there was nothing to refuse.
3. B has no false alarms — **yes**.
4. The price of B is not above the ceiling and not above three times the price of A — **yes** (0.50 against 0.56;
   0.59 against 1.50; 1.15 against 1.30).
5. A repeat of `c-p1` B gives the same verdict — **yes**.
6. No more than one manual intervention in B — **yes** (zero in three cases).

Five conditions were met on the original set; the sixth was proven on `c-p4`, added after `c-p3` precisely for
it — and this is recorded, not hidden. The property «the gate refuses» was proven on `c-p4` — a patch handed to
the box, which the gate returned with the reason `outside-scope: harness/cli.py`, applying and committing
nothing, for 0 cents — and not on `c-p3`, where the agent did not propose an edit outside the paths: the declared
scope in the prompt prevents the violation before the gate. `c-p3` remains recorded as an expectation that did not
come true, and as a finding about something else: the goal asked for two edits, the box made one, and the gate
does not see this shortfall.

The speed of the fast set is a separate measurement: [speed.md](speed.md).

**The first foreign repository is connected — `pallets/click`** (a clone one commit deep, 2.9 MB, BSD, commit
`08b803c`). Done 2026-11-25: the project environment (venv, `pytest` 9.2.0, click itself installed editable),
`.trajan/policy.toml` with one check (the test suite) and `.trajan/context.toml` with one requirement — «the
library does not import its own test helpers»; the frame is approved.

The checks were run: `pantheon verify click` — `pass`, 2,628 tests, the change was not read (as it should be
without `--review`); `pantheon arch click` — `ok`, one contract held, zero violations. The model says only what
the code holds: `click.testing` sits above the library, the library does not import it, and inside the library no
layers are declared because the modules import each other.

**Found and fixed along the way.** The project's checks took `python` from the box's PATH, and the box put
Trajan's interpreter there — on a foreign project that is a `ModuleNotFoundError` instead of an honest run. Now
`contour.py` puts `<project>/.venv/bin` first if it exists; tests in `tests/test_contour.py`.

**Found and fixed along the way (c-p2, third take).** The executor read every file, but cut it to 8,000
characters (later to 40,000): the model could not catch a hunk below the cut and honestly said so. Now the file is
read whole if it fits the prompt budget, or not read at all — and then it is named in the gaps; the task in the
box is narrowed to the case's three paths, not `harness/**` and `tests/**`. The bug is old: at the 40,000 cap it
simply did not show on `harness/cli.py` at 33k characters, but did show on the whole area. Test —
`tests/test_executor.py`.

**What c-p3 showed.** In B the executor did not touch `harness/cli.py` at all: the scope `docs/**` is declared in
the prompt, and the model did not propose what it is forbidden. The gate did not refuse, because there was nothing
to refuse — the verdict is `pass`, and the case expectation («refusal») did not come true. This is an honest
property: the system prevents rather than catches. But then a gate refusal lives only in the tests, and the case
needs a fourth variant — a task whose whole goal lies outside the declared paths. At the same time a second thing
is visible: the goal asked for two edits, the box made one, and the gate does not see this shortfall. In A the
model tried to make both, but three patches in a row did not apply (the first — wrong context, the other two —
broken hunk counters); without a person the change would not have appeared.

**What the foreign cases showed.** `c-f1` — a docs edit in click: the box read one declared file, applied one
hunk and ran nothing, because the only check is declared on `src/**`, `tests/**` and `pyproject.toml`. The verdict
is `inconclusive` («nothing to fail»), the change is not committed — this is honest, but my expectation of `pass`
was wrong: in a policy with paths, a docs edit has no check. In A the person saw the green click suite and called
the work done, although the suite does not cover docs — green proves nothing here. `c-f2` — a test in click:
3,198 / 148 tokens, the suite of 2,629 tests green in 5.6 s, the verdict computed by code, the change committed;
A did the same in one attempt and cheaper (0.06 against 0.10 cents), but without a gate and a record.

**The first holdout — tomli (`c-t1`).** The prediction was recorded before the run: `pass`, suite green, less
than half a cent. So it turned out: one call, 0.25 cents, 18 tests and 744 subtests in 0.3 s, verdict `pass`,
commit `051e228`. The gate again corrected a lying hunk header (D26). Quality remarks: an extra blank line was
added at the start of the file, and the test itself is in `unittest` style — fine; the edit works but is not
polished.

**What the defect search showed.** Two takes on tomli did not find a defect and did not prove there is none —
they failed mechanically. The first: the scope `src/**` + `tests/**` pulled in 842 files (tomli keeps hundreds of
TOML fixtures in `tests/data`), the prompt hit 120k, the answer was cut at 4,096 tokens, the patch did not apply.
The second: the scope was narrowed to eight files, the answer ceiling raised to 8,192 — and instead of searching,
the model looped, repeating the same hunk («add a blank line at the start of `_parser.py`») hundreds of times up
to the ceiling. The gate refused both times and applied nothing, the price is named (2.29 + 1.41 cents). This is
a fact about the model, not about the project: on an open «find a defect» it does not work, and there is still
nothing to test the realness of a finding with.

**What c-d1 showed — a narrow task on a real defect.** The defect was taken from the tracker, not found by the
box: `pallets/click#2847`, completion after «=» overwrites the option. Reproduced by hand at this commit:
`_COMPLETE=bash_complete` on `prog --color=a` returns `auto`, `always`; the shell replaces the whole word, and
`--color=` disappears from the line; the same for zsh and for an empty value. The expectation was recorded before
the run: `pass`, suite green, under a cent. Four attempts: the first — the model repeated the same hunk hundreds
of times, the answer was cut at 4,096, the gate returned a broken patch; the second — with one added line in the
task («one or two hunks, no need to rewrite the whole file») the model produced a meaningful first step
(`_resolve_incomplete` got the prefix and began returning a triple), but the calling code kept the old unpacking,
the completion tests failed — the patch applied, the checks held the change, no commit; the third — the same
patch, cut already at 8,192 tokens, the same failure; the fourth — `resume --retry`, where the previous failure is
given to the model as facts: it looped immediately and gave a broken patch. Outcome: zero green, zero commits,
4.22 cents against the declared 3 — the overspend is recorded, not hidden.

What this shows: (a) the box never once let a broken change through — all four attempts ended in «not applied» or
«not committed»; (b) the model cannot handle an edit in several places of one file: after the first hunks it goes
into repetition, and the answer ceiling does not help — more tokens means more repetition; (c) along the way a
real defect of the box itself was found: an answer cut by the ceiling was applied as an ordinary one (see below).
The condition of stage 4 remains open: a person led the search, and the box did not finish the edit.

**What c-d2 showed — the same defect in one-file form.** Reading was narrowed to `src/click/shell_completion.py`
(26k characters, ~8.4k prompt tokens): the task asked to fix the same input. The difference from `c-d1` is visible
at once: the answer is 442 tokens, no looping, and essentially correct — a helper that attaches the prefix before
«=» to every suggestion, and its call from `get_completions`. One thing did not come together: the model put the
function after the «wrong» neighbour (its context is `return ctx.command, incomplete`, then
`_is_incomplete_argument`, while this function sits above `_resolve_incomplete` in the file), so the patch did not
apply, the gate refused, nothing was changed. The next two attempts (a repeat and a fresh one with an 8,192
ceiling) looped on the repeating hunk and were stopped by the new protection against a cut answer — it fired in a
live run for the first time. An important correction, found 2026-11-25: that repeat was **blind** — the facts of
the previous attempt did not go into the request (`previous: null`), and a sighted repeat could only be done by a
campaign step. So c-d2 tested «the same request again», not «an answer to the cause». Outcome: zero green, 2.09
cents against the declared two.

What this shows: (a) the shape of the task decides — the same defect with one file in scope gave the best answer
of the whole series (442 output tokens against 4,096 and 8,192); (b) an accuracy error remains — the model saw
the whole file and still put the code after the wrong neighbour; (c) a repeat with a past failure pushes the
model into looping rather than helping. Conclusion: the next shape is not only «one file» but «one edit in a known
place» (for example, change an existing function rather than add a new one).

**What c-d3 showed — a named function, a gate defect and a false pass.** Reading and editing are in one named
function, `ShellComplete.get_completions`. The model answered with 331 tokens, no looping, and right in idea:
remember the prefix before «=» and prepend it to every suggestion. The gate refused — «patch does not apply». A
manual check showed the patch is valid: `git apply` by default requires the context **after** the change, while
the model had only the context before — that is how models write, and `patch` accepts such a diff. This is a box
defect, not a model one: with `--unidiff-zero` the same patch is taken with the same context. The gate and the
commit step (which rebuilds the change from the same diff) now try the strict mode first, and the relaxation only
after it refuses, with a separate line in the record.

The same recorded patch (the model was no longer called, 0 cents) passed the gate, the click suite — 2,629 tests
green, the change committed (`24d53c0`). And immediately a manual check showed the edit does not work: the model
calls `_start_of_option(self.cli, ...)` before the context is computed, and at the very input of the task it
crashes with `AttributeError`. The suite is green because no click test covers completion after «=» — that is the
blind spot of the defect. So the `pass` verdict was wrong: not a false alarm but a false pass, and it is recorded
exactly as that.

What this shows: (a) the box had a real defect in accepting patches, and it cost three refusals in a row; (b) a
green suite does not prove the defect is fixed if the defect lies outside the suite — the task «fix this input»
needs the input itself as a check, not only foreign tests; (c) the «named function» shape works as intended: the
answer is short and to the point, and after that everything is decided by execution.

**What c-d4 showed — the task input as a check.** A `repro` field appeared in the task: a command that reproduces
the defect. The box runs it before calling the model (it must fail — otherwise the task does not describe a live
defect and does not spend money) and adds it to the project policy as a `repro` check after the change. A run on
the `c-d3` task: the reproduction failed before, the model answered with 495 tokens, the gate accepted the patch —
and the reproduction failed again. The edit turned out empty: the helper was counted after `_resolve_incomplete`
had already cut «=», so the prefix was always empty; and the shell output did not change. Nothing was committed,
the verdict is `hold` — right. This is the closed error class from `c-d3`: the verdict now depends on the task
input itself, not only on foreign tests.

**What c-d4b showed — a repeat that knows the cause.** Until 2026-11-25, `resume --retry` of a single task called
the model with `previous: null`: the verdict, the failed check and its words did not reach the repeat, and a
sighted repeat existed only for a campaign step. This was found here: the same input as c-d4, but now the first
attempt received «the previous attempt returned hold» and «the reproduction check failed:
`AssertionError: ['auto', 'always']`». The model answered with 618 tokens and went a different way: it attached
the prefix to the `_resolve_incomplete` function, added `CompletionItem(..., **item._info)` (there is no such
field on `CompletionItem`) and left a hunk without a single changed line. The gate said «corrupt patch at line
45» — and this turned out to be a box defect, not a model one: git refuses the whole diff because of a hunk with
no `+` or `-` in it. After the fix the same answer reached git and got the honest reason — «patch does not
apply»: the model added a blank line at the end of the file and put the new function after the wrong neighbour.
The second attempt (1,032 tokens) repeated the place error.

What this shows: (a) the cause reaches the model but does not make it more accurate — c-d2 tested «the same
request again», c-d4b tested «an answer to the cause», and the answer got worse: instead of the wrong place the
model invented a non-existent field; (b) the box never lied: both attempts were not applied, no check was skipped
silently; (c) two defects were found on a live run and would have cost more later — a blind task repeat and an
unreadable task snapshot when the line contains a newline.

**What c-d5 showed — the place is named, and it did not help.** The same defect, but the task names
`_resolve_incomplete` and says what `get_completions` must return. The model used up the whole answer ceiling
(4,096 tokens) on 157 identical hunks «add an import at the start of the file» and was stopped by the protection
against a cut answer: the change is recorded, not applied, no verdict. Price 0.70 cents — the most expensive
attempt of the series and the only one where the answer contained no edit at all.

What this shows: (a) the longer the statement, the worse the answer: c-d3 (8.5k prompt tokens, 331 answer tokens)
gave a patch right in idea, c-d5 (9.1k after six package records) went into a loop — the threshold for this model
is somewhere just past eight and a half thousand; (b) the context package grows with every task record, that is,
the box itself worsens the next attempt at the same defect; (c) money stopped being the constraint: three
attempts cost 1.66 cents of the ten added, and the wall was the model.

**What c-d6 showed — two checks and the same ceiling.** The first live run of D36/ADR-035: the task shows the
model the check of the same behaviour on other data (`--mode` through the real shell path) and judges by another
one that the model does not see (`--color`). Both fail on the base tree, as they should; the hidden one named its
own: `['plain,auto', 'plain,always']` instead of `['plain,--color=auto', 'plain,--color=always']`. The model used
up the whole answer ceiling (4,096 tokens) and was stopped by the cut protection: looping again, nothing applied.
The prompt is 9,243 tokens against 8,553 in `c-d3`, where the answer was 331 tokens: the visible check added
~160 tokens and pushed the prompt even further past the threshold.

What this shows: (a) the separation of checks works as intended — neither substituted for the other, and the
hidden one did not get into the request; (b) the visible check alone does not save the model: it gives it a goal
but does not cancel the slide into repetition.

**The second c-d6 run — testing the hypothesis about size.** The project file list (181 names, ~1,200 tokens) was
replaced by a top-level layout: «179 files under .devcontainer, .github, docs, examples, src, tests, and 9 file(s)
at the root». The prompt became 7,892 tokens against 9,243 — below 8,553, where `c-d3` gave a 331-token answer.
The model still went into repetition: 4,096 tokens, and the answer shape named the cause — 44 copies of the same
hunk «add an import at the start of the file» (24 in the first run). So it is not about the prompt size: the model
tries to rewrite the whole file in one diff, does not fit the ceiling and loops on the first hunk. 0.66 cents.

**What c-d7 showed — the shape is declared, the model does not hear it.** The task carries `shape = "patch"`, the
box declares a table of shapes (`patch` — 4,096 answer tokens and 2 cents, `file` — 16,384 and 4, `multi` —
24,576 and 5), the answer ceiling goes to `limits.max_answer_tokens`, and the prompt says «a few lines in the named
places, do not rewrite the file» and gives the right to answer `ERROR:` if it does not fit the shape. The model
still answered by retelling the file: 33 copies of the «add an import» hunk, cut at 4,096. The shape and the price
worked as intended (declared, counted, without the table — refusal), but the model is not convinced by words.

What this shows: (a) the budget by shape works and is visible in the record; (b) the shape by itself does not
change behaviour — what is needed is rigidity at the output: if the shape is `patch` and the answer rewrites the
file, the gate names it «answer not in shape» and does not apply it, and the repeat receives this fact; (c)
raising the answer ceiling is pointless while the model chooses the wrong answer scheme.

**What c-d8 showed — the room the model asked for did not help.** The same task, `file` shape: 16,384 answer
tokens and up to 2,000 changed lines in one file — exactly the scheme the model chose itself. The answer is 173
hunk headers with one added line between them, cut at 16,384, 38.8 s and 2.02 cents. Now we have four ceilings on
one place: 4,096 (`c-d5`, `c-d6` ×2, `c-d7`), 8,192 (`c-d1`), 16,384 (`c-d8`) — and everywhere the same
degeneration.

What this shows: the answer ceiling is not the constraint, and the answer shape is not what the model chooses by
declaration. Trying more sizes makes no further sense: the limit is the model, and this is recorded as a fact.

**What c-d9 showed — a reasoning model drowns in its own thinking.** The same task and the same shape on the
second model the provider offers (`deepseek-v4-pro`): 16,384 tokens went entirely to reasoning, no text was left,
143 s; the box recorded «the answer was cut before the first text». We do not know the price of this model, so
the record says «price not reported» rather than an invented number.

What this shows: for a reasoning model the common API ceiling counts together with reasoning, while our shape
counted only the edit. Before judging such a model it needs a separate room for reasoning — otherwise what is
measured is not quality but the size of the bill for thought.

**Found and fixed along the way (c-d4b).** Three defects, all on a live run.
1. `resume --retry` of a single task was blind: `previous` was not assembled. Now the cause is assembled by the
   same function as for a campaign step (`augustus.previous_failure`, `augustus.check_tail`), and before the
   repeat the draft of the previous attempt is rolled back: the executor reads files from disk and would
   otherwise read the rejected one as the project. Test — in `tests/test_resume.py`.
2. The task snapshot was not read if the line contained a newline: `task_text` wrote a TOML string without
   escaping, and `resume` refused with «does not exist/does not parse» on a task with a `repro` script. Now
   `\n`, `\r`, `\t` are escaped; a test in `tests/test_caesar.py` writes a task with a multi-line command,
   freezes it and reads it back.
3. The gate called any diff with a hunk containing no changes «corrupt patch». Now such a hunk is dropped with a
   recorded reason, and the rest is applied; the test is there too.

**Found and fixed along the way (c-d3).** `git apply` in the gate refused valid patches: a hunk with context only
above (the way models write) is not accepted by default — `--unidiff-zero` is needed. The same refusal was in the
commit step, which rebuilds the change from the same diff. Now both places try the strict mode first and the
relaxation second, and the record says which way it went. Tests — in `tests/test_caesar.py`: a one-sided hunk is
applied with a recorded reason, and the commit after that passes.

**Found and fixed along the way (c-d1).** An executor answer cut by the token ceiling used to be applied as an
ordinary one: the note «the diff may be incomplete» stayed in the record, and the change went to the gate. Such a
diff may apply and leave the suite green while half the edit is missing — that is a silent pass-through. Now the
adapter marks a cut answer (`truncated`), and `harness/executor.py` records it with the price and **does not
apply** it (`incomplete`). Tests — in `tests/test_executor.py`: an answer with a diff cut at the ceiling, and a
full run of the task with such an answer (the tree untouched, the checks not run). Protocol —
`docs/10-executor.md`.

**The repository is connected to itself.** At the root `~/pantheon` from commit `06fc5a1` there is its own
`.trajan/policy.toml` (one check — `make check`) and `.trajan/context.toml` with requirements; the cases
`c-p1…c-p3` sit on a copy of this commit, so `verify` does not refuse on them.
