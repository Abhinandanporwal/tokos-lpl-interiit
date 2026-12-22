"""BUDGET EXPERIMENT: every request of a JSONL file priced in exact mode under several `config` variants (time budgets), one row per request with the result of every variant.

    python tools/budget_check.py REQUESTS.jsonl INDEX COUNT --variants '[{"name":"6","config":{}},{"name":"20","config":{"time_budget":20,"time_limit":12}}]' [--out DIR]

Request k is handled by the line with k % COUNT == INDEX. Row: seed, family, n_lots (all lots of the CI), and per variant: status, code, trusted, cost, time_limited, seconds. Written to DIR/budget_<INDEX>.jsonl."""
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


def n_lots(req):
    ci = req.get("ci") or {}
    return sum(len(h.get("lots") or []) for a in ci.get("accounts") or [] for h in a.get("holdings") or [])


def main():
    path, idx, cnt = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    variants = json.loads(sys.argv[sys.argv.index("--variants") + 1])
    out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else "."
    from transition import gateway as G
    rows = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "budget_%d.jsonl" % idx), "w", encoding="utf-8") as f:
        for k, row in enumerate(rows):
            if k % cnt != idx:
                continue
            req = row["request"]
            res = {"seed": row.get("seed"), "family": row.get("family"), "variant": row.get("variant"), "n_lots": n_lots(req)}
            for v in variants:
                t = time.time()
                try:
                    o = G.price(dict(req, options={"mode": "exact", "config": v.get("config") or {}}))
                    r = (o.get("results") or [{}])[0]
                    err = o.get("error") or r.get("error") or {}
                    s = r.get("summary") or {}
                    res[v["name"]] = {"status": r.get("status") or o.get("status"), "code": err.get("code"), "trusted": r.get("trusted"), "cost": s.get("grand_total_cost"),
                                      "time_limited": s.get("time_limited"), "failed": (r.get("verification") or {}).get("failed"), "seconds": round(time.time() - t, 2)}
                except Exception as e:
                    res[v["name"]] = {"status": "raised", "code": "%s: %s" % (type(e).__name__, str(e)[:100]), "seconds": round(time.time() - t, 2)}
            f.write(json.dumps(res) + "\n")
            f.flush()


if __name__ == "__main__":
    main()
