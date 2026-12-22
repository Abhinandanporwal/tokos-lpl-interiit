# State resident income tax — 2026

This describes the state income tax engine: what it calculates, what it
deliberately refuses to calculate, and where its parameters come from. It
supersedes nothing in [STATE_HEALTH.md](STATE_HEALTH.md), which still describes
the persona snapshot path and the health components.

## What it calculates

`AnnualTaxEngine.calculate_state_resident_v1(facts)` returns an unrounded
**full-year resident individual income tax** from facts the caller has
established. All 50 states and the District of Columbia have a record; what each
record can actually resolve varies, and the **Coverage** section below says
exactly which jurisdictions and filing statuses produce an amount and which
refuse. `state_coverage_v1()` reports the same thing per jurisdiction.

The calculation is, in order:

1. `state_agi = max(0, starting_income + additions − subtractions)`
2. less the federal income tax deduction, where the jurisdiction allows one, capped as the jurisdiction caps it
3. less the standard deduction (by the jurisdiction's own model) or the caller's itemized amount
4. less exemptions, where the jurisdiction grants an amount rather than a credit
5. the jurisdiction's rate schedule for the filing status, applied band by band
6. less exemption credits, where the jurisdiction grants a credit rather than an amount
7. less the caller's established nonrefundable credits, floored at zero

`starting_income` is the amount at **that jurisdiction's own starting point**.
The rule record names which (`starting_point`), and the caller is responsible
for supplying the right one. The engine never substitutes a federal amount for
a state amount, and never infers an absent parameter from a present one.

### The starting point, and why it is not federal AGI everywhere

Every jurisdiction's starting point is read from **topic ST-13** of the frozen
tax package (`TAX_DATA_FINAL`, version stamp 2026-11-15) by
`tools/apply_base_rules.py`, which writes it into the dataset together with the
tier, basis, audited cell status and resolved source documents of each of the
six ST-13 elements. Run `python -I tools/apply_base_rules.py --check` to prove
the dataset still matches the package; `tests/test_state_base_rules.py` runs it.

| Token | Jurisdictions | What the caller supplies |
|---|---|---|
| `federal_agi` | 31 | federal adjusted gross income |
| `federal_agi_then_federal_standard_or_itemized_deduction` | MT | federal adjusted gross income; Montana then deducts the federal standard or itemized amount on its own form line |
| `federal_taxable_income` | CO, IA, ND, SC | federal taxable income, which **already contains** the federal standard or itemized deduction |
| `own_tax_base` | AL, AR, MA, MS, NJ, PA | the state's own income figure, built on its own form lines; no federal figure is that base |
| `none_no_broad_based_state_income_tax` | AK, FL, NH, NV, SD, TN, TX, WA, WY | nothing; the jurisdiction levies no broad-based income tax |

Before this was wired in, the dataset recorded `federal_agi` for all 42 taxing
jurisdictions as a placeholder ("not stated per state in the project tables").
Eleven of them do not start there.

**The standard deduction is taken exactly once.** Colorado, Iowa and North
Dakota start from federal taxable income *and* the state allowance recorded for
them is the federal amount under a state name (`document_grade = derived` in the
package). Subtracting it would deduct the same allowance twice, so the record
carries `standard_deduction.already_included_in_starting_point` and the
calculation returns a zero deduction with an explicit assumption on the result.
South Carolina also starts from federal taxable income but publishes its own
allowance (the SCIAD, tier 1), so it keeps it. Montana's token names what it
does *after* the starting figure, so its deduction is a real subtraction.

Supplying federal AGI where the jurisdiction starts from federal taxable income
overstates the base by the whole federal deduction. The engine cannot see the
caller's intent, but where `starting_income` equals `federal_agi` for such a
jurisdiction and both are positive it says so on the result.

**Assumed cells.** 54 of the 252 ST-13 method rows are tier 11: the state's own
document for that cell was not obtained and the method read in other states was
applied. Every result carries `base_rule.assumed_elements` and one
`state_base_rule_assumed:<element>` assumption per such cell. Any output that
rests on one must say "assumed".

**Additions and subtractions are lists, not formulas.** The `additions` and
`subtractions` tokens name a list that lives in the package's evidence rows and
is not machine-readable. They state what the caller must supply; the engine
computes nothing from them.

Arithmetic is exact `Decimal` under a 40-digit context with the `Inexact` trap
armed. Nothing is rounded to cents; presentation rounding is the caller's.

## What it does not calculate

These are reported as explicit issues on the result. **None of them is assumed
to be zero.**

| Gap | Issue code |
|---|---|
| Part-year and nonresident allocation | `part_year_or_nonresident_allocation_not_implemented` |
| A jurisdiction that builds income on its own form lines, inside the persona pipeline | `state_builds_its_own_tax_base_no_federal_starting_figure:own_tax_base` |
| Credit for taxes paid to another state | not calculated; the result is a residence-state amount only |
| Local and school-district income tax | `local_income_tax_not_calculated` |
| Surtaxes and benefit recapture not folded into the schedule | `surtax_or_recapture_not_calculated:<code>` |
| State alternative minimum tax | `surtax_or_recapture_not_calculated:alternative_minimum_tax` |
| Separate state-level taxes in no-income-tax states (e.g. Washington's capital gains excise) | `separate_state_level_tax_not_calculated:<code>` |
| Refundable credits, payments, withholding, penalties | outside the result by scope |

Provisions that change the **base** rather than the tax — Social Security
treatment, retirement income exclusions, capital gains exclusions, state-specific
additions and subtractions — are listed on the result under
`caller_established_provisions`. The caller supplies their effect through
`additions` and `subtractions`; the engine records that it did not derive them.
A provision that adds to **tax** (a surtax or recapture) cannot be supplied that
way, which is why it raises an issue instead.

## Coverage, as of this build

| | Count |
|---|---|
| Jurisdictions in the dataset | **51** (50 states + DC) |
| No individual income tax | 9 — AK, FL, NH, NV, SD, TN, TX, WY, WA |
| Taxing jurisdictions | 42 |
| Resolving **single and married-filing-jointly** | **40 of 42** |
| Resolving **all five filing statuses** | **19** — CA, CO, CT, GA, HI, IA, IL, IN, KS, KY, LA, MA, MD, ND, NY, OK, PA, VT, WV |
| Resolving four statuses | 6 — AZ, ME, MN, NC, NE, WI |
| Resolving two statuses (single, joint) | 15 |
| Refusing for want of a usable standard deduction | 2 — MI, UT |
| Unexplained disagreements with the project tables | **0** (28 band differences are documented corrections) |

**Update of 17 Nov 2026 (`tools/apply_final_state_data.py`).** Measured by one probe of every taxing
jurisdiction and status (standard deduction, one personal exemption, $75,000 of starting income), the cells that
resolve rose from **110 to 149 of 210**: married-separate 11 → 24, head of household 11 → 25, surviving spouse
8 → 20 of 42; single and joint stayed at 40. The tool applies the package's own stated convention (2026 where an
official 2026 document exists, otherwise the latest earlier year, flagged) cell by cell, with guards, instead of
refusing a whole record: 34 standard-deduction and 31 personal-exemption cells filled (five standard-deduction
cells with a per-box age/blindness step), 40 rate schedules added, 6 replaced by the official 2026 ones (ND, VT
and WV single and joint, which the dataset held at 2025 values), and an age/blindness addition added for 12
jurisdictions. Every applied cell writes a note with its tax year and source into the result's
`unverified_parameters`. Every decision, **including what was not applied and why**, is in `_update_log/`
(`CHANGES.md` first). Not applied: Michigan and Utah standard deductions, North Carolina's married-separate
figure and Ohio's income-stepped exemption (conditional on who the filer is), Iowa's 2022 figures (they would
deduct the federal allowance twice), schedules that were incomplete or from a year whose structure differs from
the state's own 2026 schedule (ID, NE and NJ non-joint), and twelve schedules where the package holds one band and
the record a surtax-folded schedule (CA, MA, ME, OH), which need a person to decide.

**MI and UT refuse.** Neither publishes a general standard deduction the engine
can apply. Michigan's only rows are the Tier 2 and Tier 3 Michigan Standard
Deduction, which a filer qualifies for **by birth year**; taking either as a
general allowance would hand every Michigan filer $20,000. Utah's figure is the
federal standard deduction *as entered in the qualified exempt taxpayer
worksheet* — an input to Utah's taxpayer credit, not a deduction from income.
Taxing the whole base as though none existed would be wrong by the size of a
deduction, so the engine returns `standard_deduction_amount_unavailable` rather
than a number. Vermont used to be on this list; its five amounts were filled
from the frozen package's official 2025 rows on 15 Nov 2026.

A personal exemption is treated differently: Georgia and Louisiana abolished
theirs, so absence in 2026 may be the law. Its absence is disclosed and the
calculation continues, because omitting one overstates tax rather than
understating it.

### Reconciliation against the frozen table

`tools/reconcile_current_values.py` compares every standard-deduction and
personal-exemption amount in the dataset with `current_values.csv` and
classifies each one. It replaces a value the package **withdraws**, fills an
empty cell only where the figure can be shown to belong beside the amounts
already in that record, and reports everything else rather than deciding it.

Arizona is why it exists. The dataset carried 8,350 / 16,700 from the tax
team's unverified rows while the package recommends the loop-verified official
15,750 / 31,500 — roughly double. Nothing in the engine could have caught that:
a number was available and no rule was missing.

A cell is filled only when all four hold: the package's rows for it agree on
one amount; no row makes the allowance conditional on who the filer is; the
amounts already in that record trace to package rows; and the new figure shares
their tax year and document grade. The last test is what keeps Iowa honest —
its newest rows for the remaining filing statuses are 2022 figures from before
Iowa conformed to the federal deduction, and mixing them in would have switched
off the no-double-count rule and deducted the federal allowance twice.

Run `python -I tools/reconcile_current_values.py` for the current report;
`--check` is run by `tests/test_current_values_reconciliation.py`.

Where a status has no stated schedule or allowance, the engine returns
`status='unsupported'`, a `None` amount and an issue ending `_unavailable`. It
does **not** borrow another status' parameters. The project's tax tables state
only `single` and `mfj` for most states, which is the whole reason for the gap.

For a state whose entire schedule is one band from zero to infinity, the rate
cannot vary by filing status, so the same band is recorded for every status.
That is arithmetic, not an assumption. For any multi-band schedule a status the
tables do not state is left null.

`AnnualTaxEngine().state_coverage_v1()` reports this per jurisdiction, including
each record's `unverified_parameters`.

### What `unverified` means on a result

A result can carry an amount **and** an issue `state_parameters_partially_unverified`.
That combination means the number was computed, but at least one parameter that
could change it was not established. The two that matter most:

- **An unapplied income-based withdrawal of an allowance understates tax.** Several
  table rows are flagged `eligibility=conditional` without stating the condition.
  Connecticut is the clearest case: its $15,000 personal exemption is withdrawn as
  income rises, the tables record neither threshold nor rate, and the engine
  therefore applies it in full.
- **An unapplied federal income tax deduction overstates tax** in the handful of
  states that allow one. The tables do not establish it for any state.

Both are listed in the record's `unverified` array and echoed on every result.

## Where the parameters come from

`annual_tax/state_tax/data/state_income_tax_2026.json` holds one record per
jurisdiction: structure, starting point, rate schedule per filing status,
standard deduction model, exemption model, federal-tax-deduction treatment,
provisions, citations, and an `evidence_status`.

- `verified_primary` — the taxing authority or the enacted statute.
- `verified_secondary` — a reputable secondary source only. The result carries a
  `secondary_source_parameters` assumption.
- `unverified` — the calculator refuses to produce a number for that jurisdiction. No
  record currently carries this status, so it is a guard rather than a live case.

The `unverified` **array** is a different thing from the `evidence_status` above
and carries no such guarantee: a record can list unverified parameters and still
return an amount. See *What `unverified` means on a result*.

Any parameter that could not be confirmed for the tax year is listed in that
record's `unverified` array and surfaced on every result that touches it.

A missing parameter is never filled from another year, another filing status or
another state. Whether it produces no number at all, or a number with the gap
disclosed, depends on which way the error would run:

- A missing **rate schedule** or **standard deduction** refuses with
  `..._unavailable`, because applying none would overstate tax by the full size
  of the relief.
- A missing **personal exemption** is disclosed and the calculation continues,
  because a state may genuinely have abolished it — Georgia in 2024, Louisiana
  in 2025 — and omitting one that still exists errs toward overstating tax
  rather than understating it.
- A **claim the record cannot honour**, such as an age-65 allowance in a
  jurisdiction whose record grants none, refuses outright: the number would be
  knowably too high.

`AnnualTaxEngine.state_coverage_v1()` reports all of this per jurisdiction.

## Invariants the loader enforces

These are structural, so the class of error cannot come back through a data edit.

| Invariant | Why |
|---|---|
| An exemption record granting neither a personal nor a dependent amount must say `model: "none"` | Otherwise an omission reads as a deliberate nil. Dropping a dependent amount because no personal one was stated cost nine jurisdictions their 2026 dependent figure. |
| A `credit`-model record may not also state a separate `dependent_credit` | Both would be credits, so the record would say the same thing twice and invite double counting. |
| An age or blindness allowance appears on **exactly one** of the deduction side and the exemption side | Recorded on both it is granted twice; Kansas' $850 removed $1,700 from the base for one claim. The gap, when neither side grants it, is reported once as `age65_or_blind_allowance_unavailable`. |
| A record stating `standard_deduction.model: "none"` may not carry an addition to that deduction | An addition to a deduction that does not exist can never be applied, so it would be silently dropped. Massachusetts' $700 was. |
| Every schedule starts at zero, is contiguous, and ends open-ended | A gap or overlap between bands would tax some income twice or not at all. |
| A `flat` jurisdiction has at most one **positive** rate | A flat state may still exempt a first band; Idaho, Mississippi and Ohio do. |
| Every status key is present in a parameter map, `null` where unknown | A status omitted from the record would read as "same as the others" rather than "not stated". |
| Every jurisdiction cites at least one authority | |

Arithmetic is exact or it is refused. Amounts too wide for the 40-digit context
raise `ValueError` rather than returning a rounded amount, and rather than
letting a bare `decimal.Inexact` escape the public API.

**A refusal clears every amount.** When a result is `unsupported`, all of
`state_agi`, `deduction_allowed`, `exemption_allowance`, `exemption_credits`,
`federal_income_tax_deduction_taken`, `taxable_income`,
`income_tax_before_credits` and `income_tax_after_credits` are `None` — including
figures computed before the gap was reached. A half-built amount on a refused
result invites being read as an answer.

**A claim the engine cannot honour refuses rather than drops.** Asking for an
age-65 or blindness allowance in a jurisdiction whose record grants none returns
no amount at all, because returning one would be knowably too high. Claiming a
personal exemption where the jurisdiction grants none is different: that is the
law rather than a gap, so the calculation continues and says
`jurisdiction_grants_no_personal_exemption` rather than leaving the caller to
infer it from an unchanged figure.

## Rate schedules and the zero-rate band

Several states publish only their positive brackets (DE, ID, MO, MS, ND, OH, OK).
Income below the lowest published bracket is taxed at zero, not undefined. Both
the dataset and `jurisdictions.state_schedule` state that band **explicitly**:

- in the dataset it is an ordinary band with rate `"0"`;
- in `state_schedule` it is synthesised and labelled
  `derived-zero-rate-band-below-lowest-published-bracket`, carries no source
  fact ID, and raises a `derived_zero_rate_band` assumption on the component.

Before this, those seven states' schedules were rejected outright as
non-contiguous, so no schedule was available for them at all.

## Reconciliation against the project tax tables

The dataset and `TAX_DATA_STANDARD/tables/state_facts.csv` are two independent
records of the same published schedules. `tools/verify_state_rules.py` compares
them band by band **and allowance by allowance** — standard deductions, personal
exemptions, personal credits and dependent amounts — reporting every
disagreement rather than resolving one:

```
python -B tools/verify_state_rules.py --json outputs/state_rule_reconciliation.json
```

A disagreement is a finding for a human. Comparing rate bands alone was not
enough: it let nine jurisdictions lose a sourced 2026 dependent amount while
reporting that the two sources agreed. The classes the tool labels rather than
reports are `documented_correction`, `conflict_resolved_in_dataset`,
`conflict_refused_in_dataset`, and `float_artifact_in_tables`: table values that went through a
binary float and came back as `0.044000000000000004` instead of `0.044`. The
dataset carries exact decimal strings.

`tests/test_state_resident_2026.py` runs this reconciliation as a test, so the
two sources cannot drift apart silently.

## Tests

| Module | Covers |
|---|---|
| `tests/test_state_rules_engine.py` | Loader validation and calculator mechanics on synthetic jurisdictions, so no vector can be mistaken for a claim about a real state |
| `tests/test_state_resident_2026.py` | Coverage of all 51 jurisdictions, schedule invariants, monotonicity, refusals, reconciliation |
| `tests/test_state_golden_2026.py` | Worked expectations from cited parameters, bracket-edge exactness, and agreement between the Illinois module and the general engine |

## Relationship to the existing modules

- `annual_tax/state_tax/illinois.py` keeps its own bounded contract and public
  method. `test_state_golden_2026.py` asserts that it and the general engine
  produce the same amounts for the same established facts.
- `annual_tax/jurisdictions.py` still drives the **persona snapshot** path. A
  snapshot does not establish a state taxable base, so that path continues to
  return explicit gaps rather than a number. The state engine is reached through
  established facts, not through the snapshot.
