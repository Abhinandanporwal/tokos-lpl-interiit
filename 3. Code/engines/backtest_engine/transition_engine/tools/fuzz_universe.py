"""FUZZ THE ENGINE WITH CLIENTS FROM NOTHING (tests/random_universe.py): any state of the tax data, any filing status, age and income, random accounts, lots and proposals, no persona record.

    python tools/fuzz_universe.py [N=500] [START=0] [OUT=results/fuzz_universe.jsonl]

Per seed the request goes through `transition.gateway.price` in exact mode, exactly as the optimiser would send it. A FAILURE is: an internal error, an illegal record from the generator
(the harness's fault, still counted), a `check_failed`, a priced answer that is not `trusted` (the independent verification disagrees), or a feasible alternative plan that is cheaper than
the engine's (the alternative-plan audit of dashboard/live.py, 8 plans built outside the solver). A refusal with a reason (`infeasible`, `move_refused`) is counted, not a failure.
Prints the coverage (states, filing statuses, account kinds) so the claim 'every state' is checked, not assumed."""
import collections
import json
import os
import random
import sys
import time
import warnings

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.abspath(os.path.join(HERE, ".."))
for p in (os.path.join(ENGINE, "src"), os.path.join(ENGINE, "tests"), ENGINE):
    sys.path.insert(0, p)
warnings.filterwarnings("ignore")


def one(seed, audit=True):
    import random_universe as RU
    from transition import gateway as G
    c = RU.make(seed)
    req = c["request"]
    row = {"seed": seed, **c["about"]}
    t = time.time()
    o = G.price(dict(req, options={"mode": "exact"}))
    row["seconds"] = round(time.time() - t, 2)
    r = (o.get("results") or [{}])[0]
    err = o.get("error") or r.get("error") or {}
    row["status"], row["code"] = r.get("status") or o.get("status"), err.get("code")
    if row["code"] in ("infeasible", "move_refused", "solver_timeout"):
        row["kind"] = "refused"
        row["reason"] = (err.get("message") or "")[:200]
        if row["code"] == "solver_timeout":
            row["kind"] = "failure"
        return row
    if r.get("status") != "ok":
        row["kind"] = "failure"
        row["reason"] = (err.get("message") or str(o.get("status")))[:300]
        return row
    row["cost"] = r["summary"]["grand_total_cost"]
    if not r.get("trusted"):
        row["kind"] = "failure"
        row["reason"] = "not trusted: %s" % (r.get("verification") or {}).get("failed")
        return row
    row["kind"] = "ok"
    if audit:
        from dashboard import live
        from transition.engine import prepare
        from transition.model import Config
        persona, _ = G.profile_persona(req["tax_profile"], req["ci"])
        prep = prepare(req["ci"], persona, req.get("moves") or [], Config(validate_intake=False), tables=G._tables())
        w = {"weights": r["input_weights"]}
        orc = live.oracle(prep, w, r["result"], random.Random(seed), k=8, annuity=req.get("annuity"))
        row["alt_tried"], row["alt_beaten"], row["alt_gap"] = orc["tried"], orc["beaten"], orc["worst_gap"]
        if orc["beaten"]:
            row["kind"] = "failure"
            row["reason"] = "a feasible alternative plan is cheaper by $%.2f" % orc["worst_gap"]
    return row


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 500
    start = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    out = sys.argv[3] if len(sys.argv) > 3 else os.path.join(ENGINE, "results", "fuzz_universe.jsonl")
    rows, t0 = [], time.time()
    with open(out, "w", encoding="utf-8") as f:
        for k in range(n):
            try:
                row = one(start + k)
            except Exception as e:
                row = {"seed": start + k, "kind": "failure", "reason": "harness raised %s: %s" % (type(e).__name__, str(e)[:200])}
            rows.append(row)
            f.write(json.dumps(row) + "\n")
            f.flush()
            if (k + 1) % 50 == 0:
                print("%d/%d, %d failures, %.0f s" % (k + 1, n, sum(1 for r in rows if r["kind"] == "failure"), time.time() - t0), flush=True)
    kinds = collections.Counter(r["kind"] for r in rows)
    ok = [r for r in rows if r["kind"] == "ok"]
    print("\nseeds %d..%d: %s" % (start, start + n - 1, dict(kinds)))
    print("states covered (priced): %d of %d | filing statuses: %s" % (len({r["state"] for r in ok}), len(__import__("transition.gateway", fromlist=["x"]).state_codes()), dict(collections.Counter(r["filing_status"] for r in ok))))
    print("account kinds: %s" % dict(collections.Counter(a for r in rows for a in r.get("accounts", []))))
    print("alternative plans tried %d, beaten %d | mean exact seconds %.2f" % (sum(r.get("alt_tried", 0) for r in ok), sum(1 for r in rows if r.get("alt_beaten")), sum(r.get("seconds", 0) for r in ok) / max(len(ok), 1)))
    print("refusals by code: %s" % dict(collections.Counter(r.get("code") for r in rows if r["kind"] == "refused")))
    for r in [r for r in rows if r["kind"] == "failure"][:25]:
        print("  FAIL seed %s: %s | %s" % (r["seed"], r.get("reason"), {k: r.get(k) for k in ("state", "filing_status", "accounts", "pi_style", "moves")}))
    sys.exit(1 if kinds.get("failure") else 0)


if __name__ == "__main__":
    main()
