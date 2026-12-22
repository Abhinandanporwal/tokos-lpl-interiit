from __future__ import annotations
import argparse, json
from pathlib import Path
import numpy as np
import pandas as pd

HERE=Path(__file__).resolve().parent
RELEASE=HERE.parents[2]/'LOOP_2026-11-24'/'shared_inputs'/'release_2026-11-13'   # the released data copy (laptop run)
ASSET=RELEASE/'asset_data'/'ASSET_DATA_V2'
COSTS=RELEASE/'costs'/'COSTS_V2'/'COST_TABLE_BY_PRODUCT.csv'
# Fixed, narrow model menu. Benchmark IDs are explicit comparison buckets, not a claim of employer-plan availability.
MENU_SPEC={
    'VTI':('02_ETFs_and_mutual_funds','US_TOTAL_EQUITY','fund',True),
    'VXUS':('02_ETFs_and_mutual_funds','NON_US_EQUITY','fund',True),
    'BND':('03_Bonds_and_nominal_Treasuries','US_INVESTMENT_GRADE_BONDS','fund',True),
    'BIL':('05_Cash_and_T-bills','SHORT_TREASURY_CASH_PROXY','cash',False),
}

def read_weekly(ticker, folder):
    path=ASSET/folder/'prices.csv'
    frame=pd.read_csv(path,low_memory=False)
    frame=frame[(frame.product_id==ticker)&(frame.data_status.fillna('')!='rejected')].copy()
    if frame.empty: raise ValueError(f'{ticker}: no released price rows')
    frame['date']=pd.to_datetime(frame.date,errors='coerce')
    frame['close']=pd.to_numeric(frame.close,errors='coerce')
    frame=frame.dropna(subset=['date','close'])
    # Keep the released primary close field, preferring the published close where duplicated.
    preferred=frame[frame.price_field.eq('close_as_published')]
    if not preferred.empty: frame=preferred
    frame=frame.sort_values(['date','source_row']).drop_duplicates('date',keep='last')
    daily=frame.set_index('date').close.sort_index()
    weekly=daily.resample('W-FRI').last().dropna()
    returns=weekly.pct_change().dropna()
    return returns

def main():
    ap=argparse.ArgumentParser(description='Build the explicitly assumed A10 plan menu from released prices and cost screen only.')
    ap.add_argument('--out',default=str(HERE/'assumed_menu.json'))
    a=ap.parse_args()
    cost=pd.read_csv(COSTS,low_memory=False).set_index('product_id')
    ret={t:read_weekly(t,spec[0]) for t,spec in MENU_SPEC.items()}
    common=ret[next(iter(ret))].index
    for values in ret.values(): common=common.intersection(values.index)
    common=common.sort_values()
    if len(common)<104: raise ValueError(f'common weekly history too short: {len(common)}')
    registry={}; result={'_meta':{'source':'released 2026-11-13 data copy','benchmark_registry':registry,'frequency':'weekly W-FRI simple returns','date_alignment':'common week-ending dates across every menu entry','expense_ratio_use':'screen only; never double counted'}}
    for ticker,(folder,bid,kind,diversified) in MENU_SPEC.items():
        if ticker not in cost.index: raise ValueError(f'{ticker}: no released cost row')
        fee=float(cost.loc[ticker,'expense_ratio_percent_INFO_ONLY_do_not_charge'])
        if not np.isfinite(fee): raise ValueError(f'{ticker}: expense ratio missing from released cost screen')
        aligned=ret[ticker].reindex(common)
        if aligned.isna().any(): raise ValueError(f'{ticker}: missing value on common weekly index')
        arr=aligned.to_numpy(dtype=float)
        annual=float(np.prod(1.0+arr)**(52.0/len(arr))-1.0)
        result[ticker]={'kind':kind,'weekly_dates':[d.strftime('%Y-%m-%d') for d in common],
          'weekly_returns':[float(x) for x in arr],'annual_return':annual,
          'expense_ratio':fee/100.0,'diversified':diversified,
          'provenance':{'source':'released asset price series + released cost table','benchmark_id':bid,
                        'proxy_method':f'{ticker} weekly closes, last close in each W-FRI week; common aligned weeks'},
          'assumed':True,'assumed_flag':'ASSUMED: menu availability in an employer plan is not observed'}
        registry[bid]={'members':[ticker],'broad_role':kind}
    target=Path(a.out); target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print('tickers:',', '.join(MENU_SPEC))
    print('weekly date range:',common[0].date(),'to',common[-1].date(),f'({len(common)} weekly returns)')
    print('first rows:')
    for ticker in MENU_SPEC:
        vals=result[ticker]['weekly_returns']
        print(ticker,[(result[ticker]['weekly_dates'][i],round(vals[i],6)) for i in range(min(3,len(vals)))])
    print('wrote:',target)

if __name__=='__main__': main()

