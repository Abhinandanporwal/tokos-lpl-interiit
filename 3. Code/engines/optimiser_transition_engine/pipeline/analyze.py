"""ANALYSE a round's stored rows (reports/rounds/<label>/rows.jsonl) and print/write the key figures. Re-scores with the CURRENT scoring.py, so a changed rule can be applied to old rounds.

    python pipeline/analyze.py r1 [--rescore]
"""
import collections
import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import scoring  # noqa: E402


def load(label):
    return [json.loads(l) for l in open(ROOT / "reports" / "rounds" / label / "rows.jsonl", encoding="utf-8") if l.strip()]


def main():
    label = sys.argv[1]
    rescore = "--rescore" in sys.argv
    rows = [r for r in load(label) if r.get("kind") == "client"]
    n = len(rows)
    ok = [r for r in rows if r.get("ok")]
    out = {"label": label, "clients": n, "ok": len(ok), "not_ok": [r["client"] for r in rows if not r.get("ok")]}
    errs = collections.Counter()
    for r in rows:
        for e in r.get("errors") or []:
            errs[e[:90]] += 1
    out["error_kinds"] = dict(errs.most_common(8))
    st = collections.Counter()
    for r in rows:
        for k, v in (r.get("opt_status") or {}).items():
            st[(k, v["status"])] += 1
    out["strategy_status"] = {f"{k}:{s}": c for (k, s), c in sorted(st.items())}
    if rescore:
        for r in rows:
            if r.get("pis"):
                r["choice"] = scoring.score_client(r)
    chosen = collections.Counter(next((p["strategy"] for p in r.get("pis", []) if p["label"] == (r.get("choice") or {}).get("best")), None) for r in ok)
    out["best_strategy_counts"] = dict(chosen.most_common())
    fb = sum(1 for r in ok if (r.get("choice") or {}).get("fallback"))
    keep = sum(1 for r in ok if (r.get("choice") or {}).get("keep_beats_all"))
    out["fallback_no_pi_meets_risk"] = fb
    out["keep_beats_all"] = keep
    adv = [r["choice"]["best_advantage"] / r["v0"] for r in ok if r.get("v0") and r["choice"].get("best_advantage") is not None]
    if adv:
        out["best_advantage_pct_of_v0"] = {"median": round(100 * statistics.median(adv), 3), "p10": round(100 * sorted(adv)[int(.1 * len(adv))], 3), "p90": round(100 * sorted(adv)[int(.9 * len(adv))], 3)}
    tr = collections.Counter()
    gap = []
    for r in rows:
        for p in r.get("pis", []):
            tr[(p.get("status"), bool(p.get("trusted")))] += 1
            if p.get("cost") is not None and p.get("opt_tax") is not None:
                gap.append(p["cost"] - (p["opt_tax"] + p["opt_cost"]))
    out["transition_verdicts"] = {f"{s}/trusted={t}": c for (s, t), c in tr.most_common()}
    if gap:
        out["transition_minus_optimiser_cost_usd"] = {"median": round(statistics.median(gap), 2), "p10": round(sorted(gap)[int(.1 * len(gap))], 2), "p90": round(sorted(gap)[int(.9 * len(gap))], 2)}
    secs = sorted(r.get("stages", {}).get("total_s", 0) for r in rows)
    out["client_seconds"] = {"median": secs[len(secs) // 2] if secs else None, "p90": secs[int(.9 * len(secs))] if secs else None, "max": secs[-1] if secs else None}
    out["rss_mb_max"] = max((r.get("rss_mb", 0) for r in rows), default=0)
    print(json.dumps(out, indent=1))
    (ROOT / "reports" / "rounds" / label / "analysis.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
