"""RE-168: the equilibrium averages (cash + beta x the market premium, on the path generator's own paths) are the default table.

Run from the project folder:  python -B -m unittest tests.test_equilibrium -v
"""
import json
import math
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from retirement import equilibrium as EQ, path_generator as G, price_models  # noqa: E402


def cfg():
    return json.loads((ROOT / "config" / "fixed_rates.json").read_text(encoding="utf-8"))


class Equilibrium(unittest.TestCase):
    def test_it_is_the_default_everywhere(self):
        self.assertEqual(G.DEFAULTS["return_table"], "equilibrium")
        s = json.loads((ROOT / "config" / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(s["return_table"], "equilibrium")
        self.assertEqual(price_models.table_values("equilibrium"), cfg()["equilibrium_real_return"])

    def test_the_table_was_built_on_the_calibration_in_use(self):
        self.assertEqual(cfg()["_equilibrium"]["calibration_sha256"], G.load_calibration()["meta"]["sha256"],
                         "calibration changed: run python -B tools/build_equilibrium_returns.py")

    def test_the_table_obeys_its_rule_and_its_anchors(self):
        c = cfg()
        rr, meta = c["equilibrium_real_return"], c["_equilibrium"]
        self.assertEqual(EQ.check(rr, meta["detail"], meta), [])
        self.assertEqual(rr[EQ.MARKET], c["real_return"][EQ.MARKET])        # anchor: RE-36a
        self.assertEqual(rr[EQ.CASH], c["real_return"][EQ.CASH])            # anchor: RE-36e
        for f, src in EQ.FOLLOWERS.items():
            self.assertEqual(rr[f], rr[src])
        d = meta["detail"]
        # paid for market risk only: a higher beta never gives a lower arithmetic average
        order = sorted((x for x in d if "follows" not in d[x]), key=lambda x: d[x]["beta"])
        for a, b in zip(order, order[1:]):
            self.assertLessEqual(d[a]["arithmetic"], d[b]["arithmetic"] + 1e-9, (a, b))
        # volatility drag: compound never above arithmetic
        for x in d:
            self.assertLessEqual(d[x]["compound"], d[x]["arithmetic"] + 1e-12, x)

    def test_rebuilding_gives_the_stored_table(self):
        c = cfg()
        meta = c["_equilibrium"]
        res = EQ.build(meta["anchors"]["market_compound_real"], meta["anchors"]["cash_compound_real"], meta["months"], meta["paths"], meta["seed"])
        v4 = set(c.get("arithmetic_anchor") or {}) | {"gold_and_commodities"}          #: gold and crypto follow path generator, not the CAPM build
        for k, v in res["real_return"].items():
            if k in v4:
                continue
            self.assertAlmostEqual(v, c["equilibrium_real_return"][k], places=6, msg=k)
        self.assertEqual(c["equilibrium_real_return"]["gold_and_commodities"], c["real_return"]["gold_and_commodities"])     #: gold 1.0% compound (RE-145)
        self.assertIsNone(c["equilibrium_real_return"]["crypto"])                                                     #: crypto = cash, arithmetic (RE-146)

    def test_paths_compound_to_the_table_and_say_which_table(self):
        s = G.generate_monthly(24, 2, 1, {"volatility_scale": 0.0})
        rr = price_models.resolve_anchors(price_models.table_values("equilibrium"), cfg(), "equilibrium")        #: crypto resolved to cash (with no volatility arithmetic = compound)
        for c in s["class_return"][0][0]:
            g = math.prod(1 + s["class_return"][1][m][c] for m in range(12)) - 1
            self.assertAlmostEqual(g, rr[c], places=12, msg=c)
        self.assertTrue(any("RE-168" in n for n in s["notes"]))
        self.assertFalse(any("another calibration" in n for n in s["notes"]))

    def test_the_old_tables_stay_available(self):
        for t in ("borrowed_long_run", "ten_year_window"):
            s = G.generate_monthly(12, 1, 1, {"volatility_scale": 0.0, "return_table": t})
            rr = price_models.table_values(t)
            g = math.prod(1 + s["class_return"][0][m]["us_large_cap"] for m in range(12)) - 1
            self.assertAlmostEqual(g, rr["us_large_cap"], places=12)
        with self.assertRaises(ValueError):
            G.generate_monthly(12, 1, 1, {"return_table": "nope"})


if __name__ == "__main__":
    unittest.main()
