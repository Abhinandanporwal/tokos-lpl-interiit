# SEPP modification recapture tax — 26 U.S.C. §72(t)(4)

## What this is

A series of substantially equal periodic payments (SEPP) under §72(t)(2)(A)(iv)
is exempt from the 10% additional tax that
[`early_distribution.py`](EARLY_DISTRIBUTION.md) imposes. If the series is
**modified**, the shelter is withdrawn retroactively: the tax that the exception
kept off every prior payment comes back in the year of modification, **plus
interest for the deferral period**.

`annual_tax/federal_taxes/sepp_recapture.py` computes the tax part.
**It does not compute the interest part, and it says so on every result that
charges anything.**

## The trigger

Recapture applies if the modification — other than by reason of death or
disability — happens:

- before the close of the 5-year period beginning with the date of the first
  payment and after the taxpayer reaches 59½, **or**
- before the taxpayer reaches 59½.

Equivalently, and this is how the module is written: **there is no recapture
only if the modification happens after BOTH (a) five years from the first
payment and (b) age 59½.** Either leg alone is not enough. This is the one
place where a reader's intuition from the ordinary §72(t) additional tax —
which simply stops at 59½ — gives the wrong answer.

## What the supplied data establishes

| Rule | Fact | Source |
|---|---|---|
| A modification triggers a recapture tax | `L-B0032-V00020` `sepp_recapture_rule` | IRS, 2025, `loop_verified:GOV` |
| Death and disability are carved out; the trigger is modification "before the date limitation" | `L-B0032-V00020` **`condition`** | same record |
| A one-time switch to the RMD method incurs no recapture, and the RMD method must be followed afterwards | `L-B0032-V00019` `sepp_one_time_switch` | IRS, 2025 |
| The three permitted methods: RMD, fixed amortization, fixed annuitization | `L-B0032-V00018` `sepp_methods` | IRS, 2025 |
| Age 59½ as one leg of the date test | `L-B0401-V00003`, `L-B0401-V00004` | IRS; 26 U.S.C. §72(t)(2)(A)(i) |
| 10% — the rate recaptured at, IRAs | `L-B0410-V00001` | IRS |
| 10% — the rate recaptured at, qualified plans | `L-B0401-V00002` | 26 U.S.C. §72(t)(1) |

Note the second row. `L-B0032-V00020`'s value text is truncated to the lead-in
— *"You may have to pay a recapture tax if you modify"* — and the substance
lives in its `condition` field: *"SEPP: modification (other than death or
disability) before the date limitation triggers recapture tax"*. The death and
disability carve-outs are **sourced**, not assumed.

The rate is read through `early_distribution.KIND_RATE_FACTS` and the age test
through `early_distribution.reached_age_59_and_a_half`, deliberately: one rate
lookup and one age convention serve both halves of §72(t), so the recapture
can never charge at a rate the additional tax would not, or disagree with it
about when 59½ arrives.

The three SEPP rule records carry `tax_year = 2025`. Every result reports them
in `policy_fallback_facts` with
`status = prior_value_not_verified_for_target_year`; they are never presented
as verified 2026 law.

## What it does not establish

### 1. The length of the period — declared, not sourced

`L-B0032-V00020` says *"before the date limitation"* and stops. **No supplied
record anywhere states five years, sixty months, or any other span.** A test in
`tests/test_sepp_recapture.py` sweeps every SEPP row in every table for such a
phrase and asserts none exists, so this claim fails loudly if the data changes.

The module applies five years from 26 U.S.C. §72(t)(4)(A)(ii) and **declares it
as a stated assumption** (ASSUMPTIONS SEPP-1), exactly as
`reached_age_59_and_a_half` declares its six-month convention:

> The period closes on the fifth anniversary of the first payment date, so a
> modification **on or after** that anniversary is outside it. Where the
> anniversary month is shorter than the day of the month of the first payment
> (29 February), it falls on that month's last day.

Two consequences, both tested:

- Any result whose five-year leg was *derived* carries the assumption
  `five_year_period_length_not_in_supplied_data`. A result whose leg was
  *stated* by the caller does not.
- A caller who reads the statute differently may supply
  `five_year_period_elapsed` directly instead of the dates, and it wins.

**The age leg is sourced. The five-year leg is not.** `five_year_basis` and
`age_basis` report, per result, which of `caller_stated`,
`derived_from_first_payment_date` / `derived_from_birth_date` was used.

### 2. The interest — absent, and never silently dropped

§72(t)(4)(A) imposes the deferred tax **plus interest for the deferral
period**. Nothing in the supplied tables computes it. So:

| Field | On a positive recapture |
|---|---|
| `recapture_tax` | the 10% on the sheltered payments — **the tax part alone** |
| `recapture_interest` | `None` |
| `total_recapture_including_interest` | `None` |

and three issues ride on every such result:
`recapture_interest_not_computed`,
`total_recapture_incomplete_without_interest`, and
`caller_established_sheltered_payments_and_modification_facts_not_independently_verified`,
plus the assumption `recapture_interest_not_in_supplied_data`.

**A recapture reported without interest is understated.** The engine therefore
never offers a single number as "the recapture". Where no recapture arises, the
interest and the total are a real `0`, not `None` — a settled answer must not
look like a missing one.

#### Two near misses, named so nobody reaches for them

- **`L-B0278-V00001`–`V00004`** carry the 2026 quarterly §6621 underpayment
  rates (7%, 6%, 7%, 7%), and `L-B0278-V00051` carries the rule text *"the
  underpayment rate established under section 6621"*. They are **not** used.
  Three things are missing, not one: (a) no supplied record connects §6621 to
  the §72(t)(4) recapture; (b) the deferral period runs back across the years
  the sheltered payments were made, and the tables hold no underpayment rate
  for any year before 2026; (c) no compounding or daily-rate convention is
  stated anywhere. A figure built from these rows would be an invention with a
  citation stapled to it.
- **`L-B0446-V00001`/`V00002`/`V00003`** are the SEPP interest rate rule — the
  greater of 5% or 120% of the federal mid-term rate. **That is the rate used
  to CALCULATE the SEPP payment amounts under the fixed amortization and fixed
  annuitization methods. It is NOT the interest charged on the recapture.** The
  module never reads them; a test asserts they never appear in a trace.

### 3. Whether the series was modified, and why

`modification_reason` is the caller's assertion. The *carve-outs* are sourced;
*that this modification was one of them* is not, and neither is whether the RMD
method was in fact followed after a one-time switch, or that the switch was the
only one. Those results are `provisional` and name the gap.

## The contract

`engine.calculate_sepp_recapture_tax_v1(facts)` takes one series:

```python
engine.calculate_sepp_recapture_tax_v1({
    'schema_version': 'sepp_recapture_facts_v1',
    'tax_year': 2026,                        # must be the year of modification
    'return_scope_id': persona_id,
    'series': {
        'series_id': 'SEPP-1',
        'plan_kind': 'ira',                  # ira | roth_ira | qualified_plan
        'modification_reason': 'other',      # death | disability
                                             # | one_time_switch_to_rmd_method | other
        'sheltered_payments': ['12000', '12000', '12000'],   # per-year amounts
        # or 'sheltered_payments_total': '36000'  — one route or the other, never both
        'first_payment_date': '2023-02-01',
        'modification_date': '2026-05-15',
        'birth_date': '1975-08-20',
        # or state the legs directly instead of the dates:
        # 'reached_age_59_and_a_half': False, 'five_year_period_elapsed': False,
    },
})
```

`sheltered_payments` are **the prior payments the SEPP exception sheltered** —
the amounts that would have borne the additional tax but for §72(t)(2)(A)(iv).
Supplying a list and a total together is rejected: two figures for one quantity
is a disagreement, and preferring either would let argument order decide a tax.

The recapture increases the tax for the **year of modification**, so a
`modification_date` outside `tax_year` raises `SeppRecaptureError` rather than
producing a number for the wrong return.

### Order of operations

1. Structural errors raise `SeppRecaptureError` — bad types, both payment
   routes at once, a modification before the first payment or before birth, a
   modification outside `tax_year`, an unrecognised `modification_reason`.
2. `plan_kind` unknown, a non-qualified annuity, or a SIMPLE IRA ⇒
   `unsupported`, every amount `None`.
3. `modification_reason` unknown ⇒ `needs_input`.
4. Death, disability or a one-time switch to the RMD method ⇒ no recapture,
   `provisional`, the assertion recorded and flagged unverified. No dates or
   payments are needed to reach this.
5. Otherwise the date test. Either leg unknown ⇒ `needs_input` naming both the
   issue and the fields that would resolve it. **An unknown leg is never
   inferred**: read as satisfied it erases a real recapture, read as
   unsatisfied it invents one.
6. Both legs satisfied ⇒ zero, `complete`. Payments are *not* required here;
   their amount cannot change an answer of zero.
7. Otherwise rate × sheltered payments, exact and unrounded, `provisional`,
   with the interest gap. Missing payments at this point ⇒ `needs_input`.

A refusal clears **every** amount field, the `rate_fact_id` and the whole
`trace`. A result carrying a real payment total next to a null tax would invite
a reader to apply 10% by hand and call it the answer.

### Why a SIMPLE IRA is refused

§72(t)(6)(A) substitutes 25% for 10% on a SIMPLE account distribution inside
the two-year participation period. A SEPP series spans years, so the rate would
differ payment by payment, and no supplied record lets the module decide which
payments fell inside. One blended rate chosen here would be a guess by a factor
of 2.5 on the affected payments, in one direction or the other. The series
returns `unsupported` with
`simple_ira_two_year_rate_not_resolvable_per_payment`.

### Exactness

The per-payment sum **and** the multiplication both run under this module's own
40-digit `Decimal` context with `Inexact` trapped — never the caller's ambient
context, whose 28 digits and absent trap would round a wide total after every
part had been computed exactly. (A sibling module had precisely that bug in its
batch total; `tests/test_sepp_recapture.py` reproduces the scenario here on
purpose, under caller precisions of 6, 15 and 28.) A value too wide raises
`SeppRecaptureError` naming which step overflowed; nothing is ever rounded into
a plausible-looking figure.

## Where the result belongs in the annual return

`recapture_tax` goes into the annual federal facts as
**`other_taxes.post_credit_excluding_niit`**, alongside the §72(t) additional
tax and for the same reason: a nonrefundable credit cannot offset it, so
putting it in `pre_credit` would let credits absorb it and understate the
return. See [EARLY_DISTRIBUTION.md](EARLY_DISTRIBUTION.md#where-the-result-belongs-in-the-annual-return).

**It is not the whole §72(t)(4) liability**, because the interest is missing.
Do not add `recapture_tax` to a return and present the return as complete; the
`recapture_interest_not_computed` issue has to travel with it.

A year containing both a modification *and* a distribution owes both this
recapture and the ordinary §72(t) additional tax on the modification-year
distribution. This module computes only the first.

## Still outside this module

- The interest under §72(t)(4)(A) (no supplied mechanics; see above).
- Whether a series was in fact "substantially equal" under any of the three
  methods in `L-B0032-V00018`. The module tests no payment schedule.
- The SEPP payment *calculation* itself (`L-B0446-*` interest rate, the RMD and
  annuity factor tables).
- §72(q) on non-qualified annuities, and the SIMPLE two-year rate across a
  series.
- Any state additional or recapture tax on a modified series.
