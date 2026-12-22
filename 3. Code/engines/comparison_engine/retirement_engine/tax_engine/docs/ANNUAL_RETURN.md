# Full annual federal assembly — 2026

`AnnualTaxEngine.calculate_annual_return_v1(facts)` computes a complete annual
federal tax from established facts: regular tax, alternative minimum tax, net
investment income tax, self-employment tax, the §72(t) additional tax and the
SEPP modification recapture, each placed correctly relative to the
nonrefundable credits.

## What it fixes

`calculate_annual_federal_v1` has always produced a figure, but two things made
it hard to use as a complete return:

1. **Its `federal_total` key is initialised to `None` and never assigned.** The
   computed figure is `bounded_federal_tax`, with the components under
   `calculation`. A caller reading `federal_total` got `null` on a perfectly
   complete calculation.
2. **`other_taxes.pre_credit` and `post_credit_excluding_niit` were caller
   scalars.** Those are exactly the taxes this package now computes, so a caller
   had to run four modules, know which Schedule 2 part each belongs to, and add
   them up by hand.

## The order, and why it matters

Form 1040 puts these taxes on opposite sides of the credits:

```
line 16   regular tax
line 17   Schedule 2 Part I    -> alternative minimum tax
line 18   = 16 + 17
lines 19-21  nonrefundable credits
line 22   = 18 - credits
line 23   Schedule 2 Part II   -> self-employment tax, section 72(t)
                                  additional tax, SEPP recapture, NIIT
line 24   total tax
```

So the **alternative minimum tax is reduced by nonrefundable credits** and the
others are not. `federal_return.calculate_federal_bounded` already implements
exactly this:

```
federal_total = (regular_tax + pre_credit) - credits_used + niit + post_credit
```

Both misplacements are silent — the return still looks complete:

- AMT put in `post_credit` shields it from credits the taxpayer may use against
  it, and **overstates** the return.
- Self-employment tax put in `pre_credit` lets credits absorb a tax they cannot
  reach, and **understates** it.

One half of the self-employment tax is an above-the-line deduction, so it is
added to `income.adjustments` and reduces AGI before any of the above.

## Two passes

The alternative minimum tax is the excess of the tentative minimum tax over the
regular tax — and the regular tax is not known until the return has been
computed once. So the return is computed twice: first with the AMT slot at
zero, then again with the AMT in it. The first figure is reported as
`regular_tax_first_pass`, so the amount the AMT was measured against is visible
rather than buried.

## Refusals compose

**If any component cannot be resolved, `total_tax` is `None`** and the issue
names which one. A component read as zero is indistinguishable from a tax that
was never computed — which is the precise defect this package found in the
§72(t) additional tax, where the ledger produced a base and nothing ever applied
a rate to it.

The one deliberate exception is SEPP recapture interest: the §6621 rate is not
in the supplied tables, so the computable recapture tax is included and the
missing interest is named in `total_tax_excludes` and raised as
`sepp_recapture_interest_excluded_from_total`. Refusing a whole return over one
unsourced rate would be heavy-handed; dropping it silently would understate the
total without saying so.

## Worked results

From `examples/annual_return_2026_demo.py`, all computed from
`TAX_DATA_STANDARD` with nothing fetched:

| Case | Total |
|---|---|
| A. Wages 150,000 | `24,734.00` |
| B. Sole proprietor, 150,000 net profit | `43,385.006` |
| C. Early IRA withdrawal at 51 | `26,734.00` |
| D. AMTI 700,000 on income of 300,000, 5,000 of credits | `186,110.000` |
| E. All three at once | `209,304.325` |
| F. One unresolved component | `None` |

Two of these are worth checking by hand:

**Case D totals the tentative minimum tax less the credits**: 191,110 − 5,000 =
186,110. That is the defining property of a year in which the AMT applies, and
it only comes out right because the AMT sits *before* the credits.

**Case E**: the self-employment deduction lowers the regular tax, which raises
the AMT by exactly the same amount, because the AMT is the excess of a *fixed*
tentative minimum over that regular tax. `regular + AMT` stays pinned at
191,110. `tests/test_annual_return.py` asserts that identity directly.

## Using it

```python
engine.calculate_annual_return_v1({
    **annual_federal_facts,            # an annual_federal_facts record
    'self_employment': se_facts,       # optional, each a versioned record
    'alternative_minimum_tax': amt_facts,
    'early_distributions': early_facts,
    'sepp_recapture': sepp_facts,
})
```

An absent component key means the caller asserts that tax does not arise. A key
whose record cannot be resolved blocks the total.

## Outside the total

`total_tax_excludes` lists them on every result: refundable credits, payments
and withholding, penalties, and all state and local tax. State tax is a separate
residence-state calculation — see [STATE_TAX.md](STATE_TAX.md).
