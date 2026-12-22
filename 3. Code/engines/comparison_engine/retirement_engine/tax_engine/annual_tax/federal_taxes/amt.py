"""Alternative minimum tax over a caller-established AMTI.

What the supplied tables establish for 2026
-------------------------------------------
The parameter set is complete and internally consistent. The exemption, the
phase-out threshold and the 50% phase-out rate reproduce the separately
published complete-phase-out amount exactly for every statutory category:

    single  90,100 at 500,000 and 50%   -> 680,200   (published 680,200)
    joint  140,200 at 1,000,000 and 50% -> 1,280,400 (published 1,280,400)
    sep.    70,100 at 500,000 and 50%   -> 640,200   (published 640,200)
    estate  31,400 at 104,800 and 50%   -> 167,600   (published 167,600)

The 50% rate is new for 2026: every earlier year in the tables carries 25%.
`L-B0007-V00020` records the effective date, "shall apply to taxable years
beginning after December 31, 2025" under section 70107(d), which is what
changed it.

What they do not establish
--------------------------
* **AMTI itself.** Form 6251 Part I adjustments and preferences are almost
  entirely absent: only the specified private activity bond preference exists,
  as undated rule text (`L-B0027-V00024`). There is nothing for incentive stock
  option spreads, depletion, intangible drilling costs, the AMT net operating
  loss, or the itemized deduction add-backs. The caller must therefore supply
  AMTI and attest that it is complete. The engine cannot build it and does not
  guess at it: an AMTI missing its preferences understates the tax silently.
* **The 26% and 28% rates for 2026.** The latest are the 2025 records
  `L-B0004-V00123` and `L-B0004-V00124`. They are the standing statutory rates
  under section 55(b)(1) and are carried forward here under the repository's
  latest-earlier convention, reported in `policy_fallback_facts` style on the
  result rather than presented as verified 2026 law.
* **The married-filing-separately 28% breakpoint for 2026.** The 2026 table
  states one breakpoint for all filers. The halving is derived; see below.
* **The AMT foreign tax credit and the minimum tax credit** (Form 8801). Rule
  text exists for the credit's limitation and scope, but no mechanics. Both are
  outside this result.
"""
from __future__ import annotations

from decimal import Context, Decimal, DecimalException, Inexact, localcontext

ZERO = Decimal(0)
TWO = Decimal(2)
LAW_YEAR = '2026'

# Section 55(d)(1) categories. A head of household is an unmarried individual
# other than a surviving spouse, and a qualifying surviving spouse is in the
# joint category. The 2026 rows carry only the amounts; the 2020 rows name the
# categories in words ("unmarried individuals incl. head of household",
# "joint returns or surviving spouses"). See ASSUMPTIONS AMT-2.
EXEMPTION_CATEGORY = {'single': 'single', 'hoh': 'single',
                      'mfj': 'mfj', 'qss': 'mfj', 'mfs': 'mfs'}
FILING_STATUSES = tuple(EXEMPTION_CATEGORY)

PHASEOUT_RATE = 'amt_exemption_phaseout_rate'
EXEMPTION = 'amt_exemption'
THRESHOLD = 'amt_phaseout_threshold'
BREAKPOINT = 'amt_28pct_breakpoint'
LOWER_RATE = 'amt_rate_first_tier'
UPPER_RATE = 'amt_rate_second_tier'
COMPLETE_PHASEOUT = 'amt_exemption_phaseout_complete_amount'


class AmtError(ValueError):
    """A supplied input is structurally invalid, not merely incomplete."""


def _fact(policy, param, filing_status):
    """The newest record at or before the law year, with its source year.

    Returns (value, row, fallback_year). A `fallback_year` that is not the law
    year marks a value carried forward, never a verified figure for this year.
    """
    rows = [r for r in policy.find(param=param, filing_status=filing_status)
            if r['tax_year'].isdigit() and int(r['tax_year']) <= int(LAW_YEAR)]
    if not rows:
        return None, None, None
    year = max(int(r['tax_year']) for r in rows)
    current = [r for r in rows if int(r['tax_year']) == year]
    values = {r['value_std'] for r in current if r.get('value_std')}
    if len(values) != 1:
        # Two sourced records for the same year disagree, or none has a value.
        return None, current[0], None
    value = Decimal(values.pop())
    if not value.is_finite() or value < 0:
        return None, current[0], None
    return value, current[0], (None if str(year) == LAW_YEAR else year)


def _money(value, name, *, nonnegative=True):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, Decimal) or not value.is_finite():
        raise AmtError(name + ' must be a finite Decimal or unknown')
    if nonnegative and value < 0:
        raise AmtError(name + ' must be nonnegative')
    return value


def exemption_for(policy, filing_status, amti, trace, fallbacks):
    """Section 55(d) exemption after the phase-out, or None with a gap code."""
    category = EXEMPTION_CATEGORY[filing_status]
    base, base_row, base_back = _fact(policy, EXEMPTION, category)
    threshold, thr_row, thr_back = _fact(policy, THRESHOLD, category)
    rate, rate_row, rate_back = _fact(policy, PHASEOUT_RATE, 'not_applicable')
    if base is None or threshold is None or rate is None:
        return None, 'amt_exemption_parameters_unavailable'
    if not ZERO < rate <= 1:
        return None, 'amt_exemption_phaseout_rate_invalid'
    for row, back, name in ((base_row, base_back, EXEMPTION), (thr_row, thr_back, THRESHOLD),
                            (rate_row, rate_back, PHASEOUT_RATE)):
        trace.append(policy.reference(row))
        if back:
            fallbacks.append({'parameter': name, 'filing_status': category,
                              'source_year': back, 'law_year': int(LAW_YEAR),
                              'status': 'prior_value_not_verified_for_target_year'})
    reduced = base - max(ZERO, amti - threshold) * rate
    return max(ZERO, reduced), None


def tentative_minimum_tax(policy, filing_status, taxable_excess, trace, fallbacks):
    """26% to the breakpoint and 28% above it, on the taxable excess."""
    lower, low_row, low_back = _fact(policy, LOWER_RATE, 'all')
    upper, up_row, up_back = _fact(policy, UPPER_RATE, 'all')
    breakpoint_value, bp_row, bp_back = _fact(policy, BREAKPOINT, 'all')
    if lower is None or upper is None or breakpoint_value is None:
        return None, 'amt_rate_parameters_unavailable'
    if not ZERO <= lower <= upper <= 1:
        return None, 'amt_rate_parameters_invalid'
    for row, back, name in ((low_row, low_back, LOWER_RATE), (up_row, up_back, UPPER_RATE),
                            (bp_row, bp_back, BREAKPOINT)):
        trace.append(policy.reference(row))
        if back:
            fallbacks.append({'parameter': name, 'filing_status': 'all', 'source_year': back,
                              'law_year': int(LAW_YEAR),
                              'status': 'prior_value_not_verified_for_target_year'})
    if filing_status == 'mfs':
        # The 2026 table states one breakpoint for all filers. Section
        # 55(b)(1)(A) halves it for a separate return, and the 2025 pair in the
        # same table shows the relationship: 239,100 for all others against
        # 119,550 for married filing separately. See ASSUMPTIONS AMT-3.
        breakpoint_value = breakpoint_value / TWO
    lower_part = min(taxable_excess, breakpoint_value)
    return lower_part * lower + max(ZERO, taxable_excess - breakpoint_value) * upper, None


def alternative_minimum_tax(policy, *, filing_status, alternative_minimum_taxable_income,
                            regular_tax_for_comparison, amti_complete,
                            amt_foreign_tax_credit=None, preferential_income=None):
    """Return the additional tax the AMT imposes, or state the gaps.

    `regular_tax_for_comparison` is the regular tax the AMT is measured against
    on Form 6251; the alternative minimum tax is the excess of the tentative
    minimum tax over it, and is never negative. A tentative minimum tax below
    the regular tax produces zero, not a refund.
    """
    if filing_status not in FILING_STATUSES:
        raise AmtError('unsupported federal filing status')
    amti = _money(alternative_minimum_taxable_income,
                  'alternative_minimum_taxable_income', nonnegative=False)
    regular = _money(regular_tax_for_comparison, 'regular_tax_for_comparison')
    credit = _money(amt_foreign_tax_credit, 'amt_foreign_tax_credit')
    if amti_complete is not None and type(amti_complete) is not bool:
        raise AmtError('amti_complete must be a boolean or unknown')

    out = {'schema_version': 'alternative_minimum_tax_v1', 'status': 'needs_input',
           'issues': [], 'law_year': int(LAW_YEAR), 'filing_status': filing_status,
           'exemption_category': EXEMPTION_CATEGORY[filing_status],
           'alternative_minimum_taxable_income': amti, 'exemption': None,
           'taxable_excess': None, 'tentative_minimum_tax': None,
           'regular_tax_for_comparison': regular, 'alternative_minimum_tax': None,
           'trace': [], 'policy_fallback_facts': [], 'assumptions': [],
           'scope': 'Alternative minimum tax only, from an established AMTI. Excludes the AMT '
                    'foreign tax credit, the minimum tax credit under Form 8801, any state '
                    'alternative minimum tax, and the construction of AMTI itself.'}

    if amti is None:
        out['issues'].append('alternative_minimum_taxable_income_missing')
    if regular is None:
        out['issues'].append('regular_tax_for_comparison_missing')
    if amti_complete is not True:
        # The tables enumerate almost no preference or adjustment item, so the
        # engine cannot verify AMTI and will not treat an unattested figure as
        # complete. An AMTI short of its preferences understates the tax.
        out['issues'].append('amti_preferences_and_adjustments_not_established')
    if credit is not None:
        out['issues'].append('amt_foreign_tax_credit_not_applied')
    if out['issues']:
        return out
    if preferential_income is not None and preferential_income > 0:
        # Section 55(b)(3) / Form 6251 Part III keep the 0/15/20% rates on net capital gain and qualified dividends inside AMTI. No such
        # rule is in TAX_DATA_STANDARD, so charging 26/28% on all of AMTI would overstate the tax, silently. Refuse instead.
        out['status'] = 'unsupported'
        out['issues'].append('amt_preferential_income_rules_not_in_tables')
        return out

    try:
        with localcontext(Context(prec=40)) as arithmetic:
            arithmetic.traps[Inexact] = True
            exemption, gap = exemption_for(policy, filing_status, amti,
                                           out['trace'], out['policy_fallback_facts'])
            if exemption is None:
                out['status'] = 'unsupported'
                out['issues'].append(gap)
                return out
            out['exemption'] = exemption
            taxable_excess = max(ZERO, amti - exemption)
            out['taxable_excess'] = taxable_excess
            tentative, gap = tentative_minimum_tax(policy, filing_status, taxable_excess,
                                                   out['trace'], out['policy_fallback_facts'])
            if tentative is None:
                out['status'] = 'unsupported'
                out['issues'].append(gap)
                out.update({'exemption': None, 'taxable_excess': None})
                return out
            out['tentative_minimum_tax'] = tentative
            # Never negative: a tentative minimum tax below the regular tax
            # means no alternative minimum tax, not a refund of regular tax.
            out['alternative_minimum_tax'] = max(ZERO, tentative - regular)
    except DecimalException as exc:
        raise AmtError('supplied amounts exceed the exact arithmetic this calculation '
                       'supports; no rounded result is produced') from exc

    out['status'] = 'provisional'
    out['issues'].append('caller_established_amti_not_independently_verified')
    if preferential_income is None:
        out['issues'].append('amti_preferential_income_not_declared')
    out['assumptions'].append({
        'code': 'amti_supplied_not_derived',
        'message': 'AMTI is the caller\'s figure. The supplied tables carry no Form 6251 Part I '
                   'adjustment or preference except the specified private activity bond item, so '
                   'the engine neither builds nor checks it.'})
    if out['policy_fallback_facts']:
        out['assumptions'].append({
            'code': 'rate_carried_from_an_earlier_year',
            'message': 'One or more parameters have no 2026 record and were carried forward from '
                       'the newest earlier year. They are standing statutory figures, not values '
                       'verified for this tax year.',
            'parameters': list(out['policy_fallback_facts'])})
    return out


def alternative_minimum_tax_v1(facts, policy):
    """Validate a versioned public record and return the diagnostic."""
    names = {'schema_version', 'tax_year', 'filing_status',
             'alternative_minimum_taxable_income', 'regular_tax_for_comparison',
             'amti_complete', 'amt_foreign_tax_credit'}
    if isinstance(facts, dict) and 'preferential_income_in_amti' in facts:
        names = names | {'preferential_income_in_amti'}     # optional: net capital gain + qualified dividends included in AMTI
    if (not isinstance(facts, dict) or set(facts) != names
            or facts['schema_version'] != 'alternative_minimum_tax_facts_v1'):
        raise AmtError('invalid alternative minimum tax facts v1 record')
    if facts['tax_year'] != int(LAW_YEAR):
        raise AmtError('only ' + LAW_YEAR + ' law is supported')

    def money(value, name):
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
            raise AmtError(name + ' must be an exact decimal string, integer, Decimal or null')
        try:
            return Decimal(value)
        except ArithmeticError as exc:
            raise AmtError(name + ' is not a decimal') from exc

    return alternative_minimum_tax(
        policy, filing_status=facts['filing_status'],
        alternative_minimum_taxable_income=money(facts['alternative_minimum_taxable_income'],
                                                 'alternative_minimum_taxable_income'),
        regular_tax_for_comparison=money(facts['regular_tax_for_comparison'],
                                         'regular_tax_for_comparison'),
        amti_complete=facts['amti_complete'],
        amt_foreign_tax_credit=money(facts['amt_foreign_tax_credit'], 'amt_foreign_tax_credit'),
        preferential_income=money(facts.get('preferential_income_in_amti'), 'preferential_income_in_amti'))
