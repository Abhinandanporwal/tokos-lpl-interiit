# Results of the run: 34 synthetic clients

All clients, portfolios and numbers are **SYNTHETIC**. No real person, account or advisor is described. Human review is pending.

These are the outputs of the end-to-end pipeline for the 34 clients of the client pack (`CP01` to `CP34`): one run per client through the web app in its default mode, which passes the input to the pipeline and saves the pipeline's single output file.

| File | What it is |
|---|---|
| `results_decisions.csv` / `.json` | **one row per client**, 20 columns: the decision (`decision_code`: one of four outcomes), the delivered portfolio, the basis and grade of the decision, the verdict of each of the three seeds |
| `results_portfolios.csv` / `.json` | **one row per client and portfolio**, 37 columns: the current portfolio, each of our proposals and each advisor proposal, with the transition cost and tax on day 0, the back-test figures (`bt_*`), the simulated-path projection figures (`proj_*`), the paired difference against the current portfolio on the same paths (`paired_*`) and the class against the current portfolio on each seed (`vs_ci_seedN`) |
| `per_client/CPnn_result.json` | the engines' single output file for the client (schema `lpl_client_result`): decision, table of portfolios, the three seeds, the assumptions and limitations that apply |
| `MANIFEST.csv` | SHA-256 of every file here |

## The four outcomes (`decision_code`)

| Code | Meaning | Clients |
|---|---|---|
| `RETAIN_CI` | keep the current portfolio | 20 |
| `SWITCH_TO_ADVISOR_PI` | full transition to the named advisor proposal | 8 |
| `PARTIAL_TRANSITION_OUR_PI` | transition to our proposal that keeps at least one in-scope holding of the current portfolio (in whole or in part) | 3 |
| `FULL_TRANSITION_OUR_PI` | transition to our proposal that sells or moves every in-scope holding | 3 |

An advisor proposal is always a full transition. A client without a result would stay in the table as `NO_RESULT` with the reason; every client of this run has a result.

## How to read the tables

- A value that does not exist for a row is empty (`null` in JSON); `status` and `transition_warnings` say why.
- Money is in 2026 US dollars, after tax unless the column name says otherwise. Rates and probabilities are fractions (0.44 = 44%).
- `delivered` is true for the one portfolio the engine delivers for the client. A switch is delivered only if the same portfolio wins on all three seeds (100, 100 and 200 simulated paths); otherwise the current portfolio is kept. A portfolio replaces the current one only if it is worse on no criterion and better on at least one, compared on the same paths with one standard error as the tolerance. Nothing is weighted.
- `vs_ci_seedN` is the class of the portfolio against the current one on seed N (`dominates`, `trade_off`, ...).
- `grade` (`HIGH` or `MEDIUM`) is the confidence grade of a delivered switch; it is empty for `RETAIN_CI`.
- The portfolio tables and the per-client files are the same numbers: the per-client file holds the full detail (per seed, with the assumptions and limitations), the tables the flat view of it.

## Limits

- The clients are synthetic and the pack is not a population sample: its last 15 clients (`outcome_showcase`) were constructed so that the engine's other outcomes appear. The share of switches in this table says nothing about how often a switch is right for real clients (`CLIENT_GENERATION.md` in the client pack explains how the clients were made).
- The simulation uses 100 to 200 paths per seed: results near a threshold can change with the seed, which is why a switch needs all three seeds.
- In the result files only the explanatory text was cleaned (version labels, internal source references and names of internal tools are removed or replaced by a short notice); numbers are unchanged, and the app's run identifier is replaced by the client id.
- Third-party market data in the data pack is labelled as not cleared for redistribution and for evaluation only.

## AI-assisted work

The engines, the client builder and the generation of these results were developed with an AI coding assistant under the team's direction; the team reviews and owns the results.
