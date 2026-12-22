""" (1 Dec 2026): a surrender of an INDEXED annuity inside a crediting term.
  1. the insurer's QUOTED cash surrender value (CI 0.1.2 `account_facts.annuity.interim_surrender_value`) is the amount received: charge = stated value - quote, the checks pass, the result stays trusted;
  2. a quote that is zero or ABOVE the stated value is refused with a flag and the schedule estimate stands (no negative exit cost);
  3. without a quote: the amount received stays priced on the stated value; the RANGE (`interim_range`) reports what it would be if the index move since the term start were credited today, never inside the cost;
     no credit accrued (the index is below the term start) -> no range and an info flag; no issue date or no index data -> nothing is invented;
  4. the term start is the latest anniversary of the issue date that is a multiple of the term; a RILA buffer shows a loss beyond the buffer as the low end.
Needs the synthetic annuity package for the parts that price an indexed contract (LPL_ANNUITY_SYNTH_PKG and LPL_ANNUITY_SYNTH_DATA_ROOT; skipped otherwise). The quote part also runs without it.
Run: python -m unittest test_interim_value   (from the tests folder, PYTHONPATH=../src)"""
import copy
import datetime as dt
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import gen  # noqa: E402,F401   (gen.py takes the package variables out of the environment for the legacy tests of the folder: they are read back from gen.SYNTH_ENV, as test_new_annuities does)
from transition import annuity_exit, gateway, synth_link  # noqa: E402

KEEP = {k: gen.SYNTH_ENV.get(k) or os.environ.get(k) for k in ("LPL_ANNUITY_SYNTH_PKG", "LPL_ANNUITY_SYNTH_DATA_ROOT")}
HAVE = all(KEEP.values())


def package_on(on):
    for k, v in KEEP.items():
        if on and v:
            os.environ[k] = v
        else:
            os.environ.pop(k, None)
    synth_link.reset()
CI = json.load(open(os.path.join(HERE, "fixtures_interim", "ci_fia_t08.json"), encoding="utf-8"))
PERSONA = json.load(open(os.path.join(HERE, "fixtures_interim", "persona_cl052.json"), encoding="utf-8"))
HOLD = "H022"
VALUE = 137676.0


def annuity_of(ci):
    return next(a["account_facts"]["annuity"] for a in ci["accounts"] if a["account_facts"].get("annuity"))


def price(ci):
    ans = gateway.price({"ci": ci, "persona": PERSONA, "pi": {"weights": {"VTI": 0.5, "VXUS": 0.2, "BND": 0.3}}, "annuity": "surrender_all", "options": {"record": True}})
    r = (ans.get("results") or [{}])[0]
    return r, (r.get("result") or {})


def exit_lines(res):
    return {x["category"]: x["amount_usd"] for x in (res.get("ledger") or []) if x.get("scope") == HOLD and x["category"] in ("surrender_charge", "bonus_recapture", "market_value_adjustment")}


def setUpModule():                                                                                      # the whole module runs with the package on: the gateway caches a prepared client per CI, so one file must not price the same CI both with and without it
    package_on(True)


def tearDownModule():
    package_on(False)


def with_quote(q, date="2026-11-06"):
    ci = copy.deepcopy(CI)
    ci["schema_version"] = "0.1.2"
    a = annuity_of(ci)
    a["interim_surrender_value"], a["interim_value_date"] = q, date
    return ci


class Quote(unittest.TestCase):
    def test_the_quote_is_the_amount_received_and_the_result_stays_trusted(self):
        r, res = price(with_quote(130000.0))
        self.assertEqual(r.get("status"), "ok")
        self.assertTrue(r.get("trusted"))
        self.assertAlmostEqual(exit_lines(res)["surrender_charge"], VALUE - 130000.0, places=2)           # the whole exit charge = stated value - quote
        self.assertEqual(exit_lines(res).get("bonus_recapture", 0.0), 0.0)                              # bonus recapture and market value adjustment are inside the quote
        self.assertEqual(exit_lines(res).get("market_value_adjustment", 0.0), 0.0)
        self.assertEqual(res.get("interim_range"), [])                                                  # a quote needs no range
        self.assertTrue(any("QUOTED" in f for f in res.get("flags", [])))
        bad = [c for c in (res.get("checks") or []) if isinstance(c, dict) and not c.get("ok", True)]
        self.assertEqual(bad, [], bad)                                                                  # the verifier  re-derives the charge from the quote

    def test_a_quote_above_the_stated_value_is_refused_not_a_negative_cost(self):
        base_r, base = price(CI)
        r, res = price(with_quote(VALUE + 5000.0))
        self.assertEqual(exit_lines(res)["surrender_charge"], exit_lines(base)["surrender_charge"])    # the schedule estimate stands
        self.assertTrue(any(f.startswith("needs_input:the quoted cash surrender value") for f in res.get("flags", [])))
        self.assertGreaterEqual(exit_lines(res)["surrender_charge"], 0.0)

    def test_a_zero_quote_is_refused_at_intake(self):
        ans = gateway.price({"ci": with_quote(0.0), "persona": PERSONA, "pi": {"weights": {"VTI": 1.0}}, "annuity": "surrender_all"})
        self.assertEqual(ans.get("status"), "error")
        self.assertEqual((ans.get("error") or {}).get("code"), "ci_invalid")
        self.assertIn("interim_surrender_value must be positive", json.dumps(ans.get("error")))

    def test_a_quote_equal_to_the_stated_value_means_no_exit_cost(self):
        r, res = price(with_quote(VALUE))
        self.assertAlmostEqual(exit_lines(res).get("surrender_charge", 0.0), 0.0, places=2)                  # a zero line is not written to the ledger

    def test_a_higher_quote_means_a_lower_cost_and_more_cash(self):
        _, a = price(with_quote(120000.0))
        _, b = price(with_quote(135000.0))
        self.assertGreater(exit_lines(a)["surrender_charge"], exit_lines(b)["surrender_charge"])


@unittest.skipUnless(HAVE, "needs the package")
class RangeWithoutAQuote(unittest.TestCase):
    def test_no_credit_accrued_means_no_range_and_an_info_flag(self):
        r, res = price(CI)                                                                              # the index is below its level at the term start (2026-05-08): the 1-year FIA credits nothing
        self.assertEqual(res.get("interim_range"), [])
        self.assertTrue(any(f.startswith("info:inside a crediting term") and "no range" in f for f in res.get("flags", [])))

    def test_a_credit_accrued_gives_a_range_beside_the_cost(self):
        ci = copy.deepcopy(CI)
        annuity_of(ci)["issue_date"] = "2023-11-10"                                                     # term start 2025-11-10: the index has risen since
        r, res = price(ci)
        rng = res.get("interim_range") or []
        self.assertEqual(len(rng), 1, rng)
        g = rng[0]
        self.assertEqual(g["holding_id"], HOLD)
        self.assertGreater(g["credit"], 0.0)
        self.assertLessEqual(g["credit"], annuity_of(ci)["indexed_terms"]["cap"] + 1e-12)               # never above the cap
        self.assertAlmostEqual(g["low"], g["base"], places=2)                                           # a credit can only add: the base is the low end
        self.assertGreater(g["high"], g["base"])
        total_charge = sum(exit_lines(res).values())
        self.assertAlmostEqual(g["base"], VALUE - total_charge, places=2)                                   # the base is the stated value less the cost the ledger shows: the range adds NOTHING to the cost
        self.assertTrue(any(f.startswith("range:inside a crediting term") for f in res.get("flags", [])))

    def test_without_an_issue_date_nothing_is_invented(self):
        ci = copy.deepcopy(CI)
        annuity_of(ci)["issue_date"] = None
        r, res = price(ci)
        self.assertEqual(res.get("interim_range"), [])


class _Mk:
    def __init__(self, levels):
        self.levels = levels
        self.index_dates = sorted(levels)

    def index_level(self, d):
        k = max(x for x in self.levels if x <= d.isoformat())
        return k, self.levels[k]


class _Indexed:
    def __init__(self, mk):
        self.mk = mk

    @staticmethod
    def credit(R, terms):                                                                                # the package's own payoff for a buffer strategy (copied from annuity_synth.indexed)
        b = terms["strategy"]["buffer"]
        cap = terms.get("cap")
        par = terms.get("participation") or 1.0
        if R >= 0:
            return min(par * R, cap) if cap is not None else par * R
        return 0.0 if R >= -b else R + b


class _Synth:
    def __init__(self, mk):
        self.indexed = _Indexed(mk)


class TermStartAndBuffer(unittest.TestCase):
    def setUp(self):
        self.keep = synth_link.synth

    def tearDown(self):
        synth_link.synth = self.keep

    def use(self, levels):
        stub = _Synth(_Mk(levels))
        synth_link.synth = lambda: stub

    CC = {"index_terms": {"strategy": {"term_years": 6, "buffer": 0.10}, "cap": 0.5, "participation": 1.0}}

    def test_the_term_start_is_the_latest_anniversary_that_is_a_multiple_of_the_term(self):
        self.use({"2016-01-01": 100.0, "2021-06-01": 100.0, "2026-11-05": 130.0})
        out = annuity_exit.accrued_credit(self.CC, {"issue_date": "2021-06-01"}, "2026-11-07")
        self.assertEqual(out["term_start"], "2021-06-01")                                                  # a 6-year term issued 2021-06-01 started then: it ends 2027-06-01
        self.assertAlmostEqual(out["index_return"], 0.30, places=9)
        self.assertAlmostEqual(out["credit"], 0.30, places=9)

    def test_a_second_term_starts_on_the_multiple(self):
        self.use({"2010-01-01": 100.0, "2020-01-01": 100.0, "2026-01-01": 120.0, "2026-11-05": 90.0})
        cc = {"index_terms": {"strategy": {"term_years": 6, "buffer": 0.10}, "cap": None, "participation": 1.0}}
        out = annuity_exit.accrued_credit(cc, {"issue_date": "2020-01-01"}, "2026-11-07")
        self.assertEqual(out["term_start"], "2026-01-01")                                                  # 2020 + 6 years
        self.assertAlmostEqual(out["index_return"], 90.0 / 120.0 - 1.0, places=9)

    def test_a_loss_beyond_the_buffer_is_a_negative_credit(self):
        self.use({"2016-01-01": 100.0, "2021-06-01": 100.0, "2026-11-05": 75.0})
        out = annuity_exit.accrued_credit(self.CC, {"issue_date": "2021-06-01"}, "2026-11-07")
        self.assertAlmostEqual(out["credit"], -0.25 + 0.10, places=9)                                       # a 10% buffer absorbs the first 10% of the loss

    def test_a_loss_inside_the_buffer_is_no_credit(self):
        self.use({"2016-01-01": 100.0, "2021-06-01": 100.0, "2026-11-05": 95.0})
        self.assertEqual(annuity_exit.accrued_credit(self.CC, {"issue_date": "2021-06-01"}, "2026-11-07")["credit"], 0.0)

    def test_missing_pieces_give_none(self):
        self.use({"2016-01-01": 100.0, "2026-11-05": 130.0})
        self.assertIsNone(annuity_exit.accrued_credit(self.CC, {"issue_date": None}, "2026-11-07"))
        self.assertIsNone(annuity_exit.accrued_credit({"index_terms": {}}, {"issue_date": "2021-06-01"}, "2026-11-07"))
        self.assertIsNone(annuity_exit.accrued_credit(self.CC, {"issue_date": "2026-11-07"}, "2026-11-07"))     # issued today: no term has run
        self.assertIsNone(annuity_exit.accrued_credit(self.CC, {"issue_date": "2021-06-01"}, "2027-06-30"))      # the series ended long before: not computed

    def test_a_few_days_of_data_lag_are_allowed(self):
        self.use({"2016-01-01": 100.0, "2021-06-01": 100.0, "2026-11-05": 110.0})
        self.assertIsNotNone(annuity_exit.accrued_credit(self.CC, {"issue_date": "2021-06-01"}, "2026-11-07"))


class SchemaVersion(unittest.TestCase):
    def test_this_trees_schema_knows_the_two_fields(self):
        sch = json.load(open(os.path.join(HERE, "..", "reference", "ci", "schema", "ci.schema.json"), encoding="utf-8"))
        self.assertEqual(sch["properties"]["schema_version"], {"enum": ["0.1.0", "0.1.1", "0.1.2"]})
        an = sch["properties"]["accounts"]["items"]["properties"]["account_facts"]["properties"]["annuity"]
        self.assertIn("interim_surrender_value", an["properties"])
        self.assertIn("interim_value_date", an["properties"])
        self.assertNotIn("interim_surrender_value", an["required"])


if __name__ == "__main__":
    unittest.main()
