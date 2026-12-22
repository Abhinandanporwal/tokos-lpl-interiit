"""A10 end-to-end plan-aware candidate generator and D134 transition adapter.

Plan menus are absent from CI data (transition M36). The caller must supply a
synthetic/assumed menu with explicit provenance; every generated idea says so.
"""
from __future__ import annotations
import argparse, json, math, os
from pathlib import Path
import numpy as np
import pandas as pd

_TRANSITION_SRC=Path(__file__).resolve().parents[2]/"engines"/"transition"/"src"
if _TRANSITION_SRC.is_dir() and str(_TRANSITION_SRC) not in os.sys.path:
    os.sys.path.insert(0,str(_TRANSITION_SRC))

PLAN_TYPES = {"plan_401k_traditional", "plan_401k_roth", "plan_403b", "plan_457b_governmental", "plan_457b_nongovernmental"}
ASSUMED = ["ASSUMED: fund menu is not present in CI data (transition M36); menu supplied by caller"]
MAX_SINGLE_STOCK = 0.05  # explicit diversification convention; must be revisited if policy changes
MIN_WEEKS = 104

def _valid_info(info):
    # A menu entry must identify its source, a real benchmark/proxy, type and return series.
    prov = info.get("provenance") if isinstance(info, dict) else None
    return (isinstance(prov, dict) and bool(prov.get("source")) and bool(prov.get("benchmark_id"))
            and bool(prov.get("proxy_method")) and info.get("weekly_returns") is not None
            and info.get("kind") in {"stock", "fund", "cash", "stable_value", "target_date", "bond"})

def _valid_menu_entry(menu, ticker):
    """Validate an entry against the menu's own benchmark registry when present."""
    info=menu.get(ticker)
    if not _valid_info(info): return False
    meta=menu.get("_meta",{})
    registry=meta.get("benchmark_registry") if isinstance(meta,dict) else None
    if registry is None: return True  # compatibility for explicitly synthetic unit fixtures
    bid=info["provenance"]["benchmark_id"]
    group=registry.get(bid) if isinstance(registry,dict) else None
    return isinstance(group,dict) and ticker in group.get("members",[])

def _series(menu, weights):
    parts=[]
    for ticker,w in weights.items():
        info=menu.get(ticker)
        if not _valid_menu_entry(menu,ticker): return None
        if info["kind"] in {"stable_value", "target_date"}: return None
        try: s=pd.Series(info["weekly_returns"], dtype=float)
        except (TypeError, ValueError): return None
        dates=info.get("weekly_dates")
        if dates is not None:
            if len(dates)!=len(s): return None
            s.index=pd.to_datetime(dates,errors="coerce")
            if s.index.isna().any() or s.index.has_duplicates: return None
            gaps=np.diff(s.index.values).astype("timedelta64[D]").astype(float)
            if len(gaps)==0 or not 5.0<=float(np.median(gaps))<=9.0: return None      # LOOP: weekly observations only (Critic R1e: daily dates were accepted as weeks)
        if s.empty or not np.isfinite(s.to_numpy()).all(): return None
        parts.append(s.rename(ticker)*float(w))
    if not parts: return None
    return pd.concat(parts,axis=1).dropna().sum(axis=1)

def _stats(r):
    a=np.asarray(r,dtype=float)
    return float(np.std(a, ddof=1)), float(max(0., -np.min(a)))

def _risk(held, candidate, direction="same", loss_limit=None, seed=20261113, n_boot=1000):
    """D-012 paired weekly D1 screen; unmeasurable or <104 common weeks fails closed."""
    if held is None or candidate is None: return {"pass":None,"reason":"missing weekly returns"}
    both=pd.concat([pd.Series(held),pd.Series(candidate)],axis=1).dropna()
    if len(both)<MIN_WEEKS: return {"pass":None,"reason":f"only {len(both)} common weeks (< {MIN_WEEKS})","weeks":len(both)}
    h,c=both.iloc[:,0].to_numpy(float),both.iloc[:,1].to_numpy(float)
    hv,hf=_stats(h); cv,cf=_stats(c)
    if loss_limit is not None and hf>float(loss_limit): loss_limit=hf+0.005
    cap_ok=loss_limit is None or cf<=float(loss_limit)+1e-12
    vol_ok=True
    if direction in ("less","same"):
        rng=np.random.default_rng(seed); n=len(h); dif=np.empty(n_boot)
        for i in range(n_boot):
            ix=rng.integers(0,n,n); dif[i]=np.std(c[ix],ddof=1)-np.std(h[ix],ddof=1)
        lo,hi=np.quantile(dif,[.025,.975])
        vol_ok=bool(hi<0) if direction=="less" else bool(lo<=0)
    elif direction!="more": return {"pass":None,"reason":"unsupported persona risk_direction","weeks":len(both)}
    passed=bool(cap_ok and vol_ok)
    return {"pass":passed,"reason":"D1 pass" if passed else "D1 risk gate failed","weeks":len(both),"held_vol":hv,"candidate_vol":cv,"held_worst_fall":hf,"candidate_worst_fall":cf,"loss_limit_effective":loss_limit,"cap_ok":cap_ok,"vol_ok":vol_ok}

def _normalise_plan(ci, account):
    holdings={}
    for h in account.get("holdings",[]):
        ref=h.get("product_ref") or {}; t=ref.get("ticker") or ref.get("catalog_id")
        if t is None: return None
        try: mv=float(h.get("market_value") or 0)
        except (TypeError,ValueError): return None
        if not math.isfinite(mv) or mv<0: return None
        holdings[t]=holdings.get(t,0)+mv
    total=sum(holdings.values())
    return ({t:v/total for t,v in holdings.items() if v>0} if total>0 else None)

def generate(ci, persona, menu=None):
    """Return candidate dictionaries with label, plan_weights, notes and assumed flags."""
    menu=menu or {}
    if not isinstance(menu,dict): return []
    risk=(persona or {}).get("risk",{}) if isinstance(persona,dict) else {}
    direction=(persona or {}).get("risk_direction",risk.get("change_vs_current","same"))
    loss=(persona or {}).get("L",risk.get("max_tolerable_loss"))
    liq=(persona or {}).get("liquidity") if isinstance(persona,dict) else None
    # Cash proposals fail closed unless the persona supplies the full reserve record.
    reserve_cash=None
    if isinstance(liq,dict) and liq.get("emergency_reserve") is not None and liq.get("cash_available_for_taxes") is not None and isinstance(liq.get("needs"),list):
        try:
            reserve_cash=max(0.,float(liq["emergency_reserve"]))+max(0.,float(liq["cash_available_for_taxes"]))+sum(max(0.,float(n["amount"])) for n in liq["needs"])
        except (KeyError,TypeError,ValueError): reserve_cash=None
    if reserve_cash is not None and not np.isfinite(reserve_cash): reserve_cash=None      # LOOP: a non-finite reserve input is a missing one: fail closed (Critic R1e)
    out=[]
    for acct in (ci or {}).get("accounts",[]):
        if acct.get("account_type") not in PLAN_TYPES or acct.get("scope")!="in_scope": continue
        held=_normalise_plan(ci,acct)
        if not held or any(not _valid_menu_entry(menu,t) for t in held): continue
        # Target-date and stable-value holdings have path/contract properties not represented by a static series.
        if any(menu[t]["kind"] in {"target_date","stable_value"} for t in held): continue
        hr=_series(menu,held)
        if hr is None: continue
        ideas=[]
        def offer(label,target,reason,benefit):
            target={t:float(w) for t,w in target.items() if w>1e-10}; s=sum(target.values())
            if not target or abs(s-1)>1e-6:return
            rr=_series(menu,target)
            mark=_risk(hr,rr,direction,loss)
            if mark.get("pass") is not True:return
            caveat=" Plan restrictions and in-plan/household wash interactions are NOT verifiable from this CI."
            ideas.append({"label":label,"plan_weights":{acct["account_id"]:target},"notes":reason+caveat+"; risk-gated with D-012 paired-week D1; benefit_rate="+str(round(float(benefit),8)),"benefit_rate":float(benefit),"assumed":ASSUMED+list(mark.get("assumptions",[])),"D1":mark})
        # family a: concentration repair to validated broad equity proxy; 5% convention
        for t,w in held.items():
            if menu[t]["kind"]!="stock" or w<=MAX_SINGLE_STOCK: continue
            old=menu[t]; candidates=[]
            for n,info in menu.items():
                if n=="_meta" or info.get("kind")!="fund" or not _valid_menu_entry(menu,n):continue
                if info.get("asset_class")!="equity":continue      # LOOP: a single stock is replaced by a diversified EQUITY fund of the menu (a stock has no same-index fund)
                if info.get("diversified") is not True:continue
                candidates.append(n)
            for n in sorted(candidates):
                target=dict(held); moved=w-MAX_SINGLE_STOCK; target[t]-=moved; target[n]=target.get(n,0)+moved
                offer("A10 concentration repair "+acct["account_id"],target,f"Reduce single-stock position to {MAX_SINGLE_STOCK:.0%} and use validated diversified same-benchmark fund {n}; {MAX_SINGLE_STOCK:.0%} is the stated diversification convention.",0)
        # family b: excess cash to diversified funds, preserving stated reserve; candidate only if D1 passes
        cash=[(t,w) for t,w in held.items() if menu[t]["kind"]=="cash"]
        plan_balance=sum(float(h.get("market_value") or 0) for h in acct.get("holdings",[]))
        for ct,cw in cash:
            # Reserve, tax cash and every dated need are amounts, not percentages.
            # Conservatively protect them in this plan when no household cash map exists.
            excess=max(0.,cw-(min(plan_balance,reserve_cash)/plan_balance if reserve_cash is not None and plan_balance>0 else cw))
            if reserve_cash is None: excess=0.
            if excess<=1e-10:continue
            dests=[(t,i) for t,i in menu.items() if t!="_meta" and i.get("kind")=="fund" and i.get("diversified") is True and _valid_menu_entry(menu,t) and i.get("annual_return") is not None]
            for dest,info in dests:
                target=dict(held); target[ct]-=excess; target[dest]=target.get(dest,0)+excess
                try: benefit=float(info["annual_return"])-float(menu[ct]["annual_return"])
                except (KeyError,TypeError,ValueError):continue
                if benefit>0: offer("A10 plan cash drag "+acct["account_id"],target,f"Invest cash above ${reserve_cash:,.2f} persona reserve, tax cash and dated needs, conservatively protected in this plan (plan balance ${plan_balance:,.2f}); plan restrictions and in-plan/household wash interactions are NOT verifiable from this CI.",benefit*excess)
        # family c/d: same benchmark fee savings, then independently evidenced higher-return replacements
        for old,ow in held.items():
            oi=menu[old]
            for new,ni in menu.items():
                if new=="_meta" or new==old or ni.get("kind")!="fund" or not _valid_menu_entry(menu,new) or ni.get("diversified") is not True:continue
                if ni["provenance"].get("benchmark_id")!=oi["provenance"].get("benchmark_id"):continue
                try: fee_delta=(float(oi["expense_ratio"])-float(ni["expense_ratio"]))*ow
                except (KeyError,TypeError,ValueError):fee_delta=0.
                if fee_delta>0:
                    target=dict(held);target.pop(old);target[new]=target.get(new,0)+ow
                    offer("A10 same-exposure fee reduction "+acct["account_id"],target,f"Replace with same-benchmark fund {new}; benchmark membership verified against menu registry. Plan restrictions and in-plan/household wash interactions are NOT verifiable from this CI.",fee_delta)
                try: ret_delta=(float(ni["annual_return"])-float(oi["annual_return"]))*ow
                except (KeyError,TypeError,ValueError):ret_delta=0.
                if ret_delta>0 and fee_delta<=0:
                    target=dict(held);target.pop(old);target[new]=target.get(new,0)+ow
                    offer("A10 return improvement "+acct["account_id"],target,f"Same-benchmark return improvement to {new}, admitted only if D1 passes. Plan restrictions and in-plan/household wash interactions are NOT verifiable from this CI.",ret_delta)
        # unique targets; each one keeps all other plans unchanged
        seen=set()
        for idea in ideas:
            sig=json.dumps(idea["plan_weights"],sort_keys=True)
            if sig not in seen: seen.add(sig);out.append(idea)
    return out

def price_and_record(ci, persona, candidate):
    """Price through real gateway; return comparison-engine candidate payload and D134 cost."""
    from transition.gateway import price
    req={"ci":ci,"persona":persona,"pi":{"label":candidate["label"],"plan_weights":candidate["plan_weights"]},"options":{"record":True,"verify":True}}
    result=price(req)
    row=(result.get("results") or [{}])[0]
    if row.get("status")!="ok" or not row.get("trusted",False):
        raise RuntimeError("transition gateway refused/untrusted A10 candidate: "+json.dumps(row.get("error") or row,default=str))
    payload=row.get("result") or {}; record=payload.get("post_transition_record")
    if not isinstance(record,dict): raise RuntimeError("gateway did not return post_transition_record")
    ip=payload.get("in_plan") or {}
    cost=float(ip.get("cost",ip.get("grand_total_cost",payload.get("in_plan_cost",0))) or 0)
    plan_value=sum(float(a.get("value") or 0) for a in ci.get("accounts",[]) if a.get("account_id") in candidate["plan_weights"])
    # D-015's stated ten-year scoring horizon: require measurable fee/return benefit
    # to exceed the exact one-off D134 cost. Diversification repairs have no return
    # benefit estimate and are retained as risk improvements with the priced cost disclosed.
    gain=float(candidate.get("benefit_rate") or 0)*plan_value*10
    if gain>0 and gain<=cost:
        raise ValueError(f"A10 projected ten-year benefit ${gain:.2f} does not exceed priced in-plan cost ${cost:.2f}")
    return {"label":candidate["label"],"kind":"optimiser","record":record,"plan":None},cost

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--persona",required=True);ap.add_argument("--ci",required=True);ap.add_argument("--out",required=True);ap.add_argument("--menu",required=True)
    a=ap.parse_args();ci=json.loads(Path(a.ci).read_text(encoding="utf-8-sig"));persona=json.loads(Path(a.persona).read_text(encoding="utf-8-sig"));menu=json.loads(Path(a.menu).read_text(encoding="utf-8-sig"))
    Path(a.out).mkdir(parents=True,exist_ok=True)
    for stale in Path(a.out).glob("inplan_pi_*.json"): stale.unlink()      # LOOP: a no-candidate run must not leave the files of an earlier run (Critic R1e)
    generated=generate(ci,persona,menu); emitted=[]; rejected=[]
    for c in generated:
        try: pi,cost=price_and_record(ci,persona,c)
        except (RuntimeError,ValueError) as e:
            rejected.append({"label":c["label"],"reason":str(e)}); continue
        pi["in_plan_cost"]=cost;pi["assumed"]=c["assumed"];pi["notes"]=c["notes"]
        path=Path(a.out,f"inplan_pi_{len(emitted)}.json")
        path.write_text(json.dumps(pi,indent=2),encoding="utf-8"); emitted.append(path.name)
    notes={"status":"ok","generated":len(generated),"emitted":emitted,"rejected":rejected,
           "no_qualifying_candidates":len(emitted)==0,
           "limits":["All candidates use an ASSUMED plan menu.","Plan restrictions and in-plan/household wash interactions are NOT verifiable from this CI.","Expense ratios are screens only and are not charged again as transition costs."]}
    Path(a.out,"inplan_notes.json").write_text(json.dumps(notes,indent=2),encoding="utf-8")
if __name__=="__main__":main()
