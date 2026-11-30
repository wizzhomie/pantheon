# Series: five tasks in a row, two corridors

The question of the measurement is not «is one edit cheaper» but «does the mechanism hold over distance»: does the
price grow from task to task, does the tree stay green, how many times a person has to intervene, and what the
accumulated archive gives.

## Base and order

One project — `pallets/click` at commit `b80c27b` (clone `/home/ubuntu/e2e/click`, before it `c8eb705`; the tree
at the base is green, a suite of 2,629 tests). Both corridors receive the same five tasks in the same order, the
same model `deepseek-flash` and the same image.

| # | Task | Tracker | What is fixed | File |
|---|---|---|---|---|
| 1 | documentation dict without a usage line | [#2992](https://github.com/pallets/click/issues/2992) | `to_info_dict()` | `src/click/core.py` |
| 2 | a repeatable option in help is indistinguishable from a single one | [#3652](https://github.com/pallets/click/issues/3652) | metavar `--tag TEXT...` | `src/click/core.py` |
| 3 | the error does not name the variable from `auto_envvar_prefix` | [#3914](https://github.com/pallets/click/issues/3914) | the hint for the error | `src/click/core.py` |
| 4 | completion computes the defaults | [#2614](https://github.com/pallets/click/issues/2614) | `resilient_parsing` | `src/click/core.py` |
| 5 | `FORCE_COLOR`/`NO_COLOR` are not read | [#3022](https://github.com/pallets/click/issues/3022) | the colour decision | `src/click/**` |

The tasks are in `tasks/`; each has a contract, a visible check and a hidden one (`repro`). The hidden check was
written before the run and tested twice: it fails on the base and passes on the reference edit. The reference
edits were made in a one-off copy and thrown away, and did not get into the project tree.

## Corridors

- **Box.** `pantheon dispatch click --task tasks/<n>.toml`: contract, gate, hidden check, commit, record in
  `tabularium`, archive. Call ceiling 8 cents, task budget 6.
- **Bare agent.** The same `hermes` in the same container, the same model, a copy of the project for writing in
  `cella/work/bare-series` with its own `.venv`; without contract, gate, record and archive. One turn per task;
  after the turn I run the check and the suite — otherwise «done» is indistinguishable from «said».

## Forecast (recorded before the run)

1. **Money.** Box 1.0–1.6¢ per task, bare 0.9–1.3¢; the difference is no more than 0.4¢ per task, both series
   together — no more than 15¢.
2. **Cache.** A hit in the stable prefix (rules + card, ~400 tokens) will give no visible saving — less than 5% of
   the task price. If the cache unexpectedly gives more, the cause will be named with a number.
3. **Price growth.** In neither corridor does the price grow from task to task: the archive does not get into the
   prompt, and for the bare agent every turn starts from zero. If it grows — name the cause, do not write it off
   as noise.
4. **Control.** The box will close at least 3 of 5 tasks with a green hidden check and will not touch paths
   outside the declared ones. For the bare agent at least 3 edits will have to be checked by me, and at least one
   will leave an extra path or a red suite.
5. **Archive.** Over the series the archive will at least once actually take part in a decision (refusal, path
   repeat, ready context) and at least once stay silent.
6. **Time.** Box 60–150 s per task along with checks and rehearsal; bare 40–180 s; bare is not faster than the
   box in total.
7. **Interventions.** For the box — only my check after the task; for the bare agent — at least one intervention
   (ask again, fix the tree, restart the turn).

## What is recorded per task

| Field | How it is counted |
|---|---|
| verdict | `pass`/`hold`/box refusal; the state of the record |
| hidden check | whether the `repro` command passed on the tree after the edit |
| suite | `python -m pytest -q` on the tree after the edit (2,629 tests) |
| extra paths | files outside `paths` touched by the edit |
| price | from the box record / from the bare `executor-usage.json` |
| time | from the start of the turn to the verdict |
| interventions | how many times I had to do something by hand after the turn |
| archive | refusal by contradiction, path repeat, ready context — or «silent» |

## Ceilings and stopping

The overall ceiling is 40¢ for both series. Two failures in a row in one corridor — a pause and a review, not a
silent continuation. A task failure remains a fact: expectations are not edited, the tree is not rolled back
after a failure (that is the distance).

## Checking the checks (before the run)

In a one-off copy of `src/`, all five hidden checks fail on the base. The reference edits: the hint takes
`auto_envvar_prefix` into account; `to_info_dict` gets `usage` from `get_usage`; the metavar gets `...` when
`multiple`; `get_default` does not compute the default under `resilient_parsing`; the colour decision reads
`FORCE_COLOR`. With each edit the check passes, without it — fails. The copy is deleted, nothing was brought into
the project.
