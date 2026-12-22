""" (30 Nov 2026): back-test items B1 (full), B2, B3, B4, B5 of the engine update plan - a held annuity gets a monthly return series from the SYNTHETIC annuity package.
Needs LPL_ANNUITY_SYNTH_PKG and LPL_ANNUITY_SYNTH_DATA_ROOT (the data root must hold client_sets/CLIENTS_100_2026-11-16/all_personas.json); skipped otherwise.
The whole back-test over every annuity case is `tools/annuity_sweep.py` (not a unit test: about 10 s a record). The last tests prove that without the package the back-test is  (a variable, indexed or income annuity refuses, a fixed one keeps its rule)."""
import json
import os
import pathlib
import sys
import unittest

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from btengine import annuity_series, intake, synth_link  # noqa: E402

KEEP = {k: os.environ.get(k) for k in ("LPL_ANNUITY_SYNTH_PKG", "LPL_ANNUITY_SYNTH_DATA_ROOT")}
HAVE = all(KEEP.values())
VAL = "2026-11-07"
_STATE = {}


def setup_env(on):
    for k, v in KEEP.items():
        if on and v:
            os.environ[k] = v
        else:
            os.environ.pop(k, None)
    synth_link.reset()


def panel():
    if "panel" not in _STATE:
        from btengine.api import Backtester
        _STATE["panel"] = Backtester().panel
    return _STATE["panel"]


def persona():
    if "persona" not in _STATE:
        base = pathlib.Path(KEEP["LPL_ANNUITY_SYNTH_DATA_ROOT"]) / "client_sets" / "CLIENTS_100_2026-11-16" / "all_personas.json"
        raw = json.load(open(base, encoding="utf-8"))
        raw = raw if isinstance(raw, list) else list(raw.values())
        for q in raw:
            q = q.get("persona", q)
            if str(q.get("persona_id") or q.get("client_id")).startswith("CL018"):
                _STATE["persona"] = q
                break
    return _STATE["persona"]


def holding(product, **perf):
    return {"holding_id": "H1", "product_type": product, "market_value": 200000.0,
            "performance_source": dict({"kind": "labelled_proxy", "series_ref": None, "proxy_label": "SYNTHETIC", "proxy_reason": "SYNTHETIC"}, **perf),
            "product_ref": {"ticker": None, "cusip": None, "catalog_id": "synthetic"},
            "exit_terms": {"kind": "surrender_charge", "applies_to": "both", "anchor_date": "2023-08-26", "end_date": "2030-08-26",
                           "schedule": [{"from_year": 1, "rate": 0.07}, {"from_year": 2, "rate": 0.05}, {"from_year": 3, "rate": 0.03}], "free_withdrawal_pct": 0.1, "market_value_adjustment": False}}


def account(**ann):
    base = {"annuity_type": "variable", "qualified": False, "investment_in_contract": 195000.0, "issue_date": "2023-08-26", "annuitised": False, "income_start_date": None,
            "guaranteed_payout_rate": None, "income_rider_value": None, "bonus_recapture": False, "guarantee_period_years": None, "crediting_rate": None,
            "guaranteed_minimum_crediting_rate": None, "premium_bonus_rate": None, "indexed_terms": None, "annuitant": "primary", "income_start_age": None,
            "annual_income_amount": None, "payout_option": None, "period_certain_years": None, "survivor_percent": None, "income_cola": {"kind": None, "fixed_rate": None},
            "rider_rollup_rate": None, "payout_rate_by_age": [], "annual_charges": {"mortality_and_expense": 0.0115, "administrative": 0.0015, "rider": 0.011, "subaccount": 0.007},
            "state_of_issue": "MO", "partial_1035_dates": [], "death_benefit": None}
    base.update(ann)
    return {"account_id": "A1", "account_type": "annuity_nonqualified", "account_facts": {"annuity": base}}


def months_with_credit(series):
    return [i for i, x in enumerate(series) if x != 0.0]


@unittest.skipUnless(HAVE, "needs the package")
class SeriesV15(unittest.TestCase):
    def setUp(self):
        setup_env(True)

    def test_variable_annuity_is_the_blend_net_of_every_charge(self):
        P = panel()
        a = account()
        h = holding("variable_annuity", proxy_label="VBIAX:1")
        flags = []
        ser, note, ch = annuity_series.build(a, h, P, VAL, persona(), flags)
        self.assertEqual(ch, 0.0)                                            # contract charges are inside the series, never charged twice
        self.assertEqual(len(ser), len(P.months))
        self.assertTrue(np.isfinite(ser).all())
        gross = P.ret[P.idx["VBIAX"]]
        g_net = float(np.prod(1 + ser)) ** (12 / len(ser)) - 1
        g_gross = float(np.prod(1 + gross)) ** (12 / len(gross)) - 1
        drag = g_gross - g_net
        self.assertGreater(drag, 0.025)                                      # M&E 1.15 + admin 0.15 + sub-account 0.70 + rider 1.10 = 3.10% less the fund's own expense ratio
        self.assertLess(drag, 0.036)
        self.assertIn("synthetic", note)

    def test_fia_is_level_inside_the_year_and_never_negative(self):
        P = panel()
        a = account(annuity_type="fixed_indexed", guaranteed_minimum_crediting_rate=0.0,
                    indexed_terms={"index_name": "S&P 500 (price)", "crediting_term_years": 1, "cap": 0.068, "participation_rate": 1.0, "spread": None, "buffer": None, "floor": 0.0,
                                   "return_basis": "contract_guaranteed_floor", "return_modelled_from_data": False},
                    annual_charges={"mortality_and_expense": 0.0, "administrative": 0.0, "rider": 0.011, "subaccount": 0.0})
        h = holding("indexed_annuity", proxy_label="SYNTHETIC index model")
        ser, note, ch = annuity_series.build(a, h, P, VAL, persona(), [])
        self.assertIsNone(ch)                                                # the stated layers stay in the position's annuity_charge
        idx = months_with_credit(ser)
        self.assertGreaterEqual(len(idx), 5)
        self.assertGreaterEqual(float(ser.min()), 0.0)                        # an FIA never loses
        self.assertLessEqual(float(ser.max()), 0.068 + 1e-9)                  # the stated cap
        self.assertTrue(all((j - idx[0]) % 12 == 0 for j in idx))              # credited only in the anniversary month, every 12 months
        self.assertIn("client's stated", note)

    def test_rila_can_lose_up_to_its_floor_and_is_capped(self):
        P = panel()
        a = account(annuity_type="index_linked", indexed_terms={"index_name": "S&P 500 (price)", "crediting_term_years": 1, "cap": 0.15, "participation_rate": 1.0, "spread": None,
                                                                 "buffer": None, "floor": -0.10, "return_basis": "contract_guaranteed_floor", "return_modelled_from_data": False},
                    annual_charges={"mortality_and_expense": 0.0, "administrative": 0.0, "rider": 0.0, "subaccount": 0.0})
        h = holding("indexed_annuity", proxy_label="SYNTHETIC floor model")
        ser, note, _ = annuity_series.build(a, h, P, VAL, persona(), [])
        self.assertGreaterEqual(float(ser.min()), -0.10 - 1e-9)
        self.assertLessEqual(float(ser.max()), 0.15 + 1e-9)
        self.assertIn("RILA", note)
        self.assertIn("interim value", note)                                 # the stated limit

    def test_started_income_annuity_is_marked_to_each_months_rates_like_a_long_bond(self):
        P = panel()
        a = account(annuity_type="immediate_income", annuitised=True, income_start_date="2025-12-13", annual_income_amount=16000.0, payout_option="life_only",
                    annual_charges={"mortality_and_expense": None, "administrative": None, "rider": None, "subaccount": None}, income_cola={"kind": "none", "fixed_rate": None})
        h = holding("income_annuity", kind="crediting_rate", proxy_label=None, proxy_reason=None)
        ser, note, ch = annuity_series.build(a, h, P, VAL, persona(), [])
        self.assertEqual(ch, 0.0)
        self.assertTrue(np.isfinite(ser).all())
        g = float(np.prod(1 + ser)) ** (12 / len(ser)) - 1
        self.assertTrue(-0.02 < g < 0.10, g)
        self.assertLess(float(ser.min()), -0.03)                                   # rates rose in 2022: a long stream fell, as a long bond did (no longer a smooth series)
        self.assertGreater(float(ser.max()), 0.03)
        self.assertIn("marked to each month's rates", note)

    def test_a_cpi_linked_income_uses_the_panels_cpi(self):
        P = panel()
        a = account(annuity_type="immediate_income", annuitised=True, income_start_date="2025-12-13", annual_income_amount=16000.0, payout_option="life_only",
                    annual_charges={"mortality_and_expense": None, "administrative": None, "rider": None, "subaccount": None}, income_cola={"kind": "cpi", "fixed_rate": None})
        h = holding("income_annuity", kind="crediting_rate", proxy_label=None, proxy_reason=None)
        ser, note, _ = annuity_series.build(a, h, P, VAL, persona(), [])
        flat = annuity_series.build(account(annuity_type="immediate_income", annuitised=True, income_start_date="2025-12-13", annual_income_amount=16000.0, payout_option="life_only",
                                            annual_charges={"mortality_and_expense": None, "administrative": None, "rider": None, "subaccount": None}, income_cola={"kind": "none", "fixed_rate": None}),
                                    h, P, VAL, persona(), [])[0]
        self.assertIn("linked to CPI", note)
        self.assertTrue(np.isfinite(ser).all())
        self.assertGreater(float(np.prod(1 + ser)), float(np.prod(1 + flat)))        # a CPI-linked stream keeps its buying power: it ends higher in nominal dollars than a level one

    def test_deferred_income_with_no_amount_uses_the_package_estimate(self):
        P = panel()
        a = account(annuity_type="deferred_income", annuitised=False, income_start_age=80, annual_income_amount=None, payout_option="life_only",
                    annual_charges={"mortality_and_expense": None, "administrative": None, "rider": None, "subaccount": None})
        h = holding("income_annuity", kind="crediting_rate", proxy_label=None, proxy_reason=None)
        r = annuity_series.build(a, h, P, VAL, persona(), [])
        self.assertIsNotNone(r)
        self.assertIn("synthetic payout rate", r[1])
        self.assertTrue(np.isfinite(r[0]).all())

    def test_fixed_annuity_past_its_guarantee_renews_on_each_anniversary(self):
        P = panel()
        a = account(annuity_type="fixed", crediting_rate=0.05, guarantee_period_years=3, issue_date="2016-03-01", guaranteed_minimum_crediting_rate=0.01)
        h = holding("fixed_annuity", kind="crediting_rate", proxy_label=None, proxy_reason=None)
        ser, note, _ = annuity_series.build(a, h, P, VAL, persona(), [])
        yearly = np.array([float(np.prod(1 + ser[i:i + 12])) - 1 for i in range(0, len(ser) - 11, 12)])
        self.assertGreater(len(set(np.round(yearly, 4))), 3)                    # the rate changes from year to year (one curve per anniversary)
        self.assertEqual(len(set(np.round(ser[:2], 8))), 1)                     # constant inside a contract year
        self.assertIn("each contract anniversary", note)

    def test_a_stated_rate_inside_the_guarantee_is_untouched(self):
        a = account(annuity_type="fixed", crediting_rate=0.05, guarantee_period_years=10, issue_date="2025-03-01")
        h = holding("fixed_annuity", kind="crediting_rate", proxy_label=None, proxy_reason=None)
        flags = []
        intake._VAL = VAL
        self.assertIsNone(intake._synth_series(h, a, panel(), flags))           # the  rule keeps it ("rate", 0.05)
        self.assertEqual(intake._source(h, a, panel(), flags, []), ("rate", 0.05))

    def test_plan_until_defaults_to_the_shared_horizon_rule(self):
        intake._VAL = VAL
        lastage = intake._synth_last_age(persona())
        self.assertIsNotNone(lastage)
        self.assertGreaterEqual(lastage, 100)
        flags = []
        base = type("B", (), {"age": 60.0})()
        rule, _, used = intake.client_facts(persona(), base, None, flags)
        self.assertEqual(used["plan_until_age"]["value"], lastage)
        self.assertIn("mortality horizon", used["plan_until_age"]["source"])
        rule2, _, used2 = intake.client_facts(persona(), base, {"plan_until_age": 90}, [])
        self.assertEqual(used2["plan_until_age"]["value"], 90)                 # a stated age always wins


class WithoutThePackage(unittest.TestCase):
    def setUp(self):
        setup_env(False)

    def tearDown(self):
        setup_env(True)

    def test_every_function_returns_none_without_the_package(self):
        a = account()
        h = holding("variable_annuity", proxy_label="VBIAX:1")
        self.assertIsNone(annuity_series.build(a, h, panel() if HAVE else None, VAL, None, []))
        intake._VAL = VAL
        self.assertIsNone(intake._synth_series(h, a, None, []))

    def test_variable_annuity_still_refuses_as_in_v13(self):
        intake._VAL = VAL
        a = account()
        h = holding("variable_annuity", proxy_label="VBIAX:1")
        needs = []

        class Panel:
            def has(self, t):
                return False
        self.assertEqual(intake._source(h, a, Panel(), [], needs)[0], "missing")
        self.assertTrue(needs)

    def test_plan_until_default_is_100_without_the_package(self):
        intake._VAL = VAL
        base = type("B", (), {"age": 60.0})()
        _, _, used = intake.client_facts({}, base, None, [])
        self.assertEqual(used["plan_until_age"]["value"], 100.0)


if __name__ == "__main__":
    unittest.main()
