"""Taxable Social Security benefits (IRC 86), from the supplied tables only.

Statute: law_text_verbatim SS-FED-IRC86 section 86(a)(1), (a)(2), (b)(2), (c). Base amounts: federal_facts ss_base_amount and ss_adjusted_base_amount for
2026 (STATUTORY): 25,000 / 34,000 single, 32,000 / 44,000 joint, 0 / 0 for a married-separate filer who lived with the spouse at any time in the year.

  P  = AGI before Social Security + tax-exempt interest + half of the benefits
  a1 = min(0.5 B, 0.5 (P - t1))
  taxable = a1                                                   if P <= t2
          = min(0.85 (P - t2) + min(a1, 0.5 (t2 - t1)), 0.85 B)  if P >  t2

Conventions (ASSUMPTIONS R-19): head of household and surviving spouse use the non-joint amounts (neither files a joint return); a married-separate
filer who lived apart all year uses the single amounts; modified AGI here is AGI plus tax-exempt interest (the section 911/931/933 and similar
add-backs are not represented). The AGI passed in must only contain adjustments the Social Security worksheet deducts; the caller attests that.
The benefits figure is an explicit amount received in the year, never the persona's benefit at claim age.
"""
from __future__ import annotations

from decimal import Context, Decimal, Inexact, localcontext

ZERO = Decimal(0)
HALF = Decimal('0.5')
EIGHTY_FIVE = Decimal('0.85')


def _bases(policy, filing_status, mfs_lived_with_spouse):
    """(t1, t2, trace) from the supplied 2026 rows, or None when they are unavailable."""
    if filing_status == 'mfs' and mfs_lived_with_spouse is True:
        key = 'mfs'
    elif filing_status == 'mfj':
        key = 'mfj'
    else:
        key = 'single'                         # single, head of household, surviving spouse, and married-separate living apart
    if key == 'mfs':
        # 2026 base amount 0 (ss_base_amount, mfs); the adjusted base amount is the printed word "zero" in L-B0399-V00007 (86(c)(2)(C))
        base = [r for r in policy.find(param='ss_base_amount', filing_status='mfs') if r.get('tax_year') == '2026']
        upper = policy.find(fact_id='L-B0399-V00007')
        if len(base) != 1 or len(upper) != 1 or upper[0].get('value_raw', '').strip().lower() != 'zero':
            return None
        return policy.number(base[0], 'usd'), ZERO, [policy.reference(base[0]), policy.reference(upper[0])]
    rows = []
    for param in ('ss_base_amount', 'ss_adjusted_base_amount'):
        found = [r for r in policy.find(param=param, filing_status=key) if r.get('tax_year') == '2026']
        if len(found) != 1:
            return None
        rows.append(found[0])
    return policy.number(rows[0], 'usd'), policy.number(rows[1], 'usd'), [policy.reference(r) for r in rows]


def taxable_social_security(policy, *, filing_status, benefits, agi_before, tax_exempt_interest, mfs_lived_with_spouse=None):
    out = {'taxable_benefits': None, 'issues': [], 'provisional_income': None, 'base_amount': None, 'adjusted_base_amount': None, 'trace': []}
    if benefits is None or tax_exempt_interest is None or agi_before is None:
        out['issues'].append('social_security_input_missing')
        return out
    if filing_status == 'mfs' and mfs_lived_with_spouse is None:
        out['issues'].append('social_security_mfs_residence_unknown')
        return out
    bases = _bases(policy, filing_status, mfs_lived_with_spouse)
    if bases is None:
        out['issues'].append('social_security_base_amounts_unavailable')
        return out
    t1, t2, trace = bases
    with localcontext(Context(prec=40)) as ctx:
        ctx.traps[Inexact] = True
        provisional = agi_before + tax_exempt_interest + HALF * benefits
        first = min(HALF * benefits, HALF * max(ZERO, provisional - t1))
        if provisional <= t1:
            taxable = ZERO
        elif provisional <= t2:
            taxable = first
        else:
            taxable = min(EIGHTY_FIVE * (provisional - t2) + min(first, HALF * (t2 - t1)), EIGHTY_FIVE * benefits)
    out.update({'taxable_benefits': taxable, 'provisional_income': provisional, 'base_amount': t1, 'adjusted_base_amount': t2, 'trace': trace,
                'benefits_received': benefits, 'tax_exempt_interest': tax_exempt_interest})
    return out
