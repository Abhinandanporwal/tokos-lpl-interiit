"""Back-test a folder of client cases: <dir>/personas/<id>_persona.json, <dir>/ci/<id>_ci.json, <dir>/pi/<id>_pi.json
(optional <dir>/MANIFEST.csv with the optimiser's expectations). For each client: run_pair(CI, PI, persona) on the same
months, both HTML reports, and one summary. A fee a record states is used; a managed account with none pays the proposed
1.00% (A01) on BOTH sides (B50). Two extra views per client, in the summary only:
  - ci_fee_as_stated: the CI's unstated fees at 0% (B45), the PI at 1.00%
  - long_history: both sides with proxies for late-starting products (SGOV <- BIL, IBIT <- BTC; B51), over more months

python tools/run_sample.py <dir> [out_dir]      -> out_dir/<id>_compare.html, <id>_ci.html, <id>_pi.html, <id>.json, summary.csv, summary.json
"""
import csv
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from btengine.api import Backtester  # noqa: E402
from btengine.report import strip_internal  # noqa: E402
from btengine.report_html import render, render_compare  # noqa: E402


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def main(src, out=None):
    src = Path(src)
    out = Path(out) if out else ROOT / "results" / src.name
    out.mkdir(parents=True, exist_ok=True)
    man = {}
    if (src / "MANIFEST.csv").exists():
        with open(src / "MANIFEST.csv", encoding="utf-8") as f:
            man = {r["client"]: r for r in csv.DictReader(f)}
    ids = sorted(p.name.split("_")[0] for p in (src / "ci").glob("*_ci.json"))
    bt = Backtester()
    rows = []
    for cid in ids:
        t0 = time.time()
        persona = load(src / "personas" / f"{cid}_persona.json") if (src / "personas" / f"{cid}_persona.json").exists() else None
        ci, pi = load(src / "ci" / f"{cid}_ci.json"), load(src / "pi" / f"{cid}_pi.json")
        a, b, c = bt.run_pair(ci, pi, persona=persona)
        row = {"client": cid, "ci_status": a.get("status"), "pi_status": b.get("status"), "compare_status": c.get("status"),
               "error": (a.get("error") or b.get("error") or c.get("error") or {}).get("message")}
        if c.get("status") == "ok":
            _, _, c0 = bt.run_pair(ci, pi, persona=persona, ci_fee=None)
            _, _, cx = bt.run_pair(ci, pi, persona=persona, settings={"use_proxies": True})
            row["ci_fee_as_stated_gap"] = (c0.get("after_tax_end") or {}).get("difference")
            if cx.get("status") == "ok":
                row.update({"long_history_months": cx["window"]["months"], "long_history_window": f"{cx['window']['start']}..{cx['window']['end']}",
                            "long_history_gap": cx["after_tax_end"]["difference"]})
            else:
                row["long_history_months"] = (cx.get("error") or {}).get("message")
            fa, fb = a["full_period"], b["full_period"]
            rl, ws = c.get("risk_level") or {}, c.get("win_share") or {}
            L = max(ws, key=lambda k: int(k[:-1])) if ws else None
            m = man.get(cid, {})
            row.update({
                "months": c["window"]["months"], "window": f"{c['window']['start']}..{c['window']['end']}",
                "ci_start": fa["money"]["start_value"], "pi_start": fb["money"]["start_value"], "transition_cost": c["transition_cost"]["amount"],
                "ci_after_tax_end": c["after_tax_end"]["CI"], "pi_after_tax_end": c["after_tax_end"]["PI"], "after_tax_gap": c["after_tax_end"]["difference"],
                "ci_after_tax_cagr": fa["money"]["after_tax_cagr"], "pi_after_tax_cagr": fb["money"]["after_tax_cagr"],
                "ci_cagr_net_fees": fa["levels"]["net_fees"]["cagr"], "pi_cagr_net_fees": fb["levels"]["net_fees"]["cagr"],
                "ci_volatility": fa["levels"]["net_fees"]["volatility"], "pi_volatility": fb["levels"]["net_fees"]["volatility"],
                "ci_max_drawdown": fa["levels"]["net_fees"]["max_drawdown"], "pi_max_drawdown": fb["levels"]["net_fees"]["max_drawdown"],
                "risk_verdict": rl.get("verdict"), "ci_stock_share": (rl.get("equivalent_stock_share") or {}).get("CI"), "pi_stock_share": (rl.get("equivalent_stock_share") or {}).get("PI"),
                "risk_answer_check": (c.get("risk_answer_check") or {}).get("status"),
                "win_share_longest": f"{L}: {ws[L]['rolling_win_share_after_tax']:.0%} of {ws[L]['rolling_windows']}" if L and ws[L].get("rolling_win_share_after_tax") is not None else None,
                "break_even_month": c["break_even"]["historical_months_full_period"],
                "waterfall": {w["step"]: w["amount"] for w in c.get("waterfall") or []},
                "biggest_swaps": (c.get("holding_swaps") or {}).get("text"),
                "ci_accounts_fee_assumed": [f.split(":")[0] for f in (c.get("fees") or {}).get("ci_fee_flags") or []],
                "ci_accounts_fee_stated": [x["account_id"] for x in ci["accounts"] if (x.get("advisory_fee") or {}).get("rate") is not None],
                "fee_unknown_ci_accounts": (c.get("fees") or {}).get("unknown_fee_accounts", {}).get("CI"),
                "bands_that_can_flip": (c.get("bands") or {}).get("sign_changes_within"),
                "checks_ok": a.get("engine_status") == "ok" and b.get("engine_status") == "ok",
                "tax_engine": (a.get("tax_source") or {}).get("commit") or "fallback model",
                "state_tax_fallback": sorted(set((a.get("tax_source") or {}).get("state_tax_by_fallback_model") or {}) | set((b.get("tax_source") or {}).get("state_tax_by_fallback_model") or {})),
                "optimiser_strategy": m.get("strategy"), "optimiser_expected_ci": m.get("expected_net_return_ci"), "optimiser_expected_pi": m.get("expected_net_return_pi"),
                "optimiser_10y_advantage": m.get("advantage_vs_keep_10y_usd"), "optimiser_day0_cost": m.get("day0_cost_usd_transition_engine"),
                "pi_passes_risk_rule": m.get("passes_clients_risk_rule"), "ci_passes_risk_rule": m.get("ci_itself_passes_risk_rule")})
            (out / f"{cid}_compare.html").write_text(render_compare(a, b, c, title=f"{cid}: proposed against current"), encoding="utf-8")
            (out / f"{cid}_ci.html").write_text(render(a, title=f"{cid}: current investments"), encoding="utf-8")
            (out / f"{cid}_pi.html").write_text(render(b, title=f"{cid}: proposed investments"), encoding="utf-8")
        (out / f"{cid}.json").write_text(json.dumps({"ci": strip_internal(a), "pi": strip_internal(b), "compare": strip_internal(c)}, indent=1, default=str), encoding="utf-8")
        row["seconds"] = round(time.time() - t0, 1)
        rows.append(row)
        print(f"{cid}: {row['compare_status']} gap {row.get('after_tax_gap')} (CI fee as stated {row.get('ci_fee_as_stated_gap')}; "
              f"long history {row.get('long_history_months')} months {row.get('long_history_gap')}) risk {row.get('risk_verdict')} ({row['seconds']}s) {row.get('error') or ''}", flush=True)
    (out / "summary.json").write_text(json.dumps(rows, indent=1, default=str), encoding="utf-8")
    keys = sorted({k for r in rows for k in r if k != "waterfall"}, key=lambda k: list(rows[0]).index(k) if k in rows[0] else 999)
    with open(out / "summary.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"-> {out}")


if __name__ == "__main__":
    main(*sys.argv[1:])
