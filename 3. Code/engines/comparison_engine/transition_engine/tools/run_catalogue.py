"""Run the scenario catalogue (tests/catalogue.py) and write the result the dashboard's Testing tab shows.

    python tools/run_catalogue.py [--family clients] [--limit N] [--max-accuracy] [--out results/dashboard/catalogue.json]

For every case: price it (every annuity branch the case names), check the stated expectations, re-do the arithmetic (src/transition/verify.py), audit the plan against alternative feasible plans (a cheaper one
would be a miss) and, with --max-accuracy, solve again with every extra layer on and report whether the default answer missed anything. One process, one case at a time (memory). Resumable: finished cases are
kept in <out>.partial.jsonl and skipped on the next run."""
import argparse
import hashlib
import json
import os
import random
import subprocess
import sys
import time
import traceback
import warnings

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.abspath(os.path.join(HERE, ".."))
for p in (os.path.join(ENGINE, "src"), ENGINE, os.path.join(ENGINE, "tests")):
    sys.path.insert(0, p)
warnings.filterwarnings("ignore")


def fingerprint():
    """the SAME fingerprint the dashboard server computes for the running engine, so the page can tell whether the catalogue is of this code"""
    from dashboard.build import fingerprint as fp
    return fp()


def git_head():
    try:
        out = subprocess.run(["git", "-C", ENGINE, "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=10).stdout.strip()
        dirty = subprocess.run(["git", "-C", ENGINE, "status", "--porcelain"], capture_output=True, text=True, timeout=10).stdout.strip()
        return (out or "no git") + (" + uncommitted changes" if dirty else "")
    except Exception:
        return "no git"


def compact_check(c):
    return {"id": c["id"], "title": c["title"], "formula": c["formula"], "ok": c["ok"], "tolerance": c.get("tolerance"), "note": c.get("note"), "independent": c.get("independent", True), "inputs": c.get("inputs"),
            "rows": [{k: v for k, v in r.items() if k in ("what", "formula", "expected", "reported", "diff", "ok", "detail")} for r in (c.get("rows") or [])[:14]]}


def run_case(case, max_accuracy, rng_seed):
    from dashboard import live
    from transition.engine import cost, prepare
    from transition.model import Config, max_accuracy as max_cfg
    from transition.verify import verify
    import catalogue as C
    row = {"id": case.id, "family": case.family, "title": case.title, "what": case.what, "why": case.why, "tags": list(case.tags), "branches": [], "failures": []}
    t0 = time.perf_counter()
    try:
        setup = case.build()
    except Exception as e:
        row.update(status="build_error", failures=["the case could not be built: %s: %s" % (type(e).__name__, e)], ok=False)
        return row
    cfg = Config(**setup.cfg)
    prep = prepare(setup.ci, setup.persona, setup.moves, cfg, tables=C_tables())
    branches = [setup.annuity] + list(setup.branches or [])
    first = None
    for bi, br in enumerate(branches):
        entry = {"annuity": br or "keep"}
        if prep.error:
            r = dict(prep.error)
            r.setdefault("status", "infeasible")
        else:
            r = cost(prep, setup.weights, bands=False, record=True, annuity=br)
        entry["status"] = r.get("status")
        if r.get("status") == "ok":
            entry.update(grand_total_cost=round(r["grand_total_cost"], 2), weights_stage_cost=round(r["total_one_off_cost"], 2), moves_cost=round(r["moves_cost"], 2), net_value=round(r["net_value_after_costs"], 2),
                         cost_pct=round(100 * r["cost_pct_of_base"], 4), categories={k: round(v, 2) for k, v in (r.get("by_category") or {}).items() if abs(v) > 0.005}, seconds=r.get("seconds"),
                         candidate=(r.get("plan") or {}).get("candidate"), n_flags=len(r.get("flags") or []), flags=[f[:200] for f in (r.get("flags") or [])[:8]],
                         sells=sorted(({"lot": k, "usd": round(v, 2)} for k, v in (r["plan"].get("sells") or {}).items()), key=lambda x: -x["usd"])[:12],
                         buys=sorted(({"cell": k, "usd": round(v, 2)} for k, v in (r["plan"].get("buys") or {}).items() if v > 0.005), key=lambda x: -x["usd"])[:12],
                         tax_paid_from={k: round(v, 2) for k, v in ((r["plan"].get("funding") or {}).get("accounts") or {}).items() if v > 0.005}, moves_applied=[m["type"] for m in (r.get("moves") or {}).get("applied", []) if m.get("type") != "keep"],
                         checks_ok=all(v for v in r["checks"].values() if isinstance(v, bool)), solver=(r["plan"].get("solver_stats") or {}), roth_order=r.get("roth_order"))
            try:
                v = verify(prep, setup.weights, r, annuity=br, baselines=(bi == 0))
                entry["verification"] = {"ok": v["ok"], "n_ok": v["n_ok"], "n_total": v["n_total"], "checks": [compact_check(c) for c in v["checks"]]}
                if not v["ok"]:
                    row["failures"] += ["verification %s failed: %s" % (c["id"], c["title"]) for c in v["checks"] if not c["ok"]]
            except Exception as e:
                entry["verification"] = {"ok": False, "n_ok": 0, "n_total": 0, "checks": [], "error": "%s: %s" % (type(e).__name__, e)}
                row["failures"].append("verification crashed: %s: %s" % (type(e).__name__, e))
            if not entry["checks_ok"]:
                row["failures"].append("an engine check failed: %s" % [k for k, v in r["checks"].items() if isinstance(v, bool) and not v])
            if True:
                try:
                    o = live.oracle(prep, setup.weights, r, random.Random(rng_seed), k=12, annuity=br)
                    entry["audit"] = {"tried": o["tried"], "beaten": o["beaten"], "families": o["families"], "worst_gap": o["worst_gap"], "inconclusive": o["inconclusive"]}
                    if o["beaten"]:
                        row["failures"].append("a feasible alternative plan was CHEAPER by up to $%.2f" % o["worst_gap"])
                except Exception as e:
                    entry["audit"] = {"error": "%s: %s" % (type(e).__name__, e)}
                if bi == 0 and max_accuracy and (r.get("plan") or {}).get("sells"):
                    try:
                        prep2 = prepare(setup.ci, setup.persona, setup.moves, max_cfg(**setup.cfg), tables=C_tables())
                        t1 = time.perf_counter()
                        r2 = cost(prep2, setup.weights, bands=False, annuity=br)
                        dt = time.perf_counter() - t1
                        if r2.get("status") == "ok":
                            gain = r["grand_total_cost"] - r2["grand_total_cost"]
                            entry["deep"] = {"max_accuracy_cost": round(r2["grand_total_cost"], 2), "gain_vs_default": round(gain, 2), "seconds": round(dt, 2), "candidate": (r2.get("plan") or {}).get("candidate")}
                            if gain > 0.5:
                                row["default_gap"] = round(gain, 2)                      # NOT a failure of the case: the default (fast) mode left this much on the table, the maximum-accuracy mode found it. Shown on the page.
                                row.setdefault("notes", []).append("the default mode missed $%.2f that maximum accuracy found (%s)" % (gain, (r2.get("plan") or {}).get("candidate")))
                            try:                                                          # the FINAL answer (maximum accuracy) is audited too: a cheaper feasible plan than that one is a real miss
                                o2 = live.oracle(prep2, setup.weights, r2, random.Random(rng_seed + 1), k=12, annuity=br)
                                entry["deep"]["audit_tried"], entry["deep"]["audit_beaten"] = o2["tried"], o2["beaten"]
                                if o2["beaten"]:
                                    row["failures"].append("even the MAXIMUM-ACCURACY answer was beaten by a feasible alternative plan (by up to $%.2f)" % o2["worst_gap"])
                            except Exception as e:
                                entry["deep"]["audit_error"] = "%s: %s" % (type(e).__name__, e)
                    except Exception as e:
                        entry["deep"] = {"error": "%s: %s" % (type(e).__name__, e)}
        else:
            entry["reason"] = str(r.get("infeasible_reason") or "")[:400]
            entry["move_errors"] = (r.get("move_errors") or [])[:4]
        if first is None:
            first = r
        row["branches"].append(entry)
    # the expectations are about the first branch
    row["expectations"] = []
    for ex in case.expect:
        try:
            text, ok = ex(first, row["branches"][0].get("verification"), setup)
        except Exception as e:
            text, ok = "expectation could not be evaluated (%s)" % e, False
        row["expectations"].append({"text": text, "ok": bool(ok)})
        if not ok:
            row["failures"].append("expected: " + text)
    b0 = row["branches"][0]
    row.update(status=b0.get("status"), grand_total_cost=b0.get("grand_total_cost"), seconds=round(time.perf_counter() - t0, 2), ok=not row["failures"])
    row["default_gap"] = row.get("default_gap", 0.0)
    row["answer_was_refusal"] = b0.get("status") != "ok"
    strengths = [getattr(ex, "strength", None) for ex in case.expect]
    row["strength"] = "exact" if "exact" in strengths else ("condition" if len(case.expect) > 1 else "price_and_prove")      # exact = a dollar figure worked by hand; condition = a stated property; price_and_prove = it must price, verify and survive the audit
    return row


_T = {}


def C_tables():
    if "t" not in _T:
        from dashboard import runner
        _T["t"] = runner.tables()
    return _T["t"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--family")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--skip", type=int, default=0)
    ap.add_argument("--max-accuracy", action="store_true")
    ap.add_argument("--out", default=os.path.join(ENGINE, "results", "dashboard", "catalogue.json"))
    ap.add_argument("--fresh", action="store_true")
    a = ap.parse_args()
    import catalogue as C
    cases = [c for c in C.REGISTRY if not a.family or c.family == a.family][a.skip:]
    if a.limit:
        cases = cases[: a.limit]
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    part = a.out + ".partial.jsonl"
    done = {}
    if os.path.exists(part) and not a.fresh:
        for line in open(part, encoding="utf-8"):
            try:
                d = json.loads(line)
                done[d["id"]] = d
            except Exception:
                pass
    elif os.path.exists(part):
        os.remove(part)
    t0 = time.time()
    with open(part, "a", encoding="utf-8") as f:
        for i, c in enumerate(cases):
            if c.id in done:
                continue
            try:
                row = run_case(c, a.max_accuracy, 1000 + i)
            except Exception as e:
                row = {"id": c.id, "family": c.family, "title": c.title, "what": c.what, "why": c.why, "status": "crash", "ok": False, "failures": ["the runner crashed: %s: %s" % (type(e).__name__, e)], "trace": traceback.format_exc()[-600:], "branches": []}
            done[c.id] = row
            f.write(json.dumps(row, default=str) + "\n")
            f.flush()
            if (i + 1) % 20 == 0:
                print("%d/%d cases, %d failing, %.0f s" % (i + 1, len(cases), sum(1 for d in done.values() if not d.get("ok")), time.time() - t0), flush=True)
    rows = [done[c.id] for c in cases if c.id in done]
    fams = {}
    for r in rows:
        s = fams.setdefault(r["family"], {"cases": 0, "ok": 0, "refused_as_expected": 0})
        s["cases"] += 1
        s["ok"] += int(bool(r.get("ok")))
        s["exact"] = s.get("exact", 0) + int(r.get("strength") == "exact")
        s["condition"] = s.get("condition", 0) + int(r.get("strength") == "condition")
        s["refused_as_expected"] += int(bool(r.get("ok")) and r.get("answer_was_refusal"))
    out = {"built_at": time.strftime("%Y-%m-%d %H:%M:%S"), "engine_fingerprint": fingerprint(), "git_head": git_head(), "max_accuracy": a.max_accuracy, "n_cases": len(rows), "n_ok": sum(1 for r in rows if r.get("ok")),
           "families": fams, "seconds": round(time.time() - t0, 1), "cases": rows,
           "not_covered": ["Real client records: every client here is synthetic, and the scenario clients are built by hand on the 54 final persona records.",
                           "The tax baseline of a persona is the engine's reading of it; the verification re-computes the federal tax from that baseline, not the baseline itself.",
                           "The state income tax of a graduated or flat state is verified only against the team's own calculator (in the unit tests), not by a second implementation here.",
                           "Strategies over several years: the engine prices ONE action on the valuation date (a user rule).",
                           "Optimality is not proven: a cheaper plan is looked for (alternative plans, a deep re-solve that forbids each expensive trade); finding none is evidence, not proof.",
                           "Real-time prices: costs are today's tables; nothing here moves with the market."]}
    json.dump(out, open(a.out, "w", encoding="utf-8"), default=str)
    print("done: %d cases, %d ok, %d failing; %.0f s -> %s" % (len(rows), out["n_ok"], len(rows) - out["n_ok"], time.time() - t0, a.out))
    for r in rows:
        if not r.get("ok"):
            print("FAIL", r["id"], r["title"][:70], "|", "; ".join(r["failures"])[:300])


if __name__ == "__main__":
    main()
