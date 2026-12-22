"""NIIT calculation over established bases and a selected policy."""
from decimal import Context, Decimal, Inexact, localcontext


def niit_from_bundle(niit_magi, net_investment_income, filing_status, bundle):
    """NIIT diagnostic only: caller establishes eligibility, MAGI and NII."""
    if any(not isinstance(x, Decimal) or not x.is_finite()
           for x in (niit_magi, net_investment_income)) or net_investment_income < 0:
        raise ValueError('NIIT bases must be finite Decimals and NII nonnegative')
    threshold = bundle.require('niit_threshold', 'FED', filing_status, 'usd').value
    rate = bundle.require('niit_rate', 'FED', 'all', 'fraction').value
    if threshold < 0 or rate < 0 or rate > 1:
        raise ValueError('invalid NIIT policy values')
    with localcontext(Context(prec=40)) as ctx:
        ctx.traps[Inexact] = True
        return min(net_investment_income, max(Decimal(0), niit_magi - threshold)) * rate
