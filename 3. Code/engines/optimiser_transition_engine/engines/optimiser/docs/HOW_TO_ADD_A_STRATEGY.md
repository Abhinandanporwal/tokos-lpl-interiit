# How to add a strategy

A strategy only says **what book it wants**; the core solves it, prices it exactly, settles the cash, and step 7 checks and
writes it. You never touch the solver, the tax model or the output writer.

## 1. One file, five names

Create `optengine/strategies/<name>.py` (the file name is the strategy name; files starting with `_` are helpers and are
skipped). The registry (`optengine/strategies/__init__.py`) loads every such file and refuses one that lacks any of:

| Name | Meaning |
|---|---|
| `NAME` | the registry name, equal to the file name |
| `KIND` | `optimizer`, `benchmark`, `allocator`, `plan` or `goals_dp` (`plan` and `goals_dp` are never de-duplicated against the books they build on) |
| `NEEDS` | one line saying what the strategy needs; shown by `python -m optengine --list` |
| `applies(ctx) -> (bool, reason)` | whether it applies to this client; a `False` becomes status `skipped` with that reason |
| `build(ctx, deps) -> list[Candidate]` | the candidates; return `deps.skip(reason)` when there is nothing to build, or set `deps.infeasible = True` when it applies but no book meets the hard constraints |

`ctx` is the frozen `Context` (profile, lots, market inputs, models, config). `deps` (`strategies/_common.Deps`) carries
the client's `core` (shared with the A1 grid), `ci_eval` (the CI's metrics), the run's `finisher`, `options` (the finished A1
options, for plans) and `notes` (a list you append reports to).

Add the name to `PLANNED` in `strategies/__init__.py` to fix its place in the run order (an unlisted strategy runs last), and
a `strategies.<name>` block with `"on": True` (and any lambdas or grids) in `config.py`. Anything else it needs from the
config is read with `get(ctx.config, "strategies.<name>.<key>")`, never hard-coded.

## 2. A worked example (tested)

`tests/example_70_30.py` is a 70 % equity / 30 % bond benchmark. `tests/test_strategies.py` runs it through the engine and
checks its books with `check_book`:

```python
from optengine.strategies._common import BOND_ORDER, EQUITY_ORDER, available_sleeves, track

NAME, KIND = "example_70_30", "benchmark"
NEEDS = "a buyable US equity sleeve and a buyable US bond sleeve"


def applies(ctx):
    return True, ""


def build(ctx, deps):
    have = available_sleeves(deps.core)
    eq = next((s for s in EQUITY_ORDER if s in have), None)
    bd = next((s for s in BOND_ORDER if s in have), None)
    if not (eq and bd):
        return deps.skip("70/30 skipped: no buyable equity or bond sleeve")
    out, notes = track(deps.core, deps.ci_eval, NAME, KIND, "Example 70/30", {"by": "sleeve", "w": {eq: 0.7, bd: 0.3}}, [0.1],
                       finisher=deps.finisher)
    deps.notes += notes
    return out
```

`track(core, ci_eval, strategy, kind, label, target, lambdas, finisher=...)` solves one book per tracking weight (the
LP minimises the tracking distance to `target` plus `lambda` x tax and cost, within every cap), applies the finisher,
drops a book equal to a smaller lambda's, and returns `(candidates, notes)`. A target is
`{"by": "sleeve" | "instrument", "w": {name: weight}}`.

## 3. The three ways to ask the core for a book

| You want | Use |
|---|---|
| the best book for a risk / return trade-off | `core.solve(gamma, m, ...)` and `strategies/_common.candidate(...)` (as `a1_cvar_options`) |
| a book close to a target allocation | `track(...)` (benchmarks, A3, A5) |
| a book with a floor on a sleeve or a group | `core.solve(gamma, m, floor={"group_by": "sleeve", "groups": ["tips"], "dollars": ...})` (the floor is a hard constraint), as `a4_tips_floor` |
| several books over time | a `plan`: price each year with `core.tax.price(sells, base=..., terms=...)` and settle through `core.solver.apply_pot_deltas` (as `staged_half_split`) |

Always turn a core solution into a `Candidate` through `strategies/_common.candidate`, which works on **copies**: the
memoised A1 grid is shared by A1, the staged plans and A6 and must never be mutated (a test hashes it after `run_all`).

## 4. What the engine checks for you

After your strategy runs, every candidate passes through `check_book` (total identity, position = held - sold + bought,
per-pot self-financing, locked lots, caps, floor, `max_tax_this_year`, the liquidity reserve, a tax refund not credited), the risk rule, placement into real accounts, the PI
writer and a round trip. A violation becomes a flag on the candidate; it is never repaired silently. If `build` raises,
the strategy gets status `failed` and a short trace (file name, line, function; never folders); the other strategies still
run.

Two things a strategy passes on rather than computes: the exact tax arrives floored at 0 (`sol["tax_raw"]` keeps the TaxModel's
number; `_common.candidate` forwards it), and a value your strategy had to assume (not from the data) goes into
`candidate(..., synthetic=[...])`, which step 7 lists under `strategies` in `synthetic_used.json`.

## 5. Test it

Copy `tests/test_strategies.py::test_the_worked_example_of_the_how_to_runs_through_the_engine` for your module: `_check`
(the registry's own validation), `Engine._build` on a shared core, then `check_book` on every candidate. Run
`python tests/test_strategies.py`.
