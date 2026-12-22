"""A10 (LOOP, 25 Nov 2026): the assumed plan menu PER CLIENT = the four assumed broad funds + every fund the client's plan accounts already hold (a plan offers what it holds).
Price series and cost screen from the released data copy only. Held funds get their OWN benchmark id (no same-index claim), kind from the product type, `diversified` only for broad classes.
    python pipeline/inplan/inplan_all.py --clients-json LIST.json --out DIR          ([{id, persona_path, ci_path}])"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_assumed_menu as B  # noqa: E402

FOLDER = {"etfs_and_mutual_funds": "02_ETFs_and_mutual_funds", "bonds_nominal_treasuries": "03_Bonds_and_nominal_Treasuries", "cash_and_t_bills": "05_Cash_and_T-bills",
          "equities_and_indices": "01_Equities_and_indices", "tips": "04_TIPS", "gold_and_commodities": "06_Gold_and_commodities"}
BROAD = {"us_large_cap", "us_total_mid_small", "international_equity", "bonds_nominal", "us_short_bond", "intl_bonds"}
_cost = None


def _kind(h):
    pt = (h.get("product_type") or "").lower()
    if pt == "stock" or h.get("exposure_class") == "individual_stock":
        return "stock", False
    if "money_market" in pt or h.get("exposure_class") == "cash_and_t_bills":
        return "cash", False
    if h.get("exposure_class") in ("balanced_target_date", "target_date"):
        return "target_date", False
    return "fund", h.get("exposure_class") in BROAD


def client_menu(ci, base):
    global _cost
    if _cost is None:
        _cost = pd.read_csv(B.COSTS, low_memory=False).set_index("product_id")
    menu = json.loads(json.dumps(base))
    for t, ac in (("VTI", "equity"), ("VXUS", "equity"), ("BND", "bond"), ("BIL", "cash")):      # the four assumed funds
        if t in menu:
            menu[t]["asset_class"] = ac
    reg = menu["_meta"]["benchmark_registry"]
    dates = pd.to_datetime(menu["VTI"]["weekly_dates"])
    for a in ci.get("accounts", []):
        if not str(a.get("account_type", "")).startswith("plan_"):
            continue
        for h in a.get("holdings", []):
            ref = h.get("product_ref") or {}
            t = ref.get("ticker") or ref.get("catalog_id")
            if not t or t in menu:
                continue
            folder = FOLDER.get(h.get("data_domain"))
            if not folder:
                continue
            try:
                ret = B.read_weekly(t, folder)
            except Exception:  # noqa: BLE001
                continue
            r = ret.reindex(dates)
            if r.isna().mean() > 0.02:                      # no weekly history on the common weeks: not usable (fail closed)
                continue
            r = r.fillna(0.0)
            kind, div = _kind(h)
            bid = "HELD_" + t
            reg[bid] = {"members": [t], "broad_role": kind}
            fee = float(_cost.loc[t, "expense_ratio_percent_INFO_ONLY_do_not_charge"]) / 100.0 if t in _cost.index else None
            menu[t] = {"kind": kind, "weekly_dates": menu["VTI"]["weekly_dates"], "weekly_returns": [float(x) for x in r.to_numpy()],
                       "annual_return": float(np.prod(1.0 + r.to_numpy()) ** (52.0 / len(r)) - 1.0), "expense_ratio": fee, "diversified": bool(div), "asset_class": ("equity" if h.get("exposure_class") in ("us_large_cap", "us_total_mid_small", "international_equity", "us_growth_nasdaq", "individual_stock") else "bond" if "bond" in str(h.get("exposure_class")) else kind),
                       "provenance": {"source": "released asset price series (a fund the client's plan already holds)", "benchmark_id": bid, "proxy_method": f"{t} weekly closes, W-FRI"},
                       "assumed": True, "assumed_flag": "ASSUMED: the plan menu is not observed; this fund is in the plan because the CI holds it"}
    return menu
