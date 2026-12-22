"""D-037 (20 Nov 2026): the independent verifier (verify.py, check) must know the QBI deduction (26 USC 199A) and the passive-activity pool (26 USC 469) that taxmodel.py applies since D-034 / D-035.
Before, the verifier's second implementation taxed such a client's plan on a base without them and reported 'verification_failed' for every PI of the client (job 809409: 35 to 40 clients per arm, among them real client CL004).
Differential test: the verifier's _fed_tax and the engine's tax must agree on ordinary tax, preferential tax and NIIT for the same baseline and events."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from transition import verify as V  # noqa: E402
from transition.taxmodel import Baseline, Events, TaxParams, tax  # noqa: E402

TP = TaxParams()


def both(fs, b_kw, st=0.0, lt=0.0, ordinary=0.0):
    b = Baseline(fs=fs, state="TX", age=50, **b_kw)
    ev = Events(st=st, lt=lt, ordinary=ordinary)
    got = tax(TP, b, ev)
    pas = {"income": b.p_inc, "loss_active": b.p_loss_active, "loss_other": b.p_loss_other, "suspended": b.p_susp}
    w0 = V._fed_tax(fs, b.ordinary, b.pref, b.nii, b.deduction, b.ss, 0.0, 0.0, 0.0, 0.0, False, 0.0, b.qbi, pas)
    w1 = V._fed_tax(fs, b.ordinary, b.pref, b.nii, b.deduction, b.ss, st, lt, ordinary, 0.0, False, 0.0, b.qbi, pas)
    e0 = tax(TP, b, Events())
    exp = {k: w1[k] - w0[k] for k in ("ordinary", "preferential", "niit")}
    eng = {"ordinary": got["fed_ordinary"] - e0["fed_ordinary"], "preferential": got["fed_preferential"] - e0["fed_preferential"], "niit": got["niit"] - e0["niit"]}
    return exp, eng


class VerifierKnowsQbiAndPassive(unittest.TestCase):
    def check(self, fs, b_kw, **ev):
        exp, eng = both(fs, b_kw, **ev)
        for k in exp:
            self.assertAlmostEqual(exp[k], eng[k], delta=1.0, msg="%s: verifier %.2f engine %.2f" % (k, exp[k], eng[k]))
        return exp

    def test_qbi_below_threshold(self):
        # single, business income 60,000 (qbi 55,000 after half the SE tax), other ordinary 20,000, standard deduction 16,100: the deduction lowers taxable income, so a 40,000 long-term gain stacks lower
        self.check("single", dict(ordinary=80000.0, deduction=16100.0, qbi=55000.0), lt=40000.0)

    def test_qbi_limited_by_taxable_income(self):
        # a thin taxable income: 20% of (taxable income less net capital gain) binds
        self.check("single", dict(ordinary=20000.0, pref=5000.0, deduction=16100.0, qbi=20000.0), lt=10000.0, st=2000.0)

    def test_qbi_above_threshold_no_deduction(self):
        self.check("single", dict(ordinary=300000.0, deduction=16100.0, qbi=100000.0), lt=50000.0)

    def test_passive_active_loss_special_allowance(self):
        # wages 130,000 and an active rental loss of 20,000: allowance 25,000 - 0.5 x (130,000 - 100,000) = 10,000 is deductible, 10,000 carried
        self.check("mfj", dict(ordinary=130000.0, deduction=32200.0, p_loss_active=20000.0), lt=30000.0)

    def test_passive_loss_against_passive_income(self):
        self.check("single", dict(ordinary=90000.0, deduction=16100.0, p_inc=15000.0, p_loss_other=25000.0), lt=20000.0, st=5000.0)

    def test_mfs_together_no_allowance(self):
        self.check("mfs", dict(ordinary=60000.0, deduction=16100.0, p_loss_active=10000.0), lt=10000.0)

    def test_net_passive_income_flows_to_niit(self):
        exp = self.check("single", dict(ordinary=250000.0, deduction=16100.0, p_inc=30000.0, p_loss_other=5000.0), lt=20000.0)
        self.assertGreater(exp["niit"], 0.0)


if __name__ == "__main__":
    unittest.main()
