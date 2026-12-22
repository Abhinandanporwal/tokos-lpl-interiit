"""Tests for 0.3.2, on GENERATED portfolios (random seed each run, printed; replay with BT_SEED).

  B50: a managed account with no stated fee pays the same proposed fee on both sides, so a portfolio compared with
       itself has a zero gap; ci_fee=None gives the old CI-as-stated run (CI 0%, PI 1.00%), where the PI trails
  B51: use_proxies runs a late-starting product over the months before it existed, with its proxy named; fast mode refuses it
"""
import copy
import os
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from btengine import gen, te  # noqa: E402
from btengine.api import PROPOSED_FEE, Backtester  # noqa: E402

SEED = int(os.environ.get("BT_SEED") or random.SystemRandom().randrange(10 ** 6))
print(f"\n[test_2] BT_SEED={SEED}")
ST = {"walk_forward": None, "tax_fallback_check": False}


def simple(accounts):
    return {"format": "simple", "portfolio_id": "X", "valuation_date": gen.VALUATION_DATE, "accounts": accounts}


class V032(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bt = Backtester()
        cls.P = cls.bt.panel
        cls.full = gen.full_history(cls.P)
        cls.states = sorted(te.gateway.state_codes())
        cls.late = [p for p in cls.P.ids if (cls.P.coverage(p) or (0, 0))[0] > 0 and cls.bt._proxy_for(p) is not None]

    def test_unstated_fee_is_the_same_on_both_sides(self):
        rng = random.Random(SEED)
        hh = gen.household(rng, self.states)
        a = simple([{"account_id": "T1", "tax_bucket": "tax_free", "holdings": [{"ticker": rng.choice(self.full), "value": rng.uniform(1e4, 1e6)}]}])
        x, y, c = self.bt.run_pair(a, copy.deepcopy(a), tax_profile=hh, settings=ST)
        self.assertEqual(c["status"], "ok", c.get("error"))
        self.assertAlmostEqual(c["after_tax_end"]["difference"], 0.0, places=2)
        self.assertAlmostEqual(x["full_period"]["money"]["advisory_and_contract_fees"], y["full_period"]["money"]["advisory_and_contract_fees"], places=2)
        self.assertGreater(x["full_period"]["money"]["advisory_and_contract_fees"], 0)
        self.assertEqual(x["fee_policy"], {"rate_for_unstated": PROPOSED_FEE["base"], "applied_to_accounts": ["T1"]})
        self.assertEqual(y["fee_policy"]["rate_for_unstated"], PROPOSED_FEE["base"])
        self.assertTrue(c["fees"]["ci_fee_flags"] and c["fees"]["pi_fee_flags"])
        # the CI as stated: 0% against the PI's 1.00%, so the same portfolio trails by the fee
        _, _, c0 = self.bt.run_pair(a, copy.deepcopy(a), tax_profile=hh, settings=ST, ci_fee=None)
        self.assertLess(c0["after_tax_end"]["difference"], 0)
        self.assertIn(f"{PROPOSED_FEE['base']:.2%}", c["fees"]["pi_fee_flags"][0])

    def test_deferred_horizon_and_withdrawal_age_sources(self):
        from types import SimpleNamespace
        from btengine import intake, taxes

        flags = []
        persona = {"retirement": {"withdrawal_start_age": 67}}
        rule, _, used = intake.client_facts(persona, SimpleNamespace(age=55), {}, flags)
        self.assertEqual(rule.plan_until_age, 100)
        self.assertEqual(used["plan_until_age"]["source"], "shared horizon rule default (100; synthetic annuity package unavailable)")
        self.assertEqual(used["withdrawal_start_age"], {"value": 67, "source": "persona record"})

        flags = []
        rule, _, used = intake.client_facts({}, SimpleNamespace(age=55), {}, flags)
        self.assertEqual(used["withdrawal_start_age"], {"value": 59.5, "source": "engine default"})
        self.assertEqual(rule.start_age, 59.5)

        flags = []
        rule, _, used = intake.client_facts(persona, SimpleNamespace(age=55), {"terminal_age": 104}, flags)
        self.assertEqual(rule.plan_until_age, 104)
        self.assertEqual(used["plan_until_age"], {"value": 104.0, "source": "settings.terminal_age"})
        self.assertEqual(taxes.deferred_rule(55).plan_until_age, 100)

    def test_terminal_age_setting_is_reported_by_the_api(self):
        rng = random.Random(SEED + 3)
        hh = gen.household(rng, self.states)
        rec = simple([{"account_id": "IRA", "tax_bucket": "tax_deferred",
                       "holdings": [{"ticker": rng.choice(self.full), "value": 5e5}]}])
        r = self.bt.run(rec, tax_profile=hh, settings=dict(ST, mode="fast", terminal_age=104))
        self.assertEqual(r.get("status"), "ok", r.get("error"))
        self.assertEqual(r["deferred_horizon"], {"age": 104.0, "source": "settings.terminal_age"})

    def test_a_stated_fee_is_always_used(self):
        rng = random.Random(SEED + 1)
        hh = gen.household(rng, self.states)
        rate = rng.choice([0.0, 0.004, 0.0125])
        a = simple([{"account_id": "T1", "tax_bucket": "tax_free", "fee_rate": rate, "holdings": [{"ticker": rng.choice(self.full), "value": 5e5}]}])
        b = copy.deepcopy(a)
        b["accounts"][0].pop("fee_rate")
        x, y, c = self.bt.run_pair(a, b, tax_profile=hh, settings=ST)
        self.assertFalse(c["fees"]["ci_fee_flags"])
        self.assertEqual(rate == PROPOSED_FEE["base"], abs(c["after_tax_end"]["difference"]) < 0.01)

    def test_proxies_lengthen_the_run_and_are_named(self):
        if not self.late:
            self.skipTest("no late-starting product with a proxy in this panel")
        rng = random.Random(SEED + 2)
        hh = gen.household(rng, self.states)
        t = rng.choice(self.late)
        b = simple([{"account_id": "T1", "tax_bucket": "tax_free", "holdings": [{"ticker": t, "value": 4e5}, {"ticker": rng.choice(self.full), "value": 6e5}]}])
        a = simple([{"account_id": "T1", "tax_bucket": "tax_free", "holdings": [{"ticker": rng.choice(self.full), "value": 1e6}]}])
        _, _, c = self.bt.run_pair(a, b, tax_profile=hh, settings=ST)
        _, y, cx = self.bt.run_pair(a, b, tax_profile=hh, settings=dict(ST, use_proxies=True))
        self.assertEqual(cx["status"], "ok", cx.get("error"))
        self.assertGreater(cx["window"]["months"], c["window"]["months"])
        self.assertEqual(cx["window"]["start"], self.P.months[0])
        self.assertEqual([p["product"] for p in y["proxies_used"]["proxies"]], [t])
        self.assertEqual(y["proxies_used"]["proxies"][0]["proxy"], self.bt._proxy_for(t)["proxy"])
        r = self.bt.run(b, tax_profile=hh, settings=dict(ST, use_proxies=True, mode="fast"))
        self.assertEqual(r["error"]["code"], "bad_settings")


if __name__ == "__main__":
    unittest.main()
