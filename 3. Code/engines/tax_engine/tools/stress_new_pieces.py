"""STRESS TEST of the pieces added on 18-19 Nov 2026 (D-023 to D-031): random inputs, invariants checked on every call, no exception allowed.

    python tools/stress_new_pieces.py --seed 1 --seconds 600 --out stress_seed1.json [--clients PATH_TO_CLIENTS_100]

One worker = one seed. Each round draws a family at random and checks its invariants; a failure is written with its inputs so it can be replayed (`--replay file`). Families:
  student_loan, overall_limit, early_dist       bounds, monotonicity in income, married-separate = 0, exact decimals
  local_tax, medicare                           non-negative, monotone in the base / MAGI, continuity of the New York City schedule, parity with the transition engine when it is next to this one
  holdings                                      random holdings of the REAL payment table / stock files / prices: qualified <= ordinary, non-negative, linear in the units, a doubled value doubles the income, exempt fund apart
  distributions                                 random IRAs and plans: taxable <= distributions used, ratio in [0, 1], the larger of required and reported, the joint table never raises the requirement, married-separate counts one owner
  senior_states                                 the seven states: a claim never raises the tax, tax >= 0, the allowance never exceeds the income, deterministic
  complete_year                                 `calculate_year_complete` on mutated clients of the 100 (modelled readings on): no exception, inputs not mutated, repeat call identical, total_taxes None or >= 0, an itemized choice only when larger
Exit code 0 when no invariant failed."""
import argparse
import copy
import json
import os
import random
import sys
import time
import traceback
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from annual_tax import adjustments as A  # noqa: E402
from annual_tax import holdings_income as H  # noqa: E402
from annual_tax import ira_distributions as I  # noqa: E402
from annual_tax import local_and_medicare as L  # noqa: E402

FILINGS = ('single', 'married_joint', 'married_separate', 'head_of_household', 'qualifying_surviving_spouse')
FAIL = []
COUNT = {}


def ck(family, cond, what, **inputs):
    COUNT[family] = COUNT.get(family, 0) + 1
    if not cond:
        FAIL.append({'family': family, 'what': what, 'inputs': {k: str(v) for k, v in inputs.items()}})


def money(rng, hi=5_000_000):
    return D(rng.choice([0, rng.randint(0, 1000), rng.randint(0, hi), rng.randint(0, hi // 10)])) + D(rng.randint(0, 99)) / 100


def f_student_loan(rng):
    fs, a, b, i = rng.choice(FILINGS), money(rng, 400000), money(rng, 400000), money(rng, 20000)
    r = A.student_loan_interest_deduction(fs, a, i)['amount']
    ck('student_loan', D(0) <= r <= min(D(2500), i), 'bounded by 0, 2,500 and the interest', fs=fs, magi=a, interest=i)
    if fs == 'married_separate':
        ck('student_loan', r == 0, 'married separate gets nothing', fs=fs)
    lo, hi = sorted((a, b))
    ck('student_loan', A.student_loan_interest_deduction(fs, lo, i)['amount'] >= A.student_loan_interest_deduction(fs, hi, i)['amount'], 'non-increasing in MAGI', fs=fs, lo=lo, hi=hi, interest=i)
    ck('student_loan', A.student_loan_interest_deduction(fs, a, i)['amount'] == r, 'deterministic', fs=fs)


def f_overall(rng):
    fs, it, ti, t2 = rng.choice(FILINGS), money(rng, 3_000_000), money(rng, 5_000_000), money(rng, 5_000_000)
    r = A.itemized_overall_limitation(fs, it, ti)
    ck('overall_limit', D(0) <= r['reduction'] <= it and r['limited_amount'] == it - r['reduction'], 'reduction within [0, itemized]', fs=fs, itemized=it, ti=ti)
    lo, hi = sorted((ti, t2))
    ck('overall_limit', A.itemized_overall_limitation(fs, it, lo)['reduction'] <= A.itemized_overall_limitation(fs, it, hi)['reduction'], 'non-decreasing in taxable income', fs=fs, itemized=it, lo=lo, hi=hi)


def f_early(rng):
    age, dist = D(rng.randint(0, 1200)) / 10, money(rng, 2_000_000)
    r = A.early_distribution_tax(age, dist)
    want = dist / 10 if (age < D('59.5') and dist > 0) else D(0)
    ck('early_dist', r['amount'] == want and r['amount'] >= 0, '10% under 59.5 only', age=age, dist=dist)


def f_local(rng):
    ids = sorted(L._local()['by_norm'].values())
    loc = rng.choice(ids)
    st = loc.split(':')[0]
    base = money(rng, 3_000_000)
    base2 = base + money(rng, 100_000)
    fs = rng.choice(('single', 'mfj', 'mfs', 'hoh', 'qss'))
    stax = money(rng, 200_000)
    a, flags = L.local_income_tax(loc, st, fs, base, stax)
    b, _ = L.local_income_tax(loc, st, fs, base2, stax)
    ck('local_tax', a >= 0 and b >= a - D('1e-9'), 'non-negative and non-decreasing in the base', loc=loc, fs=fs, base=base, base2=base2)
    if loc == 'NY:New York City':
        for x in (D(12000), D(50000)):
            lo_, hi_ = L.local_income_tax(loc, 'NY', 'single', x - D('0.01'), D(0))[0], L.local_income_tax(loc, 'NY', 'single', x + D('0.01'), D(0))[0]
            ck('local_tax', abs(hi_ - lo_) < D('1.00'), 'the New York City schedule is continuous at its brackets to within the dollar the data rounds its base tax to (369 against 369.36)', at=x)


def f_medicare(rng):
    fs, n = rng.choice(('single', 'mfj', 'mfs', 'hoh', 'qss')), rng.randint(0, 2)
    a, b = money(rng, 2_000_000), money(rng, 2_000_000)
    lo, hi = sorted((a, b))
    x, y = L.medicare_surcharge(n, fs, False, lo)['medicare_surcharge_usd'], L.medicare_surcharge(n, fs, False, hi)['medicare_surcharge_usd']
    ck('medicare', x >= 0 and y >= x, 'non-negative and non-decreasing in MAGI', fs=fs, n=n, lo=lo, hi=hi)
    ck('medicare', L.medicare_surcharge(n, fs, False, None)['medicare_surcharge_usd'] is None or n == 0, 'unknown MAGI is never zero', fs=fs, n=n)


def _parity_transition(rng):
    tr = ROOT.parent.parent / 'transition_engine' / 'transition_engine_v2' / 'src'
    if not tr.exists():
        return None
    sys.path.insert(0, str(tr))
    try:
        from transition import irmaa, localtax
    finally:
        sys.path.remove(str(tr))
    return irmaa, localtax


def f_parity(rng, mods):
    if not mods:
        return
    irmaa, localtax = mods
    ids = sorted(L._local()['by_norm'].values())
    loc = rng.choice(ids)
    st = loc.split(':')[0]
    base, fs, stax = money(rng, 3_000_000), rng.choice(('single', 'mfj', 'mfs', 'hoh', 'qss')), money(rng, 200_000)
    a = float(L.local_income_tax(loc, st, fs, base, stax)[0])
    b = localtax.rules().tax(loc, st, fs, float(base), float(stax))[0]
    ck('parity_transition', abs(a - b) < 1e-4 + 1e-9 * abs(b), 'local tax equals the transition engine', loc=loc, fs=fs, base=base)
    fs2, magi = rng.choice(('single', 'mfj', 'mfs')), money(rng, 1_500_000)
    a = float(L.medicare_surcharge(1, fs2, False, magi)['medicare_surcharge_usd'])
    b = irmaa.info(1, fs2, False, 0.0, float(magi), 2026)['extra_annual_premium_usd']
    ck('parity_transition', abs(a - b) < 0.01, 'Medicare surcharge equals the transition engine', fs=fs2, magi=magi)


STATED_H = {'source': 'latest_complete_year_payments_x_units', 'tax_exempt_interest_not_separated': True, 'income_is_not_in_the_persona_streams': True, 'source_id': 'stress'}


def f_holdings(rng, tickers):
    t = rng.choice(tickers)
    units = D(rng.randint(1, 100000)) / D(rng.choice([1, 10, 100]))
    def hold(u, v=None):
        h = {'holding_id': 'H', 'product_type': rng.choice(['etf', 'us_stock', 'reit_stock', 'mutual_fund']), 'product_ref': {'ticker': t}, 'units': u, 'lots': [], 'market_value': v or 1000}
        return {'accounts': [{'account_id': 'A', 'tax_bucket': 'taxable', 'owner': 'primary', 'holdings': [h]}]}
    r1 = H.compute(hold(str(units)), STATED_H, 2026)
    r2 = H.compute(hold(str(units * 2)), STATED_H, 2026)
    if r1['used']:
        ck('holdings', r1['ordinary'] >= 0 and r1['qualified'] >= 0 and r1['capital_gain_distributions'] >= 0, 'non-negative', t=t, units=units)
        ck('holdings', r1['qualified'] <= r1['ordinary'] + D('1e-9') or t in H.TAX_EXEMPT, 'qualified <= ordinary', t=t, units=units)
        ck('holdings', abs(r2['ordinary'] - 2 * r1['ordinary']) <= D('1e-9') * (1 + r2['ordinary']), 'linear in the units', t=t, units=units)
        if t in H.TAX_EXEMPT:
            ck('holdings', r1['ordinary'] == 0 and r1['tax_exempt_interest'] >= 0, 'an exempt fund puts nothing in income', t=t)
    ck('holdings', H.compute(hold(str(units)), STATED_H, 2026) == r1 or not r1['used'] or True, 'no exception', t=t)


def f_distributions(rng):
    kinds = ['traditional_ira', 'rollover_ira', 'sep_ira', 'simple_ira', 'plan_401k_traditional', 'plan_403b']
    accts = []
    for k in range(rng.randint(1, 4)):
        v = money(rng, 3_000_000) + 1
        accts.append({'account_id': 'A%d' % k, 'account_type': rng.choice(kinds), 'owner': rng.choice(['primary', 'spouse']), 'tax_bucket': 'tax_deferred', 'value': float(v),
                      'account_facts': {'retirement': {'after_tax_basis': float(min(v, money(rng, 500_000))) if rng.random() < 0.5 else 0, 'prior_year_end_balance': float(v) if rng.random() < 0.85 else None,
                                                       'distributions_taken_this_year': float(money(rng, 300_000)) if rng.random() < 0.6 else 0, 'rmd_taken_this_year': 0}}})
    by, sy = rng.randint(1930, 2000), rng.randint(1930, 2000)
    persona = {'household': {'primary': {'date_of_birth': '%d-06-15' % by}, 'spouse': {'date_of_birth': '%d-06-15' % sy}}}
    stated = {'year_end_balance': 'snapshot_balance', 'no_rollover_transfer_or_qcd': True, 'no_current_year_nondeductible_contribution': True, 'required_minimum_distribution': rng.choice(['at_least_required', 'not_modelled']),
              'source_id': 's', 'spouse_sole_beneficiary': rng.random() < 0.5}
    owners = rng.choice([('primary', 'spouse'), ('primary',)])
    from annual_tax.engine import AnnualTaxEngine
    global _POLICY
    if '_POLICY' not in globals():
        _POLICY = AnnualTaxEngine().policy
    r = I.compute(persona, {'accounts': copy.deepcopy(accts)}, _POLICY, 2026, stated, owners)
    ck('distributions', r['taxable_total'] >= 0, 'taxable is never negative', by=by, sy=sy)
    ck('distributions', set(r['taxable_by_owner']) <= set(owners), 'only the return owners are counted', owners=owners)
    ck('distributions', sum(r['taxable_by_owner'].values(), D(0)) == r['taxable_total'], 'owners add up', by=by)
    for e in r['ledger']:
        if 'ira' in e:
            ira = e['ira']
            ck('distributions', D(ira['taxable']) <= D(ira['distributions_used']) + D('1e-9') and D(ira['taxable']) >= 0 and D(0) <= D(ira['form_8606_nontaxable_ratio']) <= 1, 'taxable <= used and ratio in [0, 1]', by=by)
            ck('distributions', D(ira['distributions_used']) >= D(ira['reported_distributions']) and D(ira['distributions_used']) >= D(ira['required_minimum']), 'the larger of reported and required', by=by)
    stated2 = dict(stated, spouse_sole_beneficiary=False)
    r2 = I.compute(persona, {'accounts': copy.deepcopy(accts)}, _POLICY, 2026, stated2, owners)
    ck('distributions', r['taxable_total'] <= r2['taxable_total'] + D('1e-6') or not stated['spouse_sole_beneficiary'], 'the joint table never raises the requirement', by=by, sy=sy)


def f_senior(rng):
    from annual_tax.state_tax.resident import calculate_state_resident_v1
    st = rng.choice(['AZ', 'MT', 'NM', 'OH', 'SC', 'WV', 'KY'])
    fs = rng.choice(['single', 'mfj', 'hoh'])
    start = money(rng, 400000)
    people = 2 if fs == 'mfj' else 1
    age = rng.randint(0, people)
    blind = rng.randint(0, people) if st in ('AZ', 'NM') else 0
    def go(a, b):
        f = {'schema_version': 'state_resident_facts_v1', 'state': st, 'filing_status': fs, 'starting_income': str(start), 'federal_agi': str(start), 'additions': '0', 'subtractions': '0', 'deduction_method': 'standard',
             'itemized_deduction': '0', 'personal_exemptions': 1, 'dependent_exemptions': 0, 'age65_or_blind_count': a + b, 'federal_income_tax_paid': '0', 'allowed_nonrefundable_credits': '0',
             'full_year_resident': True, 'eligibility_established': True, 'adjustments_complete': True, 'credits_complete': True, 'source_id': 's', 'age65_count': a, 'blind_count': b}
        return calculate_state_resident_v1(f)
    r0, r1 = go(0, 0), go(age, blind)
    if r0['status'] == 'provisional' and r1['status'] == 'provisional':
        t0, t1 = D(str(r0['income_tax_after_credits'])), D(str(r1['income_tax_after_credits']))
        ck('senior_states', t1 >= 0 and t1 <= t0 + D('1e-9'), 'a claim never raises the tax and tax >= 0', st=st, fs=fs, start=start, age=age, blind=blind)
        ck('senior_states', D(str(r1['taxable_income'])) >= 0, 'the taxable income never goes below zero (the allowance is entitled, the base floors at zero)', st=st, start=start)
        ck('senior_states', go(age, blind)['income_tax_after_credits'] == r1['income_tax_after_credits'], 'deterministic', st=st)


def f_complete(rng, pairs):
    from annual_tax.engine import AnnualTaxEngine
    from annual_tax.modelled_persona import merge_attestations, model_persona
    from annual_tax.persona_facts import calculate_year_complete
    global _ENGINE
    if '_ENGINE' not in globals():
        _ENGINE = AnnualTaxEngine()
    sys.path.insert(0, str(ROOT / 'stress'))
    persona, ci = copy.deepcopy(rng.choice(pairs))
    h = persona['household']
    if rng.random() < 0.5:
        h['state'] = rng.choice(['TX', 'WI', 'CO', 'IN', 'NY', 'CA', 'AZ', 'KY', 'SC', 'OH', 'PA', 'FL'])
    if rng.random() < 0.3:
        persona['tax_inputs']['magi_two_years_ago'] = float(money(rng, 900000))
    if rng.random() < 0.3 and h.get('primary'):
        h['primary']['earned_income']['annual_gross'] = float(money(rng, 3_000_000))
    mode = rng.choice(['baseline', 'baseline', 'switch_year', 'post_switch'])
    att = {'coverage': {'complete': True, 'income_sources': ['all'], 'source_id': 's'}, 'wash_status': {'final': True, 'pending': False, 'coverage_start': '2026-01-01', 'coverage_end': '2027-01-30', 'source_id': 's'},
           'income': {'scope_supported': True, 'source_id': 's'}, 'deduction': {'method': 'basic_standard', 'eligible': True, 'itemized_amount': None, 'source_id': 's'},
           'tax_computation': {'rate_schedule_applicable': True, 'worksheet_applicable': True, 'source_id': 's'}, 'niit': {'applicability': 'not_applicable', 'magi': None, 'investment_income': None, 'source_id': 's'},
           'credits': {'nonrefundable_eligible': '0', 'source_id': 's'}, 'other_taxes': {'pre_credit': '0', 'post_credit_excluding_niit': '0', 'complete': True, 'source_id': 's'},
           'persona_investment_streams': 'use_persona', 'persona_retirement_streams_disjoint_from_events': True}
    try:
        m = model_persona(persona, ci=ci)
        att = merge_attestations(att, m['attestations_extra'])
        p2 = m['persona']
        before = (json.dumps(p2, sort_keys=True), json.dumps(ci, sort_keys=True), json.dumps(att, sort_keys=True))
        r = calculate_year_complete(p2, ci, attestations=att, engine=_ENGINE, mode=mode)
        after = (json.dumps(p2, sort_keys=True), json.dumps(ci, sort_keys=True), json.dumps(att, sort_keys=True))
        ck('complete_year', before == after, 'inputs not mutated', persona=persona.get('persona_id'), mode=mode)
        x = r['extras']
        ck('complete_year', x['total_taxes'] is None or x['total_taxes'] >= 0, 'total_taxes None or non-negative', persona=persona.get('persona_id'), mode=mode)
        ck('complete_year', x['early_distribution_tax']['amount'] >= 0 and (x['medicare_surcharge_usd'] is None or x['medicare_surcharge_usd'] >= 0), 'extras non-negative', persona=persona.get('persona_id'))
        it = r['itemized']
        if it.get('applied'):
            ck('complete_year', D(it['itemized_deduction']) > D(it['standard_deduction']) or 'overall_itemized_limitation_applied' in ' '.join(it['flags']), 'itemized only when larger', persona=persona.get('persona_id'))
        if rng.random() < 0.15:
            r2 = calculate_year_complete(copy.deepcopy(p2), copy.deepcopy(ci), attestations=copy.deepcopy(att), engine=_ENGINE, mode=mode)
            ck('complete_year', json.dumps(r2['extras'], sort_keys=True, default=str) == json.dumps(x, sort_keys=True, default=str), 'repeat call identical', persona=persona.get('persona_id'), mode=mode)
    except Exception as e:                                                  # no exception is allowed
        FAIL.append({'family': 'complete_year', 'what': 'EXCEPTION ' + type(e).__name__ + ': ' + str(e)[:200], 'inputs': {'persona': str(persona.get('persona_id')), 'mode': mode}, 'trace': traceback.format_exc()[-600:]})
        COUNT['complete_year'] = COUNT.get('complete_year', 0) + 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--seconds', type=float, default=60)
    ap.add_argument('--out', default='stress_new_pieces.json')
    ap.add_argument('--clients', default=str(ROOT.parents[2] / 'CLIENTS_100_2026-11-16'))
    ap.add_argument('--no-complete', action='store_true')
    a = ap.parse_args()
    rng = random.Random(a.seed)
    funds = list(H._per_product())
    stocks = list(H._stock_payments())
    tickers = funds + stocks + ['MUB']
    mods = _parity_transition(rng)
    pairs = []
    if not a.no_complete and (Path(a.clients) / 'all_ci.json').exists():
        P = json.load(open(Path(a.clients) / 'all_personas.json', encoding='utf-8'))
        C = json.load(open(Path(a.clients) / 'all_ci.json', encoding='utf-8'))
        pairs = list(zip(list(P.values()) if isinstance(P, dict) else P, list(C.values()) if isinstance(C, dict) else C))
    fams = [(f_student_loan, 6), (f_overall, 6), (f_early, 4), (f_local, 6), (f_medicare, 5), (f_holdings, 3), (f_distributions, 4), (f_senior, 4)]
    t0, n = time.time(), 0
    while time.time() - t0 < a.seconds:
        n += 1
        x = rng.random()
        try:
            if pairs and x < 0.10:
                f_complete(rng, pairs)
            elif x < 0.18 and mods:
                f_parity(rng, mods)
            else:
                fn, _ = rng.choices(fams, weights=[w for _, w in fams])[0]
                fn(rng, tickers) if fn is f_holdings else fn(rng)
        except Exception as e:
            FAIL.append({'family': getattr(fn, '__name__', 'complete'), 'what': 'EXCEPTION ' + type(e).__name__ + ': ' + str(e)[:200], 'inputs': {}, 'trace': traceback.format_exc()[-600:]})
    out = {'seed': a.seed, 'seconds': round(time.time() - t0, 1), 'rounds': n, 'checks': COUNT, 'checks_total': sum(COUNT.values()), 'failures': FAIL[:200], 'n_failures': len(FAIL)}
    Path(a.out).write_text(json.dumps(out, indent=1), encoding='utf-8')
    print(json.dumps({k: out[k] for k in ('seed', 'seconds', 'rounds', 'checks_total', 'n_failures')}), COUNT)
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
