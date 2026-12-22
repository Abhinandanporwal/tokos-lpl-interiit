"""Collectibles ("28% rate gain") in the transition engine (18 Nov 2026, D155). 26 USC 1(h): a LONG-TERM gain on a collectible is taxed at the ordinary rate but never above 28%.

HAND-WORKED, 2026 single (frozen reference/tax_params_2026.csv): brackets 10% to 12,400; 12% to 50,400; 22% to 105,700; 24% to 201,775; 32% to 256,225; 35% above; 0% gain limit 49,450; 15% limit 545,500.
Ordinary tax on 201,775 = 1,240 + 4,560 + 12,166 + 23,058 = 41,024.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

from transition import collectibles  # noqa: E402
from transition.taxmodel import Baseline, Events, TaxParams, marginal, marginal_rates4, tax  # noqa: E402

TP = TaxParams()


def single(ordinary, **kw):
    return Baseline(fs="single", state="TX", age=40.0, ordinary=ordinary, deduction=0.0, **kw)


class TheRate(unittest.TestCase):
    def test_the_cap_comes_from_the_separate_params_file(self):
        self.assertEqual(TP.const[("collectibles_max_rate", "all")], 0.28)

    def test_a_collectible_gain_above_the_24_percent_band_is_taxed_at_the_cap_not_at_the_gain_rate(self):
        # 200,000 ordinary + a 50,000 long-term collectible gain: taxable income 250,000.
        # regular rates on 201,775 (the top of the 24% band) = 41,024; the other 48,225 at the 28% cap = 13,503; NIIT 3.8% of 50,000 = 1,900
        t = tax(TP, single(200000.0), Events(lt=50000.0, coll=50000.0))
        self.assertAlmostEqual(t["fed_ordinary"], 41024.0, places=2)
        self.assertAlmostEqual(t["fed_preferential"], 0.28 * (250000.0 - 201775.0), places=2)           # 13,503
        self.assertAlmostEqual(t["fed_ordinary"] + t["fed_preferential"], 54527.0, places=2)
        self.assertAlmostEqual(t["niit"], 1900.0, places=2)
        self.assertAlmostEqual(t["collectibles_28pct_gain"], 50000.0, places=2)

    def test_the_same_gain_not_flagged_is_taxed_at_fifteen_percent(self):
        t = tax(TP, single(200000.0), Events(lt=50000.0))               # no collectible: 200,000 ordinary = 40,598; 50,000 at 15% = 7,500
        self.assertAlmostEqual(t["fed_ordinary"] + t["fed_preferential"], 40598.0 + 7500.0, places=2)    # 48,098
        self.assertEqual(t["collectibles_28pct_gain"], 0.0)

    def test_flagging_costs_6429_dollars_on_that_gain(self):
        a = marginal(TP, single(200000.0), Events(lt=50000.0, coll=50000.0))
        b = marginal(TP, single(200000.0), Events(lt=50000.0))
        self.assertAlmostEqual((a["fed_ordinary"] + a["fed_preferential"]) - (b["fed_ordinary"] + b["fed_preferential"]), 54527.0 - 48098.0, places=2)      # 6,429
        self.assertAlmostEqual(a["niit"], b["niit"], places=6)           # the NIIT does not care which kind of gain it is

    def test_28_percent_is_a_cap_not_a_flat_rate(self):
        # 20,000 ordinary + a 10,000 collectible gain: all taxable income (30,000) is inside the 12% band, so the gain is taxed at 12%, not 28%
        t = tax(TP, single(20000.0), Events(lt=10000.0, coll=10000.0))
        self.assertAlmostEqual(t["fed_ordinary"], 1240.0 + 0.12 * (30000.0 - 12400.0), places=2)         # 3,352
        self.assertAlmostEqual(t["fed_preferential"], 0.0, places=2)
        plain = tax(TP, single(20000.0), Events(lt=10000.0))             # the same gain not flagged sits in the 0% zone
        self.assertAlmostEqual(plain["fed_ordinary"] + plain["fed_preferential"], 1240.0 + 0.12 * (20000.0 - 12400.0), places=2)     # 2,152
        self.assertAlmostEqual(t["fed_ordinary"] + t["fed_preferential"] - (plain["fed_ordinary"] + plain["fed_preferential"]), 1200.0, places=2)

    def test_a_short_term_loss_reduces_the_28_percent_gain(self):
        # short-term -20,000 against a 50,000 long-term collectible gain: 30,000 net long-term gain, all of it a collectible
        t = tax(TP, single(200000.0), Events(st=-20000.0, lt=50000.0, coll=50000.0))
        self.assertAlmostEqual(t["collectibles_28pct_gain"], 30000.0, places=2)

    def test_a_collectible_loss_leaves_no_28_percent_gain(self):
        # long-term: collectibles -30,000, other +40,000 (net +10,000): nothing is a collectible gain, the 10,000 is taxed as a plain long-term gain
        t = tax(TP, single(200000.0), Events(lt=10000.0, coll=-30000.0))
        self.assertEqual(t["collectibles_28pct_gain"], 0.0)
        plain = tax(TP, single(200000.0), Events(lt=10000.0))
        self.assertAlmostEqual(t["fed_ordinary"] + t["fed_preferential"], plain["fed_ordinary"] + plain["fed_preferential"], places=6)

    def test_no_collectible_is_bit_identical_to_the_old_arithmetic(self):
        for o, lt in ((50000.0, 20000.0), (300000.0, 90000.0), (10000.0, 5000.0)):
            a = tax(TP, single(o), Events(lt=lt))
            b = tax(TP, single(o), Events(lt=lt, coll=0.0))
            self.assertEqual(a["total"], b["total"])

    def test_the_total_never_exceeds_the_regular_tax_on_all_taxable_income(self):
        for o, g in ((20000.0, 10000.0), (0.0, 30000.0), (100000.0, 80000.0), (500000.0, 90000.0), (60000.0, 5000.0)):
            t = tax(TP, single(o), Events(lt=g, coll=g))
            ti = o + g
            self.assertLessEqual(t["fed_ordinary"] + t["fed_preferential"], TP.fed_ordinary(ti, "single") + 1e-6, (o, g))

    def test_the_marginal_rate_per_dollar_of_a_collectible_gain(self):
        # 300,000 ordinary: the next ordinary dollar is at 35%; a collectible dollar is capped at 28%; a plain long-term gain dollar is at 15%; the NIIT adds 3.8% to both gain kinds
        rs, rl, ro, rc = marginal_rates4(TP, single(300000.0), 0.0, 50000.0, coll=0.0)       # at a point with 50,000 of plain long-term gain (away from the kink at zero)
        self.assertAlmostEqual(rl, 0.15 + 0.038, places=6)               # taxable income 350,000 is below the 15% limit (545,500): a plain long-term gain dollar is at 15%
        self.assertAlmostEqual(rc, 0.28 + 0.038, places=6)
        self.assertAlmostEqual(ro, 0.35, places=6)


class Classification(unittest.TestCase):
    def test_the_record_wins_over_the_list(self):
        h = {"product_ref": {"ticker": "GLD"}, "tax_flags": {"collectible": False}}
        self.assertEqual(collectibles.classify(h), (False, None))
        h = {"product_ref": {"ticker": "VTI"}, "tax_flags": {"collectible": True}}
        self.assertEqual(collectibles.classify(h), (True, None))          # stated by the record: no team assumption involved

    def test_a_silent_record_uses_the_list_and_says_it_is_a_team_assumption(self):
        h = {"product_ref": {"ticker": "GLD"}, "tax_flags": {"collectible": None}}
        yes, flag = collectibles.classify(h)
        self.assertTrue(yes)
        self.assertIn("collectibles_classification_is_a_team_assumption", flag)
        self.assertIn("documented", flag)

    def test_an_unknown_ticker_or_an_untagged_fund_is_not_a_collectible(self):
        for t in ("VTI", "PSLV", "DBC", "PDBC", None, "ZZZZ"):
            self.assertEqual(collectibles.classify({"product_ref": {"ticker": t}, "tax_flags": {"collectible": None}}), (False, None), t)

    def test_the_evidence_levels_can_be_narrowed(self):
        h = {"product_ref": {"ticker": "IAU"}, "tax_flags": {"collectible": None}}
        self.assertTrue(collectibles.classify(h)[0])                                                   # product_type_only: on by default
        self.assertFalse(collectibles.classify(h, levels=("documented",))[0])
        self.assertTrue(collectibles.classify({"product_ref": {"ticker": "GLD"}, "tax_flags": {"collectible": None}}, levels=("documented",))[0])


class EndToEnd(unittest.TestCase):
    """A priced client. HAND-WORKED: single TX client, wages 90,000, standard deduction 16,100, taxable income 73,900 (regular tax 10,970; the 22% band runs to 105,700). A GLD lot of 100,000 with a basis of 50% is
    half sold: every dollar of gain sits between 73,900 and 105,700, so the collectible gain is taxed at the regular 22%, not at the 15% a plain long-term gain would get."""
    @classmethod
    def setUpClass(cls):
        import catalogue as C
        from dashboard import runner
        from transition.engine import cost, prepare
        from transition.model import Config
        from transition.verify import verify
        cls.C, cls.Config, cls.tables = C, Config, runner.tables()
        cls.cost, cls.prepare, cls.verify = staticmethod(cost), staticmethod(prepare), staticmethod(verify)         # plain functions kept on the class must not become bound methods

    def run_client(self, ticker="GLD", flag="unset", cfg=None, record=False):
        C = self.C
        p = C.persona("P17", state="TX", income=90000)
        ci = C.ci_of(p, [C.taxable("A1", [(ticker, [(100000.0, 0.5, 900)])])])
        if flag != "unset":
            ci["accounts"][0]["holdings"][0]["tax_flags"]["collectible"] = flag
        prep = self.prepare(ci, p, [], cfg or self.Config(), tables=self.tables)
        self.assertIsNone(prep.error)
        w = C.w(**{ticker: 0.5, "AGG": 0.5})
        r = self.cost(prep, w, bands=False, record=record)
        self.assertEqual(r["status"], "ok")
        return prep, w, r

    @staticmethod
    def sold(r):
        return sum((r["plan"].get("sells") or {}).values())

    def test_a_gold_lot_is_taxed_at_the_ordinary_rate_not_the_gain_rate(self):
        prep, w, r = self.run_client("GLD")
        gain = 0.5 * self.sold(r)
        self.assertGreater(gain, 20000.0)
        self.assertLess(gain, 31800.0)                                                        # inside the 22% band, so the cap (28%) does not bind
        self.assertAlmostEqual(r["by_category"]["tax_federal_ordinary"], 0.22 * gain, delta=0.05)
        self.assertAlmostEqual(r["by_category"].get("tax_federal_capital_gain", 0.0), 0.0, delta=0.05)
        self.assertTrue(any("collectibles_classification_is_a_team_assumption" in f for f in r["flags"]), r["flags"])

    def test_the_same_client_with_a_plain_fund_is_taxed_at_fifteen_percent(self):
        prep, w, r = self.run_client("VTI")
        gain = 0.5 * self.sold(r)
        self.assertAlmostEqual(r["by_category"]["tax_federal_capital_gain"], 0.15 * gain, delta=0.05)
        self.assertFalse(any("collectibles_classification" in f for f in r["flags"]))

    def test_switching_the_rule_off_gives_the_old_number(self):
        prep, w, r = self.run_client("GLD", cfg=self.Config(collectibles=False))
        gain = 0.5 * self.sold(r)
        self.assertAlmostEqual(r["by_category"]["tax_federal_capital_gain"], 0.15 * gain, delta=0.05)

    def test_the_record_can_say_a_fund_is_not_a_collectible_and_the_list_then_does_not_apply(self):
        prep, w, r = self.run_client("GLD", flag=False)
        gain = 0.5 * self.sold(r)
        self.assertAlmostEqual(r["by_category"]["tax_federal_capital_gain"], 0.15 * gain, delta=0.05)

    def test_the_record_can_say_a_fund_is_a_collectible_and_no_team_assumption_is_involved(self):
        prep, w, r = self.run_client("VTI", flag=True)
        gain = 0.5 * self.sold(r)
        self.assertAlmostEqual(r["by_category"]["tax_federal_ordinary"], 0.22 * gain, delta=0.05)
        self.assertFalse(any("collectibles_classification" in f for f in r["flags"]))

    def test_the_independent_verifier_agrees(self):
        prep, w, r = self.run_client("GLD")
        v = self.verify(prep, w, r)
        v5 = [c for c in v["checks"] if c["id"] == "V5"][0]
        self.assertTrue(v5["ok"], v5["rows"])
        self.assertIn("collectibles", v5["formula"])
        self.assertTrue(v["ok"], [c["title"] for c in v["checks"] if not c["ok"]])

    def test_the_per_lot_tax_slope_the_solver_uses_is_the_collectible_one(self):
        from transition import solve
        prep, w, r = self.run_client("GLD")
        P = prep.state
        self.assertTrue(solve.has_collectibles(P))
        rs, rl, ro, rc = solve.rates4(P, 0.0, 40000.0, 0.0, 0.0, 0.0, 10000.0)               # 30,000 of plain long-term gain and 10,000 of collectible gain (away from the kink where the plain part is zero)
        self.assertAlmostEqual(rl, 0.15, places=6)                                            # a plain long-term gain dollar: 15%
        self.assertAlmostEqual(rc, 0.22, places=6)                                            # a collectible dollar: the regular 22% (taxable income stays inside that band, so the 28% cap does not bind)
        prep2, _, _ = self.run_client("VTI")
        self.assertFalse(solve.has_collectibles(prep2.state))
        rs2, rl2, ro2, rc2 = solve.rates4(prep2.state, 0.0, 10000.0, 0.0, 0.0, 0.0, 0.0)
        self.assertEqual(rc2, rl2)

    def test_a_holding_bought_by_the_plan_is_marked_in_the_post_transition_record(self):
        from transition import collectibles as K
        C = self.C
        p = C.persona("P17", state="TX", income=90000)
        ci = C.ci_of(p, [C.taxable("A1", [("VTI", [(100000.0, 0.9, 900)])])])
        prep = self.prepare(ci, p, [], self.Config(), tables=self.tables)
        r = self.cost(prep, C.w(VTI=0.5, GLD=0.5), bands=False, record=True)
        self.assertEqual(r["status"], "ok")
        holds = [h for a in r["post_transition_record"]["accounts"] for h in a["holdings"]]
        gld = [h for h in holds if (h["product_ref"] or {}).get("ticker") == "GLD"]
        self.assertTrue(gld)
        self.assertTrue(all(h["tax_flags"]["collectible"] is True for h in gld))
        vti = [h for h in holds if (h["product_ref"] or {}).get("ticker") == "VTI"]
        self.assertTrue(all(h["tax_flags"]["collectible"] is None for h in vti))
        notes = [x for x in r["post_transition_record"]["provenance"] if "tax_flags.collectible" in x.get("note", "")]
        self.assertTrue(notes and K.assumption_code() in notes[0]["note"], notes)
        self.assertEqual(notes[0]["source_type"], "team_assumption")


class OneSourceOfTruth(unittest.TestCase):
    TAX_FILE = os.path.join(HERE, "..", "..", "..", "tax_engine", "annual_tax_engine_v2", "annual_tax", "collectibles_tags.py")

    def test_the_list_equals_the_annual_tax_engines_list(self):
        if not os.path.exists(self.TAX_FILE):
            self.skipTest("the annual tax engine copy is not next to this engine")
        import importlib.util
        spec = importlib.util.spec_from_file_location("tax_collectibles_tags", self.TAX_FILE)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        self.assertEqual(json.loads(json.dumps(m.TAGS, sort_keys=True)), json.loads(json.dumps(collectibles.tags(), sort_keys=True)))
        self.assertEqual(m.ASSUMPTION["code"], collectibles.assumption_code())


if __name__ == "__main__":
    unittest.main()
