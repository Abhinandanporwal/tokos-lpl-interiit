"""Phase 2: measure the D9 deposit fix against two v4.3 baselines.
  v4.3 off: deposit_rate / cd_maturity off: every deposit is CASH_SWEEP and earns the cash proxy (T-bill) return mu_cash
  v4.3 shipped: deposit_rate / cd_maturity on (the default): M3 charges kept deposit dollars the gap (mu_cash - rate) x f,
                  f = share of the year before a CD matures (1 for savings), so a kept deposit earns rate*f + mu_cash*(1-f);
                  bought cash and the scenarios still use mu_cash, volatility as the proxy's

python tools/d9_effect.py [household...]   -> one row per deposit and a per-household summary (Markdown)
Runs optengine twice per household with the reference's settings: D9 off (= v4.3) and D9 on.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT.parents[1]          #: the folder holding the *_FINAL data packages
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from compare_steps import REF, inputs_of  # noqa: E402
from optengine import Engine  # noqa: E402
from optengine.config import from_v43, put  # noqa: E402
from phase0_report import md  # noqa: E402


def run(h: str):
    cfg, _ = from_v43(json.loads((REF / "main" / h / "reference.json").read_text(encoding="utf-8"))["config"])
    eng = Engine(DATA_ROOT, full_config=cfg)
    off = eng.prepare(*inputs_of(h))
    put(eng.config, "intake.deposits.own_instrument", True)
    on = eng.prepare(*inputs_of(h))
    mi0, mi1 = off.market.mi, on.market.mi
    proxy_mu = float(mi0.mu["CASH_SWEEP"]) if "CASH_SWEEP" in mi0.mu else float("nan")
    proxy_after = float(mi0.mu_after.loc["CASH_SWEEP", "taxable"]) if "CASH_SWEEP" in mi0.mu_after.index else float("nan")
    rows = []
    for d in on.profile.intake.flags.get("deposits_d9", []):
        lot = on.book.lots.set_index("lot_id").loc[d["lot_id"]]
        rows.append({"household": h, "deposit": d["instrument"], "kind": d["kind"], "value": round(float(lot.value)),
                     "own_rate": d["rate"], "tau_m": round(d["tau_m"], 3), "term_m": d["term_months"], "fdic": d["fdic_rate"],
                     "r12_D9": round(d["r12"], 5), "v43_off": round(proxy_mu, 5),
                     "v43_shipped": round(d["rate"] * (d["tau_m"] if d["kind"] == "cd" else 1.0)
                                          + proxy_mu * (1 - (d["tau_m"] if d["kind"] == "cd" else 1.0)), 5),
                     "after_tax_D9": round(float(mi1.mu_after.loc[d["instrument"], lot.account_bucket if lot.account_bucket in mi1.mu_after.columns else "taxable"]), 5),
                     "after_tax_v43_off": round(proxy_after, 5), "notes": d["notes"]})
        rows[-1]["D9_minus_shipped_pts"] = round((rows[-1]["r12_D9"] - rows[-1]["v43_shipped"]) * 100, 3)
    t0, t1 = off.models.tax, on.models.tax
    summ = {"household": h, "deposit_value": sum(r["value"] for r in rows),
            "base_tax_v43": round(float(t0.base_tax["total_tax"]), 2), "base_tax_D9": round(float(t1.base_tax["total_tax"]), 2),
            "ordinary_rate_v43": round(t0.marginal_rates()["ordinary"], 4), "ordinary_rate_D9": round(t1.marginal_rates()["ordinary"], 4),
            "shortlist_v43": len(off.universe.shortlist), "shortlist_D9": len(on.universe.shortlist),
            "gain_vs_off_usd": round(sum((r["r12_D9"] - r["v43_off"]) * r["value"] for r in rows), 0),
            "gain_vs_shipped_usd": round(sum((r["r12_D9"] - r["v43_shipped"]) * r["value"] for r in rows), 0)}
    # side effects on everything else (the cash proxy may leave M2's base set; marginal rates move drag and screening)
    s0, s1 = set(off.universe.shortlist.instrument), set(on.universe.shortlist.instrument)
    dep = {r["deposit"] for r in rows} | {"CASH_SWEEP"}
    common = sorted((set(mi0.instruments) & set(mi1.instruments)) - dep)
    dmu = (mi0.mu[common] - mi1.mu[common]).abs()
    dsig = (mi0.sigma.loc[common, common] - mi1.sigma.loc[common, common]).abs().to_numpy().max() if common else 0.0
    summ.update({"shortlist_added": ", ".join(sorted(s1 - s0 - dep)) or "-", "shortlist_dropped": ", ".join(sorted(s0 - s1 - dep)) or "-",
                 "base_set_change": ", ".join(sorted(set(mi0.base_assets) ^ set(mi1.base_assets))) or "-",
                 "window_same": mi0.window == mi1.window, "lw_delta_change": round(abs(mi0.lw_delta - mi1.lw_delta), 6),
                 "max_dmu_bp": round(float(dmu.max()) * 1e4, 4) if len(dmu) else 0.0, "max_dsigma": float(f"{dsig:.3g}")})
    return rows, summ


def main():
    hs = sys.argv[1:] or sorted(p.name for p in (REF / "main").iterdir() if (p / "reference.json").exists())
    rows, summ = [], []
    for h in hs:
        r, s = run(h)
        rows += r
        summ.append(s)
    print("### Deposits\n")
    print(md(pd.DataFrame(rows).drop(columns=["notes"])))
    notes = [r["notes"] for r in rows if r["notes"]]
    print("\nNotes: " + ("; ".join(notes) if notes else "none (every deposit has a recorded rate and dates)"))
    print("\n### Per household\n")
    print(md(pd.DataFrame(summ)))


if __name__ == "__main__":
    main()
