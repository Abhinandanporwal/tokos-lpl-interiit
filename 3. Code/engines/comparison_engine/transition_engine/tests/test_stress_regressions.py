"""Clients that the cluster stress test (17 Nov 2026, tools/stress_worker.py) found wrong and that were then repaired. Each file in tests/stress_regressions/ holds the whole request,
the seed it came from and what was wrong; the test prices it again and states what must now be true. Add a file here for every defect the stress test finds and the engine repairs."""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from transition import gateway as G  # noqa: E402

DIR = os.path.join(HERE, "stress_regressions")


def load(name):
    return json.load(open(os.path.join(DIR, name + ".json"), encoding="utf-8"))


class Repaired(unittest.TestCase):
    def test_round1_a_plan_off_by_seven_cents_is_trusted_not_rejected_by_the_flat_five_cents_check(self):
        # seed 10114781: single, 80, a taxable account and a traditional IRA, a full Roth conversion; the engine's conservation gap was $0.0671 on a $135k plan and the independent
        #  account balance (a flat $0.05) said the plan was not to be used.  now allows the LP's own relative tolerance (1e-6 of the account's flow), as the conservation check does.
        c = load("r1_balance_tolerance")
        o = G.price(dict(c["request"], options={"mode": "exact"}))
        r = o["results"][0]
        self.assertEqual(r["status"], "ok", r.get("error"))
        self.assertTrue(r["trusted"], (r.get("verification") or {}).get("failed"))

    def test_round2_a_negative_qualified_dividend_is_refused_not_priced_with_a_disagreeing_check(self):
        # seed 20002119: other_income [{qualified_dividends, -1000}] reached the tax model and the independent federal check  disagreed
        c = load("p2_negative_qualified_dividend")
        o = G.price(dict(c["request"], options={"mode": "exact"}))
        err = o.get("error") or (o.get("results") or [{}])[0].get("error") or {}
        self.assertEqual(err.get("code"), "tax_profile_invalid", o)
        self.assertTrue(any("qualified_dividends" in d for d in (err.get("details") or [err.get("message") or ""])), err)


    def test_round2_the_eight_clients_that_crashed_highs_are_priced_without_killing_the_process(self):
        # Stress round 2 (233,580 clients): nine lines died with signal 11, eight of them on these requests (deterministic, inside HiGHS's presolve, scipy 1.18.1). Each request is priced in its
        # OWN process (a crash cannot be caught, it would end this test run): exit code 0 and an answer are required. With the automatic presolve rule (D141) presolve is off below $100 million.
        import glob
        import subprocess
        code = ("import json,sys\nsys.path.insert(0, sys.argv[2])\nfrom transition import gateway as G\n"
                "o = G.price(json.load(open(sys.argv[1])))\nr = (o.get('results') or [{}])[0]\nprint('RESULT:' + str(r.get('status') or o.get('status')))\n")
        files = sorted(glob.glob(os.path.join(DIR, "r2_highs_crash_*.json")))
        self.assertEqual(len(files), 8)
        for f in files:
            p = subprocess.run([sys.executable, "-c", code, f, os.path.join(HERE, "..", "src")], capture_output=True, text=True, timeout=300)
            self.assertEqual(p.returncode, 0, "%s: exit code %s (a negative code is a signal: -11 = segmentation fault)\n%s" % (os.path.basename(f), p.returncode, p.stderr[-300:]))
            got = [ln.split("RESULT:", 1)[1] for ln in p.stdout.splitlines() if ln.startswith("RESULT:")]          # HiGHS may print its own log lines to stdout: only the marked line counts
            self.assertEqual(len(got), 1, "%s: no RESULT line in %r" % (os.path.basename(f), p.stdout[-200:]))
            self.assertIn(got[0], ("ok", "infeasible", "move_refused"), os.path.basename(f))

    def test_round3_plans_inside_the_engines_own_tolerance_are_trusted_by_the_independent_checks(self):
        # seeds 30071414 ($0.0593 on one account), 30015653 ($0.44 on $2.0M), 30083277 ($0.38 on $791k and the weight band missed by $0.12): the engine's conservation check accepted all three,
        # the independent,  and  had flat cent tolerances and said `untrusted`. They now allow 1e-6 of the portfolio (D144).
        import glob
        files = sorted(glob.glob(os.path.join(DIR, "r3_tolerance_*.json")))
        self.assertEqual(len(files), 3)
        for f in files:
            o = G.price(dict(json.load(open(f, encoding="utf-8")), options={"mode": "exact"}))
            r = o["results"][0]
            self.assertEqual(r["status"], "ok", (os.path.basename(f), r.get("error")))
            self.assertTrue(r["trusted"], (os.path.basename(f), (r.get("verification") or {}).get("failed")))

    def test_round3_the_supervised_worker_turns_a_native_crash_into_a_refusal_and_stays_usable(self):
        # seed 30056425 crashes HiGHS (signal 11) EVEN with presolve off, deterministically (scipy 1.18.1): the one crash D141 does not remove. Called in-process it would kill the caller; through
        # the supervised worker (the way the optimiser must call the engine) the caller gets a normal "not a verdict" answer and the next request works.
        sys.path.insert(0, os.path.join(HERE, ".."))
        sys.path.insert(0, HERE)
        from dashboard.worker import PriceWorker
        import random_universe as RU
        crash = json.load(open(os.path.join(DIR, "r3_highs_crash_30056425.json"), encoding="utf-8"))
        ok_req = RU.make(7)["request"]
        w = PriceWorker(timeout=300.0)
        try:
            ans, why = w.call("price", crash)
            self.assertTrue(ans is not None or "ended without an answer" in why, (ans, why))        # a fixed HiGHS may price it: either is acceptable, a dead caller is not
            ans2, why2 = w.call("price", ok_req)
            self.assertIsNone(why2, why2)
            self.assertIn(ans2["results"][0]["status"], ("ok", "infeasible", "move_refused"))
        finally:
            w.close()

    def test_round3_two_lots_of_one_holding_with_the_same_id_are_refused_at_intake(self):
        # the frozen CI validator checks duplicate account and holding ids, not lot ids; plans, ledger and verification key lots by id (D143)
        import copy
        sys.path.insert(0, HERE)
        import random_universe as RU
        req = copy.deepcopy(RU.make(5)["request"])
        h = req["ci"]["accounts"][0]["holdings"][0]
        h["lots"] = h["lots"] + [copy.deepcopy(h["lots"][0])]
        h["lots"][-1]["market_value"] = 0.01                         # tiny, so that no wealth rule fires first: the duplicate id is the only fault
        o = G.price(dict(req, options={"mode": "exact"}))
        err = o.get("error") or (o.get("results") or [{}])[0].get("error") or {}
        self.assertEqual(err.get("code"), "ci_invalid", o)
        self.assertIn("duplicate lot_id", json.dumps(err), err)

    def test_round3_a_roth_conversion_of_nan_is_refused_not_priced(self):
        # seed 30000693 (round 3 pilot): `amount <= 0 or amount > value` is False for NaN, so a conversion of NaN went through the whole engine
        import random
        sys.path.insert(0, HERE)
        import edge_universe as EU
        for seed in range(400):
            req = EU.f_moves_invalid(seed, random.Random(seed))
            if "frac_nan" in req["request_id"]:
                break
        else:
            self.fail("the generator never drew a NaN fraction")
        for k in [k for k in req if k.startswith("_")]:
            del req[k]
        o = G.price(dict(req, options={"mode": "exact"}))
        err = o.get("error") or (o.get("results") or [{}])[0].get("error") or {}
        self.assertEqual(err.get("code"), "move_refused", o)


if __name__ == "__main__":
    unittest.main()
