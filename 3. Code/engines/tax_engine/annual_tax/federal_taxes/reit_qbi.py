"""Bounded section 199A calculation for established qualified REIT dividends.

Source: IRC 199A(a)-(b) and IRS Form 8995 instructions, lines 6-15 and 17.
PTP/business income and loss, patronage, elections and eligibility require
separate determination; the caller must establish they are outside this scope.
"""
from decimal import Context, Decimal, Inexact, localcontext


def calculate_reit_qbi(*, policy, qualified_reit_dividends, prior_reit_ptp_loss,
                       taxable_before_qbi, net_capital_gain_and_qualified_dividends,
                       eligibility_established, other_qbi_absent):
    amounts = {'qualified_reit_dividends': qualified_reit_dividends,
               'prior_reit_ptp_loss': prior_reit_ptp_loss,
               'taxable_before_qbi': taxable_before_qbi,
               'net_capital_gain_and_qualified_dividends': net_capital_gain_and_qualified_dividends}
    for name, value in amounts.items():
        if value is not None and (not isinstance(value, Decimal) or not value.is_finite() or value < 0):
            raise ValueError(name + ' must be a finite nonnegative Decimal or unknown')
    for name, flag in (('eligibility_established', eligibility_established), ('other_qbi_absent', other_qbi_absent)):
        if flag is not None and type(flag) is not bool:
            raise ValueError(name + ' must be a boolean or unknown')
    issues = [name + '_missing' for name, value in amounts.items() if value is None]
    if eligibility_established is not True:
        issues.append('eligibility_unresolved')
    if other_qbi_absent is not True:
        issues.append('other_qbi_or_ptp_unresolved')
    result = {'status': 'needs_input', 'issues': issues, 'deduction': None,
              'next_year_reit_ptp_loss': None, 'law_year': policy.law_year,
              'policy_id': policy.identity,
              'scope': 'Qualified REIT-only Section 199A; no business or PTP income.'}
    if issues:
        return result
    rate = policy.require('qbi_deduction_rate', 'FED', 'all', 'fraction').value
    if not Decimal(0) <= rate <= Decimal(1):
        raise ValueError('invalid qualified business income deduction rate')
    with localcontext(Context(prec=40)) as ctx:
        ctx.traps[Inexact] = True
        net_reit = qualified_reit_dividends - prior_reit_ptp_loss
        tentative = max(Decimal(0), net_reit) * rate
        income_cap = max(Decimal(0), taxable_before_qbi - net_capital_gain_and_qualified_dividends) * rate
        result.update({'status': 'provisional', 'deduction': min(tentative, income_cap),
                       'next_year_reit_ptp_loss': max(Decimal(0), -net_reit),
                       'issues': ['caller_eligibility_not_independently_verified']})
    return result
