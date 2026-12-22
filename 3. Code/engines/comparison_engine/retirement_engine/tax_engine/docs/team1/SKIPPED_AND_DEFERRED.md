# Person 1 — things we are skipping, approximating, or leaving to others

Register of everything the transactions/lot/account-event work does **not** do, or does only in a limited way. Updated 13 Nov 2026, after Delivery C. Policy set by the user: implement what the supplied rules or data support; where rule and data are both missing, remove the feature and record it in `ASSUMPTIONS.md`; prefer an engine that works for 99% of cases over one that tries to cover 100% and stalls.

**"Where":** the file and place where the skip happens. *existing* = code in `annual_tax/account_events.py` (Person 3's file, unchanged) that already refuses today. Status: `skipped`, `removed` (taken out on purpose), `limited`/`approximated` (works with a documented simplification), `implemented`, `not mine`.

## A. Skipped or removed because there is no supplied rule or data

| ID | What | Status | Why (short) | Where |
|---|---|---|---|---|
| S1 | **Return of capital (ROC)** reducing basis | skipped (user: written off, final) | Rules L-B0027-V00011/12 exist and V2 has ROC on 176 fund payments, but the user chose to write it off: there is no back-test history of when companies paid ROC. A built-and-tested version was removed on 13 Nov. Any ROC component is refused as `unsupported`; the adapter drops the ROC fraction (T1-28) | `distributions.parse_distribution()` |
| S2 | **Stock splits** | skipped (data exists, rule missing) | V2 holds 210 split events, but no supplied rule gives split basis handling and the asset prices and distributions are already split-adjusted, so applying a split to lots would double count. A `split` event is `unsupported_event_type` | `transactions._parse_event()` |
| S3 | **Other corporate actions** (mergers, spin-offs, reorganizations) | skipped | No rules, no event data | `transactions._parse_event()` |
| S4 | **Gift and inherited lots** (dual basis, tacked holding period, section 1014 basis) | removed (user) | The CI lacks donor facts and section 1014 elections. Not modelled: basis stays as reported, the lot's term is `unsupported`, and such lots (and `unknown` ones) are not purchases, so they are never wash-sale replacements | `lot_ledger.holding_term()`, `wash_sales.analyze()`; existing `account_events.py:119-126` |
| S8 | **Roth ordering, qualified status** | skipped | No supplied rule found. The caller-reported taxable part is carried once | `retirement.post_roth()`; existing `account_events.py:176-205` |
| S10b | **Annuity: joint-life exclusion ratio, refund/period-certain adjustment, losses on surrender** | skipped | No two-life table in the supplied data; refund adjustment not supplied | `annuity.post_annuity()` returns `unsupported` records |
| S11 | **HSA non-medical distributions and exceptions** | skipped | No supplied inclusion/exception rules | existing `account_events.py:210-223` |
| S12 | **Bond OID/premium, TIPS inflation accrual, municipal and Treasury state treatment** | skipped | Needs coupon, issue and purchase dates and accrual data (audit T-08) | unsupported event type |
| S13 | **Collectibles, section 1256, REIT section 199A, digital-asset special characters** | skipped | Needs typed characters and worksheets (audit T-09) | unsupported event type |
| S29 | **Form 8606 special computation** (same-year nondeductible IRA contribution) | skipped | L-B0446-V00010 says a special computation is required but does not give it. The record is `unsupported` | `retirement.post_ira()` (`ira_special_computation_required`) |

## B. Data or rules exist, but not implemented here (reasons in ASSUMPTIONS "Could have been implemented")

| ID | What | Status | Why not |
|---|---|---|---|
| S9 | **RMD required amount** (rmd_tables, RET-02) | skipped (user, 13 Nov) | Taxing what was actually distributed does not need it; it matters to a projection that generates withdrawals. RMD-taken is never added as an extra distribution |
| S14 | **Account-wide average-cost basis election** (L-B0026-V00007/8/51) | skipped (user, 13 Nov) | No input carries the election; FIFO is used (T1-1). The same-date pro-rata rule (T1-4) is a separate convention |
| S15 | **Specific identification, HIFO, LIFO** (L-B0026-V00006) | skipped (user) | Would complicate the back-testing engine. A `lot_selection` field is refused |
| S21 | **Qualified-dividend 60-day holding test** (L-B0027-V00013) and verification of reported characters (the data's `qualified_income` column is filled in only 72 of about 15,000 rows; T1-27) | skipped (user: keep simple) | Characters are taken as reported (the broker's test is already in the figure); the test needs ex-dividend dates and per-lot holding history |
| S22 | **Wash sales through options, contracts and short sales** (L-B0025-V00061, V00066) | skipped (user, 13 Nov) | No such instruments in the asset universe (equities, ETFs, bonds, TIPS, cash, gold, REITs, crypto); no event types for them |
| S28 | **Employer-plan items**: pension simplified method (RET-05), NUA, plan loans, SEPP (RET-03) | skipped (user, 13 Nov) | Data exists but outside the IRA/Roth/annuity priority of the workflow |
| S10c | **Partial 1035 exchange** (ANN-02 partial_* records) | skipped (user, 13 Nov) | Rules exist; needs basis allocation and 180-day tracking; rare. Returned as `unsupported` |

## C. Not mine (another person owns it)

| ID | What | Owner |
|---|---|---|
| S16 | Capital netting, carryovers, annual tax | Person 2 |
| S17 | Public API, canonical TEAM-V1 types, shared files | Person 3 |
| S18 | Fees, surrender charges, transfer costs (only eligible buy/sell costs inside an event are handled) | cost layer |
| S19 | Policy-year selection (`law_year` is carried; 2025-dated rules are treated as current, T1-26) | Person 2/3 |
| S27 | **10% additional tax on early distributions** (rate L-B0410-V00001, age 59 1/2 L-B0401-V00003) and its exceptions | Person 2. Records carry `additional_tax_base` and `additional_tax_status = base_provided_for_tax_calculation` |
| S30 | Tax-exempt-interest treatment | Person 2 (`income_inclusion_amount = null`, `separate_fact_not_income_here`) |

## D. Implemented with a documented simplification

| ID | What | Status | Simplification | Where |
|---|---|---|---|---|
| S5 | **Wash-sale coverage** | implemented | With no `wash_sale_coverage`, the supplied events are assumed complete (result says `assumed_complete`). An explicit but short or incomplete statement makes the sale `pending`. Pending also when the rules are unavailable or a replacement lot's basis is unknown | `wash_sales.analyze()` (T1-10) |
| S6 | **Wash sale with IRA replacement** | implemented | A `purchase` with `tax_bucket = tax_advantaged` is a trigger only: the loss is disallowed and no basis is added anywhere (L-B0025-V00062/89/90) | `transactions._run()`, `wash_sales.analyze()` |
| S7 | **Traditional IRA pro rata** | implemented | Form 8606 lines 5, 6, 10 to 14 from the supplied records. Line 9 = lines 6+7+8 is not in the supplied text but was checked against the printed 2026 form (T1-17); ratio rounded to 3 places; caller supplies figures after removing rollovers/QCDs | `retirement.post_ira()` |
| S10 | **Annuities** | implemented | Withdrawal, contract loan, full surrender, direct whole 1035 exchange, and single-life annuitized payments (Pub 939 Table V multiples, supplied) | `annuity.post_annuity()` |
| S20 | **Holding-period term and wash evaluation on sales** | implemented | Term only for purchases and reinvested dividends; a 2025-dated rule is treated as current (T1-26) | `lot_ledger.holding_term()`, `wash_sales.analyze()` |
| S23 | **Overlapping wash matches** (a lot that is both a replacement and later sold at a loss; same-lot remainder; several losses sharing replacements) | approximated | Matching order is a convention (T1-9). Units of each lot are used earliest first, each once (T1-16). The same-lot remainder is a replacement (T1-15). A replacement sold later at a loss carries the deferred loss in its basis, and its own disallowance uses the unadjusted loss | `wash_sales._take()`, `analyze()` |
| S24 | **Replacement lot larger than the matched units** | approximated | Basis adjustment spread over the whole lot and the lot's term `unsupported` (T1-11); info issue `wash_sale_partial_replacement_approximation` | `wash_sales.analyze()` |
| S25 | **Capital gain distribution term** | implemented | Long-term by supplied rule (L-B0443-V00012, L-B0027-V00004). OID/accrual characters are skipped (S12) | `distributions.post_distribution()` |
| S26 | **Units at acquisition for opening lots** | limited | The ledger only knows an opening lot's current units; a lot partly sold before the batch understates replacement capacity | `transactions._run()` |
