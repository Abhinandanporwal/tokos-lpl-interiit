"""D-035 (19 Nov 2026): Additional Medicare Tax, the SEP / solo 401(k) deduction, the self-employed health insurance deduction, business losses with the excess business loss limit, and the passive-activity rules for rental
(pool of passive income and losses, the special allowance for active participation, suspended losses, real estate professionals). Every number is WORKED BY HAND from rows of our final tax data
(reference/tax_params_2026_selfemp.csv): Additional Medicare 0.9% over 200,000 (single) / 250,000 (joint) / 125,000 (separate); annual additions limit 72,000; excess business loss threshold 256,000 (single);
passive allowance 25,000, reduced by 50% of income over 100,000 (nothing at 150,000); married separate living apart 12,500 over 50,000; nothing if they lived together.  Single, Texas, standard deduction 16,100.

  Additional Medicare:  wages 250,000 -> 0.009 x (250,000 - 200,000) = 450.00;  SE profit 300,000 -> net earnings 277,050 -> 0.009 x (277,050 - 200,000) = 693.45
  SEP:  profit 100,000, half SE tax 7,064.775, contribution 10,000 -> income 82,935.225;  stated 80,000 -> capped at 72,000
  Health insurance 8,000 -> income 84,935.225;  with SEP 10,000 -> 74,935.225;  premiums 200,000 -> only what is left (92,935.225 - 10,000...)
  Business loss -20,000 + pension 30,000 -> income 10,000, no SE tax;  loss -300,000 -> -300,000 + (300,000 - 256,000) = -256,000
  Passive: wages 100,000, active rental loss 10,000 -> allowance 25,000 -> deduct 10,000 -> AGI 90,000
           wages 130,000, loss 20,000 -> allowance 25,000 - 0.5 x 30,000 = 10,000 -> AGI 120,000, carried 10,000
           wages 160,000 -> allowance 0 -> AGI 160,000, carried 20,000"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from transition import gateway as G  # noqa: E402
from transition.taxmodel import Events, TaxParams, baseline_from_persona, tax  # noqa: E402

CI = {"valuation_date": "2026-11-07", "persona_id": "X", "total_value": 1000000.0}
TP = TaxParams()


def persona(gross=100000.0, se=False, profit=None, qbi=None, other=None, fs="single", **kw):
    prof = {"state": "TX", "filing_status": fs, "age": 50, "earned_income": gross}
    if fs == "married_separate":
        prof["spouse"] = {"age": 50, "earned_income": 0.0}
        prof["mfs_lived_with_spouse"] = kw.pop("together", True)
    p, probs = G.profile_persona(prof, CI)
    assert not probs, probs
    q = p["household"]["primary"]
    q["earned_income"]["self_employed"] = se
    if profit is not None:
        q["earned_income"]["annual_net_profit"] = profit
    q["qbi_eligible"] = qbi
    p["retirement"]["other_income"] = other or []
    for k, v in kw.items():
        if k == "sep":
            q.setdefault("contributions", {})["sep_or_solo_401k"] = v
        elif k == "premiums":
            q["earned_income"]["se_health_insurance_premiums"] = v
        elif k == "rep":
            q["real_estate_professional"] = v
        elif k == "suspended":
            p.setdefault("tax_inputs", {})["suspended_passive_losses"] = v
    return p


def stream(typ="rental", amt=20000.0, net=None, active=None, material=False, personal=0, owner="primary", **kw):
    s = {"type": typ, "owner": owner, "annual_amount": amt, "start_age": 20.0, "end_age": None, "inflation_indexed": True, "taxable_fraction": None, "after_tax_basis": None, "source_state": "TX", "foreign_source_country": None,
         "sponsor_type": None, "material_participation": material, "personal_use_days": personal, "qualified": None, "state_exempt": None, "withholding": 0.0}
    if net is not None:
        s["net_annual_amount"] = net
    if active is not None:
        s["active_participation"] = active
    s.update(kw)
    return s


def agi(p, ev=None):
    return tax(TP, baseline_from_persona(TP, p), ev or Events())


class AdditionalMedicare(unittest.TestCase):
    def test_wages_over_the_threshold(self):
        b = baseline_from_persona(TP, persona(gross=250000.0))
        self.assertAlmostEqual(b.addl_medicare, 450.0, places=6)

    def test_below_the_threshold_nothing(self):
        self.assertEqual(baseline_from_persona(TP, persona(gross=199999.0)).addl_medicare, 0.0)

    def test_self_employment_earnings_count(self):
        b = baseline_from_persona(TP, persona(se=True, profit=300000.0, gross=300000.0))
        self.assertAlmostEqual(b.addl_medicare, 693.45, places=6)

    def test_it_is_in_total_and_cancels_in_the_marginal_cost_of_a_sale(self):
        from transition.taxmodel import marginal
        b = baseline_from_persona(TP, persona(gross=250000.0))
        self.assertAlmostEqual(tax(TP, b, Events())["total"] - tax(TP, baseline_from_persona(TP, persona(gross=250000.0)), Events())["addl_medicare"], tax(TP, b, Events())["total"] - 450.0, places=6)
        m1 = marginal(TP, b, Events(lt=10000.0))["total"]
        b.addl_medicare = 0.0
        self.assertAlmostEqual(m1, marginal(TP, b, Events(lt=10000.0))["total"], places=9)


class SepAndHealth(unittest.TestCase):
    def test_sep_deduction(self):
        b = baseline_from_persona(TP, persona(se=True, profit=100000.0, sep=10000.0, gross=100000.0))
        self.assertAlmostEqual(b.ordinary, 82935.225, places=6)

    def test_sep_is_capped_by_the_annual_additions_limit(self):
        b = baseline_from_persona(TP, persona(se=True, profit=300000.0, sep=80000.0, gross=300000.0))
        half = 0.5 * 30912.45
        self.assertAlmostEqual(b.ordinary, 300000.0 - half - 72000.0, places=6)

    def test_health_insurance_deduction(self):
        b = baseline_from_persona(TP, persona(se=True, profit=100000.0, premiums=8000.0, gross=100000.0))
        self.assertAlmostEqual(b.ordinary, 84935.225, places=6)
        c = baseline_from_persona(TP, persona(se=True, profit=100000.0, premiums=8000.0, sep=10000.0, gross=100000.0))
        self.assertAlmostEqual(c.ordinary, 74935.225, places=6)

    def test_health_insurance_is_limited_to_the_profit_left(self):
        b = baseline_from_persona(TP, persona(se=True, profit=100000.0, premiums=200000.0, sep=10000.0, gross=100000.0))
        self.assertAlmostEqual(b.ordinary, 0.0, places=6)

    def test_qbi_is_reduced_by_both_deductions(self):
        b = baseline_from_persona(TP, persona(se=True, profit=100000.0, premiums=8000.0, sep=10000.0, qbi=True, gross=100000.0))
        self.assertAlmostEqual(b.qbi, 74935.225, places=6)


class BusinessLoss(unittest.TestCase):
    def test_a_loss_offsets_other_income_and_owes_no_se_tax(self):
        b = baseline_from_persona(TP, persona(se=True, profit=-20000.0, gross=50000.0, other=[stream("pension", 30000.0)]))
        self.assertEqual(b.se_tax, 0.0)
        self.assertAlmostEqual(b.ordinary, 10000.0, places=6)

    def test_excess_business_loss_is_added_back(self):
        b = baseline_from_persona(TP, persona(se=True, profit=-300000.0, gross=50000.0))
        self.assertAlmostEqual(b.ordinary, -256000.0, places=6)


class Passive(unittest.TestCase):
    def test_active_rental_loss_inside_the_allowance(self):
        t = agi(persona(gross=100000.0, other=[stream(net=-10000.0, active=True)]))
        self.assertAlmostEqual(t["agi"], 90000.0, places=6)
        self.assertAlmostEqual(t["passive_loss_carryover"], 0.0, places=6)

    def test_allowance_phases_out(self):
        t = agi(persona(gross=130000.0, other=[stream(net=-20000.0, active=True)]))
        self.assertAlmostEqual(t["agi"], 120000.0, places=6)
        self.assertAlmostEqual(t["passive_loss_carryover"], 10000.0, places=6)
        u = agi(persona(gross=160000.0, other=[stream(net=-20000.0, active=True)]))
        self.assertAlmostEqual(u["agi"], 160000.0, places=6)
        self.assertAlmostEqual(u["passive_loss_carryover"], 20000.0, places=6)

    def test_a_gain_in_the_sale_lowers_the_allowance(self):
        t = agi(persona(gross=100000.0, other=[stream(net=-20000.0, active=True)]), Events(lt=40000.0))
        magi = 100000.0 + 40000.0
        allow = 25000.0 - 0.5 * (magi - 100000.0)
        self.assertAlmostEqual(t["agi"], 100000.0 + 40000.0 - allow, places=6)

    def test_no_active_participation_no_allowance(self):
        p = persona(gross=100000.0, other=[stream(net=-10000.0)])
        b = baseline_from_persona(TP, p)
        self.assertTrue(any("active participation not stated" in f for f in b.flags))
        t = tax(TP, b, Events())
        self.assertAlmostEqual(t["agi"], 100000.0, places=6)
        self.assertAlmostEqual(t["passive_loss_carryover"], 10000.0, places=6)

    def test_passive_income_absorbs_passive_losses(self):
        p = persona(gross=100000.0, other=[stream(net=30000.0), stream(net=-10000.0)])
        t = agi(p)
        self.assertAlmostEqual(t["agi"], 120000.0, places=6)
        self.assertAlmostEqual(t["passive_loss_carryover"], 0.0, places=6)

    def test_suspended_losses_offset_passive_income_only(self):
        t = agi(persona(gross=100000.0, other=[stream(net=10000.0)], suspended=15000.0))
        self.assertAlmostEqual(t["agi"], 100000.0, places=6)
        self.assertAlmostEqual(t["passive_loss_carryover"], 5000.0, places=6)
        u = agi(persona(gross=100000.0, other=[], suspended=15000.0))
        self.assertAlmostEqual(u["agi"], 100000.0, places=6)

    def test_a_real_estate_professional_who_participates_deducts_the_loss_in_full(self):
        p = persona(gross=300000.0, other=[stream(net=-10000.0, material=True)], rep=True)
        self.assertAlmostEqual(agi(p)["agi"], 290000.0, places=6)
        q = persona(gross=300000.0, other=[stream(net=-10000.0, material=True)], rep=False)
        self.assertAlmostEqual(agi(q)["agi"], 300000.0, places=6)

    def test_married_separate_living_apart_uses_the_smaller_allowance(self):
        t = agi(persona(gross=40000.0, fs="married_separate", together=False, other=[stream(net=-20000.0, active=True)]))
        self.assertAlmostEqual(t["agi"], 40000.0 - 12500.0, places=6)
        self.assertAlmostEqual(t["passive_loss_carryover"], 7500.0, places=6)

    def test_married_separate_living_together_gets_nothing(self):
        t = agi(persona(gross=40000.0, fs="married_separate", together=True, other=[stream(net=-20000.0, active=True)]))
        self.assertAlmostEqual(t["agi"], 40000.0, places=6)
        self.assertAlmostEqual(t["passive_loss_carryover"], 20000.0, places=6)

    def test_personal_use_days_are_flagged_not_applied(self):
        b = baseline_from_persona(TP, persona(gross=100000.0, other=[stream(net=-10000.0, active=True, personal=30)]))
        self.assertTrue(any(f.startswith("not_checked:") and "280A" in f for f in b.flags))

    def test_without_a_loss_the_old_path_is_unchanged(self):
        b = baseline_from_persona(TP, persona(gross=100000.0, other=[stream(net=12000.0)]))
        self.assertAlmostEqual(b.ordinary, 112000.0, places=6)
        self.assertAlmostEqual(b.nii, 12000.0, places=6)
        self.assertEqual(b.p_inc, 0.0)


if __name__ == "__main__":
    unittest.main()
