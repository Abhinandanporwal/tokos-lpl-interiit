# LPL engines (final submission)

All clients, numbers and data in this project are SYNTHETIC. Human review is pending.

## What is in this zip

| Folder | What it is |
|---|---|
| `tax_engine/` | federal and state tax calculations for a client record |
| `optimiser_transition_engine/` | the portfolio optimiser (`engines/optimiser`) and the transition engine (`engines/transition`) that prices the move from the current to a proposed portfolio |
| `retirement_engine/` | the yearly retirement projection (withdrawals, required distributions, Social Security, annuities, rebalancing) with the tax engine inside |
| `backtest_engine/` | the historical back-test |
| `comparison_engine/` | tests every proposal against the current portfolio on simulated paths; it bundles the retirement projection, the back-test and the transition engine so that it runs on its own |

Every folder has its own `README.md`, tests and documentation of what it does and assumes. The copies bundled inside the comparison engine and the retirement engine are the same files as the stand-alone folders.

## Checks run on this exact content

- Unit suites of the tax engine, the back-test, the comparison engine and the retirement engine were run from the cleaned copy that this zip was built from.
- Each engine gives the same numbers on the same inputs and seeds as the earlier build it replaces: 291 paired comparison runs (97 clients x 3 seeds, 6.48 million values compared) and 107 paired optimiser runs (about 5.0 million values) matched exactly, one core per run.
- The optimiser suite (24 test files, run on a compute cluster with the 100 synthetic client profiles) passes.

## What the 3 December evening build adds
- **Advisor proposals, none or many.** The comparison engine takes any number of advisor proposals for a client, each a record in the same schema as the current portfolio and our proposal (`tools/run_client.py --advisor-pi FILE`, repeatable; labels Advisor PI 1, 2, ...). Each is priced through the transition engine as a record that keeps its own placement, and the decision runs over the whole menu. With none, only our proposals and the current portfolio are compared.
- **Advisor records are followed to the dollar.** A record is priced within $5 per product (widened to $25, then to the engine's own tolerance, when no plan is found), so a correct record on a small account is not marked untrusted by rounding dust. A record that drops an in-scope annuity is priced as its fund weights plus the surrender of that contract, and the transition engine chooses the placement of the money.
- **Bank cash and the emergency reserve (optimiser).** Bank deposits and CDs are never sold or moved by the optimiser any more (it used to sell them and put the money into the largest brokerage account, which the transition engine refuses, so most proposals were never priced), and only cash counts as the emergency reserve: bank deposits, CDs and money-market funds; an ETF, even a T-bill ETF, does not. This changes the proposals of clients whose stated reserve is larger than the cash they hold.
- **Spot gold and crypto are set aside (input policy, 4 Dec 2026).** Spot bitcoin, ether, USDT, physical gold and the gold price series are not investable wealth here: before any engine runs, the pipeline (`pipeline/input_policy.py`, called by `solve_client` and by `e2e_select`) removes them from the client's CI (any account, in scope or held away; an account that held only spot assets leaves the CI) and moves the dollars from the persona's investable wealth to its assets outside the review (`other_assets`); an advisor's proposal is stripped of them too and its accounts are conformed to the client's trimmed accounts. ETFs on gold, silver or bitcoin stay investable. The output file has an `input_policy` block (schema 1.2.0) with the dollars set aside. The early refusal of the pipeline file stays as a safety net for any other product the cost table says cannot be held. Every proposal row keeps the transition engine's sentence, and when nothing could be priced the stage lists the most common sentences.
- **Pricing placement.** The optimiser's own pipeline file (`optimiser_transition_engine/pipeline/integrated.py`) now asks the transition engine to follow each proposal's own accounts and to refuse a plan that makes less than 90% of the asked change, as the end-to-end pipeline already did; without it a client's proposals could all be marked untrusted and the run ended without a recommendation.
- **Optimiser, strategy A1.** When no candidate met the client's risk limit it stopped with a `KeyError` and three dependent strategies failed with it; it now returns an empty option list.
- **Retirement engine, married filing separately.** A separate filer with Social Security could not be projected (`social_security_mfs_residence_unknown`); the persona's own answer (`household.mfs_facts.lived_apart_all_year`) is now passed to the tax engine.
- **Version texts.** The engines' version texts in their output files carry no release number.

## Known limits

- Three retirement-engine tests (`test_path_bank` x2, `test_speed_paths`) can fail on some machines: a matrix product in the path generator returns last-digit different numbers for the same path when it is made in a block of another size. Results are reproducible for a given block size; the numbers were left unchanged on purpose.
- The optimiser needs `cvxpy` and `highspy`; the other engines need numpy, pandas and scipy only. Python 3.11 or newer.
- The supplied data packages inside the engine folders (tax tables, cost tables, personas, client record schema) are kept exactly as supplied, with their own manifests and notes; some of their notes use the abbreviation "IIT" for individual income tax.
- Third-party market data in the data pack is labelled as not cleared for redistribution and for evaluation only.
- Results are synthetic-data results: no claim is made about real clients or real markets.
