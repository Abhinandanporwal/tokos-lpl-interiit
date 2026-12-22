"""Read the campaign of build_cmp7_package.py (arms v8, v9, v10rx0 on the same clients) and tell what changed.

    python pipeline/cmp7_report.py OUT_DIR [--selection loop/cmp_work2/selection.json] [--json REPORT.json]

  v8 -> v8     everything  changes (projection: retirement; back-test:  with the new embedded transition tree, worksheets and the exclusion)
  v10rx0 -> v8  the back-test's retirement-income exclusion alone (BT_STATE_RETIREMENT_EXCLUSION=off in v10rx0; the projection is the same in both)
  identity     the projection numbers of v9 and v10rx0 must be equal (the back-test switch does not touch the projection)
  decisions    the headline of each client's comparison (the recommendation) per arm; a flip is listed"""
import argparse
import json
from pathlib import Path

CAND = (("tax", "projection_lifetime_tax_median", "life", "tax"), ("bt", "end_value_after_tax", "bt_end", "bt"), ("tax", "backtest_yearly_tax_paid", "bt_yearly", "tax"))


def num(c, label, block, key):
    for cand in c["candidates"]:
        if cand["label"] == label:
            return (cand.get(block) or {}).get(key)
    return None


def pct(a, b):
    if a is None or b is None:
        return None
    return 0.0 if a == b else ((b - a) / abs(a) if a else float("inf"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--selection", default="loop/cmp_work2/selection.json")
    ap.add_argument("--json")
    a = ap.parse_args()
    d = Path(a.dir)
    sel = json.loads(Path(a.selection).read_text(encoding="utf-8"))
    out = {"rows": [], "identity_failures": [], "flips": [], "missing": []}
    for s in sel:
        cid = s["client"]
        try:
            c = {arm: json.loads((d / ("%s_%s" % (cid, arm)) / "comparison.json").read_text(encoding="utf-8")) for arm in ("v9", "v10", "v10rx0")}
        except FileNotFoundError:
            out["missing"].append(cid)
            continue
        heads = {arm: (c[arm].get("narrative") or {}).get("headline") for arm in c}
        if len({heads["v9"], heads["v10"]}) > 1 or len({heads["v10"], heads["v10rx0"]}) > 1:
            out["flips"].append({"client": cid, "state": s["state"], "headlines": heads})
        for lab in [x["label"] for x in c["v9"]["candidates"]]:
            row = {"client": cid, "state": s["state"], "label": lab}
            for blk, key, tag, _ in CAND:
                row[tag] = {arm: num(c[arm], lab, blk, key) for arm in c}
            if row["life"]["v10"] != row["life"]["v10rx0"]:
                out["identity_failures"].append({"client": cid, "label": lab, "what": "projection numbers differ between v9 and v10rx0", "v10": row["life"]["v10"], "v10rx0": row["life"]["v10rx0"]})
            out["rows"].append(row)
    f = lambda x: "-" if x is None else "%+.2f%%" % (100 * x)
    moved = {"life": [], "bt_end": [], "bt_yearly": []}
    rx_effect = {"bt_end": [], "bt_yearly": []}
    for r in out["rows"]:
        for tag in moved:
            p = pct(r[tag]["v9"], r[tag]["v10"])
            if p:
                moved[tag].append((abs(p), p, r["client"], r["state"], r["label"], r[tag]["v9"], r[tag]["v10"]))
        for tag in rx_effect:
            p = pct(r[tag]["v10rx0"], r[tag]["v10"])
            if p:
                rx_effect[tag].append((abs(p), p, r["client"], r["state"], r["label"], r[tag]["v10rx0"], r[tag]["v10"]))
    print("candidates compared: %d (%d clients); missing clients: %s" % (len(out["rows"]), len({r["client"] for r in out["rows"]}), out["missing"] or "none"))
    for title, grp in (("v9 -> v10, projection lifetime tax", moved["life"]), ("v9 -> v10, back-test end value after tax", moved["bt_end"]), ("v9 -> v10, back-test yearly tax", moved["bt_yearly"]),
                       ("v10rx0 -> v8 (exclusion alone), back-test end value after tax", rx_effect["bt_end"]), ("v10rx0 -> v8 (exclusion alone), back-test yearly tax", rx_effect["bt_yearly"])):
        grp.sort(reverse=True)
        clients = sorted({g[2] + "/" + g[3] for g in grp})
        print("\n%s: %d candidates moved, %d clients %s" % (title, len(grp), len(clients), clients[:30]))
        for g in grp[:6]:
            print("   %-6s %-3s %-22s %s  (%s -> %s)" % (g[2], g[3], g[4][:22], f(g[1]), "-" if g[5] is None else "%.0f" % g[5], "-" if g[6] is None else "%.0f" % g[6]))
    print("\nidentity failures (projection v8 vs v10rx0):", len(out["identity_failures"]), out["identity_failures"][:3] or "none")
    print("recommendation flips:", out["flips"] or "none")
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
