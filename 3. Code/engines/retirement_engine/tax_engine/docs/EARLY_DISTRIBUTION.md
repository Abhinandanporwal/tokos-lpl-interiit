# Additional tax on early distributions — 26 U.S.C. §72(t)

## What was wrong

The ledger has always produced `additional_tax_base` on every taxable
retirement and annuity record — the amount the 10% would apply to. **Nothing
ever applied a rate to it.** The event adapter's own field is called
`additional_tax_bases_not_computed`, and two module docstrings claimed the tax
was "APPLIED BY THE TAX CALCULATION" when no such calculation existed.

So an early IRA distribution produced regular income tax and no additional tax,
with no issue saying one was owed. That understates the liability by 10% of the
includible amount, silently.

`annual_tax/federal_taxes/early_distribution.py` applies it.

## What the supplied data establishes

| Rule | Fact | Source |
|---|---|---|
| 10% on an early IRA distribution included in gross income, unless an exception applies | `L-B0410-V00001` | IRS |
| 10% on a qualified retirement plan distribution included in gross income | `L-B0401-V00002` | 26 U.S.C. 72(t)(1) |
| **25%** instead of 10% on a SIMPLE account distribution inside the two-year period | `L-B0409-V00002` | 26 U.S.C. 72(t)(6)(A) |
| Age 59½ is where the additional tax stops applying | `L-B0401-V00003`, `L-B0401-V00004` | IRS; 26 U.S.C. 72(t)(2)(A)(i) |

Rates are read from `TAX_DATA_STANDARD/tables/federal_facts.csv` by fact ID, and
every computed record carries the rate record and the age records in its `trace`.

## What it does not establish, and what the engine does about it

**The other exceptions are not enumerated anywhere in the supplied tables.**
Death, disability, substantially equal periodic payments, medical expenses, a
first home, higher education, a qualified birth or adoption, a federal levy and
the rest exist in law. `L-B0410-V00001` says so *in words* — "unless an
exception applies" — but no record states any of their conditions.

So the engine cannot determine an exception and does not pretend to:

- Under 59½ with `exception_applies` unknown ⇒ **`needs_input`, no amount**.
  Silence is not a finding that no exception applies.
- `exception_applies=True` ⇒ tax of zero, `status='provisional'`, a required
  `exception_code`, and the issue
  `exception_asserted_by_caller_not_verified_against_supplied_rules`. The
  assertion is recorded, not checked.

**Non-qualified annuities are refused.** 26 U.S.C. §72(q) imposes the analogous
tax on a non-qualified annuity and is absent from the supplied tables.
`L-B0410-V00001` is expressly about IRAs and `L-B0401-V00002` expressly about
qualified retirement plans; neither reaches a non-qualified annuity contract.
An `annuity_withdrawal` or `annuity_surrender` therefore returns `unsupported`
with `annuity_additional_tax_rule_unavailable`, rather than being charged under
a rule that does not cover it. This also corrects `annuity.py`, whose docstring
had cited the IRA rule for annuity contracts.

## Order of operations

1. Unknown kind ⇒ `unsupported`.
2. Kind with no supplied rule (non-qualified annuity) ⇒ `unsupported`.
3. Missing base, unknown age, or unresolved exception ⇒ `needs_input`, no amount.
4. Age 59½ reached ⇒ zero, `complete`. This is the one exception the data states.
5. Exception asserted ⇒ zero, `provisional`, assertion recorded.
6. Otherwise rate × base, exact and unrounded. SIMPLE inside the two-year
   period uses 25%; the period must be stated, not assumed.

**The total is `None` if any record is unresolved**, and `unresolved_event_ids`
names them. Omitting an unresolved record from the total would understate the
liability by exactly its amount.

An unrecognised `kind` is reported as `unsupported` rather than raised, so one
bad record does not discard the records around it. The total goes null while it
is unresolved, so nothing can be understated by it.

**Exactness covers the total, not just each record.** Both the per-record
multiplication and the batch sum run under a 40-digit context with `Inexact`
trapped, so a caller's own `decimal` precision cannot change the answer. An
amount too wide for that context raises `EarlyDistributionError`; it is never
rounded into a plausible-looking figure.

## The age test

`reached_age_59_and_a_half` may be supplied directly, or derived from
`birth_date` and `distribution_date`; the result reports which in `age_basis`.

The supplied records print the age as "59½" in words and state **no date
convention**, so one is applied here and declared: the age is reached six
calendar months after the fifty-ninth birthday, and where that month is shorter
than the birth day of the month, on its last day. See ASSUMPTIONS ED-2.

## Using it

```python
engine.calculate_early_distribution_additional_tax_v1({
    'schema_version': 'early_distribution_facts_v1',
    'tax_year': 2026,
    'return_scope_id': persona_id,
    'distributions': [
        {'event_id': 'I1', 'kind': 'ira_distribution',
         'additional_tax_base': '20000',          # from the ledger record
         'birth_date': '1975-03-15', 'distribution_date': '2026-07-01',
         'exception_applies': False},
    ],
})
```

Feed it the `additional_tax_base` figures the ledger already emits; see
`event_adapter.run_annual_federal`'s `additional_tax_bases_not_computed`.

### Where the result belongs in the annual return

`total_additional_tax` goes into the annual federal facts as
**`other_taxes.post_credit_excluding_niit`**, not `other_taxes.pre_credit`.

`federal_return.calculate_federal_bounded` computes
`federal_total = (regular_tax + pre_credit_other_tax) − nonrefundable_credits_used + niit + post_credit_other_tax`.
A nonrefundable credit cannot offset the §72(t) additional tax, so putting it in
`pre_credit` would let credits absorb it and understate the return. The engine
does not move the amount for you — the two fields are caller-supplied, and this
is the one place the distinction matters for this tax.

If any record is unresolved, `total_additional_tax` is `None`. Supplying `0` in
its place would assert that no additional tax is owed; supply nothing and let
the annual path report the dependency instead.

## Still outside this module

- §72(q) on non-qualified annuities (no supplied rule).
- The statutory exceptions themselves (no supplied rules); the caller asserts.
- Roth ordering and qualification, which decide how much of a Roth distribution
  is includible in the first place — `retirement.py` takes the caller's reported
  taxable part and does not recompute it.
- State additional taxes on early distributions.
- The 20% HSA additional tax (`L-B0137-V00299`, present in the tables but a
  different tax).
- The §72(t)(4) recapture on a SEPP series that is modified — now implemented
  separately in [SEPP_RECAPTURE.md](SEPP_RECAPTURE.md). A year containing both
  a modification and a distribution owes both taxes; neither module computes
  the other.
