"""Batch run: N seeded random cases through the engine (process pool) -> results/cases.csv, results/SUMMARY.md

Per case: the KEEP branch (the default; priced with the moves), and, when the CI holds a contract the engine can surrender: surrender_all (no partial surrender, D100) and every
branch of annuity_branches (reported separately). Every 5th seed also runs the favours/base/against bands. Every solved run is checked: conservation, PI reached, no loss sale with rebuy,
tax funded by the portfolio, post-transition record valid, `distributions_taken_this_year` untouched (R8), transition events inside the tax engine's grammar.
Env: FAST=1 runs the LP-relaxed mode, GEN_NULLS=0 draws no null contract fields (the generator of before R9, for an A/B comparison).
"""
import collections, csv, os, sys, time, json, statistics
from concurrent.futures import ProcessPoolExecutor
HERE=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,os.path.join(HERE,'..','src')); sys.path.insert(0,HERE)

SOLVED_CHECKS=('conservation_ok','pi_reached','no_loss_sale_with_rebuy','tax_funded_by_the_portfolio','outside_cash_within_tax_paid')

def _dist_untouched(rec, ci):
    before={a['account_id']:(a['account_facts'].get('retirement') or {}).get('distributions_taken_this_year') for a in ci['accounts']}
    for a in rec['accounts']:
        ret=(a['account_facts'] or {}).get('retirement')
        if ret is not None and a['account_id'] in before and ret.get('distributions_taken_this_year')!=before[a['account_id']]: return False
    return True

def _events_ok(r):
    from test_events import GRAMMAR, REQUIRED
    ev=r['transition_events']
    if not all(set(e)<=GRAMMAR[e['event_type']] and REQUIRED[e['event_type']]<=set(e) and e['event_id'] in ev['audit'] for e in ev['events']): return False
    return len({e['event_id'] for e in ev['events']})==len(ev['events']) and len([e for e in ev['events'] if e['event_type']=='ira_distribution'])<=2

def _run_ok(r):
    if r['status']!='ok': return None
    return all(r['checks'].get(k,True) for k in SOLVED_CHECKS)

def one(seed):
    import gen
    from transition.engine import prepare, cost, surrenderable_annuities, annuity_branches
    from transition.model import Config
    global _PREP
    try: _PREP
    except NameError: _PREP=prepare()
    try:
        gen.NULLED.clear()
        ci,pi,persona=gen.random_case(seed)
        import random
        rg=random.Random(seed*13+5); n_pi=rg.choice([1,2,3,5,8,12,15,20])          # the optimiser passes a VARIABLE number of products (user 14 Nov)
        pi=gen.random_pi(rg,ci,n=n_pi)
        ids={a['account_id'] for a in ci['accounts']}
        nulls=sorted({f for aid,fl in gen.NULLED.items() if aid in ids for f in fl})
    except Exception as e: return {'seed':seed,'status':'gen_error','note':str(e)[:80]}
    moves=[]
    for a in ci['accounts']:
        for h in a['holdings']:
            if h['product_type']=='fixed_annuity' and (a['account_facts']['annuity'] or {}).get('annuitised') is False and a['scope']=='in_scope': moves.append({'type':'annuity_exchange','holding_id':h['holding_id'],'product':'GUARDIAN_FTA','guarantee_years':5})
        if a['account_type']=='plan_401k_traditional' and a['account_facts']['retirement'].get('separation_date'): moves.append({'type':'rollover','account_id':a['account_id']})
    cfg=Config(milp=not os.environ.get('FAST'))
    t=time.time(); prep=prepare(ci,persona,moves,cfg,tables=_PREP); r=cost(prep,pi,bands=False,record=True); dt=time.time()-t
    if r['status']=='infeasible' and r.get('move_errors'): return {'seed':seed,'status':'move_refused','note':'; '.join(r['move_errors'])[:90],'n_moves':len(moves),'seconds':round(dt,3),'nulls':'|'.join(nulls)}
    if r['status'] in ('infeasible','solver_timeout'): return {'seed':seed,'status':r['status'],'note':r['infeasible_reason'][:90],'seconds':round(dt,3),'nulls':'|'.join(nulls)}
    bc=r['by_category']
    row={'seed':seed,'status':r['status'],'persona':persona['persona_id'],'filing':persona['household']['filing_status'],'state':persona['household']['state'],
            'age':round(r['checks'].get('x',0)),'n_accounts':len(ci['accounts']),'base_value':round(r['net_value_after_costs']+r['total_one_off_cost']-r['outside_cash_used'],2),
            'pi_products':len(pi['weights']),'total_cost':round(r['total_one_off_cost'],2),'cost_pct':round(100*r['cost_pct_of_base'],4),
            'tax':round(sum(v for k,v in bc.items() if k.startswith('tax_')),2),'surrender':round(bc.get('surrender_charge',0),2),'trade_charge':round(bc.get('trade_charge',0),2),
            'spread':round(bc.get('spread',0),2),'account_fee':round(bc.get('account_fee',0),2),'exit_charge':round(bc.get('exit_charge',0),2),
            'embedded_gain_left':round(r['carried_forward']['embedded_gain_short_term']+r['carried_forward']['embedded_gain_long_term'],2),
            'out_of_base_value':round(sum(o['value'] for o in r['out_of_base']),2),'conservation_ok':r['checks']['conservation_ok'],'pi_reached':r['checks']['pi_reached'],
            'n_flags':len(r['flags']),'seconds':round(dt,3),'rmd':round(sum(m.get('amount',0) for m in r['moves']['applied'] if m['type']=='rmd'),2),'pretax_dist':round(r['plan']['pretax_distribution'],2),'loss_ok':r['checks']['no_loss_sale_with_rebuy'],'tax_funded':r['checks']['tax_funded_by_the_portfolio'],'n_moves':len(moves),'moves_cost':round(r['moves_cost'],2),'grand_total_cost':round(r['grand_total_cost'],2),
            'record_valid':(not gen.validate(r['post_transition_record'],persona)) if r.get('post_transition_record') else None,
            'dist_untouched':_dist_untouched(r['post_transition_record'],ci) if r.get('post_transition_record') else None,'events_ok':_events_ok(r),'n_events':len(r['transition_events']['events']),
            'nulls':'|'.join(nulls),'needs_input':any(f.startswith('needs_input') for f in r['flags']),'assumed_exit':any('surrender-charge contract' in f for f in r['flags']),'unpriced_flag':any(f.startswith('unpriced:') for f in r['flags'])}
    # ------------------------------------------------ annuity branches (reported separately)
    # the exchange moves above block their contracts (one contract, one action: R7), so the surrender runs use a second prepare WITHOUT the exchange moves (rollovers stay)
    moves_s=[m for m in moves if m['type']!='annuity_exchange']
    prep_s=prepare(ci,persona,moves_s,cfg,tables=_PREP) if len(moves_s)!=len(moves) or any(h['product_type'] in ('fixed_annuity','variable_annuity') for a in ci['accounts'] for h in a['holdings']) else prep
    sur=surrenderable_annuities(prep_s)
    row['n_surrenderable']=len(sur)
    prep=prep_s
    if sur:
        keep_s=cost(prep,pi,bands=False,annuity='keep')
        t=time.time(); sa=cost(prep,pi,bands=False,annuity='surrender_all',record=True); row['surr_seconds']=round(time.time()-t,3)
        row['surr_status']=sa['status']
        if sa['status']=='ok' and keep_s['status']=='ok':
            row['surr_extra_cost']=round(sa['grand_total_cost']-keep_s['grand_total_cost'],2); row['surr_checks_ok']=_run_ok(sa); row['surr_record_valid']=not gen.validate(sa['post_transition_record'],persona)
            row['surr_dist_untouched']=_dist_untouched(sa['post_transition_record'],ci); row['surr_events_ok']=_events_ok(sa); row['surr_charge']=round(sa['by_category'].get('surrender_charge',0),2)
        br=annuity_branches(prep,pi,bands=False)
        row['n_branches']=len(br); row['branches_ok']=sum(1 for b in br if b['status']=='ok'); row['branches_checks_ok']=all(_run_ok(b) for b in br if b['status']=='ok')
    if seed%5==0:                                   # the bands, on a sample (each band re-solves two more states)
        t=time.time(); rb=cost(prep,pi,bands=True); row['band_seconds']=round(time.time()-t,3)
        if rb['status']=='ok':
            row['band_width']=round(rb['band_grand_range']['width'],2) if rb.get('band_grand_range') else None; row['band_drivers']=len(rb['band_drivers']); row['band_flips']=rb['plan_flips_across_band']
            row['band_errors']=sum(1 for v in rb['band_grand_cost'].values() if 'error' in v)
        if sur:
            rs=cost(prep,pi,bands=True,annuity='surrender_all')
            if rs['status']=='ok': row['band_width_surr']=round(rs['band_grand_range']['width'],2) if rs.get('band_grand_range') else None
    return row

def _all(rows,key):
    v=[r[key] for r in rows if r.get(key) is not None]
    return all(v) if v else None

if __name__=='__main__':
    n=int(sys.argv[1]) if len(sys.argv)>1 else 200
    t=time.time()
    with ProcessPoolExecutor(max_workers=int(sys.argv[2]) if len(sys.argv)>2 else 16) as ex: rows=list(ex.map(one,range(1000,1000+n),chunksize=4))
    wall=time.time()-t
    keys=[]; [keys.append(k) for r in rows for k in r if k not in keys]
    tag='_fast' if os.environ.get('FAST') else ''
    with open('results/cases%s.csv'%tag,'w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=keys); w.writeheader(); w.writerows(rows)
    ok=[r for r in rows if r['status']=='ok']; inf=[r for r in rows if r['status']=='infeasible']; ref=[r for r in rows if r['status']=='move_refused']; bad=[r for r in rows if r['status'] not in('ok','infeasible','move_refused')]
    secs=[r['seconds'] for r in rows if 'seconds' in r]
    reasons=collections.Counter(r['note'][:60] for r in inf+ref)
    sur=[r for r in ok if r.get('n_surrenderable')]
    nullc=collections.Counter(f for r in rows for f in (r.get('nulls') or '').split('|') if f)
    med=lambda xs: statistics.median(xs or [0])
    S=["# Batch of %d seeded random cases (%s)%s\n"%(n,time.strftime('%Y-%m-%d %H:%M'),' - FAST mode' if tag else ''),
       "- ok: %d | infeasible: %d | move refused: %d | other (check_failed/gen_error/solver_timeout): %d"%(len(ok),len(inf),len(ref),len(bad)),
       "- cases with moves: %d | post-transition record valid in all ok cases: %s | `distributions_taken_this_year` untouched in all: %s | transition events inside the tax engine's grammar in all: %s"%(sum(1 for r in ok if r.get('n_moves')),all(r.get('record_valid') for r in ok),_all(ok,'dist_untouched'),_all(ok,'events_ok')),
       "- moves cost share of grand total (cases with moves): %.3f"%(sum(r['moves_cost'] for r in ok if r.get('n_moves'))/max(sum(r['grand_total_cost'] for r in ok if r.get('n_moves')),1e-9)),
       "- conservation_ok all: %s | pi_reached all: %s | no loss sale with rebuy all: %s | tax funded by the portfolio all: %s"%(all(r['conservation_ok'] for r in ok), all(r['pi_reached'] for r in ok), all(r['loss_ok'] for r in ok), all(r['tax_funded'] for r in ok)),
       "- cases with an RMD taken: %d | cases where tax was paid by a pre-tax distribution: %d | PI product counts: %s"%(sum(1 for r in ok if r['rmd']>0), sum(1 for r in ok if r['pretax_dist']>0), sorted(collections.Counter(r['pi_products'] for r in ok).items())),
       "- wall time %.1fs with the process pool; per-call seconds (prepare + keep-branch cost, bands off) median %.3f, p90 %.3f, max %.3f (wall time of one call INSIDE the 16-worker pool: it includes core contention; the quiet single-process figures come from tests/profile_speed.py and are in docs/08 section 7)"%(wall,statistics.median(secs),sorted(secs)[int(.9*len(secs))],max(secs)),
       "- cost %% of base: median %.3f, p90 %.3f, max %.3f"%(statistics.median(r['cost_pct'] for r in ok),sorted(r['cost_pct'] for r in ok)[int(.9*len(ok))],max(r['cost_pct'] for r in ok)),
       "- cost share by component, KEEP branch (sum over ok cases): "+json.dumps({k:round(sum(r[k] for r in ok)/max(sum(r['total_cost'] for r in ok),1e-9),3) for k in('tax','surrender','trade_charge','spread','account_fee','exit_charge')}),
       "\n## unknown (null) contract fields drawn by the generator (R9), over all %d cases\n"%n,
       "- fields: %s | cases where the engine said `needs_input` (annuitised unknown): %d | cases with an assumed exit schedule (R2): %d | cases with an `unpriced:` flag (bonus recapture / rider, R5): %d"%(dict(nullc),sum(1 for r in ok if r.get('needs_input')),sum(1 for r in ok if r.get('assumed_exit')),sum(1 for r in ok if r.get('unpriced_flag'))),
       "\n## annuity branches (reported separately; %d ok cases hold a contract the engine can surrender)\n"%len(sur),
       "- surrender_all: %s ok of %d | extra grand cost over keep (median / max): %.0f / %.0f | checks all true: %s | record valid all: %s | distributions untouched all: %s | events in grammar all: %s"%(
           sum(1 for r in sur if r.get('surr_status')=='ok'),len(sur),med([r['surr_extra_cost'] for r in sur if 'surr_extra_cost' in r]),max([r['surr_extra_cost'] for r in sur if 'surr_extra_cost' in r] or [0]),
           _all(sur,'surr_checks_ok'),_all(sur,'surr_record_valid'),_all(sur,'surr_dist_untouched'),_all(sur,'surr_events_ok')),
       "- annuity_branches: %d branches priced, %d ok | checks all true: %s | surrender-branch seconds median %.3f max %.3f"%(sum(r.get('n_branches',0) for r in sur),sum(r.get('branches_ok',0) for r in sur),_all(sur,'branches_checks_ok'),med([r['surr_seconds'] for r in sur if 'surr_seconds' in r]),max([r['surr_seconds'] for r in sur if 'surr_seconds' in r] or [0])),
       "- non-ok surrender runs (surrender status): %s"%(dict(collections.Counter(r.get('surr_status') for r in sur if r.get('surr_status')!='ok')) or 'none'),
       "\n## bands (every 5th seed, %d runs)\n"%sum(1 for r in ok if 'band_seconds' in r),
       "- keep branch: grand-cost band width median %.2f max %.2f | plan flips in %d | scenario re-solve errors in %d | seconds median %.3f max %.3f"%(med([r['band_width'] for r in ok if r.get('band_width') is not None]),max([r['band_width'] for r in ok if r.get('band_width') is not None] or [0]),sum(1 for r in ok if r.get('band_flips')),sum(1 for r in ok if r.get('band_errors')),med([r['band_seconds'] for r in ok if 'band_seconds' in r]),max([r['band_seconds'] for r in ok if 'band_seconds' in r] or [0])),
       "- surrender_all band width median %.2f max %.2f"%(med([r['band_width_surr'] for r in ok if r.get('band_width_surr') is not None]),max([r['band_width_surr'] for r in ok if r.get('band_width_surr') is not None] or [0])),
       "\n## infeasible reasons\n"]+["- %d x %s"%(c,k) for k,c in reasons.most_common(8)]+["\n## non-ok rows\n"]+["- %s"%r for r in bad[:10]]
    open('results/SUMMARY%s.md'%tag,'w',encoding='utf-8').write("\n".join(S)); print("\n".join(S))
