""" (21 Nov 2026): typed retirement streams, the state's retirement-income exclusion, the own-tax-base approximation and the CT / MN / CO Social Security worksheets in the retirement adapter. New file."""
import json
import pathlib
import sys
import unittest
from decimal import Decimal

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from retirement import engine as E                       # noqa: E402
from retirement import state_social_security as SSS      # noqa: E402
from retirement import tax_real                           # noqa: E402
from test_state_social_security import CASE1, facts       # noqa: E402

D = Decimal


def make8(state, **settings):
    persona = E.load_json(CASE1)
    base = {"tax_part": "real", "last_age": 100, "state_social_security": "subtract"}
    base.update(settings)
    rt = tax_real.RealTax(persona, E.load_settings(base))
    rt.persona["household"]["state"] = state
    return rt


class Streams(unittest.TestCase):
    def test_stream_helper_adds_by_kind_and_owner(self):
        f = {}
        E._stream(f, "private_pension", "primary", 100.0)
        E._stream(f, "private_pension", "primary", 50.0)
        E._stream(f, "ira", "joint", 10.0)
        E._stream(f, None, "primary", 99.0)
        E._stream(f, "annuity", "spouse", 0.0)
        self.assertEqual(f["retirement_streams"], {"private_pension": {"primary": 150.0}, "ira": {"household": 10.0}})

    def test_the_sponsor_decides_the_kind(self):
        k = E._other_income_kind
        self.assertEqual(k({"type": "pension", "sponsor_type": "federal"}), "government_pension")
        self.assertEqual(k({"type": "pension", "sponsor_type": "state_local_government"}), "government_pension")
        self.assertEqual(k({"type": "pension", "sponsor_type": "military"}), "military_pension")
        self.assertEqual(k({"type": "pension", "sponsor_type": "private"}), "private_pension")
        self.assertEqual(k({"type": "pension", "sponsor_type": None}), "private_pension")
        self.assertIsNone(k({"type": "pension", "sponsor_type": "railroad"}))
        self.assertIsNone(k({"type": "annuity"}))                          # not told apart from a commercial annuity: not typed
        self.assertIsNone(k({"type": "rental"}))

    def test_frozen_thresholds_scale_the_streams_with_the_price_level(self):
        seen = {}

        def tax_fn(n):
            seen.update(n)
            return {"total": 0.0, "state_tax": None, "detail": {}}
        f = facts()
        f["retirement_streams"] = {"ira": {"primary": 1000.0}}
        for k in E.DOLLAR_FACTS:
            f.setdefault(k, 0.0)
        E._tax_in_nominal_dollars(tax_fn, f, 1.25)
        self.assertEqual(seen["retirement_streams"], {"ira": {"primary": 1250.0}})
        self.assertEqual(f["retirement_streams"], {"ira": {"primary": 1000.0}})                  # the input is not changed

    def test_the_cache_does_not_confuse_two_sets_of_streams(self):
        rt = make8("IL")
        a = rt(facts(retirement_streams={"ira": {"primary": 20000.0}}))
        b = rt(facts())
        self.assertLess(a["state_tax"], b["state_tax"])


class ThroughTheEngine(unittest.TestCase):
    """the whole projection: a persona pension and the draws from the accounts arrive in the yearly facts as typed streams"""
    def test_the_facts_of_a_year_carry_typed_streams(self):
        import copy
        import retirement
        from test_engine import load, flat_market
        p, c = load("case_1_single_retiree", income=False)
        p = copy.deepcopy(p)
        p["retirement"]["other_income"] = [{"type": "pension", "owner": "primary", "annual_amount": 12000.0, "start_age": 60.0, "end_age": None, "inflation_indexed": False, "taxable_fraction": 1.0,
                                           "after_tax_basis": 0.0, "source_state": None, "foreign_source_country": None, "sponsor_type": "federal", "material_participation": None,
                                           "personal_use_days": None, "qualified": True, "state_exempt": False, "withholding": 0.0}]
        seen = []
        orig = E._no_tax

        def spy(f):
            seen.append({k: {o: v for o, v in d.items()} for k, d in f.get("retirement_streams", {}).items()})
            return orig(f)
        E._no_tax = spy
        try:
            retirement.project(p, c, {"tax_part": "none", "last_age": 82}, flat_market())
        finally:
            E._no_tax = orig
        self.assertTrue(seen)
        first = [x for x in seen if x][0]
        self.assertAlmostEqual(first["government_pension"]["primary"], 12000.0, places=4)         # a federal pension, taxed in full
        self.assertTrue(any("ira" in x for x in seen), "the draws and required distributions of a tax-deferred account are typed ira")
        self.assertFalse(any("private_pension" in x for x in seen), "a persona pension is the only private_pension; this one is federal")


class Exclusion(unittest.TestCase):
    def test_illinois_excludes_the_ira_income_at_its_flat_rate(self):
        streams = {"ira": {"primary": 20000.0}}
        on = make8("IL")._compute(facts(retirement_streams=streams))
        off = make8("IL", state_retirement_exclusion="off")._compute(facts(retirement_streams=streams))
        self.assertAlmostEqual(off["state_tax"] - on["state_tax"], 20000 * 0.0495, places=2)
        self.assertEqual(float(on["detail"]["state_retirement_exclusion"]), 20000.0)
        self.assertIsNone(off["detail"]["state_retirement_exclusion"])

    def test_no_streams_means_nothing_changes(self):
        for st in ("IL", "OR", "TX"):
            a = make8(st)._compute(facts())
            b = make8(st, state_retirement_exclusion="off")._compute(facts())
            self.assertEqual(a["state_tax"], b["state_tax"], st)

    def test_the_setting_is_checked(self):
        with self.assertRaises(ValueError):
            make8("IL", state_retirement_exclusion="maybe")
        with self.assertRaises(ValueError):
            make8("IL", state_own_base_approximation="maybe")


class OwnBase(unittest.TestCase):
    def test_mississippi_is_refused_when_off_and_approximated_when_on(self):
        off = make8("MS", state_own_base_approximation="off")._compute(facts())
        self.assertIsNone(off["state_tax"])
        rt = make8("MS")
        on = rt._compute(facts())
        self.assertIsNotNone(on["state_tax"])
        self.assertTrue(on["detail"]["state_own_base_approximation"])
        self.assertTrue(any("own form lines" in n for n in rt.notes))

    def test_mississippi_excludes_ira_income_at_59_and_a_half(self):
        streams = {"ira": {"primary": 20000.0}}
        on = make8("MS")._compute(facts(retirement_streams=streams))
        none = make8("MS", state_retirement_exclusion="off")._compute(facts(retirement_streams=streams))
        self.assertAlmostEqual(none["state_tax"] - on["state_tax"], 488.0, places=2)      # the base falls from 22,200 to 2,200: only the part above Mississippi's 10,000 zero bracket (12,200) is taxed at 4 percent

    def test_pennsylvania_at_79_is_computed_since_v9_because_the_table_says_it_has_no_age_allowance(self):
        rt = make8("PA")
        r = rt._compute(facts())
        self.assertIsNotNone(r["state_tax"])
        self.assertFalse(any("age65_or_blind_allowance_unavailable" in n for n in rt.notes))

    def test_other_states_are_not_flagged(self):
        r = make8("OR")._compute(facts())
        self.assertFalse(r["detail"]["state_own_base_approximation"])


class Worksheets(unittest.TestCase):
    def test_the_functions_are_the_tax_engines_text(self):
        mine = (ROOT / "retirement" / "state_social_security.py").read_text(encoding="utf-8")
        theirs = (ROOT / "tax_engine" / "annual_tax" / "state_tax" / "ss_worksheets.py").read_text(encoding="utf-8")
        body = theirs[theirs.index("def _d(x):"):].rstrip()
        self.assertIn(body, mine)

    def test_the_lookup_equals_the_tax_engines_compiled_file(self):
        compiled = json.loads((ROOT / "tax_engine" / "annual_tax" / "state_tax" / "data" / "state_social_security_rules_2026.json").read_text(encoding="utf-8"))["states"]

        def num(x):
            return {k: D(str(v)) for k, v in x.items()}
        ct, mn, co = SSS.treatment("CT"), SSS.treatment("MN"), SSS.treatment("CO")
        self.assertEqual((ct["action"], mn["action"], co["action"]), (compiled["CT"]["action"], compiled["MN"]["action"], compiled["CO"]["action"]))
        self.assertEqual(ct["limits"], num(compiled["CT"]["limits"]))
        self.assertEqual(mn["thresholds"], num(compiled["MN"]["thresholds"]))
        self.assertEqual(mn["alternative_base"], num(compiled["MN"]["alternative_base"]))
        self.assertEqual(mn["alternative_max"], num(compiled["MN"]["alternative_max"]))
        self.assertEqual(co["age_55_64_limits"], num(compiled["CO"]["age_55_64_limits"]))
        self.assertEqual(D(str(co["cap_above_limit"])), D(compiled["CO"]["cap_above_limit"]))
        self.assertEqual(mn["constants"], compiled["MN"]["constants"])

    def test_the_two_implementations_agree_on_a_grid(self):
        sys.path.insert(0, str(ROOT / "tax_engine"))
        from annual_tax.state_tax import ss_worksheets as W
        compiled = json.loads((ROOT / "tax_engine" / "annual_tax" / "state_tax" / "data" / "state_social_security_rules_2026.json").read_text(encoding="utf-8"))["states"]
        n = 0
        for filing in ("single", "mfj", "mfs", "hoh", "qss"):
            for agi in (30000, 74999, 75000, 86410, 99999, 100000, 110780, 140000, 400000):
                for taxable, benefits in ((0, 0), (1000, 1200), (25500, 30000), (40000, 47000)):
                    prov = D(agi) - D(taxable) + D(benefits) / 2
                    base = D(32000) if filing == "mfj" else D(25000)
                    for key, fn_new, fn_old, args_new, args_old in (
                        ("CT", W.connecticut, SSS.connecticut, (filing, D(benefits), D(taxable), D(agi), prov, base), None),
                        ("MN", W.minnesota, SSS.minnesota, (filing, D(taxable), D(agi), prov), None),
                        ("CO", W.colorado, SSS.colorado, (filing, D(taxable), D(agi), [60]), None),
                    ):
                        self.assertEqual(fn_new(compiled[key], *args_new), fn_old(SSS.treatment(key), *args_new), (key, filing, agi, taxable))
                        n += 1
        self.assertGreater(n, 500)


if __name__ == "__main__":
    unittest.main()
