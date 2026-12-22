"""The state exclusion of pension and retirement income (tax engine, 21 Nov 2026).

    exclusion = retirement_exclusion(state, filing_status, people, streams, agi, ss_gross=0, ss_subtracted=0)

`people`  = the filers in order, [{'age': 66}, {'age': 64}] (primary first; the age at the end of the tax year).  `streams` = the TAXABLE retirement income by kind and owner,
{'private_pension': {'primary': '12000'}, 'ira': {'primary': '8000', 'spouse': '3000'}, 'military_pension': {'household': '5000'}}; the owners are 'primary', 'spouse' or 'household' (owner unknown).
`agi` = the federal AGI of the return (the state's own income tests are approximated by it).  `ss_gross` and `ss_subtracted` = the Social Security received and the part the state subtracted (some caps are shared with it).
The rules are the data file state_retirement_rules_2026.json (see tools/apply_retirement_rules.py for the schema and the provenance of every figure).

Returns {'amount': Decimal, 'layers': [{'id', 'excluded'}], 'assumptions': [...], 'status': the state's status, 'not_modelled': text or None}.
The amount is for the STATE base: the caller subtracts it (with the Social Security subtraction) as the state's subtractions.  Nothing here changes the federal tax.
Rules of reading: layers are applied in order; income excluded by a layer is not excluded again by a later one; a cap per person is applied per person when the owners are known and pooled over the eligible people when a stream's owner is 'household' (assumption `retirement_owner_unknown_pooled`);
a cap shared with Social Security is reduced by the gross benefit or by the part subtracted and floored at zero (the reduction is applied to the pooled cap)."""
from __future__ import annotations

import json
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
from pathlib import Path

ZERO = Decimal(0)
FILE = Path(__file__).resolve().parent / 'data' / 'state_retirement_rules_2026.json'
_CACHE = {}
STATUS_KEYS = ('single', 'mfj', 'mfs', 'hoh', 'qss')


def rules():
    if 'r' not in _CACHE:
        _CACHE['r'] = json.loads(FILE.read_text(encoding='utf-8'))['states']
    return _CACHE['r']


def _d(x):
    return x if isinstance(x, Decimal) else Decimal(str(x))


def _by_status(table, filing_status):
    """the value of a status table; a status the table lacks takes the single column (head of household, surviving spouse) - flagged by the caller through assumptions"""
    if filing_status in table:
        return _d(table[filing_status]), False
    return _d(table['single']), True


def _lim(x, filing_status):
    """an income-test figure: one number for every filing status, or a table by filing status (the single column stands in for a missing status, flagged by the caller)"""
    if isinstance(x, dict):
        return _by_status(x, filing_status)
    return _d(x), False


def _owner_ages(people):
    owners = {}
    if people:
        owners['primary'] = people[0].get('age')
    if len(people) > 1:
        owners['spouse'] = people[1].get('age')
    return owners


def retirement_exclusion(state, filing_status, people, streams, agi, ss_gross=0, ss_subtracted=0, ruleset=None, limit_divisor=1, statements=()):
    rule = (ruleset or rules()).get(state)
    out = {'amount': ZERO, 'layers': [], 'assumptions': [], 'status': None if rule is None else rule['status'], 'not_modelled': None if rule is None else rule.get('not_modelled')}
    if rule is None:
        out['assumptions'].append({'code': 'retirement_rules_missing_for_state', 'message': 'no retirement rule for %s: nothing excluded' % state})
        return out
    if rule.get('not_modelled'):
        out['assumptions'].append({'code': 'retirement_exclusion_partly_not_modelled', 'message': '%s: %s' % (state, rule['not_modelled'])})
    if rule.get('note') and rule['status'] == 'none':
        out['assumptions'].append({'code': 'retirement_no_exclusion_modelled', 'message': '%s: %s' % (state, rule['note'])})
    agi, ss_gross, ss_subtracted = _d(agi), _d(ss_gross), _d(ss_subtracted)
    div = _d(limit_divisor)                                   # the price level when the amounts fixed by statute are held in nominal dollars against real-dollar income (as in decide); 1 otherwise
    ages = _owner_ages(people)
    rem = {}
    for kind, by_owner in (streams or {}).items():
        for owner, amount in by_owner.items():
            if _d(amount) > 0:
                rem.setdefault(kind, {})[owner] = _d(amount)
    household_used = False
    for lay in rule['layers']:
        covered_kinds = [k for k in rem if k.partition(':')[0] in lay['covers']]                 # M-072: a stream key may end in ':' + a client statement, e.g. 'government_pension:service_without_social_security'
        if not covered_kinds:
            out['layers'].append({'id': lay['id'], 'excluded': ZERO})
            continue
        lo, hi = lay.get('min_age'), lay.get('max_age')

        def eligible(age):
            return age is not None and (lo is None or age >= lo) and (hi is None or age < hi)
        elig = {o: a for o, a in ages.items() if eligible(a)}
        # the covered income of each owner (a household stream counts when someone is eligible)
        cov = {}
        for k in covered_kinds:
            for owner, amount in rem[k].items():
                if owner == 'household':
                    if elig:
                        cov['household'] = cov.get('household', ZERO) + amount
                elif owner in elig:
                    cov[owner] = cov.get(owner, ZERO) + amount
        total_cov = sum(cov.values(), ZERO)
        if total_cov <= 0:
            out['layers'].append({'id': lay['id'], 'excluded': ZERO})
            continue
        need = lay.get('needs_statement')                                   #: a layer that rests on a fact about the client that the persona does not hold applies only when the caller states it
        if need:
            stated = need in set(statements or ())                         # the whole return ( caller statement) or, since M-072, one stream that carries the statement in its key
            kept = [k for k in covered_kinds if k.partition(':')[2] == need or (not k.partition(':')[2] and stated)]
            if not kept:
                out['layers'].append({'id': lay['id'], 'excluded': ZERO})
                out['assumptions'].append({'code': 'retirement_layer_needs_client_statement', 'message': '%s %s: applies only when the client states %s; not applied' % (state, lay['id'], need.replace('_', ' '))})
                continue
            if len(kept) < len(covered_kinds):                              # M-072: only the streams that carry the statement; the cap of a person is applied once to what remains
                covered_kinds = kept
                cov = {}
                for k in covered_kinds:
                    for owner, amount in rem[k].items():
                        if owner == 'household':
                            if elig:
                                cov['household'] = cov.get('household', ZERO) + amount
                        elif owner in elig:
                            cov[owner] = cov.get(owner, ZERO) + amount
                total_cov = sum(cov.values(), ZERO)
                if total_cov <= 0:
                    out['layers'].append({'id': lay['id'], 'excluded': ZERO})
                    continue
        # income tests on the AGI
        factor, cap_cut = Decimal(1), ZERO
        t = lay.get('agi')
        if t:
            mode = t['mode']
            if mode in ('cliff_below', 'cliff_at_or_below'):
                lim, fallback = _by_status(t['limit'], filing_status)
                lim = lim / div
                if fallback:
                    out['assumptions'].append({'code': 'retirement_status_uses_single_column', 'message': '%s %s: %s uses the single column' % (state, lay['id'], filing_status)})
                if not (agi < lim if mode == 'cliff_below' else agi <= lim):
                    factor = ZERO
            elif mode == 'reduce_dollar_for_dollar':
                start, fallback = _by_status(t['start'], filing_status)
                start = start / div
                cap_cut = max(ZERO, agi - start)
            elif mode == 'bands':
                factor = _d(t['above'])
                for band in t['bands']:
                    if agi <= _d(band['upto']) / div:
                        factor = _d(band['factor'])
                        break
            elif mode == 'linear_share':                                        #, Vermont: all below the lower AGI, nothing from the upper AGI, in between (upper - AGI) / width rounded to two decimals
                lo, _f1 = _lim(t['full_below'], filing_status)
                hi, _f2 = _lim(t['zero_at'], filing_status)
                lo, hi = lo / div, hi / div
                if agi < lo or (t.get('full_inclusive') and agi <= lo):
                    factor = Decimal(1)
                elif agi >= hi:
                    factor = ZERO
                else:
                    factor = min(Decimal(1), ((hi - agi) / (_d(t['width']) / div)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))
            elif mode == 'step_reduction':                                      #, Minnesota: 10 percent less for each step (rounded up) of AGI above the start
                start, _f1 = _lim(t['start'], filing_status)
                start = start / div
                if agi > start:
                    steps = ((agi - start) / (_d(t['step']) / div)).to_integral_value(rounding=ROUND_CEILING)
                    factor = max(ZERO, Decimal(1) - _d(t['rate']) * steps)
            else:
                raise ValueError('unknown income test %r' % mode)
        if factor == 0:
            out['layers'].append({'id': lay['id'], 'excluded': ZERO})
            continue
        am = lay['amount']
        pct = _d(lay.get('pct', 1))
        shared = ZERO
        if lay.get('reduced_by_ss') == 'gross':
            shared = ss_gross
        elif lay.get('reduced_by_ss') == 'subtracted':
            shared = ss_subtracted
        if lay.get('reduced_by_layers'):                                    # M-070, Michigan Worksheet 3.3: the combined cap is reduced by what earlier layers (military) excluded
            shared += sum((x['excluded'] for x in out['layers'] if x['id'] in lay['reduced_by_layers']), ZERO)
        if am['kind'] == 'unlimited':
            excluded = total_cov * factor * pct
        elif am['kind'] == 'per_person':
            cap = max(ZERO, _d(am['value']) / div * factor - cap_cut)
            if 'household' in cov:
                household_used = True
                excluded = min(max(ZERO, cap * len(elig) - shared), total_cov)
            elif shared:
                excluded = min(max(ZERO, cap * len(cov) - shared), total_cov)           # the shared reduction is taken from the pooled cap, before the comparison with the income
            else:
                excluded = ZERO
                for owner, amount in cov.items():
                    excluded += min(cap, amount)
            excluded *= pct
        elif am['kind'] == 'per_return':
            cap, fallback = _by_status(am['by_status'], filing_status)
            if fallback:
                out['assumptions'].append({'code': 'retirement_status_uses_single_column', 'message': '%s %s: %s uses the single column' % (state, lay['id'], filing_status)})
            cap = max(ZERO, cap / div * (Decimal(1) if lay.get('factor_after_cap') else factor) - cap_cut - shared)
            excluded = min(cap, total_cov) * pct
            if lay.get('factor_after_cap'):                                     #: the share applies to the lesser of the income and the cap (Minnesota line 9, Vermont line 12)
                excluded *= factor
            if lay.get('alternative_to_ss'):                                    #, Vermont: the filer elects ONE exemption, so only what exceeds the Social Security exemption already taken is added
                excluded = max(ZERO, excluded - ss_subtracted)
        else:
            raise ValueError('unknown amount kind %r' % am['kind'])
        excluded = min(excluded, total_cov)
        # take it out of the covered streams, in proportion
        if excluded > 0:
            for k in covered_kinds:
                for owner in list(rem[k]):
                    if owner in cov or (owner == 'household' and 'household' in cov):
                        share = rem[k][owner] / total_cov if total_cov else ZERO
                        rem[k][owner] = max(ZERO, rem[k][owner] - excluded * share)
        out['layers'].append({'id': lay['id'], 'excluded': excluded})
        out['amount'] += excluded
    if household_used:
        out['assumptions'].append({'code': 'retirement_owner_unknown_pooled', 'message': 'a retirement stream with no owner was taken for the household: the caps of the eligible people are pooled'})
    return out
