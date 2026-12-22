"""Soak: generated clients (optimiser team's generator) -> CI back-test; each generated PI -> transition gateway (record=true)
-> PI back-test -> compare. Every result is checked against invariants; failures are written to results/soak_failures.jsonl.

python tools/soak.py FIRST_SEED N_SEEDS
"""
import json
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "transition_engine" / "tests"))
import gen_v2  # noqa: E402
from btengine import te  # noqa: E402
from btengine.api import Backtester  # noqa: E402
from btengine.report import strip_internal  # noqa: E402
from btengine.report_html import render, render_compare  # noqa: E402

ST = {"upgrade_legacy_ci": True}


def invariants(res):
    bad = []
    if res["status"] != "ok":
        return [f"status {res['status']}: {res.get('error')}"]
    bad += [c["check"] + f" {c.get('difference')}" for c in res["checks"] if not c["pass"]]
    m = res["full_period"]["money"]
    if m["end_value_after_tax"] is not None and m["end_value_after_tax"] > m["end_value_pre_tax"] + 5000:
        bad.append(f"after-tax {m['end_value_after_tax']} above pre-tax {m['end_value_pre_tax']}")
    b = m["end_value_after_tax_band"]
    if None not in b.values() and not (b["all_unknown_qualified"] + 1 >= b["base"] >= b["all_unknown_ordinary"] - 1):
        bad.append(f"band out of order {b}")
    tb = m.get("trade_cost_band")
    if tb and not (tb["low_cost"]["trade_costs"] <= tb["base"]["trade_costs"] + 0.01 <= tb["high_cost"]["trade_costs"] + 0.02):
        bad.append(f"trade-cost band out of order {tb}")
    re_ = res["full_period"].get("rebalancing_effect") or {}
    if (re_.get("drift") or {}).get("trade_costs") not in (0, 0.0, None):
        bad.append("drift paid trade costs")
    try:
        json.dumps(strip_internal(res), allow_nan=False)
        render(res)
    except Exception as e:
        bad.append(f"not JSON / report failed: {type(e).__name__}: {e}")
    return bad


def main(first, n):
    bt = Backtester()
    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    fails = open(out / "soak_failures.jsonl", "a", encoding="utf-8")
    stats = {"clients": 0, "ci_ok": 0, "ci_refused": {}, "pis": 0, "pi_ok": 0, "gateway_not_ok": 0, "compare_ok": 0, "failures": 0, "ms": []}
    t0 = time.time()
    for seed in range(first, first + n):
        try:
            case = gen_v2.make(seed)
        except Exception as e:
            print(f"seed {seed}: generator failed {e}")
            continue
        stats["clients"] += 1
        ci = bt.run(case["ci"], persona=case["persona"], settings=ST)
        stats["ms"].append(ci.get("runtime_ms", 0))
        if ci["status"] != "ok":
            code = (ci.get("error") or {}).get("code")
            stats["ci_refused"][code] = stats["ci_refused"].get(code, 0) + 1
            if ci["status"] == "failed":
                stats["failures"] += 1
                fails.write(json.dumps({"seed": seed, "what": "CI failed", "error": ci.get("error")}) + "\n")
            continue
        stats["ci_ok"] += 1
        bad = invariants(ci)
        if bad:
            stats["failures"] += 1
            fails.write(json.dumps({"seed": seed, "what": "CI invariants", "bad": bad}) + "\n")
        for j, pi in enumerate(case["pis"]):
            stats["pis"] += 1
            req = {"ci": case["ci"], "persona": case["persona"], "pi": pi["pi"], "options": {"record": True, "upgrade_legacy_ci": True, "mode": "fast", "verify": False}}
            try:
                ans = te.gateway.price(req)
                r0 = (ans.get("results") or [{}])[0]
                rec = (r0.get("result") or {}).get("post_transition_record")
            except Exception:
                rec = None
                r0 = {"status": "exception"}
            if rec is None:
                stats["gateway_not_ok"] += 1
                continue
            pr = bt.run(rec, persona=case["persona"], settings=ST)
            bad = invariants(pr)
            if pr["status"] == "ok":
                stats["pi_ok"] += 1
                # the comparison always goes through run_pair: same months, and the PI pays the proposed fee (A01)
                if pr["full_period"]["window"] != ci["full_period"]["window"]:
                    stats["pairs_on_common_months"] = stats.get("pairs_on_common_months", 0) + 1
                ca, pb, c = bt.run_pair(case["ci"], rec, persona=case["persona"], settings=ST)
                bad += [f"pair CI: {x}" for x in invariants(ca)] + [f"pair PI: {x}" for x in invariants(pb)]
                if c.get("status") == "ok":
                    stats["compare_ok"] += 1
                    try:
                        render_compare(ca, pb, c)
                        json.dumps(strip_internal(c), allow_nan=False)
                    except Exception as e:
                        bad.append(f"compare report / JSON failed: {type(e).__name__}: {e}")
                    wf = c["waterfall"]
                    if wf and abs(wf[-1]["amount"] - (c["after_tax_end"]["difference"] or 0)) > 1.0:
                        bad.append(f"waterfall {wf[-1]['amount']} != difference {c['after_tax_end']['difference']}")
                    if c["transition_cost"]["amount"] < 0:
                        bad.append("negative transition cost")
                else:
                    bad.append(f"compare {c.get('status')} {c.get('error')}")
            if bad:
                stats["failures"] += 1
                fails.write(json.dumps({"seed": seed, "pi": j, "what": "PI", "bad": bad}) + "\n")
        print(f"seed {seed}: done ({time.time() - t0:.0f}s) failures so far {stats['failures']}", flush=True)
    ms = stats.pop("ms")
    stats["median_full_run_ms"] = sorted(ms)[len(ms) // 2] if ms else None
    print(json.dumps(stats, indent=1))
    (out / "soak_summary.json").write_text(json.dumps(stats, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 100, int(sys.argv[2]) if len(sys.argv) > 2 else 10)
