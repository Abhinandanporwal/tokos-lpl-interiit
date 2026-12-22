"""Read the comparison-engine test (build_cmp_package.py) and print the three-arm comparison.

    python pipeline/cmp_report.py OUT_DIR [OUT_DIR2...] [--selection loop/cmp_work/selection.json] [--json REPORT.json]

OUT_DIR = collected out_<job> folders (the two jobs of one campaign share a task list, so every client is in ONE of them).  Per client and arm: <cid>_<arm>/comparison.json.
Arms: v1 = the bundle as shipped; v2off =  with the Social Security subtraction switched off (isolates the swap of the retirement engine); v2on =  as shipped.
  v2off against v1: the swap alone; the retirement engine's tax engine (v2-latest) against the tax engine  and the  path generator.  Same numbers expected up to rounding of the price-level amounts.
  v2on against v2off: the Social Security fix alone."""
import argparse
import json
from pathlib import Path

ARMS = ("v1", "v2off", "v2on")


def load(dirs):
    out, recs = {}, {}
    for d in dirs:
        d = Path(d)
        for f in d.glob("*/comparison.json"):
            cid, arm = f.parent.name.rsplit("_", 1)
            out[(cid, arm)] = json.loads(f.read_text(encoding="utf-8"))
        for f in d.glob("*.json"):
            try:
                r = json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                continue
            if isinstance(r, dict) and "id" in r and "rc" in r:
                recs[r["id"]] = r
    return out, recs


def summ(c):
    sel = c["decision"]["selected"]
    cands = {x["label"]: x for x in c["candidates"]}
    return {"verdict": sel.get("verdict"), "winner": sel.get("winner"), "grade": c["decision"]["confidence"]["grade"], "margin": sel.get("margin"),
            "scores": {r["label"]: r["score"] for r in sel.get("ranking", [])},
            "lifetime_tax": {k: (v.get("rt") or {}).get("lifetime_tax_median") for k, v in cands.items()},
            "first_year_tax": {k: (v.get("rt") or {}).get("first_year_tax_median") for k, v in cands.items()},
            "money_lasts": {k: (v.get("rt") or {}).get("money_lasts_probability") for k, v in cands.items()},
            "terminal_median": {k: (v.get("rt") or {}).get("terminal_wealth_median") for k, v in cands.items()},
            "status": {k: v.get("status") for k, v in cands.items()},
            "seconds": c.get("seconds") or {}, "flags": len(c.get("flags") or [])}


def rel(a, b):
    return None if (a is None or b is None) else (b - a) / abs(a) if a else (0.0 if b == 0 else float("inf"))


def maxrel(da, db):
    vals = [abs(rel(da[k], db.get(k))) for k in da if da[k] is not None and db.get(k) is not None]
    return max(vals) if vals else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dirs", nargs="+")
    ap.add_argument("--selection", default="loop/cmp_work/selection.json")
    ap.add_argument("--json")
    ap.add_argument("--arms", default="v1,v2off,v2on", help="names of the arms: shipped, new engine with the Social Security switch off, new engine on")
    a = ap.parse_args()
    global ARMS
    ARMS = tuple(a.arms.split(","))
    runs, recs = load(a.dirs)
    sel = json.loads(Path(a.selection).read_text(encoding="utf-8"))
    rep = {"clients": [], "missing": [], "unit": {k: {"rc": v["rc"], "tail": (v["stderr"] or "")[-160:]} for k, v in recs.items() if k.startswith(("unit_", "btunit_"))}}
    print("unit tests of the comparison engine:", {k: v["rc"] for k, v in rep["unit"].items()})
    print("\n%-6s %-3s %-5s | %-32s | %-32s | %-32s | swap: max rel diff (life tax / money lasts / scores) | SS fix: lifetime tax of the CI, PI | seconds v1 / v2" % ("client", "st", "fil", "v1: verdict / grade", "v2off", "v2on"))
    for s in sel:
        cid = s["client"]
        arm = {k: (summ(runs[(cid, k)]) if (cid, k) in runs else None) for k in ARMS}
        if not all(arm.values()):
            rep["missing"].append({"client": cid, "arms": [k for k in ARMS if not arm[k]]})
            print("%-6s MISSING %s" % (cid, [k for k in ARMS if not arm[k]]))
            continue
        v1, off, on = arm[ARMS[0]], arm[ARMS[1]], arm[ARMS[2]]
        fmt = lambda x: "%s %s / %s" % (x["verdict"], (x["winner"] or "")[:11], x["grade"])
        swap = (maxrel(v1["lifetime_tax"], off["lifetime_tax"]), maxrel(v1["money_lasts"], off["money_lasts"]), maxrel(v1["scores"], off["scores"]))
        names = list(on["lifetime_tax"])
        fix = " ".join("%s %+.1f%%" % (n[:3], 100 * (rel(off["lifetime_tax"][n], on["lifetime_tax"][n]) or 0.0)) for n in names if n.startswith(("Current", "Optimiser")))
        flips = {"swap": (v1["winner"], v1["verdict"], v1["grade"]) != (off["winner"], off["verdict"], off["grade"]), "fix": (off["winner"], off["verdict"], off["grade"]) != (on["winner"], on["verdict"], on["grade"])}
        print("%-6s %-3s %-5s | %-32s | %-32s | %-32s | %s | %s | %.0fs / %.0fs%s" % (cid, s["state"], s["filing"][:5], fmt(v1), fmt(off), fmt(on),
              " / ".join("-" if x is None else "%.2e" % x for x in swap), fix, v1["seconds"].get("total", 0), on["seconds"].get("total", 0),
              ("  <== FLIP swap" if flips["swap"] else "") + ("  <== FLIP fix" if flips["fix"] else "")))
        rep["clients"].append({"client": cid, "category": s["category"], "state": s["state"], "arms": arm, "swap_max_rel": swap, "flips": flips})
    n = len(rep["clients"])
    print("\nclients compared:", n, "| missing:", len(rep["missing"]))
    print("recommendation or grade changed by the swap alone (v1 -> v2off):", [c["client"] for c in rep["clients"] if c["flips"]["swap"]] or "none")
    print("recommendation or grade changed by the Social Security fix (v2off -> v2on):", [c["client"] for c in rep["clients"] if c["flips"]["fix"]] or "none")
    t = {k: sum(c["arms"][k]["seconds"].get("total", 0) for c in rep["clients"]) for k in ARMS}
    p = {k: sum(c["arms"][k]["seconds"].get("projection", 0) for c in rep["clients"]) for k in ARMS}
    print("total seconds over the clients (wall of each run, 12 worker processes): total", {k: round(v) for k, v in t.items()}, "| projection", {k: round(v) for k, v in p.items()})
    if a.json:
        Path(a.json).write_text(json.dumps(rep, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
