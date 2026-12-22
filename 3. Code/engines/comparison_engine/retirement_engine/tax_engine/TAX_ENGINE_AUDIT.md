# Tax engine audit

Audit date: 2026-11-12. This audit covers the local workspace snapshot; GitHub branch `add-annual-tax-engine` at commit `fe9c77674096595623f4e90ae58467fe8119e9a3` differs in at least `annual_tax/engine.py` and `annual_tax/federal.py`, so findings and line numbers must be rechecked against that branch before applying them. Scope: `annual_tax/`, its live contracts, policy bundle and root tests; archived colleague engines are data/reference material, not the active implementation. This is a review, not a tax return certification. The original LPL Finance problem statement was not found by a repository filename/content search; therefore its complete requirements cannot be extracted or verified. The user's task is treated as the available requirement statement, and repo contracts are identified separately. Numerical examples below state their assumptions; 
ull` is a deliberate refusal, not a computed zero.

## 1. Engine map (short)

- Public API: `annual_tax.engine.calculate(persona, portfolio, scenario_id=None)` or `AnnualTaxEngine.calculate(...)`; CLI `python -m annual_tax --persona... --portfolio... [--summary]`. Repository searches found no production integration calling the API outside this package; tools and tests exercise it. There is no PI comparison or decision/backtest caller in the active code.
- `inputs.py` and 
ew_ci.py` validate Persona 0.5.0 and nested CI 0.1.0; `account_events.py` normalizes accounts, owners, holdings and lots and accepts a reported Roth taxable part; `realizations.py` dispatches it. CI lots include ID, units, acquisition and basis, and accounts have owner/type; there is no executable trade ledger. Persona provides annual income streams, household, tax inputs and carryovers. Holdings expose income character shares rather than actual payments. `federal.py` assembles represented income and partial diagnostics; `jurisdictions.py` and `health.py` address state/local and health; `reporting.py` summarizes. `engine.py` returns component status, issues, trace, policy hashes, nulls for unresolved annual totals and carryovers.
- Policy loads CSV evidence through `policy.py`: ordinary brackets, standard/additional deductions, preferential thresholds/rates, NIIT thresholds/rate, state bands and Medicare parameters are among available facts. Selection is fixed to 2026, with explicit latest-earlier/undated fallbacks; year and fallbacks are traced, not independently verified by this audit. Scenario year is metadata and must match CI year, but does not select law. There is no caller-supplied rule set. CLI uses Decimal for JSON numbers, ISO dates and USD; direct API can receive floats; serialization returns Decimal strings with no automatic cents rounding.
- Tests cover schema and relationship validation, snapshot lots/holding period, basic bracket/preferential/netting and NIIT helpers, missing-data behavior, Roth reported amounts, state/health diagnostics, and synthetic integration. No executed annual trade ledger, wash-sale allocation, generated carryforward, full annual return, positive-tax state return or current-law replay is tested. Some legacy docs describe the superseded flat contract and must not be mistaken for current code.
- Test execution: `python -B -m pytest -q -p no:cacheprovider` could not run because pytest is not installed. The repository uses unittest. I attempted to interrupt `tools/run_tests.py` after discovering that its final step writes `outputs/test_results.json`, but it continued to completion. The direct `python -m unittest discover -s tests -q` run executed 169 tests and failed with 64 errors, including hard-coded developer paths and denied access in temporary directories. Error totals include subtest errors, so a separate passed-test count is not reliable. The first runner was not successfully interrupted: it overwrote the existing `outputs/test_results.json`. Both runs also left eight newly created temporary directories under `outputs`; cleanup was attempted but access was denied. The prior results file could not be restored because this workspace has no Git history or known backup. These are unintended changes to the requested review-only scope. `git status --short` failed: this workspace has no `.git` directory, so a Git-based clean-tree confirmation is impossible.

## 2. PS requirement coverage table

The standalone PS is unavailable. Entries below map the explicit instructions in the user's task, not purported quotations from the missing PS. Contract-specific assumptions come from `README.md`, `CI_PI/ci/schema/CI_SCHEMA.md` and `Persona/PERSONA_SCHEMA.md`.

| Requirement or stated assumption | Implemented? | Evidence / boundary |
|---|---|---|
| Portfolio sales, income, distributions and rebalancing produce tax for decisions/backtests | No | Snapshot plus one reported Roth amount; annual tax total stays null (T-01, T-02). |
| Apply chosen current law to historical scenarios, and parameterize rule year | Partial | Fixed 2026 can be replayed only insofar as contracts accept the scenario, but cannot select/update law independently (T-03). |
| Lot selection, sales, holding period and basis | Partial | Lot snapshot and calendar classification; no sales/basis ledger (T-02). |
| ST/LT netting, deductions and carryforwards | Partial | Isolated arithmetic helper; no annual integration or generated carryforward (T-04). |
| Ordinary and preferential tax, deductions, NIIT | Partial | Conditional rate diagnostic and internal NIIT helper; full federal liability is null (T-05). |
| Wash-sale aware harvesting and asset-specific treatment | No | Explicit unsupported event window and no strategy path (T-06–T-09). |
| Taxable, deferred and Roth account handling | Partial | Account classification and one reported Roth amount; full transaction and distribution rules absent (T-10). |
| Federal, state and local results | Partial | Some no-tax findings, but positive state/local liabilities unsupported (T-11). |
| Reliable validation, precision, repeatable scalable backtests | Partial | Decimal arithmetic and structured refusals; input limits, year rigidity and repeated work remain (T-03, T-12). |

## 3. Findings

Severity is relative to downstream decisions. `CONFIRMED` means the code path or omission is visible; it does not imply the engine emitted an incorrect number when its actual output is 
ull`. In such examples the correct number is an isolated tax component, not a complete federal return.

### T-01 — No usable annual liability for decisions
- **Severity:** Critical. **Status:** CONFIRMED. **Location:** `annual_tax/federal.py:435`, `annual_tax/federal.py:606`, `annual_tax/engine.py:57`.
- **What is wrong:** Federal totals, AGI, regular tax and NIIT initialize to null and never become complete annual amounts; unconditional unsupported issues prevent a full total. This is honest failure handling, but does not meet the stated integration goal.
- **Evidence:** For the structurally valid synthetic case in `tests/test_ci010_integration.py:92`, engine `annual_income_tax_total = null`. If a single person has only $30,000 taxable ordinary income after deductions, no credits or other taxes, the 2026 ordinary rate-schedule tax is $12,400 × 10% + $17,600 × 12% = $3,352; actual return table treatment depends on the applicable IRS table. IRC §1 and [Rev. Proc. 2025-32](https://www.irs.gov/irb/2025-45_IRB) establish the schedule.
- **Impact:** No usable annual after-tax comparison or backtest outcome; downstream null-to-zero coercion would be especially dangerous.
- **Proposed fix:** Define an explicit completeness contract and implement the annual return dependency graph. Recommend fail-closed total plus typed partials: `if all_required_bases_and_rules_known: total = regular + additional - credits; else: total = null`. Alternative: scoped tax delta API, cheaper but cannot substitute for annual tax. **Effort:** L; depends on T-02–T-11.

### T-02 — Transactions and adjusted-basis ledger absent
- **Severity:** Critical. **Status:** CONFIRMED. **Location:** `annual_tax/account_events.py:101`, `annual_tax/account_events.py:239`.
- **What is wrong:** Lots are snapshots, with no sale quantity, proceeds, selected lots, split, reinvestment event or adjusted-basis mutations. Gift/inheritance are prudently unclassified; their special basis and holding-period rules are not applied. HIFO/specific ID/FIFO and partial sales are unavailable.
- **Evidence:** A taxable lot of 100 shares, basis $1,000, sold 40 for $800 with valid specific ID: engine cannot accept the sale and reports realized gain 
ull`; proportional basis is $1,000 × 40/100 = $400, gain $800 − $400 = $400, remaining basis $600. IRS [Publication 550](https://www.irs.gov/publications/p550) and [Topic 703](https://www.irs.gov/taxtopics/tc703) govern identification and basis. A purchased lot sold exactly one year after acquisition is short-term; more than one year is long-term under Pub. 550; the snapshot helper implements this calendar boundary for ordinary purchases.
- **Impact:** Sales, rebalance and harvesting decisions cannot be taxed or maintain next-year holdings.
- **Proposed fix:** Add dated, owner/account/asset-linked events and immutable lot state; `basis_sold = adjusted_basis * sold_units / prior_units`, update remaining units/basis, apply elections and corporate actions. Recommend specific ID with evidenced instructions and lawful default FIFO; average basis only for eligible elected assets. Record inherited/gift facts separately. **Effort:** L; prerequisite for T-04, T-06–T-10.

### T-03 — Policy year is hard-coded and monetary basis is fixed
- **Severity:** High. **Status:** CONFIRMED. **Location:** `annual_tax/policy.py:16`, `annual_tax/federal.py:40`, `annual_tax/federal.py:64`, `annual_tax/new_ci.py:213`, `annual_tax/health.py:28`.
- **What is wrong:** Policy rejects later source rows, selectors explicitly choose 2026 and the CI contract only supports `2026_usd`. Fixed-2026 replay is intentional and labeled, but the caller cannot choose a newer current-law vintage, choose historical law, or establish whether past nominal amounts are being inflated.
- **Evidence:** `Policy.target_year = 2026`; `ordinary_schedule` filters 2026 even if scenario year is 2020 or later. For 2026 single taxable ordinary income $12,400 the schedule is $1,240; a different ruleset cannot be passed through the public API. This example establishes selection behavior, not a claim that the scenario is entitled to 2020 law.
- **Impact:** Replay results cannot be updated to current law without code changes, and date/year semantics can distort dollar thresholds.
- **Proposed fix:** Separate `event_year`, `law_year`, monetary valuation year, and immutable sourced policy snapshot; inject a validated rule bundle and explicitly choose nominal or inflation-adjusted inputs. Recommend fail on missing/conflicting exact-year parameters; optional labeled fallback only by caller choice. **Effort:** L; foundation for all tax fixes.

### T-04 — Capital netting and loss carryforward not wired to annual return
- **Severity:** High. **Status:** CONFIRMED. **Location:** `annual_tax/federal.py:125`, `annual_tax/account_events.py:45`, `annual_tax/engine.py:86`.
- **What is wrong:** The isolated helper cross-nets aggregate short and long values and caps the deduction, but it does not compute next-year short/long carryovers and is not supplied with actual trades in the public calculation. Its raw net-short/net-long fields remain pre-cross-netting; callers must not interpret them as remaining post-net amounts.
- **Evidence:** ST −$5,000, LT +$1,000, adequate other income, single: helper gives total −$4,000, deduction $3,000, generated carryover 
ull`; expected next-year ST carryover is $1,000, since −5,000 + 1,000 = −4,000 and 4,000 − 3,000 = 1,000. With insufficient taxable income the worksheet may change carryover; for MFS the cap is $1,500. See [IRS Publication 550](https://www.irs.gov/publications/p550), Schedule D and its carryover worksheet.
- **Impact:** Harvesting value and subsequent-year tax cannot be modeled.
- **Proposed fix:** Feed validated annual categorized gains and prior balances into Schedule D netting, apply status-specific deduction and taxable-income-sensitive carryover worksheet, persist both character balances. 
ext = worksheet(net_ST, net_LT, taxable_income, allowed_deduction)`. Recommend full worksheet over simple subtraction. **Effort:** L; depends on T-02 and T-03.

### T-05 — Full deductions, gains stacking, NIIT and return tax unavailable
- **Severity:** High. **Status:** CONFIRMED. **Location:** `annual_tax/federal.py:142`, `annual_tax/federal.py:452`, `annual_tax/federal.py:564`, `annual_tax/federal.py:611`.
- **What is wrong:** Preferential stacking and NIIT helpers exist, but they operate on supplied bases; actual annual gains, exact MAGI, deductions, credits and tax-table treatment are not assembled. A caller-provided itemized total is accepted for a conditional diagnostic; eligibility and standard-vs-itemized optimization are not established.
- **Evidence:** Single, NIIT MAGI $210,000, net investment income $20,000: public annual 
iit = null`; under IRC §1411, 3.8% × min($20,000, $210,000 − $200,000) = $380. Thresholds: single/HOH $200,000, MFJ/QSS $250,000, MFS $125,000 ([IRS NIIT](https://www.irs.gov/individuals/net-investment-income-tax)). With taxable ordinary $40,000, LTCG $10,000, a hypothetical zero-rate threshold $45,000 and 15% threshold above $50,000, preferential tax = $5,000 × 0% + $5,000 × 15% = $750; helper supports this arithmetic, annual integration does not. IRC §1(h), QDCG worksheet.
- **Impact:** Actual incremental liability, marginal bracket effects and tax-efficient actions remain unavailable.
- **Proposed fix:** Construct AGI, applicable adjustments and deduction election, taxable income, Schedule D/QDCG or Schedule D Tax Worksheet, Form 8960 bases and return table, then credits and other taxes; distinguish annual total from diagnostic schedule. Recommend exact tax bases and eligibility flags, refusing incomplete data. **Effort:** L; depends on T-02–T-04 and T-07–T-09.

### T-06 — Wash sales and harvesting cannot be evaluated
- **Severity:** High. **Status:** CONFIRMED. **Location:** `annual_tax/account_events.py:242`.
- **What is wrong:** A boolean purchase flag does not identify quantities, substantially identical positions or the 30-day windows before and after a loss sale. There is no loss disallowance, replacement basis adjustment, spouse/IRA coordination or harvesting logic.
- **Evidence:** Sell stock for $800 with basis $1,000, buy identical stock 10 days later for $800 in a taxable account: engine wash adjustment 
ull`; generally $200 loss is deferred and replacement basis is $800 + $200 = $1,000 under IRC §§1091 and 1091(d), [Pub. 550](https://www.irs.gov/publications/p550). IRA replacement has different basis consequences. The post-sale window may cross year-end.
- **Impact:** Harvesting benefits and future gains are unavailable or would be overstated if a caller assumes losses immediately deductible.
- **Proposed fix:** Process a rolling event ledger across owners/accounts with replacement matching and quantity allocation, retaining pending windows and basis/holding-period adjustments; refuse finality until the forward window closes. Recommend explicit security identity and configurable reviewed substantial-identity decisions, not ticker equality alone. **Effort:** L; depends on T-02.

### T-07 — Securities distributions and cash income are not event-level
- **Severity:** High. **Status:** CONFIRMED. **Location:** `annual_tax/new_ci.py:24`, `annual_tax/account_events.py:245`, `annual_tax/federal.py:298`.
- **What is wrong:** CI describes character shares and yield but has no annual payment event; reinvestment, capital-gain distributions and return of capital are not posted to income and basis. Persona may provide declared dividend/interest amounts but qualification and holding-period eligibility are not established at the lot level.
- **Evidence:** $100 nondividend return of capital on a $1,000 basis lot should reduce basis to $900 (subject to excess-over-basis gain rules); engine returns no basis adjustment. $100 ordinary interest is ordinary income, while qualifying dividends may receive §1(h) rates; a money-market fund distribution must be classified from the tax reporting, not assumed to be bank interest. See [Pub. 550](https://www.irs.gov/publications/p550), Forms 1099-DIV and 1099-INT.
- **Impact:** Omitted annual income and later overstated basis distort allocation and after-tax returns.
- **Proposed fix:** Add dated paid/credited distributions with tax-form character, account, eligibility and reinvestment links. `ROC: basis = max(0, basis - distribution); excess = gain`; create reinvestment lot. Recommend data-driven categorization with evidence and end-of-year corrections. **Effort:** L; depends on T-02.

### T-08 — Debt, municipal, Treasury and TIPS tax details missing
- **Severity:** High. **Status:** CONFIRMED. **Location:** `annual_tax/account_events.py:245`, `annual_tax/jurisdictions.py:165`.
- **What is wrong:** Annual debt interest, OID, amortizable premium, market discount and TIPS inflation adjustments are not computed from holdings, and no state Treasury subtraction or jurisdiction-specific municipal exemption is calculated. Municipal interest can have AMT and state exceptions; it is not universally tax-free.
- **Evidence:** A taxable TIPS with $10,000 principal rising to $10,300 has, in the simple no-deflation-offset case, $300 OID income and $300 basis increase; engine produces no such event. [IRS Pub. 1212](https://www.irs.gov/publications/p1212) describes inflation-indexed OID; [Pub. 550](https://www.irs.gov/publications/p550) covers debt and municipal interest. Actual OID requires instrument and acquisition details.
- **Impact:** Bond comparisons, state exposure and after-tax income are incomplete.
- **Proposed fix:** Capture coupon, issuance and purchase dates, accrued/OID amounts, premium/discount elections, issuer and state sourcing; generate annual accrued income and basis adjustments. Recommend issuer-reported tax data as an input plus reconciled calculations, with unsupported instruments refused. **Effort:** L; depends on T-02, T-07, T-11.

### T-09 — Special capital and real-estate characters are not modeled
- **Severity:** High. **Status:** CONFIRMED. **Location:** `annual_tax/federal.py:111`, `annual_tax/account_events.py:239`.
- **What is wrong:** The ordinary/preferential helper has only 0/15/20% buckets; it cannot calculate collectibles, §1256 contracts, unrecaptured §1250 gain, qualified REIT dividends or their separate worksheet/deduction. Digital-asset trades and their identity are absent too.
- **Evidence:** A $1,000 gain on a qualifying §1256 contract is generally split $600 LT and $400 ST, including applicable year-end mark-to-market, rather than one $1,000 ordinary LTCG bucket (IRC §1256; [Pub. 550](https://www.irs.gov/publications/p550)); engine emits no realization. A $1,000 eligible REIT dividend can yield up to $200 §199A deduction, subject to limits ([IRS §199A](https://www.irs.gov/newsroom/qualified-business-income-deduction)). Collectibles and unrecaptured §1250 gains have maximum 28% and 25% rate calculations, not unconditional flat rates (Schedule D Tax Worksheet).
- **Impact:** Gold, futures, REIT and property allocations cannot be compared accurately.
- **Proposed fix:** Use typed tax characters and IRS Schedule D/Form 6781/§199A worksheets; carry depreciation, contract and REIT eligibility facts. Recommend explicit unsupported status for unrecognized instruments. Digital assets are property ([IRS digital assets](https://www.irs.gov/filing/digital-assets)); ordinary cryptocurrency generally is not stock/security for §1091, but tokenized securities can be: [2026 Form 1099-DA instructions](https://www.irs.gov/pub/irs-pdf/i1099da.pdf). Do not blanket-exempt every crypto asset. **Effort:** L; depends on T-02–T-05.

### T-10 — Account distributions and ownership are incomplete
- **Severity:** High. **Status:** CONFIRMED. **Location:** `annual_tax/account_events.py:152`, `annual_tax/account_events.py:172`, `annual_tax/account_events.py:211`.
- **What is wrong:** A caller-reported Roth taxable part is accepted but ordering and additional taxes are unverified; traditional IRA, 401(k), HSA, inherited accounts and conversions lack full distribution determination. Trades inside retirement accounts should not be treated as current taxable brokerage sales, but missing event support means that distinction is not executable end to end.
- **Evidence:** $10,000 traditional IRA distribution with zero after-tax basis and no exceptions generally has $10,000 ordinary income; engine retains the gross as unresolved and taxable amount 
ull`. Form 8606 and IRC §§408(d), 72 govern basis and distributions. Qualified Roth distributions can be zero taxable, but require facts under IRC §408A; a zero result cannot be inferred from account label alone.
- **Impact:** Retirement withdrawal sequencing and conversion planning cannot use computed tax.
- **Proposed fix:** Classify events by account and owner, compute distribution basis/ordering from annual aggregation and history, model qualification and exceptions; reconcile caller-reported amounts. Recommend separate account-specific state machines, with tax-free internal trades and explicit gross/taxable cash flows. **Effort:** L; depends on T-02 and T-03.

### T-11 — State/local tax unsupported for positive-tax jurisdictions
- **Severity:** High. **Status:** CONFIRMED. **Location:** `annual_tax/jurisdictions.py:104`, `annual_tax/jurisdictions.py:151`, `annual_tax/jurisdictions.py:165`, `annual_tax/jurisdictions.py:170`.
- **What is wrong:** The engine supplies limited no-individual-income-tax findings, but state brackets alone do not produce a positive state return and local wage/other taxes generally remain unknown. It explicitly warns that Washington capital-gains excise is not captured; residency sourcing, credits and federal/state differences are unresolved.
- **Evidence:** For a hypothetical jurisdiction whose verified taxable base is $10,000 and flat rate 5% with no credits, correct local model output would be $10,000 ×.05 = $500; engine returns annual state 
ull` for unsupported positive-tax state, not $500. This is an arithmetic illustration, not a claim about any particular state's law.
- **Impact:** Location, municipal bonds and rebalancing choices cannot be compared after state/local tax.
- **Proposed fix:** Add jurisdiction/year-specific base, sourcing, brackets, subtractions, credits and locality rules, each supported by state authority; refuse unknown states. Recommend staged state-by-state support over generic federal-base proxy. **Effort:** L; depends on T-03 and complete events.

### T-12 — Costs, precision and backtest throughput lack an executable contract
- **Severity:** Medium. **Status:** CONFIRMED. **Location:** `annual_tax/engine.py:95`, `annual_tax/engine.py:69`, `annual_tax/policy.py:63`, `annual_tax/inputs.py:71`.
- **What is wrong:** Trading costs, slippage and fees are deferred; no cost-bearing trade input exists. Decimal avoids intermediate rounding, but direct API floats can arrive already rounded, and the CLI revalidates schemas, repeatedly scans policy and hashes input contracts for every calculation; performance at backtest scale is unmeasured. ISO dates are dates, not timestamp/timezone events; zero/negative checks exist but there is no complete empty-portfolio tax scenario.
- **Evidence:** Buy for $1,000 plus $10 commission, sell for $1,200 less $10 selling commission: expected gain is ($1,200 − $10) − ($1,000 + $10) = $180; engine cannot accept either trade and returns gain 
ull`. Purchase costs enter basis under [IRS Topic 703](https://www.irs.gov/taxtopics/tc703); sale expenses reduce amount realized (Pub. 550). Bid/ask is reflected in execution price; do not deduct it twice. Other advisory fees have distinct, year-dependent rules and are not automatically deductible.
- **Impact:** Cost-sensitive allocation and harvesting decisions cannot be evaluated; repeated backtests may be slow or numerically inconsistent across callers.
- **Proposed fix:** Make gross/net price and fees explicit with one convention; use Decimal or integer cents at the API boundary, preserve precision and apply documented return rounding. Cache immutable policy indexes, schema validators and snapshot hashes per rule vintage, benchmark representative portfolios before vectorizing. `gain = (gross_proceeds - sale_costs) - allocated_adjusted_basis`. **Effort:** M/L; depends on T-02–T-03.

### T-13 — Test suite is not portable and writes into the workspace
- **Severity:** Medium. **Status:** CONFIRMED. **Location:** `tests/test_new_ci.py:19`, `tests/test_integration.py:151`, `tests/test_ci010_integration.py:184`, `tools/run_tests.py:28`.
- **What is wrong:** A test policy root points to another developer's machine. Several tests place temporary directories inside `outputs`, and the documented test runner overwrites an existing results artifact. In this sandbox, temporary-directory access and cleanup fail.
- **Evidence:** `python -m unittest discover -s tests -q` ran 169 tests and returned `FAILED (errors=64)`; error traces include `FileNotFoundError` for `<user folder>\Desktop\annual_tax_engine\CI_PI\ci\schema\ci.schema.json` and `PermissionError` in output temp directories. Expected: all tests run using the checked-out project and isolated writable temporary storage, with no mutation of tracked artifacts unless explicitly requested.
- **Impact:** Tests cannot reliably validate tax changes across machines or provide trustworthy regression evidence.
- **Proposed fix:** Resolve fixtures relative to the project, use a configurable operating-system temporary location, and write test reports only to an explicit output path. Recommend these changes plus a clean-checkout CI run before interpreting coverage. **Effort:** S; independent.

**Area checks:** A: T-02; B: T-03–T-06; C: T-07–T-09; D: T-01, T-03, T-05, T-10–T-11; E: T-06, T-12; F: T-03, T-12 and test coverage above; G: T-01. The ordinary marginal schedule helper uses inclusive band widths, and the snapshot ordinary-purchase holding-period helper uses a calendar anniversary; no boundary defect was established in those helpers. This does not certify leap-day or every special acquisition case. No complete per-function coverage instrumentation or throughput benchmark was run, so absence of a function-specific test and performance severity are not asserted as measured facts.

## 4. Suggested fix order

1. T-13 — make the test suite portable before relying on regression results.
2. T-03 — versioned rules and dollar conventions.
2. T-02 — event and lot ledger.
3. T-07 — paid income and basis changes.
4. T-06 — wash-sale event matching.
5. T-04 — capital netting and carryovers.
6. T-05 — federal bases and liability worksheets.
7. T-08 — debt and TIPS.
8. T-09 — special assets and rates.
9. T-10 — account distributions.
10. T-11 — state and local modules.
11. T-12 — transaction cost and numeric/throughput contract; implement alongside T-02 where needed.
12. T-01 — integrate completeness and expose a complete annual result after dependencies are ready.

## 5. Proposed test cases

Expected results assume explicitly stated eligibility, no unrelated tax and full inputs. Where threshold variables are used, inject those exact rules rather than implying a particular year.

| Finding | Input | Expected output |
|---|---|---|
| T-01, T-05 | 2026 single ordinary taxable income $30,000, schedule diagnostic | $3,352 schedule tax; actual IRS tax table treatment separately tested. |
| T-02 | 100 shares basis $1,000; sell 40 for $800 | Gain $400; 60 shares, $600 basis remain. |
| T-02 | Purchased 2024-01-02, sale 2025-01-02 / 2025-01-03 | Short-term / long-term respectively; independently test leap-day and gifts. |
| T-03 | Same 2020 event and amounts, explicitly select 2026 policy; then another verified snapshot | First uses 2026 thresholds; second uses exactly its own snapshot, hashes and year. |
| T-04 | ST −$5,000, LT +$1,000, single, sufficient taxable income | $3,000 deduction, $1,000 ST carryover; test MFS $1,500 cap and low-income worksheet. |
| T-05 | Single NIIT MAGI $210,000, NII $20,000 | NIIT $380; test all filing thresholds and below/at/above. |
| T-05 | Ordinary $40,000, LTCG $10,000, injected 0% upper $45,000, 15% upper above $50,000 | $5,000 at 0%, $5,000 at 15%, preferential tax $750. |
| T-06 | Stock basis $1,000 sold $800, identical taxable replacement $800 ten days later | $200 disallowed, replacement basis $1,000; cover day ±30, ±31, partial, IRA and year-end. |
| T-07 | Return of capital $100, lot basis $1,000 | New basis $900, no current gain; test excess, reinvestment and qualification dates. |
| T-08 | TIPS principal rises $10,000 to $10,300 with no deflation offsets | OID income $300, basis increase $300; verify state sourcing separately. |
| T-09 | Eligible §1256 net gain $1,000 | $600 LT and $400 ST before netting; separately test mark-to-market and special-rate worksheets. |
| T-09 | $1,000 qualified REIT dividends, sufficient taxable income and no other limitations | §199A deduction $200. |
| T-10 | Traditional IRA $10,000 distribution, zero nondeductible basis | $10,000 ordinary income, subject to separate additional-tax analysis. |
| T-11 | Hypothetical verified state taxable base $10,000, flat 5%, no credits | $500; actual state fixtures must cite the applicable state law. |
| T-13 | Run suite in a clean checkout at a different absolute path with writable temporary storage | All tests execute without hard-coded-path or permission errors; no existing artifact is overwritten. |
| T-12 | Buy $1,000 + $10 cost; sell $1,200 − $10 cost | $180 gain, with no duplicated slippage. |

## 6. Open questions for me

1. Please provide the original LPL Finance mid-prep PS or its precise tax-related requirements; without it the PS coverage table cannot be certified exhaustive.
2. Which law vintage should be called “current” for each backtest run, and are historical amounts nominal or converted to a fixed purchasing-power year? Should current-law-as-of-run and historical-law modes both be supported?
3. Is the desired output a complete household return, an incremental portfolio tax delta, or both? What accuracy, tax-table, rounding, auditability and supported-jurisdiction requirements apply?
4. Which accounts, asset classes, ownership relationships, cost categories, trade-lot elections and jurisdictions are in scope? Who supplies security identity and the substantially-identical judgment?
5. Can trades and replacements outside the portfolio, spouse accounts and 30 days after year-end be obtained? How should provisional wash-sale results be revised?
6. What is the required throughput and acceptable latency for the backtest, and can callers consume structured incomplete results without treating null as zero?
7. The workspace is not a Git checkout. Can the repository with `.git` be supplied to verify pre-existing changes and a clean source diff?



