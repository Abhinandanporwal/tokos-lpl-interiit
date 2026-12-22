# MISSING DATA REGISTER

14 Nov 2026. **Rule (user, 14 Nov): the data is final and we work inside our own universe. Missing data is RECORDED as missing. Nobody fetches, scrapes, searches for or invents outside figures to fill it.** If the engine needs a value that is not in our universe, it does one of three things, in this order: (1) takes it from the client's own CI or persona record (an input); (2) uses a labelled default derived only from data we already hold, with a flag and, where it matters, a favours/base/against band; (3) does not charge it and flags it in the output. A new figure is never added to `reference/` by the engine or by a build session; only the user can reopen a data item.

Nothing in this file was fetched. Every row below is taken from the data folders' own limitation files, the advisor logs or the Q36 run. "Treated as" says what the engine does today; "Spec" says what `12_ANNUITY_ROTH_PLAN_SPEC.md` asks the build to change. Source files: `reference/costs/LIMITATIONS_AND_CONSTRAINTS.md`, `04_LIMITATIONS.md`, the CI schema guide and the tax-data limitations quoted in `04_LIMITATIONS.md` items 4-9.

## A. Costs (COSTS, final 13 Nov)
| ID | Missing | Where it bites | Treated as |
|---|---|---|---|
| M01 | The advisory fee LPL actually charges (only the 2.50% maximum is published) | recurring cost of the proposed side (not in the one-off total) | user decision 1.00% a year, band 0.50%-2.50%, break-even fee reported |
| M02 | LPL's commission size schedule below the 1.5% maximum | sale cost of holdings that cannot move in kind | `$30` a trade (base), 1.5% min `$30` (against) |
| M03 | Own bid-ask spread of 164 of 180 ETFs | every ETF trade | assumed bracket 0.01% / 0.03% / 0.11% full spread, flagged `ASSUMPTION_no_own_figure` |
| M04 | Dealer mark-up on individual bonds | bond trades | not charged, flagged (`no_source_not_charged`, P05) |
| M05 | Crypto market spread | crypto trades | not charged, flagged (P06) |
| M06 | Back-end load (CDSC) of a current fund that is sold | selling a current fund | not charged, flagged (F03; no fund in our SEC fee file reports one) |
| M07 | Charles Schwab commission schedule; other LPL programs than SAM (MWP is a sensitivity run, OMP excluded) | cost of the proposed side | SAM only |
| M08 | Total expenses of UUP, UDN, DBC, PSLV | none (expense ratios are never deducted) | shown for information |
| M09 | Plan-side redemption fees inside an employer plan | liquidate-and-roll (D67) | a NAV fund with no sourced cost counts $0 and is flagged |
| M10 | Sponsor of 60 ETFs (46 Vanguard, 9 Schwab, 5 others) | the $0 versus $9 ETF trade charge | base `$9`, flagged |
| M11 | Market impact of large orders; spreads in a stressed market | large moves | not modelled (calm-market 30-day medians of 2026-11-11) |
| M12 | Fees of an outside custodian or employer plan | account closing, transfer, termination | LPL's schedule used as a labelled proxy (`$125`, `$40`, `$15`) |

## B. Annuities (ASSET_DATA_V2 `10_Annuities`, final)
| ID | Missing | Where it bites | Treated as |
|---|---|---|---|
| M13 | **The client's own contract terms** (never public): surrender schedule, dates, free-withdrawal share, investment in contract, annuitised flag | surrender and exchange charge and tax | a CI INPUT (`exit_terms`, `account_facts.annuity`); the catalogue is never used for a source contract. Unknown values: spec section 4 |
| M14 | Jumbo premium threshold | rate of the exchange target | base rate used; jumbo shown as information |
| M15 | Renewal rates after the guarantee period | value of an exchange target | not used; the back-test's job |
| M16 | Payout rates by age and sex | annuitisation | not modelled; annuitised contracts are never moved (Q&A 43) |
| M17 | Indexed annuity and RILA terms | these products | left out of the CI by decision (12 Nov) |
| M18 | Older contract vintages | clients' existing contracts | covered by M13 (inputs) |
| M19 | New York Life Clear Income surrender schedule (the page says one exists, does not print it) | a client who holds it | the CI carries its terms (M13) |
| M20 | Prices of the funds inside variable annuities | back-test only | proxy at the back-test, labelled; not a cost |
| M21 | Bonus recapture amount (the CI has a yes/no only) | early surrender or exchange | NOT priced; to be flagged (R5) |
| M22 | Value of a rider or guaranteed payout that is forfeited | breaking a contract | NOT priced; to be flagged (R5); the back-test's job |
| M23 | Market value adjustment formula and interest-rate data | surrender or exchange of an MVA contract | flagged `range:` on both, not costed |
| M24 | Prior-anniversary contract value | the free-withdrawal share | current value used, flagged |
| M25 | Licence terms of the Fidelity annuity pages (not checked: skipped by user decision, 13 Nov) | redistribution only | zips are team-only |

## C. Tax (TAX_DATA_STANDARD, final)
| ID | Missing | Where it bites | Treated as |
|---|---|---|---|
| M26 | Most 2026 state-tax values come from the tax team's file and are not verified; state rules for retirement income, Social Security, capital gains and residency are mostly 2025 fallbacks (TAX_DATA guide section 4; `04_LIMITATIONS.md` item 5). The optimiser's page counts 59 unverified state-tax fields in its own tentative M4 data | state tax of every transition | used as given, flagged |
| M27 | **CORRECTED 17 Nov 2026 (limitation 120): the data is not absent; our final package holds 1,624 localities (LOC-01, 2,116 rows) and the engine charges none of them.** (Old text: Local income taxes for AL, CO, KY, PA are absent; Michigan cities other than Detroit are 2023, Ohio 2025 (`04_LIMITATIONS.md` item 5). The optimiser's page also lists NYC brackets and KY local rates as open in its own M4 | local tax | not charged, flagged |
| M28 | Cost-basis rules topic (CAP-03): no rows in the tax data | lot basis | implemented from the statute |
| M29 | **CORRECTED 17 Nov 2026 (limitation 120): our final tax package holds state Social Security treatment for 50 jurisdictions (ST-06, 169 rows); the engine does not use it.** (Old text: State taxation of Social Security: records for 11 states only) | state tax of retirees | assumed exempt everywhere and flagged (states that tax it are understated) |
| M30 | Estate and gift, state estate tax on a transition, foreign tax credit, K-1, AMT detail, QSBS | rare cases | not modelled; QSBS flag only. Collectibles at 28%: MODELLED since 18 Nov (D155); which fund is a collectible is a team assumption (a short list), limitation 130 |
| M31 | Per-payment tax character of fund distributions (unknown for more than half of the payments) | distributions | the engine taxes only the transition's realised gains and conversions |
| M32 | MAGI of the two prior years (null for most personas) | IRMAA and ACA cliffs | flagged, not priced |

## D. Persona, CI and universe
| ID | Missing | Where it bites | Treated as |
|---|---|---|---|
| M33 | Persona unknown fields (8 to 47 per persona: pension amounts, Social Security for retirees with a pension, prior-year-end IRA balances, after-tax basis / Form 8606 history, and others) | baseline income, pro-rata rule, RMD | reported as ranges or flagged; unknown is never zero |
| M34 | About 12% of persona wealth sits in `excluded_value` (assets with no data) | wealth reconciliation | never modelled |
| M35 | Assets with no price or cost data: direct real estate, individual municipal and corporate bonds, life-policy cash value, private assets, savings bonds, pension lump sums | CI coverage | left out of the CI (a labelled proxy only where the user decided) |
| M36 | Workplace plan menus, plan rules for in-service rollover, plan-side trade charges | rollover, in-plan rebalance (D134) | any PI product assumed holdable; partial rollover not offered |
| M37 | Purchases outside the record (spouse, other accounts) | wash-sale | the CI/PI's own accounts only; the annual tax engine owns wash-sale |
| M38 | Whether the persona's income streams already contain the RMD | double counting | open with the tax-engine owner (Q41); limitation 52 |

## E. Tax engine (`tax_engine.zip`, read 14 Nov)
| ID | Missing | Treated as |
|---|---|---|
| M39 | **PARTLY CLOSED 17 Nov 2026:** the audits against the tax engine v2 were run on the lab cluster with a trimmed tax-data folder (`tools/audit_federal_vs_tax_engine.py`: 6,000 scenarios, `tools/audit_state_vs_tax_engine.py`: 17,012 rows, both equal within $1; `TEST_NOTES.md`). (Old text: Its data bundle (724 MB `TAX_DATA_STANDARD`, 428 MB `ASSET_DATA`) is not extracted here, so nothing was run against it) | cross-checks are specified, not done (spec section 8) |
| M40 | Its state, local and health calculators do not exist; its annual result is always provisional, federal only, FIFO lots only | our state tax and non-FIFO lot choice stay ours (D76) |

## How to add to this register
Append a row with the next `M` number, the source file or log where the gap was found, where it bites, and what the engine does. Do not add a figure from outside the universe. If a gap blocks a feature, write it as a question in `07_OPEN_QUESTIONS.md` with a default and ask the user.
| M41 | Units on CI lots (`lots[].units` is null in every generated CI) | the tax engine's `sale` event needs units; our sale events are marked not emittable | no units invented (`transition_events` audit says so) |
| M42 | 31 December value of the owner's traditional IRAs | `ira_distribution.year_end_value` | proxy: the post-transition value on the valuation date, labelled |
| M43 | Whether the tax engine accepts a partial 1035 exchange | it refuses one (`annuity_partial_exchange_not_supported`, read in its source) | the event is emitted with `partial: true` and marked not emittable |
| M44 | Generated IRAs carry after-tax basis 0 everywhere (243 of 243) | Form 8606 is exercised only by randomised draws, not by generated CIs | recorded; the ratio is 0 (the whole amount taxable) |
| M45 | **PARTLY CLOSED 17 Nov 2026 (see M39); the events-replay adapter is still not built.** (Old text: The tax engine's data bundle (724 MB + 428 MB) is not extracted) | no cross-check of the one-off tax or of the event path | audit not built (D92, Q48) |
| M46 | Generated annuities always have `transferable_in_kind = False` | the field means 'moves in kind', which no annuity does | the engine ignores it for annuities (D95) |
