"""Read the campaign of build_cmp5_package.py (three arms v4, v5btalways, v5 on the same clients) and separate the two effects.

    python pipeline/cmp5_report.py OUT_DIR [--selection loop/cmp_work2/selection.json] [--json REPORT.json]

  projection effect (retirement: tax engine): v5 -> v6bt3, on the projection's lifetime tax (median) of every candidate
  back-test effect (back-test: the age split): v6bt3 -> v6, on the back-test's end value after tax and its cumulative tax of every candidate
  identity check: v4 and v5btalways must give the SAME back-test numbers (BT_STATE_SOCIAL_SECURITY=always is  exactly) and v5btalways and v5 the SAME projection numbers (the back-test rule does not touch the projection)."""
import argparse
import json
from pathlib import Path


def find_key(x, key, path=""):
    """first value found under `key` anywhere in a nested structure, with its path"""
    if isinstance(x, dict):
        if key in x:
            return path + "/" + key, x[key]
        for k, v in x.items():
            r = find_key(v, key, path + "/" + k)
            if r:
                return r
    elif isinstance(x, list):
        for i, v in enumerate(x):
            r = find_key(v, key, path + "/%d" % i)
            if r:
                return r
    return None


def num(c, label, block, key):
    for cand in c["candidates"]:
        if cand["label"] == label:
            return (cand.get(block) or {}).get(key)
    return None


def pct(a, b):
    return None if a is None or b is None else (0.0 if a == b else (b - a) / abs(a) if a else float("inf"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--selection", default="loop/cmp_work2/selection.json")
    ap.add_argument("--json")
    a = ap.parse_args()
    d = Path(a.dir)
    sel = json.loads(Path(a.selection).read_text(encoding="utf-8"))
    out = {"clients": [], "identity_failures": []}
    print("%-6s %-3s | %-22s | projection lifetime tax, v4 -> v5btalways (retirement V6) | back-test end value after tax, v5btalways -> v5 (back-test V3) | cumulative tax in the back-test" % ("client", "st", "candidate"))
    for s in sel:
        cid = s["client"]
        c = {arm: json.loads((d / ("%s_%s" % (cid, arm)) / "comparison.json").read_text(encoding="utf-8")) for arm in ("v5", "v6bt3", "v6")}
        labels = [x["label"] for x in c["v5"]["candidates"]]
        for lab in labels:
            row = {"client": cid, "state": s["state"], "label": lab}
            for blk, key, tag in (("rt", "lifetime_tax_median", "life"), ("bt", "end_value_after_tax", "bt_end"), ("bt", "cumulative_net_tax", "bt_cumtax"), ("tax", "backtest_yearly_tax_paid", "bt_yearly")):
                vals = {arm: num(c[arm], lab, blk, key) for arm in c}
                row[tag] = vals
            # identity checks
            if row["bt_end"]["v5"] != row["bt_end"]["v6bt3"] or row["bt_cumtax"]["v5"] != row["bt_cumtax"]["v6bt3"]:
                out["identity_failures"].append({"client": cid, "label": lab, "what": "back-test numbers differ between v5 and v6bt3", "v5": row["bt_end"]["v5"], "v6bt3": row["bt_end"]["v6bt3"]})
            if row["life"]["v6bt3"] != row["life"]["v6"]:
                out["identity_failures"].append({"client": cid, "label": lab, "what": "projection numbers differ between v6bt3 and v6", "a": row["life"]["v6bt3"], "b": row["life"]["v6"]})
            out["clients"].append(row)
            p_life, p_bt, p_cum = pct(row["life"]["v5"], row["life"]["v6bt3"]), pct(row["bt_end"]["v6bt3"], row["bt_end"]["v6"]), pct(row["bt_cumtax"]["v6bt3"], row["bt_cumtax"]["v6"])
            if (p_life or p_bt or p_cum):
                f = lambda x: "-" if x is None else "%+.2f%%" % (100 * x)
                print("%-6s %-3s | %-22s | %s   (%s -> %s) | %s | %s" % (cid, s["state"], lab[:22], f(p_life), "-" if row["life"]["v5"] is None else "%.0f" % row["life"]["v5"], "-" if row["life"]["v6bt3"] is None else "%.0f" % row["life"]["v6bt3"], f(p_bt), f(p_cum)))
    # where does the back-test say what it did?
    c = json.loads((d / ("CL020_v6") / "comparison.json").read_text(encoding="utf-8"))
    hit = find_key(c, "state_social_security")
    out["state_ss_report_path"] = hit[0] if hit else None
    out["state_ss_report_example"] = hit[1] if hit else None
    print("\nidentity failures:", out["identity_failures"] or "none")
    print("where the back-test reports its Social Security mode:", out["state_ss_report_path"])
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
