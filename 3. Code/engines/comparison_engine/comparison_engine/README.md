# Comparison engine: current portfolio vs advisor PI vs optimiser PI

> **Current version (, 2 Dec 2026):** the decision mode is `dominance` only (the weighted modes named in the older text below were removed); retirement  and back-test  inside with the shared rebalancing rule SR-2 (band plus loss stop); the transition engine inside is 's. The sections below keep the wording of the version they were written for: `WHAT_CHANGED.md` and the earlier `WHAT_CHANGED_V*.md` say what changed since.

The last stage of the pipeline. It takes one client (persona), the current investments (CI) and any number of proposals (the advisor's PI, the optimiser's PI,...), runs them through every engine on equal terms, and decides which one to recommend, with its reasons and a confidence grade.

```
persona + CI + proposals
   │
   ├─ transition engine ── Day-0 cost of each move (tax, spreads, trade and surrender charges); advisor weights -> a priced post-transition record
   ├─ back-test engine ─── (0.4.0) every candidate on the SAME months (common span), same fee rule, yearly tax from the shared tax engine copy (B52; tax engine  in this version; the state Social Security rule is read from the final tax table and the age split is passed to the state calculator, backtest_engine)
   ├─ retirement engine ── (RE-156) every candidate on the SAME simulated paths (path generator), tax engine  every year (retirement_engine: indexed lookup and cache, state Social Security rules and the age-65 statements from the final tax table)
   │                        both engines use ONE copy of the tax engine: retirement_engine/tax_engine (tax engine, as in retirement_engine)
   │
   └─ comparison engine ── metrics (all engines, one table) -> suitability gates -> paired comparison per criterion (own units, own noise)
                           -> dominance rule (keep by default) -> confidence at 1 and 2 standard errors -> narrative -> HTML report
```

** (30 Nov 2026): no weights anywhere.** Only the dominance rule decides: a proposal replaces the current portfolio only if it is at least as good on every criterion (within its own measured noise) and better on one that matters, by a material amount. The 0-100 scales, pillar weights, weighted modes (persona, fixed, goals), the points hurdle and the weight sweep are deleted (`scoring.py`; the gates are in `suitability.py`). Real wealth at the last age is the median of the paired path differences (robust to fat-tailed crypto paths). Every threshold and its reason: `dominance.conventions`, written into every result and shown in the report. Embeds retirement  (per-fund beta, synthetic annuities). `../WHAT_CHANGED.md`.

** (30 Nov 2026): the projection's asset-class averages come from its paths (retirement_engine, RE-168).** Every class earns cash + beta x the US market premium measured on the path generator's own risk, instead of one borrowed 6.92% for every share class and 0 for gold and crypto (RE-36). International shares, real estate and gold now earn less than US shares, and crypto's very large swing gives it a negative compound average (a crypto holding left alone shrinks in most paths) but a high arithmetic one (it still adds return inside a rebalanced mix). Results of earlier runs will move. Built on  (mortality horizon, lifetime success).

** (30 Nov 2026): one rebalancing rule in both engines.** The back-test (backtest_engine, 0.5.0) and the projection (retirement_engine) rebalance by the team's shared rule SR-1, one file in both (`shared_rebalance.py`): every 3 months, every asset class back to target when one is more than 10% of its own target off, inside each account, IRAs and Roths first, least-tax lots, small trades skipped, costs from the cost table. Before, the back-test rebalanced each holding yearly inside each account and the projection a yearly class calendar, so part of a CI-vs-PI gap could be the rule. `settings["rebalancing"]` (SR-1 keys) now goes to BOTH engines alike; the report names the rule. Rule book: `../backtest_engine/REBALANCING.md`.

**How the decision is made:** `docs/DECISION_DESIGN.md` (read this first). Every metric and its 0-100 scale: `docs/METRICS.md`. Every convention: `docs/DECISIONS.md`. Limits: `docs/LIMITATIONS.md`.

## The decision 
1. **Gates** (pass or fail, from the client's answers): G1 loss tolerance, G2 risk direction, G3 lock-up, G4 evidence. A failing portfolio is never recommended; the current portfolio is tested too.
2. **Criteria**, each in its own units, paired over the same simulated paths or the same resampled back-test months: funded to the last age; chance the money lasts at every age; unfunded share of spending; real wealth at the last age (median of paired differences, after embedded tax); legacy goal; worst fall; worst 5% of months; growth after fees. Lifetime tax plus costs is reported.
3. **Noise**: a difference counts only beyond one standard error of itself; the verdict is repeated at two.
4. **Dominance** with materiality floors (1% of wealth, 1 point of funded plans, the less-risk route); otherwise **keep**.
5. **Reproducibility**: the pipeline delivers a switch only if the same proposal wins on three seeds.

## Run
Python 3.10+, numpy, pandas, scipy, jsonschema (the engines' own requirements). From this folder:
```
python tools/run_client.py --persona P.json --ci CI.json --pi OPT_PI.json --plan PLAN.json --advisor-weights ADV.json            # 500 paths by default
python tools/run_client.py... --advisor-model            # illustrative advisor model when no advisor PI is supplied; --last-age auto (default)
python -m unittest discover -s tests                                   # decision-logic tests (no engine runs, < 1 s)
```
Writes `results/<persona_id>/comparison.json` and `comparison.html`. From code:
```python
from cmpengine import compare_client
from cmpengine.report_html import render
out = compare_client(persona, ci, [{"label": "Advisor PI", "weights": {"VTI": 0.5, "BND": 0.5}},
                                   {"label": "Optimiser PI", "record": pi_record, "plan": transition_plan}],
                     {"mode": "persona", "paths": 500})
html = render(out)
```
A proposal is `{"label", "record"}` (a CI-schema record, e.g. the optimiser's PI writer output, optional `plan` for the Day-0 cost breakdown), `{"label", "weights"}` (priced by the transition gateway) or `{"label", "advisor_model": true}`.

## Speed
With the retirement engine's indexed tax-rule lookup (RE-156, about 90 ms to 4 ms a tax call) one projected path takes about 1-2 s; paths are split across worker processes (default cores - 2, at most 8). Measured on the build laptop: 3 candidates x 20 paths in 7 s, a whole client at 20 paths in 17 s; the back-test (tax engine v2) takes 5-20 s. Default 500 paths: the paired standard error of a success difference is then about 1-2 points (reported).

## What the report shows
Recommendation (verdict, confidence, reasons, trade-offs, what to watch) · candidates · what each portfolio holds (asset mix, largest holdings, contribution by asset class) · how the decision was made (the five steps and every threshold with its reason) · the dominance table (every criterion, every proposal, with its noise) · suitability gates · projection (money left by age, wealth fan, spendable income by age, 30+ metrics, paired statistics, cash flow by age) · back-test (growth, drawdown, rolling return, 40 full-period metrics, against the CI, stress, calendar years, rolling windows, rebalancing vs drift, where each gap comes from: waterfall, holding swaps, assumption bands) · transition cost and tax · client facts · tax sources, assumptions and every engine flag.

## Folder
| Path | What |
|---|---|
| `cmpengine/pipeline.py` | `compare_client`: one client end to end |
| `cmpengine/candidates.py` | candidates; advisor weights priced by the transition gateway; illustrative advisor model |
| `cmpengine/run_backtest.py`, `run_retirement.py` | the two engines on equal terms (common months; one shared scenario set split across processes) |
| `cmpengine/metrics.py` | every metric of every candidate; paired path-by-path statistics against the CI |
| `cmpengine/persona.py` | client facts |
| `cmpengine/suitability.py` | gates G1-G4 |
| `cmpengine/dominance.py` | the decision: paired criteria, dominance, materiality, tie-break ladder, confidence, `conventions` |
| `cmpengine/narrative.py`, `report_html.py` | the plain-language reasons; the HTML report |
| `tools/run_client.py` | command line |
| `tests/` | decision logic, gates, median wealth, conventions (59 tests) |
| `results/demo_*` | three sample clients at 500 paths (JSON and HTML) |

The engines it calls live beside it in this branch: `../backtest_engine` (0.4.0), `../transition_engine`, `../retirement_engine` (with RE-156 and `tax_engine/` = tax engine, as in retirement_engine; `cmpengine/paths.py` points the back-test at the same copy through `BT_TAX_ENGINE`).
