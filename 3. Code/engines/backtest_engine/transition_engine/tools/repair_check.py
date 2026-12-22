"""A/B CHECK OF A SOLVER REPAIR on stored requests: every request of a JSONL file is priced twice in exact mode, once with a config switch OFF and once with it ON, and one result row per request is written.

    python tools/repair_check.py REQUESTS.jsonl INDEX COUNT --switch rescue_fixed_point [--out DIR] [--extra '{"time_budget": 20}']

REQUESTS.jsonl: one JSON object per line with a `request` (a gateway request) and any labels (`seed`, `family`, `why`). Request k is handled by the line with k % COUNT == INDEX, so COUNT cluster
lines share the file. Row: seed, family, status / trusted / cost / seconds for OFF and ON, and the change. Written to DIR/repair_<INDEX>.jsonl."""
import json
import os
import sys
import time
import warnings

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.abspath(os.path.join(HERE, ".."))
for p in (os.path.join(ENGINE, "src"), os.path.join(ENGINE, "tests"), ENGINE):
    sys.path.insert(0, p)
warnings.filterwarnings("ignore")


def price(G, req, config):
    t = time.time()
    o = G.price(dict(req, options={"mode": "exact", "config": config}))
    r = (o.get("results") or [{}])[0]
    err = o.get("error") or r.get("error") or {}
    s = r.get("summary") or {}
    return {"status": r.get("status") or o.get("status"), "code": err.get("code"), "trusted": r.get("trusted"), "cost": s.get("grand_total_cost"), "time_limited": s.get("time_limited"),
            "seconds": round(time.time() - t, 2)}


def main():
    path, idx, cnt = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    switch = sys.argv[sys.argv.index("--switch") + 1]
    out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else "."
    extra = json.loads(sys.argv[sys.argv.index("--extra") + 1]) if "--extra" in sys.argv else {}
    from transition import gateway as G
    rows = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "repair_%d.jsonl" % idx), "w", encoding="utf-8") as f:
        for k, row in enumerate(rows):
            if k % cnt != idx:
                continue
            req = row["request"]
            res = {"seed": row.get("seed"), "family": row.get("family"), "why": row.get("why")}
            for tag, on in (("off", False), ("on", True)):
                try:
                    res[tag] = price(G, req, dict(extra, **{switch: on}))
                except Exception as e:
                    res[tag] = {"status": "raised", "code": "%s: %s" % (type(e).__name__, str(e)[:120])}
            a, b = res["off"], res["on"]
            res["fixed"] = a.get("status") == "check_failed" and b.get("status") == "ok" and bool(b.get("trusted"))
            res["worse"] = a.get("status") == "ok" and b.get("status") != "ok"
            f.write(json.dumps(res) + "\n")
            f.flush()


if __name__ == "__main__":
    main()
