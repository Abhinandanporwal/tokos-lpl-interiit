# Tax engine v2: architecture in flowcharts (20 Nov 2026)

How to read this: every diagram is a Mermaid flowchart (it draws itself in GitHub, VS Code preview and most Markdown viewers); a plain-text version of the big picture comes first for viewers that cannot draw. It sits NEXT TO the team's original `ARCHITECTURE.md` (engine 0.3.0), which it does not replace: that file explains the contracts and the rules ("never guess, never turn unknown into zero"); this one shows how the pieces connect, including everything added in v2 (17 to 19 Nov 2026). Module descriptions are taken from the modules' own documentation; nothing here is a new claim about tax law.

---
## 0. Plain-text overview
```
CLIENT                            WHAT THE TAX ENGINE DOES FOR THE WHOLE SYSTEM
persona + CI  ---------------->   (1) answers "what tax would this client owe in a given year?"  (annual routes)
                                  (2) supplies the yearly tax of the retirement projection, year after year
OPTIMISER  -> PIs (dollars)       The switch year itself is priced by the TRANSITION engine (its own tax model,
TRANSITION -> exact Day-0 cost    checked against this engine); this engine prices the YEARS AFTER the switch.
BACK-TEST  -> what happened       Never add the two engines' tax for the same year (double-count rule).
PROJECTION -> does money last
              (calls this engine every projected year)
```

---
## 1. Where the tax engine sits in the whole system
```mermaid
flowchart TD
    A[Client: persona + current investment CI] --> B[Optimiser<br/>builds candidate PIs, own tax model for returns]
    B --> C[Transition engine<br/>exact Day-0 cost of switching<br/>own tax model for the switch year]
    C --> D{Rule v2 picks one PI<br/>or keeps the CI}
    D --> E[Back-test engine<br/>what the PI would have done]
    D --> F[Retirement projection<br/>CI and PI on the same simulated paths]
    G[Path generator <br/>monthly price paths] --> F
    F -->|every projected year| T[(TAX ENGINE v2<br/>federal + state + local + Medicare)]
    T -->|tax, shortfall, wealth| F
    F --> H[Metrics and relative gate<br/>success to age 80 / 90 / 95, wealth, regret]
    C -. verified against.-> T
    style T fill:#fde9b8,stroke:#b07800,stroke-width:2px
```
Reading: the tax engine is the "tax calculator" under the projection. The transition engine has its own copy of the tax rules for the single switch year (it matches this engine to the cent on federal tax), so the two are never added together for the same year.

---
## 2. Inside the tax engine: the two routes in
```mermaid
flowchart TD
    subgraph IN[Inputs]
        P[Persona 0.9.0<br/>0.12.0 is converted down] 
        C[CI 0.1.0<br/>accounts, holdings, lots]
        FCT[Established facts<br/>filing status, income lines, attestations]
    end
    P --> V[inputs.py + new_ci.py<br/>validate against the schemas, no guessing]
    C --> V
    V --> R1[ROUTE A: calculate persona, CI<br/>diagnostic snapshot]
    FCT --> R2[ROUTE B: calculate_annual_return_v1 facts<br/>+ calculate_state_resident_v1 facts]
    R1 --> S1[Holdings snapshot<br/>realizations.py, account_events.py]
    S1 --> S2[Income ledger<br/>what income is established, by owner and character]
    S2 --> S3[Federal diagnostics]
    R1 --> S4[State, local, health<br/>independent of the federal stage]
    R2 --> S5[annual_return.py<br/>full federal return in Form 1040 order]
    R2 --> S6[state_pipeline.py + state_tax<br/>residence-state tax]
    S5 --> OUT[Result: components with status, values,<br/>assumptions, issues, trace]
    S6 --> OUT
    S3 --> OUT
    S4 --> OUT
    style R2 fill:#fde9b8,stroke:#b07800
```
- **Route A** is the original, careful route: it never produces a complete annual return from a CI alone (a CI has no record of the year's trades and payments), so AGI and total liability stay `null` unless the caller proves completeness.
- **Route B** is the one the projection uses: the caller (the retirement engine) states the year's facts and attests that they are complete; the engine then returns a full federal total plus the state tax.

---
## 3. Route B in detail: from a year's facts to tax owed
```mermaid
flowchart TD
    F[Year's facts from the caller:<br/>wages, interest, dividends, gains,<br/>IRA withdrawals, Social Security,<br/>annuity income, early withdrawals] --> A1[Standing deductions<br/>deductions.py, senior_deduction.py<br/>aged / blind amounts, 2026 senior deduction]
    A1 --> A2[Taxable Social Security<br/>social_security.py, IRC 86]
    A2 --> A3[Capital gains and loss carryover<br/>capital_tax.py, collectibles 28 percent]
    A3 --> A4[Regular tax: rate schedules<br/>federal.py, federal_return.py]
    A4 --> A5[Extra federal taxes<br/>federal_taxes: NIIT, self-employment,<br/>early-distribution 10 percent, AMT, SEPP, REIT-QBI]
    A5 --> A6[Federal total<br/>annual_return.py]
    A6 --> B1[State income tax<br/>state_pipeline.py + state_tax/resident.py<br/>the state's own base rules]
    B1 --> B2[Local tax and Medicare surcharge<br/>local_and_medicare.py]
    B2 --> Z[Total tax of the year]
    style A6 fill:#e3f1ff,stroke:#2a6cb0
    style Z fill:#e3f1ff,stroke:#2a6cb0
```
Notes: Additional Medicare tax has its own calculator (`federal_taxes/additional_medicare.py`); the retirement adapter does NOT include it, credits, itemised deductions or AMT in its yearly call. State tax is left empty (with the reason) where a state needs facts the persona does not hold.

---
## 4. How the facts are built (the v2 additions)
```mermaid
flowchart LR
    P[Persona 0.12.0] --> PF[persona_facts.py<br/>persona + CI to the facts the calculators take]
    C[CI holdings] --> HI[holdings_income.py<br/>dividends, interest and distributions<br/>from taxable-account holdings]
    C --> ID[ira_distributions.py<br/>taxable part of reported retirement<br/>distributions + required minimum distribution]
    P --> MP[modelled_persona.py<br/>caller-side MODELLED inputs when the persona<br/>alone cannot establish the year]
    C --> CT[collectibles_tags.py<br/>which products are collectibles<br/>short explicit list]
    PF --> FACTS[(Year's facts)]
    HI --> FACTS
    ID --> FACTS
    MP --> FACTS
    CT --> FACTS
    AD[adjustments.py<br/>student-loan interest, other adjustments] --> FACTS
    IT[itemized_deduction.py<br/>itemised deduction + SALT cap<br/>pure calculator, not wired into the converter] -.-> FACTS
    FACTS --> ENG[annual_return.py and state_pipeline.py]
```
Why this layer exists: the calculators refuse to guess. For most of our 100 clients the persona alone cannot establish a year's income, so these modules build the facts from the persona and the holdings, and say what was assumed.

---
## 5. Data and speed layer
```mermaid
flowchart TD
    D[TAX_DATA_FINAL<br/>34,313 rows: federal, state, local,<br/>RMD tables, Medicare and others] --> PO[policy.py<br/>loads rows, evidence, law text<br/>offline, never runs supplied code]
    PO --> IX[Lookup index<br/>one dictionary per filter set<br/>replaced a linear scan: about 20 times faster]
    IX --> RULES[Every rule consumer:<br/>federal.py, social_security.py, state_tax,...]
    PO --> SN[Snapshot id = hash of all inputs<br/>one 2026 policy for every projected year]
    FP[fast_path.py<br/>optional: repeats less persona-only work<br/>OFF by default] -.-> RULES
    RC[rule_cache.py<br/>per-batch memo of event-rule lookups] -.-> RULES
```
Everything is the **2026 law**, for every projected year (user decision, 11 Nov); thresholds that the law indexes are inflation-adjusted and amounts fixed by statute are not (next section). Data never changes silently: the snapshot hash shows up in every output.

**v3 note (20 Nov 2026, untested draft, see `CHANGES.md`):** the policy layer now keeps the parsed tables once per process, keyed by the hashes of the data files, and gives every policy its own row copies; the evidence table is parsed only when first needed; `find` uses an index. `policy_cache=False` (or `ANNUAL_TAX_POLICY_CACHE=0`) restores the v2 constructor exactly.

---
## 6. How the retirement engine calls the tax engine, year by year
```mermaid
flowchart TD
    Y[Projected year t of path i<br/>income, withdrawals, gains in 2026 dollars] --> M{Threshold mode<br/>indexed_by_law is the default}
    M -->|indexed_by_law| L[Price level of year t<br/>statute-fixed amounts divided by the level<br/>Social Security base amounts, NIIT, capital-loss limit,<br/>additional Medicare threshold]
    M -->|indexed_with_inflation| N[All thresholds real-constant]
    M -->|frozen_2026| FZ[All thresholds nominal-fixed<br/>facts scaled up, tax scaled back]
    L --> RT[tax_real.py RealTax<br/>builds the facts, calls the tax engine]
    N --> RT
    FZ --> RT
    RT --> TE[calculate_annual_return_v1 +<br/>state pipeline: Route B]
    TE --> RES[federal tax, state tax, carryovers]
    RES --> Y2[Engine solves the withdrawal so that the<br/>amount left AFTER tax equals the client's need]
```
One projected year costs about 8 to 9 tax calls (the withdrawal is solved by iteration); one call is about 4 ms after the index (it was about 90 ms).

---
## 7. What every result carries (status ladder)
```mermaid
flowchart LR
    X[Each component] --> S{Status}
    S -->|all inputs established| C[complete]
    S -->|a stated assumption or older-year value| PR[provisional]
    S -->|law or data not supported| U[unsupported]
    S -->|a fact is missing| NI[needs_input]
    C --> AG[Annual total only if every required<br/>component is complete or provisional]
    PR --> AG
    U -->|never coerced to zero| AG2[total stays null with the reason]
    NI -->|never coerced to zero| AG2
```

---
## 8. Module map (what each file is for, in plain words)
| Area | File | Plain-words job |
|---|---|---|
| Intake | `inputs.py`, `new_ci.py` | read and check the persona and the CI against their schemas; no imputation |
| Intake | `core.py`, `team_contracts.py` | shared shapes: Context, Component, Issue; the seam between the event, tax and orchestration stages |
| Policy | `policy.py`, `policy_catalog.py` | load the 2026 tax tables and evidence; the policy bundle; the lookup index |
| Holdings and events | `realizations.py`, `account_events.py`, `lot_ledger.py`, `transactions.py`, `distributions.py`, `wash_sales.py`, `annuity.py`, `retirement.py` | what is held, lot by lot; sales, distributions, wash sales, annuity and IRA events |
| Federal tax | `federal.py`, `federal_return.py`, `annual_return.py`, `annual_federal.py`, `capital_tax.py`, `deductions.py`, `senior_deduction.py`, `social_security.py`, `federal_taxes/*` | the federal return from established facts, in Form 1040 order |
| State and local | `jurisdictions.py`, `state_pipeline.py`, `state_tax/*`, `local_and_medicare.py` | residence-state tax with each state's own base, local tax, Medicare surcharge |
| Health | `health.py` | ACA / Medicare, kept separate from income tax |
| Costs | `portfolio_costs.py`, `cost_catalog.py`, `fund_expenses.py` | dated portfolio cost scenarios from the supplied cost data |
| Fact building (v2) | `persona_facts.py`, `holdings_income.py`, `ira_distributions.py`, `modelled_persona.py`, `collectibles_tags.py`, `adjustments.py`, `itemized_deduction.py` | turn a persona and a CI into a year's facts, saying what was modelled |
| Speed (v2) | `fast_path.py`, `rule_cache.py` | optional fast path (off by default); per-batch lookup memo |
| Assembly | `engine.py`, `reporting.py`, `__main__.py` | one annual result, coverage diagnostics, command line |

---
## 9. Limits to remember
- A CI alone cannot establish a complete annual return; the projection supplies the year's facts and attests to them.
- State tax: with the final data 149 of 210 (state x filing-status) cells resolve (it was 110); Michigan and Utah still refuse for single and joint; states with their own tax base (AL, AR, MA, MS, NJ, PA) depend on facts the persona may not hold.
- Not in the yearly call used by the projection: credits, itemised deductions, AMT, additional Medicare tax.
- One 2026 policy for all years: no future law changes; state amounts are not split into indexed and fixed.
- Results are provisional while the persona is converted from 0.12.0 down to 0.9.0 (temporary arrangement).
