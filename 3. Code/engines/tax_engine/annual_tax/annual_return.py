"""Full annual federal assembly: every computed tax, in Form 1040 order.

What this fixes
---------------
`calculate_annual_federal_v1` has always produced a complete federal total, but
only if the caller arrived with `other_taxes.pre_credit` and
`other_taxes.post_credit_excluding_niit` already worked out. Those are exactly
the taxes this package now computes -- self-employment, alternative minimum,
the section 72(t) additional tax and the SEPP modification recapture -- so a
caller had to run four modules, know which Schedule 2 part each belongs to, and
add them up by hand. Getting that order wrong is silent: the return still looks
complete.

This module does the assembly instead.

Order, and why it matters
-------------------------
Form 1040 places these taxes on either side of the nonrefundable credits:

    line 16  regular tax
    line 17  Schedule 2 Part I   -> alternative minimum tax
    line 18  = 16 + 17
    lines 19-21 nonrefundable credits
    line 22  = 18 - credits
    line 23  Schedule 2 Part II  -> self-employment tax, section 72(t)
                                    additional tax, SEPP recapture, NIIT
    line 24  total tax

So the **alternative minimum tax is reduced by nonrefundable credits** and the
others are not. Putting the AMT in the post-credit slot shields it from credits
the taxpayer may use against it and overstates the return; putting the
self-employment tax in the pre-credit slot lets credits absorb a tax they
cannot reach and understates it.

One half of the self-employment tax is an above-the-line deduction, so it is
added to `income.adjustments` and reduces adjusted gross income before any of
the above. Omitting it overstates the return by the deduction times the
marginal rate.

Two passes
----------
The alternative minimum tax is measured against the regular tax, which is not
known until the return has been computed once. So the return is computed twice:
first without the AMT to obtain the regular tax, then again with the AMT in the
pre-credit slot. The first pass is reported as `regular_tax_first_pass` so the
figure the AMT was measured against is visible.

Refusals compose
----------------
If any component tax cannot be resolved, the total is `None`. A component that
is `needs_input` or `unsupported` is never read as zero, because a zero there is
indistinguishable from a tax that was simply never computed -- the exact defect
this package found in the section 72(t) additional tax, which had a base and no
rate applied to it for the whole life of the engine.
"""
from __future__ import annotations

from copy import deepcopy
from decimal import Context, Decimal, DecimalException, Inexact, localcontext

ZERO = Decimal(0)

# Component name -> (facts key, Schedule 2 placement). `pre_credit` is Part I,
# reduced by nonrefundable credits; `post_credit` is Part II, which is not.
COMPONENTS = {
    'self_employment_tax': ('self_employment', 'post_credit'),
    'alternative_minimum_tax': ('alternative_minimum_tax', 'pre_credit'),
    'early_distribution_additional_tax': ('early_distributions', 'post_credit'),
    'sepp_modification_recapture': ('sepp_recapture', 'post_credit'),
    'additional_medicare_tax': ('additional_medicare', 'post_credit'),          # 18 Nov 2026: Form 8959, Schedule 2 Part II (not reduced by credits)
}
OPTIONAL_FACTS = tuple(key for key, _ in COMPONENTS.values())


class AnnualReturnError(ValueError):
    """A supplied record is structurally invalid, not merely incomplete."""


def _amount(result, field):
    """A component's amount, or None when the component did not resolve."""
    if result is None:
        return ZERO
    return result.get(field)


def _sepp_total(result):
    """The computable part of a SEPP recapture, and whether interest is missing.

    Section 72(t)(4) charges the deferred tax *plus interest*, and the section
    6621 underpayment rate is not in the supplied tables. Refusing the whole
    return over one unsourced rate would be heavy-handed, and silently dropping
    the interest would understate the total without saying so. So the computable
    tax is included and the omission is named on the result, the same way an
    uncalculated local income tax is named in the state engine.
    """
    if result is None:
        return ZERO, False
    whole = result.get('total_recapture_including_interest')
    if whole is not None:
        return whole, False
    tax = result.get('recapture_tax')
    return tax, tax is not None


REQUIRED_ANNUAL_KEYS = ('schema_version', 'event_year', 'selected_policy_id', 'return_scope_id', 'filing_status',
                        'coverage', 'wash_status', 'capital_events', 'prior_carryovers', 'income', 'deduction',
                        'tax_computation', 'niit', 'credits', 'other_taxes')
OBJECT_GROUPS = ('coverage', 'wash_status', 'prior_carryovers', 'income', 'deduction', 'tax_computation', 'niit',
                 'credits', 'other_taxes')


def calculate_annual_return_v1(facts, engine):
    """Assemble a complete annual federal return from established facts.

    `facts` is an `annual_federal_facts` record with up to four optional
    extra keys, each the versioned record of a component tax:
    `self_employment`, `alternative_minimum_tax`, `early_distributions`,
    `sepp_recapture`, `additional_medicare` (added 18 Nov 2026). An absent key means the caller asserts that tax does not
    arise; a key whose record cannot be resolved blocks the total.

    Every amount is exact or refused (17 Nov 2026, from the stress loop): the whole call runs in a 40-digit context
    with the Inexact trap armed, so a value too wide to be exact, which used to be rounded silently (about 28 digits in
    parts of the federal arithmetic) or to leak a bare `decimal.Inexact`, is refused with a ValueError.
    """
    try:
        with localcontext(Context(prec=40)) as arithmetic:
            arithmetic.traps[Inexact] = True
            return _calculate_annual_return_v1(facts, engine)
    except DecimalException as exc:
        raise AnnualReturnError('supplied amounts exceed the exact arithmetic this calculation '
                                'supports; no rounded result is produced') from exc


def _calculate_annual_return_v1(facts, engine):
    if not isinstance(facts, dict):
        raise AnnualReturnError('annual return facts must be an object')
    annual = {k: v for k, v in facts.items() if k not in OPTIONAL_FACTS}
    supplied = {k: facts[k] for k in OPTIONAL_FACTS if k in facts}
    if annual.get('schema_version') != 'annual_federal_facts':
        raise AnnualReturnError('annual return requires an annual_federal_facts record')
    # A record missing a group used to fail as a bare KeyError deep in the assembly; say so as a ValueError.
    for key in REQUIRED_ANNUAL_KEYS:
        if key not in annual:
            raise AnnualReturnError('annual federal facts are missing the key ' + key)
    for key in OBJECT_GROUPS:
        if not isinstance(annual[key], dict):
            raise AnnualReturnError('annual federal facts: ' + key + ' must be an object')

    from .federal_taxes.self_employment import self_employment_tax_v1
    from .federal_taxes.amt import alternative_minimum_tax_v1
    from .federal_taxes.early_distribution import early_distribution_additional_tax_v1
    from .federal_taxes.additional_medicare import additional_medicare_tax_v1

    out = {'schema_version': 'annual_federal_return_v1', 'status': 'needs_input',
           'law_year': engine.policy.target_year, 'components': {}, 'issues': [],
           'placement': {name: slot for name, (_, slot) in COMPONENTS.items()},
           'regular_tax_first_pass': None, 'self_employment_deduction': None,
           'total_tax_excludes': ['refundable credits', 'payments and withholding', 'penalties',
                                  'state and local tax'],
           'other_taxes_pre_credit': None, 'other_taxes_post_credit_excluding_niit': None,
           'federal_return': None, 'total_tax': None,
           'scope': 'Annual federal tax from established facts: regular tax, the alternative '
                    'minimum tax, net investment income tax, self-employment tax, the Additional '
                    'Medicare Tax, the section '
                    '72(t) additional tax and the SEPP modification recapture. Excludes '
                    'refundable credits, payments, withholding, penalties, state and local tax.'}

    # 1. Self-employment tax first: its deductible half changes adjusted gross
    #    income, and therefore every figure computed after it.
    se_result = None
    if 'self_employment' in supplied:
        se_result = self_employment_tax_v1(supplied['self_employment'], engine.policy)
        out['components']['self_employment_tax'] = se_result
    se_tax = _amount(se_result, 'self_employment_tax')
    se_deduction = _amount(se_result, 'deductible_half') if se_result is not None else ZERO
    out['self_employment_deduction'] = se_deduction

    # Additional Medicare Tax (Form 8959): wages and the SE net earnings of the SAME return; Schedule 2 Part II, so it is added after the credits.
    am_result = None
    if 'additional_medicare' in supplied:
        am_result = additional_medicare_tax_v1(supplied['additional_medicare'], engine.policy, annual['filing_status'],
                                               se_net_earnings_from_return=(se_result or {}).get('net_earnings'))
        out['components']['additional_medicare_tax'] = am_result
    am_tax = _amount(am_result, 'additional_medicare_tax')

    early_result = None
    if 'early_distributions' in supplied:
        early_result = early_distribution_additional_tax_v1(supplied['early_distributions'],
                                                            engine.policy)
        out['components']['early_distribution_additional_tax'] = early_result
    early_tax = _amount(early_result, 'total_additional_tax')

    sepp_result = None
    if 'sepp_recapture' in supplied:
        try:
            from .federal_taxes.sepp_recapture import sepp_recapture_tax_v1
        except ImportError as exc:
            raise AnnualReturnError('SEPP recapture facts supplied but the module is '
                                    'unavailable') from exc
        sepp_result = sepp_recapture_tax_v1(supplied['sepp_recapture'], engine.policy)
        out['components']['sepp_modification_recapture'] = sepp_result
    blocking, disclosures = [], []
    sepp_tax, sepp_interest_missing = _sepp_total(sepp_result)
    if sepp_interest_missing:
        # A disclosure, not a blocker: the recapture tax itself is computable
        # and belongs in the total, with the unsourced interest named beside it.
        disclosures.append('sepp_recapture_interest_excluded_from_total')
        out['total_tax_excludes'].append('interest on the SEPP modification recapture')

    for name, amount in (('self_employment_tax', se_tax),
                         ('self_employment_deduction', se_deduction),
                         ('early_distribution_additional_tax', early_tax),
                         ('sepp_modification_recapture', sepp_tax),
                         ('additional_medicare_tax', am_tax)):
        if amount is None:
            blocking.append(name + '_unresolved')

    # 2. First pass without the alternative minimum tax, to learn the regular tax.
    try:
        with localcontext(Context(prec=40)) as arithmetic:
            arithmetic.traps[Inexact] = True
            post_credit = (None if None in (se_tax, early_tax, sepp_tax, am_tax)
                           else se_tax + early_tax + sepp_tax + am_tax)
            working = deepcopy(annual)
            if se_deduction is not None and se_deduction != ZERO:
                existing = working['income'].get('adjustments')
                if existing is None:
                    blocking.append('income_adjustments_missing_for_self_employment_deduction')
                else:
                    working['income'] = dict(working['income'])
                    working['income']['adjustments'] = str(Decimal(existing) + se_deduction)
            working['other_taxes'] = dict(working['other_taxes'])
            working['other_taxes']['pre_credit'] = '0'
            working['other_taxes']['post_credit_excluding_niit'] = (
                str(post_credit) if post_credit is not None else None)
    except DecimalException as exc:
        raise AnnualReturnError('supplied amounts exceed the exact arithmetic this calculation '
                                'supports; no rounded result is produced') from exc

    first = engine.calculate_annual_federal_v1(working)
    # `annual_federal_v1` leaves its own `federal_total` null by design and
    # reports the computed figure as `bounded_federal_tax`, with the components
    # under `calculation`. Read those, not the null.
    first_calc = first.get('calculation') or {}
    out['regular_tax_first_pass'] = first_calc.get('regular_tax')

    # 3. The alternative minimum tax, measured against that regular tax.
    amt_tax = ZERO
    if 'alternative_minimum_tax' in supplied:
        record = dict(supplied['alternative_minimum_tax'])
        first_capital = first.get('capital') or {}
        if 'preferential_income_in_amti' not in record and first_capital.get('preferential_gain') is not None:
            # The assembly knows the qualified dividends and net capital gain it just taxed (before any cap at taxable income); hand that to
            # the AMT instead of letting it tax them at 26/28%.
            record['preferential_income_in_amti'] = str(Decimal(str(working['income']['qualified_dividends'])) + Decimal(str(first_capital['preferential_gain'])) - Decimal(str(first_capital.get('collectibles_28pct_gain') or 0)))
        if record.get('regular_tax_for_comparison') is None:
            if first_calc.get('regular_tax') is None:
                blocking.append('regular_tax_unavailable_for_alternative_minimum_tax')
            record['regular_tax_for_comparison'] = first_calc.get('regular_tax')
        amt_result = alternative_minimum_tax_v1(record, engine.policy)
        out['components']['alternative_minimum_tax'] = amt_result
        amt_tax = amt_result.get('alternative_minimum_tax')
        if amt_tax is None:
            blocking.append('alternative_minimum_tax_unresolved')
        else:
            amt_tax = Decimal(amt_tax)

    out['other_taxes_pre_credit'] = amt_tax
    out['other_taxes_post_credit_excluding_niit'] = post_credit
    out['issues'].extend(disclosures)
    if blocking or post_credit is None or amt_tax is None:
        out['issues'].extend(blocking)
        out['status'] = 'needs_input'
        out['federal_return'] = first
        return out

    # 4. Second pass with the alternative minimum tax in the pre-credit slot.
    working['other_taxes'] = dict(working['other_taxes'])
    working['other_taxes']['pre_credit'] = str(amt_tax)
    final = engine.calculate_annual_federal_v1(working)
    out['federal_return'] = final
    out['total_tax'] = final.get('bounded_federal_tax')
    out['status'] = ('provisional' if out['total_tax'] is not None else
                     final.get('status', 'needs_input'))
    if out['total_tax'] is not None:
        out['issues'].append('component_facts_caller_established_not_independently_verified')
    else:
        # A result without a total must say why: carry the federal calculation's own named issues up (a wrong
        # event year used to come back as needs_input with an empty issue list).
        out['issues'].extend(i for i in final.get('issues', []) if i not in out['issues'])
    return out
