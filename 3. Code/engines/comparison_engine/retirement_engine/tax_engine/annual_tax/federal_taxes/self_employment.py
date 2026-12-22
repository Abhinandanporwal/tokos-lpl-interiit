"""Self-employment tax over caller-established net profit (Schedule SE Part I).

Why this exists
---------------
For a self-employed taxpayer this tax is about the size of the income tax. At
$150,000 of net profit it is $21,194.32, against roughly $22,190 of income tax.
The engine was not producing a wrong number -- `federal.py` refuses with
`self_employment_gross_not_profit`, because a persona carries gross earned
income and gross is not profit -- but that refusal is the single largest cause
of a null federal total across the persona set.

What the supplied tables establish for 2026
-------------------------------------------
Every parameter below is a 2026 record, `filing_status` all, `loop_verified:GOV`,
with no fallback to an earlier year:

    se_net_earnings_factor   0.9235    L-B0023-V00042
    se_oasdi_rate            0.124     L-B0023-V00044
    se_medicare_rate         0.029     L-B0023-V00046
    se_tax_deduction_share   0.5       L-B0023-V00048
    se_wage_base_oasdi       184,500   L-B0023-V00024
    se_tax_rate_combined     0.153     L-B0023-V00035 (corroboration only)

What they do not establish
--------------------------
Absent from every table: the $400 minimum net earnings threshold, the church
employee rules and the $108.28 figure, the optional farm and non-farm methods,
Schedule SE Part II, and the section 1402 definition of net earnings. The
repository flags this itself: `law_index.csv` carries `FICA-FED-IRC1402` with
`sub_area=checklist_gap` and `verification_status=MISSING_UNCONFIRMED`.

So the caller establishes net profit and attests the scope facts, and this
module refuses every scope it cannot source rather than assuming it away. In
particular it will not decide whether net earnings clear the filing threshold,
because the threshold is not in the data.

The tax and its deduction travel together
-----------------------------------------
One half of the self-employment tax is deductible above the line. Reporting the
tax without the deduction overstates the return -- at $150,000 of profit, by
$2,543.32 -- so both are returned in one object and the caller is told, in the
result, to apply them together.
"""
from __future__ import annotations

from decimal import Context, Decimal, DecimalException, Inexact, localcontext

ZERO = Decimal(0)
LAW_YEAR = '2026'

NET_EARNINGS_FACTOR = 'se_net_earnings_factor'
OASDI_RATE = 'se_oasdi_rate'
MEDICARE_RATE = 'se_medicare_rate'
DEDUCTION_SHARE = 'se_tax_deduction_share'
WAGE_BASE = 'se_wage_base_oasdi'
PARAMETERS = (NET_EARNINGS_FACTOR, OASDI_RATE, MEDICARE_RATE, DEDUCTION_SHARE, WAGE_BASE)


class SelfEmploymentError(ValueError):
    """A supplied input is structurally invalid, not merely incomplete."""


def _parameters(policy, trace):
    """The 2026 records, or a gap code naming what is missing."""
    values = {}
    for param in PARAMETERS:
        rows = [r for r in policy.find(param=param, filing_status='all')
                if r['tax_year'] == LAW_YEAR and r.get('value_std')]
        amounts = {r['value_std'] for r in rows}
        if len(amounts) != 1:
            return None, 'self_employment_parameter_unavailable:' + param
        value = Decimal(amounts.pop())
        if not value.is_finite() or value < 0:
            return None, 'self_employment_parameter_invalid:' + param
        values[param] = value
        trace.append(policy.reference(rows[0]))
    if not ZERO < values[NET_EARNINGS_FACTOR] <= 1:
        return None, 'self_employment_parameter_invalid:' + NET_EARNINGS_FACTOR
    return values, None


def _money(value, name, *, nonnegative=True):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, Decimal) or not value.is_finite():
        raise SelfEmploymentError(name + ' must be a finite Decimal or unknown')
    if nonnegative and value < 0:
        raise SelfEmploymentError(name + ' must be nonnegative')
    return value


def _flag(value, name):
    if value is not None and type(value) is not bool:
        raise SelfEmploymentError(name + ' must be a boolean or unknown')
    return value


def _businesses(raw):
    """Validate the per-business records and return those subject to the tax."""
    if not isinstance(raw, (list, tuple)):
        raise SelfEmploymentError('businesses must be a list')
    allowed = {'business_id', 'net_profit_or_loss', 'profit_is_net_of_expenses',
               'subject_to_se_tax', 'is_farm', 'source_id'}
    seen, included, issues = set(), [], []
    for item in raw:
        if not isinstance(item, dict) or not set(item) <= allowed:
            raise SelfEmploymentError('business record has unsupported fields')
        identifier = item.get('business_id')
        if not isinstance(identifier, str) or not identifier.strip():
            raise SelfEmploymentError('business record requires a nonempty business_id')
        if identifier in seen:
            raise SelfEmploymentError('duplicate business_id')
        seen.add(identifier)
        profit = _money(item.get('net_profit_or_loss'), 'net_profit_or_loss', nonnegative=False)
        net_of_expenses = _flag(item.get('profit_is_net_of_expenses'), 'profit_is_net_of_expenses')
        subject = _flag(item.get('subject_to_se_tax'), 'subject_to_se_tax')
        if profit is None:
            issues.append('net_profit_or_loss_missing:' + identifier)
        if net_of_expenses is not True:
            # Gross receipts are not profit. This is the refusal `federal.py`
            # already makes on the persona path, kept here rather than relaxed.
            issues.append('profit_not_established_as_net_of_expenses:' + identifier)
        if subject is None:
            issues.append('subject_to_se_tax_unresolved:' + identifier)
        if profit is not None and subject:
            included.append(profit)
    return included, issues


def self_employment_tax(policy, *, businesses, social_security_wages_already_taxed,
                        net_earnings_meet_filing_threshold, church_employee_income,
                        optional_method_elected, exempt_from_se_tax):
    """Return the self-employment tax and its deductible half, or state the gaps.

    `social_security_wages_already_taxed` is current-year Social Security wages
    across every employer. It consumes the old-age base before self-employment
    earnings reach it; defaulting it to zero would overstate the tax by up to
    the whole base, so it is required rather than assumed.
    """
    wages = _money(social_security_wages_already_taxed, 'social_security_wages_already_taxed')
    church = _money(church_employee_income, 'church_employee_income')
    exempt = _flag(exempt_from_se_tax, 'exempt_from_se_tax')
    meets = _flag(net_earnings_meet_filing_threshold, 'net_earnings_meet_filing_threshold')

    out = {'schema_version': 'self_employment_tax_v1', 'status': 'needs_input', 'issues': [],
           'law_year': int(LAW_YEAR), 'combined_net_profit': None, 'net_earnings': None,
           'old_age_base_available': None, 'old_age_tax': None, 'medicare_tax': None,
           'self_employment_tax': None, 'deductible_half': None,
           'trace': [], 'assumptions': [],
           'scope': 'Schedule SE Part I only, from established net profit. Excludes the optional '
                    'farm and non-farm methods, church employee income, Part II, the Additional '
                    'Medicare Tax, and any state tax. The tax and its deductible half must be '
                    'applied together: the tax alone overstates the return.'}

    included, business_issues = _businesses(businesses)
    out['issues'].extend(business_issues)
    if wages is None:
        out['issues'].append('social_security_wages_already_taxed_missing')
    if exempt is not False:
        # Only an explicit "not exempt" proceeds. The exemptions themselves
        # (sections 1402(e) and (g)) are not in the supplied tables.
        out['issues'].append('self_employment_tax_exemption_unresolved')
    if optional_method_elected != 'none':
        # The optional farm and non-farm methods are absent from the tables, so
        # an election cannot be computed and an unknown election is not "none".
        out['issues'].append('optional_method_unsupported_or_unresolved')
    if church is None or church != ZERO:
        # Church employee income has its own schedule and its own threshold,
        # neither of which the tables carry. Only an explicit zero proceeds.
        out['issues'].append('church_employee_income_unsupported_or_unresolved')
    if out['issues']:
        return out

    values, gap = _parameters(policy, out['trace'])
    if values is None:
        out['status'] = 'unsupported'
        out['issues'].append(gap)
        out['trace'] = []
        return out

    try:
        with localcontext(Context(prec=40)) as arithmetic:
            arithmetic.traps[Inexact] = True
            combined = sum(included, ZERO)
            out['combined_net_profit'] = combined
            if combined <= ZERO:
                # A loss or no profit produces no self-employment tax, and the
                # filing threshold never arises.
                out.update({'net_earnings': ZERO, 'old_age_base_available': None,
                            'old_age_tax': ZERO, 'medicare_tax': ZERO,
                            'self_employment_tax': ZERO, 'deductible_half': ZERO,
                            'status': 'complete'})
                out['issues'].append('no_self_employment_profit_no_tax')
                return out
            net_earnings = combined * values[NET_EARNINGS_FACTOR]
            out['net_earnings'] = net_earnings
            if meets is not True:
                # The minimum net earnings threshold is absent from the tables,
                # so whether these earnings clear it is a caller fact. Charging
                # the tax on earnings below it would be wrong.
                out['issues'].append('net_earnings_filing_threshold_unresolved')
                out['net_earnings'] = None
                return out
            available = max(ZERO, values[WAGE_BASE] - wages)
            old_age = min(net_earnings, available) * values[OASDI_RATE]
            medicare = net_earnings * values[MEDICARE_RATE]
            total = old_age + medicare
            out.update({'old_age_base_available': available, 'old_age_tax': old_age,
                        'medicare_tax': medicare, 'self_employment_tax': total,
                        'deductible_half': total * values[DEDUCTION_SHARE]})
    except DecimalException as exc:
        raise SelfEmploymentError('supplied amounts exceed the exact arithmetic this calculation '
                                  'supports; no rounded result is produced') from exc

    out['status'] = 'provisional'
    out['issues'].append('caller_established_net_profit_not_independently_verified')
    out['issues'].append('additional_medicare_tax_not_included')
    out['assumptions'].append({
        'code': 'tax_and_deduction_must_be_applied_together',
        'message': 'One half of this tax is deductible above the line. Adding the tax to other '
                   'taxes without subtracting `deductible_half` from adjusted gross income '
                   'overstates the return; at $150,000 of net profit, by $2,543.32.'})
    return out


def self_employment_tax_v1(facts, policy):
    """Validate a versioned public record and return the diagnostic."""
    names = {'schema_version', 'tax_year', 'taxpayer_id', 'businesses',
             'social_security_wages_already_taxed', 'net_earnings_meet_filing_threshold',
             'church_employee_income', 'optional_method_elected', 'exempt_from_se_tax'}
    if (not isinstance(facts, dict) or set(facts) != names
            or facts['schema_version'] != 'self_employment_tax_facts_v1'):
        raise SelfEmploymentError('invalid self employment tax facts v1 record')
    if facts['tax_year'] != int(LAW_YEAR):
        raise SelfEmploymentError('only ' + LAW_YEAR + ' law is supported')
    if not isinstance(facts['taxpayer_id'], str) or not facts['taxpayer_id'].strip():
        raise SelfEmploymentError('taxpayer_id must be a nonempty string')

    def money(value, name):
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
            raise SelfEmploymentError(name + ' must be an exact decimal string, integer or null')
        try:
            return Decimal(value)
        except ArithmeticError as exc:
            raise SelfEmploymentError(name + ' is not a decimal') from exc

    businesses = []
    for item in facts['businesses'] if isinstance(facts['businesses'], (list, tuple)) else []:
        if not isinstance(item, dict):
            raise SelfEmploymentError('business record must be an object')
        item = dict(item)
        if 'net_profit_or_loss' in item:
            item['net_profit_or_loss'] = money(item['net_profit_or_loss'], 'net_profit_or_loss')
        businesses.append(item)
    if not isinstance(facts['businesses'], (list, tuple)):
        raise SelfEmploymentError('businesses must be a list')

    result = self_employment_tax(
        policy, businesses=businesses,
        social_security_wages_already_taxed=money(facts['social_security_wages_already_taxed'],
                                                  'social_security_wages_already_taxed'),
        net_earnings_meet_filing_threshold=facts['net_earnings_meet_filing_threshold'],
        church_employee_income=money(facts['church_employee_income'], 'church_employee_income'),
        optional_method_elected=facts['optional_method_elected'],
        exempt_from_se_tax=facts['exempt_from_se_tax'])
    result['taxpayer_id'] = facts['taxpayer_id']
    result['tax_year'] = facts['tax_year']
    return result
