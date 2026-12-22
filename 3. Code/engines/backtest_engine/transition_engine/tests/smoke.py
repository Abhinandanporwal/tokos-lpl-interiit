import sys, os, time
HERE=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,os.path.join(HERE,'..','src')); sys.path.insert(0,HERE)
from gen import random_case
from transition.engine import prepare, transition_cost
prep=prepare()
for seed in [int(x) for x in sys.argv[1:]] or [1,2,3]:
    ci,pi,persona=random_case(seed)
    print('=== seed',seed,persona['persona_id'],persona['household']['filing_status'],persona['household']['state'],'| accounts:',[(a['account_id'],a['account_type'],a['scope'],round(a['value'])) for a in ci['accounts']])
    print('PI:',{k:round(v,3) for k,v in pi['weights'].items()})
    r=transition_cost(ci,pi,persona,prepared=prep)
    print('status',r['status'],r.get('infeasible_reason'),'| secs',r.get('seconds'))
    if r['status'] in('ok','check_failed'):
        print('cost',round(r['total_one_off_cost'],2),'pct',round(100*r['cost_pct_of_base'],3),'net',round(r['net_value_after_costs'],2),'by',{k:round(v,2) for k,v in r['by_category'].items()})
        print('checks',r['checks']); print('bands',{k:round(v,2) for k,v in r.get('bands',{}).items()},'flip',r.get('plan_flips_across_band'))
        print('flags',r['flags'][:5]); print('oob',r['out_of_base'])
