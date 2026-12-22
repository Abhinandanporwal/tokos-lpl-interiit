"""End to end: a CI, its PIs priced by the transition gateway (record=true), each PI back-tested and compared with the CI.

python tools/demo_ci_pi.py [request.json]  (default: the transition engine's examples/request_full.json)
Writes results/demo/<label>.json and.html (the back-test of each portfolio; the PI page includes the comparison) and results/demo/compare_<label>.json.
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from btengine import te  # noqa: E402
from btengine.api import Backtester  # noqa: E402
from btengine.report import strip_internal  # noqa: E402
from btengine.report_html import render, render_compare  # noqa: E402


def main(path):
    req = json.loads(Path(path).read_text())
    req.setdefault("options", {})["record"] = True
    t = time.time()
    ans = te.gateway.price(req)
    print(f"gateway: {ans.get('status')} in {time.time() - t:.1f}s")
    bt = Backtester()
    out = ROOT / "results" / "demo"
    out.mkdir(parents=True, exist_ok=True)
    ci_res = bt.run(req["ci"], persona=req.get("persona"))
    (out / "CI.json").write_text(json.dumps(strip_internal(ci_res), indent=1), encoding="utf-8")
    (out / "CI.html").write_text(render(ci_res, title="Back-test: current investment"), encoding="utf-8")
    fp = ci_res["full_period"]
    print(f"CI: {ci_res['status']} after-tax CAGR {fp['money']['after_tax_cagr']}, vol {fp['levels']['net_fees']['volatility']}, {ci_res['runtime_ms']} ms")
    for r in ans.get("results", []):
        label = r.get("label") or f"pi{r.get('index')}"
        rec = (r.get("result") or {}).get("post_transition_record")
        if r.get("status") != "ok" or rec is None:
            print(f"{label}: gateway status {r.get('status')}, no record")
            continue
        ci_pair, pi_res, cmp = bt.run_pair(req["ci"], rec, persona=req.get("persona"))
        if pi_res["status"] != "ok":
            print(f"{label}: back-test {pi_res['status']} {pi_res.get('error')}")
            continue
        safe = label.replace(" ", "_").replace(",", "")
        (out / f"{safe}.json").write_text(json.dumps(strip_internal(pi_res), indent=1), encoding="utf-8")
        (out / f"compare_{safe}.json").write_text(json.dumps(strip_internal(cmp), indent=1), encoding="utf-8")
        (out / f"{safe}.html").write_text(render(pi_res, title=f"Back-test: {label}"), encoding="utf-8")
        (out / f"compare_{safe}.html").write_text(render_compare(ci_pair, pi_res, cmp, title=f"Proposed ({label}) against current"), encoding="utf-8")
        fb = pi_res["full_period"]
        print(f"{label}: cost {cmp['transition_cost']['amount']}, after-tax CAGR {fb['money']['after_tax_cagr']} (CI {fp['money']['after_tax_cagr']}), "
              f"after-tax end diff {cmp['after_tax_end']['difference']}, break-even {cmp['break_even']['historical_months_full_period']} months, "
              f"{cmp['win_share'].get('8y', {}).get('text')}, risk check {cmp['risk_answer_check']['status']}, {cmp['dominance']['verdict']}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ROOT.parent / "transition_engine" / "examples" / "request_full.json")
