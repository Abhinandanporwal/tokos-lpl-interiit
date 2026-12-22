# How the clients of this pack were generated

All clients, portfolios, advisor proposals and numbers are **SYNTHETIC**. No real person, account or advisor is described. Human review is pending.

This note explains where the 34 clients (CP01 to CP34) come from, which groups they belong to and what each one covers. The per-client table is at the end. The README of the pack describes the files.

## 1. One method for every client

Each client is a pair of records, built by the project's client builder:

1. **A real household from the Federal Reserve's Survey of Consumer Finances 2022 (SCF).** The survey gives the household's age, household type (couple or single), work status and its balances (cash, certificates of deposit, individual stocks, funds, government bonds, IRAs, workplace plan, annuity). Dollar figures are converted from the 2025 dollars of the survey extract to **2026 dollars** with one CPI factor (1.04836). The survey record itself is not copied: it only decides which accounts exist and how large they are.
2. **A persona** (persona schema 0.12.0): household, income, tax inputs, goals and the client's risk limit, every field given a concrete value. Each value is labelled in the record's `provenance` as one of: *survey* (the household's own figure), *law/data* (a 2026 tax parameter read from the engine's data table), *synthetic* (a seeded random draw) or *team rule* (a stated rule of ours). No value is a figure copied from the problem statement. No name, address or identifier of a person is ever produced.
3. **A current investment (CI)** (CI schema 0.1.0): every account and holding. The survey balances decide the accounts (savings, certificates of deposit, brokerage, IRAs, workplace plan, annuity) and their size. Seeded draws decide the rest: which fund, how many purchase lots, Roth or traditional, which holdings are in the advisor's scope and which are held away. Prices, expense ratios, yields and the lot cost basis (the real closing price on the lot's purchase date) come from the data pack. Balance types that have no price data in the data pack (for example municipal bonds, trusts, future pensions) are carried as an excluded value and are not priced.
4. **Validation.** Every persona and every CI was checked against its schema and against the CI consistency rules before it was kept.
5. **Advisor PIs.** Each client gets zero to three synthetic advisor proposals, built by fixed rules written before any run (section 4).

Everything random uses seeded generators, so the builds are reproducible. The households of CP01 to CP19 were chosen by **fixed rules written before the build** (quota or named case, below); states were assigned by rule.

## 2. The groups

| Group | Clients | How the clients were chosen |
|---|---|---|
| `realistic` | 8 | A **quota draw** from the survey frame (households aged 35 to 80 with financial assets of $100K to $5M in 2026 dollars): quotas over age band, couple or single, work status and wealth tier; a draw is rejected when its group is full. These are ordinary clients, as close as the survey allows to the households an advisor would see. |
| `showcase` | 4 | Four **named cases**, each with $1.2M to $4.5M: S1 a couple with an annuity, S2 a couple with a plan, IRAs and stocks, S3 a single person with a plan and IRAs, S4 a retired couple with large IRAs. They exercise several account types at once. |
| `stress` | 3 | Households that make a rule bite: T1 one stock is most of the portfolio (stocks at least 55% of financial assets, large unrealised gains), T3 a $100K to $250K household that is still employed and saving (funding pressure), T4 aged 74 or more with an IRA of at least 60% of the assets (required distributions). |
| `boundary` | 3 | The edges of the frame: B2 the oldest household (79 to 80), B3 a couple filing married-separately (persona edited after the build, schema re-checked), B4 a Michigan couple (a state the tax engine refuses and falls back on). |
| `new` | 1 | CP19: one household whose figures were **typed by hand** (a 61-year-old couple, one spouse retiring in two years, Colorado) on top of a survey household's balances, to show that the solution accepts a new persona. |
| `outcome_showcase` | 15 | **Constructed on purpose** so that the pack also contains the engine's other outcomes (a switch to an advisor proposal, partial and full transitions). See section 3. |

## 3. The outcome showcase clients (CP20 to CP34)

These 15 clients are generated like the others: the same survey frame and the same builder (persona, CI and advisor PIs, section 1), with a different seed, households aged 42 to 78 with $250K to $4M of financial assets, and states taken from a no-income-tax list (TX FL WA TN NV NH SD WY) and a list of taxing states (PA OH VA NC GA CO AZ IL). In addition, the **current portfolio of each of them was given one deliberate, realistic flaw**, so that a proposal can beat it and the pack also contains the engine's other outcomes:

- **TLT flaw**: the holdings of the in-scope fund accounts sit in long Treasury funds (TLT 70%, IEF 20%, cash 10%), bought at a higher price, so the taxable lots carry a loss.
- **SLEEVE flaw**: a sound index core (70% of the survey household's holdings, kept) plus a 30% sleeve in long Treasuries bought at a higher price (a loss in a taxable account), so that a proposal can sell the sleeve and keep the core.

Of the 15, 12 have the TLT flaw and 3 the SLEEVE flaw. These clients are constructed, not a sample of any population: what the engine decides for them says nothing about how often a switch is the right answer for real clients.

## 4. The advisor PIs

64 advisor proposals in total (3 / 9 / 11 / 11 clients with 0, 1, 2 and 3 of them). They are **synthetic stand-ins built by fixed rules and never from the optimiser's output**. A client gets the archetypes that apply to them, up to three, in an order shuffled by the client id:

| Archetype | Rule |
|---|---|
| MODEL | risk-based model: four funds (US total market, international, core bonds, cash), the same mix in every account |
| BALANCED | one balanced or target-risk fund per account |
| INCOME | income tilt: bonds, TIPS, high yield, a REIT fund, large-cap stocks (for clients 55 and over) |
| GROWTH | growth tilt: Nasdaq and growth funds, large cap, international, a small bond sleeve (under 55 or with a high loss limit) |
| MISPLACED | the model mix with the bonds in the taxable account and the stocks in the tax-advantaged accounts (a common tax-location mistake: deliberately flawed) |
| ANNUITY | the model mix after the in-scope annuity is surrendered into a taxable account |

The stock share of the model mix comes from the client's loss limit L (L at most 0.08: 30%; up to 0.14: 45%; up to 0.20: 60%; up to 0.28: 75%; above: 85%), minus 10 points at age 70 or more, one tier down or up for a risk answer of "less" or "more", clamped to 20% to 90%. Every advisor PI is a **full transition** of what the advisor can trade; accounts held away from the advisor are left alone. Only funds of the data pack with a full price history are used. Each advisor PI was priced through the transition engine before it was kept.

## 5. What the clients cover, and what they do not

- 34 clients in 20 states; 28 married filing jointly, 5 single, 1 married filing separately; primary ages 42 to 80; in-scope portfolios from $156,639 to $4,732,622 (median $653,607).
- The pack is **not a population sample**. The quota draw covers eight clients; the rest are named cases or constructed.
- The survey households were **not purged** of those used for the project's earlier test client sets, so a household may coincide with one of them; ids, states and seeded details differ.
- The advisor PIs are synthetic and are not claimed to resemble any real advisor's work.
- Balance types without price data (see section 1) are not part of the portfolios the engines optimise.

## 6. The clients

For CP01 to CP19, `Case or flaw` is the rule that chose the client; for the outcome showcase it is the flaw given to its portfolio.

| Client | Group | Case or flaw | State | Filing | Age | In-scope value ($) | Advisor PIs | Decision |
|---|---|---|---|---|---|---|---|---|
| CP01 | showcase | S1 couple with an annuity | NY | married_joint | 65 | 1,193,077 | 3 | RETAIN_CI |
| CP02 | showcase | S2 couple with a plan, IRAs and stocks | TX | married_joint | 52 | 2,261,445 | 3 | RETAIN_CI |
| CP03 | showcase | S3 single with a plan and IRAs | VA | single | 60 | 1,139,269 | 2 | RETAIN_CI |
| CP04 | showcase | S4 retired couple with large IRAs | CO | married_joint | 69 | 949,392 | 3 | RETAIN_CI |
| CP05 | stress | T1 concentrated stock position | CA | married_joint | 65 | 2,800,860 | 2 | RETAIN_CI |
| CP06 | stress | T3 100-250K, employed, still saving | TN | single | 58 | 156,639 | 1 | RETAIN_CI |
| CP07 | stress | T4 aged 74+, IRA is 60%+ of the assets | GA | married_joint | 75 | 4,732,622 | 2 | RETAIN_CI |
| CP08 | boundary | B2 oldest household | ME | married_joint | 80 | 3,063,304 | 1 | RETAIN_CI |
| CP09 | boundary | B3 couple filing married-separately | OR | married_separate | 52 | 264,757 | 0 | RETAIN_CI |
| CP10 | boundary | B4 Michigan couple (state tax refused by the tax engine) | MI | married_joint | 68 | 263,699 | 1 | RETAIN_CI |
| CP11 | realistic | R1 quota draw: 50-59 couple employee 1M-5M | TX | married_joint | 52 | 364,174 | 1 | RETAIN_CI |
| CP12 | realistic | R2 quota draw: 60-64 couple employee 1M-5M | FL | married_joint | 64 | 428,869 | 2 | RETAIN_CI |
| CP13 | realistic | R3 quota draw: <50 couple employee 1M-5M | PA | married_joint | 49 | 345,882 | 1 | RETAIN_CI |
| CP14 | realistic | R4 quota draw: 50-59 couple self_employed 300K-1M | OH | married_joint | 59 | 862,770 | 0 | RETAIN_CI |
| CP15 | realistic | R5 quota draw: 50-59 couple employee 1M-5M | WA | married_joint | 59 | 1,732,426 | 2 | RETAIN_CI |
| CP16 | realistic | R6 quota draw: 73+ single employee 300K-1M | GA | single | 74 | 642,488 | 1 | RETAIN_CI |
| CP17 | realistic | R7 quota draw: 73+ single not_working 300K-1M | NC | single | 77 | 946,893 | 0 | RETAIN_CI |
| CP18 | realistic | R8 quota draw: 65-72 single self_employed 300K-1M | AZ | single | 66 | 363,693 | 1 | RETAIN_CI |
| CP19 | new | N1 hand-typed household (61, couple, one spouse retiring in two years, Colorado) | CO | married_joint | 62 | 353,070 | 2 | RETAIN_CI |
| CP20 | outcome_showcase | SLEEVE flaw | VA | married_joint | 75 | 1,055,518 | 2 | SWITCH_TO_ADVISOR_PI |
| CP21 | outcome_showcase | TLT flaw | TN | married_joint | 74 | 214,545 | 2 | SWITCH_TO_ADVISOR_PI |
| CP22 | outcome_showcase | TLT flaw | TX | married_joint | 62 | 624,523 | 3 | SWITCH_TO_ADVISOR_PI |
| CP23 | outcome_showcase | TLT flaw | TN | married_joint | 65 | 253,553 | 3 | SWITCH_TO_ADVISOR_PI |
| CP24 | outcome_showcase | TLT flaw | SD | married_joint | 74 | 1,188,605 | 3 | SWITCH_TO_ADVISOR_PI |
| CP25 | outcome_showcase | TLT flaw | WY | married_joint | 62 | 717,064 | 2 | SWITCH_TO_ADVISOR_PI |
| CP26 | outcome_showcase | TLT flaw | WA | married_joint | 77 | 372,873 | 2 | SWITCH_TO_ADVISOR_PI |
| CP27 | outcome_showcase | TLT flaw | NH | married_joint | 69 | 580,535 | 3 | SWITCH_TO_ADVISOR_PI |
| CP28 | outcome_showcase | TLT flaw | FL | married_joint | 44 | 407,748 | 2 | PARTIAL_TRANSITION_OUR_PI |
| CP29 | outcome_showcase | TLT flaw | WY | married_joint | 75 | 302,657 | 3 | FULL_TRANSITION_OUR_PI |
| CP30 | outcome_showcase | SLEEVE flaw | OH | married_joint | 59 | 667,729 | 1 | PARTIAL_TRANSITION_OUR_PI |
| CP31 | outcome_showcase | SLEEVE flaw | VA | married_joint | 72 | 2,065,144 | 3 | PARTIAL_TRANSITION_OUR_PI |
| CP32 | outcome_showcase | TLT flaw | NH | married_joint | 42 | 326,980 | 3 | RETAIN_CI |
| CP33 | outcome_showcase | TLT flaw | WA | married_joint | 73 | 664,725 | 3 | FULL_TRANSITION_OUR_PI |
| CP34 | outcome_showcase | TLT flaw | NV | married_joint | 53 | 2,083,640 | 1 | FULL_TRANSITION_OUR_PI |
