# Assumptions and methodology

Version of 3 December 2026. This file consolidates the assumptions and the method of each part of the pack. Each section points to the file that holds the full record. Counts were computed from the files of this pack when it was built. Tags used in the source documents: a value is either **as collected** (from a cited source), **derived** (computed by a script), a **proxy** (a stand-in, labelled), an **assumption** (a stated choice with its reason), or **synthetic**. An empty value is "not known", never zero.

## 1. Rules that apply to every part

| Rule | Where it comes from |
|---|---|
| Tax: current U.S. federal rules and the relevant state rules; one fixed present-law set, tax year 2026 where an official 2026 document exists, else the latest earlier year, flagged per row; no prediction of future law | the problem statement and the organisers' answers (Q18, Q35: "use current federal and relevant state tax rules for a stated tax year") |
| Costs: today's costs for everything charged at the moment of a transition; the costs of staying are counted as well | `cost_data/README_COST_DATA.md` |
| No dataset was supplied: public sources only; synthetic data only where real data is unavailable, always labelled | the problem statement |
| Missing product details: reasonable documented assumptions, each labelled in its row | the problem statement |
| Unknown is never zero; a refused or missing value is shown as missing | all limitations files |
| Proxies are labelled; a proxy never replaces a fact silently; no pre-inception history is fabricated | `asset_data/LIMITATIONS_AND_CONSTRAINTS.md`, sections 2 to 6 |
| Fund expense ratios are already inside fund prices and distributions: never deducted a second time | `asset_data/NOTE_expense_ratio_do_not_double_count.md` |
| Results are evidence of past behaviour, not a guarantee | all |

## 2. Tax data

**Method.** The table was built from three streams under a stated precedence rule (values from the scripted extraction loop of early November 2026 that copied each fact with an exact quote and a document hash from an official document come first, then values read from official documents in the later November 2026 work, then the secondary compilation only where nothing above covers the fact): record_14nov 16,224, loop 15,639, tax_team 1,721, base_rule_evidence 385, base_rule 261, gap_overlay 170, loop_postfreeze 9 rows. Every record keeps the tax year, a tier of source quality (meanings below), an exact quote and the SHA-256 of the saved document. Source records were re-checked by an independent audit script (0 failures reported for the November 2026 records; see `tax_data/CONTEXT_AND_LIMITATIONS.md`).

**Size of the shipped table (28 Nov 2026).** 34,409 rows; 31,887 are `recommended` (the best row of its key that also carries the newest year of its family). Recommended rows by tier: tier 1: 17,396, tier 2: 360, tier 3: 12,249, tier 4: 578, tier 5: 733, tier 6: 366, tier 7: 53, tier 8: 54, tier 9: 8, tier 10: 36, tier 11: 54. Meaning of each tier (the table's own `tier_label`): 1 = official 2026 document (final); 2 = official 2026 document, qualified: ESTIMATE, PRELIMINARY or WITHHOLDING document; 3 = official, latest year found (older than 2026), or loop-verified undated; 4 = verified by an official statement / statute / date window (tax-team encoding), or a record of an undated official page; 5 = derived from a verified statement or schedule (weaker); 6 = consistent with the latest official document, which is not a 2026 one; 7 = tax team, SECONDARY source (Tax Foundation), unverified; 8 = tax team, primary agency source cited, not checked; 9 = tax team, source id not in the tax team's source list, unverified; 10 = ASSUMED by the project (user decision 14 Nov 2026): no source found; capital gains treated as ordinary income. Lowest rank; replace as soon as a source is read; 11 = ASSUMED by the project (user decision 15 Nov 2026, Decision 42): this state's own document for the cell was not read; the method read in other states is applied. Lowest rank; replace as soon as the state's document is read. Recommended rows by tax year: 2016: 228, 2017: 149, 2018: 773, 2019: 133, 2020: 328, 2021: 2,021, 2022: 463, 2023: 419, 2024: 2,260, 2025: 4,563, 2026: 19,263, assumed (no year): 90, undated: 1,195, undated page, retrieved 2026-11-14: 2.

**Assumptions inside the table** (all labelled in the rows; reasons in `tax_data/CONTEXT_AND_LIMITATIONS.md`, section 5, and `tax_data/tax/DECISIONS_AND_ASSUMPTIONS.md`):
- tier 10: capital gains taxed as ordinary income in 18 states (a labelled assumption);
- tier 11: start points for Arkansas and New Jersey, the other-state credit cap in 15 states, part-year scope and method in several states;
- derived deductions (tier 5) where a state follows the federal amount;
- older-year values where no 2026 document was found (for example Michigan exemptions), flagged by `tax_year` and `is_fallback_year`.

**Limits.** State base rules are from 2025 documents; some state cells are partial; local taxes exist for ten states only (a place without rows is "not covered", not "no tax"); some states build their tax base on their own lines (`own_tax_base`). The full list of what is open is in `tax_data/CONTEXT_AND_LIMITATIONS.md`, section 6. The change notes of 20 to 22 November are in `tax_data/tax/ENGINE/CHANGES_*.md`.

## 3. Asset data

**Scope.** Daily data from 10 Nov 2016 (monthly series dated the 1st keep the 1 Nov 2016 observation); nothing earlier is held. 775 products have price rows (8 of them are flagged `excluded_product`: foreign-domiciled companies and one stablecoin, rows kept and flagged). Row totals by table, as counted when the data was released: distributions 30,696, facts 395, prices 2,134,663, series 148,165, series_annual 70, splits 212.

**Method and labels.** Every row keeps its `source_file` and `source_row`; every correction, fill or proxy has a `data_status` label and a `fill_id` in `asset_data/FILL_REGISTER.csv` (one row per correction). The glossary of labels with their counts is in `asset_data/LIMITATIONS_AND_CONSTRAINTS.md`, section 12. Prices are split-adjusted; split events are recorded, not applied again. Total-return series are not stored: compute them from ONE price source per product plus its distributions.

**Main limits (full list in the limitations file):**
- survivorship: every product with prices still trades in October 2026; the stock list is a present-day list, so single-stock back-tests overstate what an investor could have earned;
- 24 funds and other products start after 2016 (launch dates); a short history is a stated limit, not a gap, and any proxy used to lengthen it must be labelled;
- spin-offs and similar corporate actions are not resolved for 32 stocks (41 dates); a price-only back-test must flag these dates;
- the tax character of fund payments is known per payment for a minority of payments; the rest rests on year shares, nearest published year, sibling funds or is unknown (counts in section 4 of the limitations file); single-stock dividends are `not_assessed_single_stock`;
- not in the data at all: direct property, private assets, collectibles, individual bonds, options, annuity payout rates by age and sex (supplied instead by the synthetic annuity package), indexed and RILA annuity terms of real contracts, mortality tables, money-market 7-day yields;
- crypto: Binance series from 8 Mar 2019 with holes, Yahoo closes as a second source, no ether data before 9 Nov 2017.

## 4. Cost data

**Decisions recorded in `cost_data/README_COST_DATA.md` and `cost_data/TIER_DESIGN_PROPOSAL.md`** (each cell of the cost tables names its basis: an observation id, a decision, or an assumption):
- transaction costs are set per asset class and liquidity tier, each with a favours-transition, a base and an against-transition value; a spread is a full spread and half is charged per leg;
- the advisory fee is a parameter of the solution, not an LPL schedule: the base value is an assumption with a sensitivity band and a break-even fee (the organisers state that no official LPL fee schedule is provided and that the $10,000 example is illustrative);
- recurring costs are counted only if the return series of that holding is gross of them;
- where a product has no figure of its own (for example the spread of 164 ETFs) a bracket of figures that are held is used, labelled as an assumption (rule P02).

**Limits** (`cost_data/LIMITATIONS_AND_CONSTRAINTS.md`): no source for dealer mark-up on individual bonds, crypto market spread and back-end loads of current funds (not charged, flagged in the output); the contract terms of a client's own annuity and a plan's own fees come from the client record; the commission size schedule below LPL's printed maximum is unpublished.

## 5. Personas, current-investment records and clients

- **Persona** (`persona_data/`, schema 0.12.0): what is asked of a client in 14 tables, the backend assumptions (inflation, returns, tax rules and fee schedule are system assumptions, never client questions), and the rules for unknown values (`unknown_fields`). Questions a client cannot answer (an age to which money must last, a personal life expectancy) are not asked; the solution reports probabilities instead.
- **54 persona records** describe types of client; money figures follow the Survey of Consumer Finances 2022 (households aged 35 to 80 with financial assets of $100,000 to $5 million, 2026 dollars); coverage of the structural traits is in `persona_data/PERSONAS.md`.
- **Client sets** (`synthetic_data/client_sets/`): individual clients with a concrete value in every field and a full current-investment record; quotas and seeds are stated in each set's README; the state of each client is an assignment (in `CLIENTS_100_2026-11-16` every one of the 51 jurisdictions has at least one client).
- **Current-investment (CI) schema 0.1.2** (`schemas/ci_schema_0.1.2/`): accounts, holdings, lots, annuity facts, with arithmetic and cross-field rules and tests.
- **Test portfolios with annuities:** 771 generated cases with annuities of every type (variable with rider, income single and joint life, deferred income, fixed indexed, RILA, fixed MVA, period certain, qualified).

## 6. Synthetic annuity and longevity package (v2.1)

Labelled assumptions, not insurer data; every number is in `synthetic_data/annuity_synth_v2.1/config/` with its reason in `ASSUMPTIONS_AND_LOGIC.md`; the client's own contract term always wins; outputs are given as bands (low / base / high). **Planning horizon rule:** H is the age at which the chance that someone in the household is still alive falls to 10% (bands 25% and 5%); projections run to the later of H and 100. Validation: the package's own property checks (`VALIDATION_REPORT.md`).

## 7. Inflation path

One deterministic path, a written-down assumption rather than a forecast: `rate(n) = LONG_RUN + (START - LONG_RUN) x PERSISTENCE^n` with START 3.93%, LONG_RUN 2.40%, PERSISTENCE 0.65; the price level is the product of (1 + rate). Worked example and the re-check script: `reference_data/inflation_path/`.

## 8. A note on internal names

Some documents inherited from the build (for example `persona_data/PARAMETERS.md`, `asset_data/LIMITATIONS_AND_CONSTRAINTS.md`, `asset_data/schemas/*.json`) refer to the collector's earlier working folders and release versions, and carry dated change notes of November 2026. In this pack every earlier package name was replaced by the name of the matching folder (`asset_data`, `tax_data`, `cost_data`, `persona_data`, `ci_schema`); working folders that are not part of the pack (research archives, downloaded documents, build folders) therefore appear under those names too, although they are not inside it. The tables shipped here are the final versions. Where a document and a table disagree on a count, the table (and the counts in this file) win. Provenance labels inside table cells and registers (for example `collected_dataset`, `scripted_round1`, `shared_inflation` in `source_file` or `source_group` values) are collection-round labels; they are neutral names used identically in every table, register and file name, so that tables and registers still join.

## 9. Not covered by this pack

The solution's engines, the method that decides the best overall outcome, the back-test results and the AI/ML guardrails are described in the Technical Report and the source code, not here.
