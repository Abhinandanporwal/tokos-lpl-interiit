"""CI-format and gateway tests: the real record shapes (a CI, and a PI as the transition gateway's post_transition_record).
Expected values are derived from the record, the panel or the cost rules; holding ids, tickers and counts are looked up,
never typed. Generated-client properties are in test_properties.py.
Run: python -m unittest discover -s tests -v   (needs the panel: python tools/build_panel.py)"""
import copy
import json
import random
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from btengine import gen, intake, sim, te, windows  # noqa: E402
from btengine.api import PROPOSED_FEE, Backtester  # noqa: E402
from btengine.report import strip_internal  # noqa: E402
from test_properties import SEED  # noqa: E402  (one seed per test run)

EXAMPLE = ROOT.parent / "transition_engine" / "examples" / "request_full.json"
TE_TESTS = ROOT.parent / "transition_engine" / "tests"


def panel_holdings(rec, panel):
    """(holding_id, series) of every holding whose return comes from a panel series"""
    out = []
    for a in rec["accounts"]:
        for h in a["holdings"]:
            ref = (h.get("performance_source") or {}).get("series_ref")
            if (h.get("performance_source") or {}).get("kind") == "price_series" and ref and panel.has(ref):
                out.append((h["holding_id"], ref))
    return out


def set_series(rec, holding_id, ticker):
    for a in rec["accounts"]:
        for h in a["holdings"]:
            if h["holding_id"] == holding_id:
                h["performance_source"]["series_ref"] = ticker
                h["product_ref"]["ticker"] = ticker


class CIRecord(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bt = Backtester()
        cls.P = cls.bt.panel
        cls.req = json.loads(EXAMPLE.read_text())
        cls.ci = cls.req["ci"]
        cls.persona = cls.req["persona"]
        cls.full = cls.bt.run(cls.ci, persona=cls.persona)
        cls.rng = random.Random(SEED)
        cls.states = sorted(te.gateway.state_codes())

    def test_full_run_ok_every_check_passes_strict_json(self):
        self.assertEqual(self.full["status"], "ok", self.full.get("error"))
        self.assertEqual(self.full["engine_status"], "ok")
        self.assertTrue(all(c["pass"] for c in self.full["checks"]))
        json.dumps(strip_internal(self.full), allow_nan=False)

    def test_window_counts_follow_from_the_records_coverage(self):
        span = self.full["coverage"]["months"]
        for L in windows.LENGTHS_YEARS:
            if 12 * L <= span:
                self.assertEqual(self.full["rolling"][f"{L}y"]["windows"], span - 12 * L + 1)
                self.assertEqual(len(self.full["nonoverlapping"][f"{L}y"]), span // (12 * L))

    def test_buy_and_hold_gross_is_the_product_of_returns(self):
        book, err = intake.read(self.ci, self.P, persona=self.persona)
        self.assertIsNone(err)
        f, l = self.bt._coverage(book)[0]
        s = sim.simulate(book, self.P, f, l, "gross", "none")
        exp = 0.0
        for p in book.positions():
            r = self.P.ret[self.P.idx[p.source[1]]] if p.source[0] == "panel" else (self.P.deposit[p.source[1]] if p.source[0] == "deposit" else self.P.rf)
            exp += p.value * np.prod(1 + r[f:l + 1])
        self.assertAlmostEqual(s.values[-1] / exp, 1.0, places=10)

    def test_record_runs_with_a_tax_profile_for_a_client_nobody_listed(self):
        rec = copy.deepcopy(self.ci)
        rec["persona_id"] = "NOT_A_REFERENCE_PERSONA_%d" % self.rng.randrange(10 ** 6)
        prof = gen.household(self.rng, self.states)
        r = self.bt.run(rec, tax_profile=prof)
        self.assertEqual(r["status"], "ok", (prof, r.get("error")))
        self.assertEqual(r["household_source"], "tax_profile")
        self.assertEqual(self.bt.run(rec)["error"]["code"], "persona_unknown")

    def test_late_start_product_inside_a_ci(self):
        hid, _ = self.rng.choice(panel_holdings(self.ci, self.P))
        late = self.rng.choice(gen.late_starters(self.P))
        rec = copy.deepcopy(self.ci)
        set_series(rec, hid, late)
        r = self.bt.run(rec, persona=self.persona, settings={"proxy_run": True})
        self.assertEqual(r["status"], "ok", r.get("error"))
        first = max(self.P.coverage(late)[0], self.P.month_idx[self.full["coverage"]["first"]])
        self.assertEqual(r["coverage"]["first"], self.P.months[first])
        span = r["coverage"]["months"]
        self.assertEqual({x.get("length_years") for x in r["refused_windows"]} - {None}, {L for L in windows.LENGTHS_YEARS if 12 * L > span})
        pr = r["proxy_run"]
        self.assertIn(pr["status"], ("ok", "refused"))
        if pr["status"] == "ok":
            self.assertTrue(pr["label"].startswith("PROXY RUN"))
            self.assertEqual(pr["window"]["start"], self.full["coverage"]["first"])
            self.assertEqual([x["product"] for x in pr["proxies"]], [late])

    def test_run_pair_uses_the_months_both_cover(self):
        hid, _ = self.rng.choice(panel_holdings(self.ci, self.P))
        late = self.rng.choice(gen.late_starters(self.P))
        rec = copy.deepcopy(self.ci)
        set_series(rec, hid, late)
        a, b, c = self.bt.run_pair(self.ci, rec, persona=self.persona)
        self.assertEqual(c["status"], "ok", c.get("error"))
        self.assertEqual(a["full_period"]["window"], b["full_period"]["window"])
        self.assertEqual(a["full_period"]["window"]["start"], max(self.full["coverage"]["first"], self.P.months[self.P.coverage(late)[0]]))
        self.assertEqual(self.bt.compare(self.full, b)["error"]["code"], "different_months")

    def test_gateway_pi_record_pays_the_proposed_fee_only_where_it_applies(self):
        req = copy.deepcopy(self.req)
        req["pis"] = [self.rng.choice(req["pis"])]
        req["options"]["record"] = True
        ans = te.gateway.price(req)
        rec = ans["results"][0]["result"]["post_transition_record"]
        ci, pi, c = self.bt.run_pair(self.ci, rec, persona=self.persona)
        self.assertEqual(c["status"], "ok", c.get("error"))
        charged = {f.split(":")[0] for f in c["fees"]["pi_fee_flags"]}
        expect = {a["account_id"] for a in rec["accounts"] if (a.get("advisory_fee") or {}).get("rate") is None
                  and a.get("scope", "in_scope") == "in_scope" and a["account_type"] in intake.FEE_ELIGIBLE}
        self.assertEqual(charged, expect)
        self.assertEqual(bool(expect), pi["full_period"]["money"]["advisory_and_contract_fees"] > 0)
        for f in c["fees"]["pi_fee_flags"]:
            self.assertIn(f"{PROPOSED_FEE['base']:.2%}", f)
        self.assertAlmostEqual(c["transition_cost"]["amount"], max(0.0, self.ci["total_value"] - rec["total_value"]), places=2)
        wf = c["waterfall"]
        self.assertAlmostEqual(sum(s["amount"] for s in wf[:-1]), wf[-1]["amount"], places=1)
        self.assertAlmostEqual(wf[-1]["amount"], c["after_tax_end"]["difference"], places=1)


@unittest.skipUnless((ROOT.parent / "transition_engine" / "external" / "Strategy" / "generator").exists(), "optimiser team's generator not set up")
class OptimiserGenerator(unittest.TestCase):
    """CI records from the optimiser team's generator (CI schema, legacy fields upgraded)"""

    def test_generated_ci_records(self):
        sys.path.insert(0, str(TE_TESTS))
        import gen_v2
        bt = Backtester()
        rng = random.Random(SEED)
        ok = 0
        seeds = [rng.randrange(10 ** 6) for _ in range(4)]
        for seed in seeds:
            case = gen_v2.make(seed)
            res = bt.run(case["ci"], persona=case["persona"], settings={"upgrade_legacy_ci": True, "walk_forward": None})
            self.assertIn(res["status"], ("ok", "refused"), (seed, res.get("error")))
            if res["status"] == "ok":
                ok += 1
                self.assertTrue(all(c["pass"] for c in res["checks"]), (seed, res["checks"]))
                json.dumps(strip_internal(res), allow_nan=False)
            else:
                self.assertIn(res["error"]["code"], ("needs_input", "no_common_data", "record_invalid"), seed)
        self.assertGreaterEqual(ok, 2, seeds)


if __name__ == "__main__":
    unittest.main()
