""" (30 Nov 2026): the menu rule adds one risk anchor; the gate ages follow the run's last age. Synthetic rows, no client named."""
import unittest

import e2e_select as S
import gates as G


def row(pis, cvar_ci=0.10, r_ci=0.04):
    return {"cvar_ci": cvar_ci, "r_ci": r_ci, "all_pi_docs": {p["label"]: {} for p in pis}, "pis": [dict(p, eligible=True) for p in pis]}


PIS = [{"label": "Growth A", "advantage": {"10": 900}, "cvar": 0.14, "r_net": 0.060},
       {"label": "Growth B", "advantage": {"10": 800}, "cvar": 0.13, "r_net": 0.058},
       {"label": "Growth C", "advantage": {"10": 700}, "cvar": 0.12, "r_net": 0.055},
       {"label": "Balanced 60/40", "advantage": {"10": -150}, "cvar": 0.09, "r_net": 0.050},     # negative 10-year score, less tail risk
       {"label": "Cash heavy", "advantage": {"10": -400}, "cvar": 0.03, "r_net": 0.030}]


class Menu(unittest.TestCase):
    def test_advantage_alone_misses_the_low_risk_candidate(self):
        out, _ = S.pick(row(PIS), 3, "advantage")
        self.assertNotIn("Balanced 60/40", [p["label"] for p in out])

    def test_menu_adds_the_best_candidate_within_the_clients_tail_risk(self):
        out, _ = S.pick(row(PIS), 3, "menu")
        labels = [p["label"] for p in out]
        self.assertEqual(labels[:3], ["Growth A", "Growth B", "Growth C"])
        self.assertEqual(labels[3], "Balanced 60/40")              # highest net return among cvar <= the CI's

    def test_no_anchor_when_nothing_is_within_the_clients_risk(self):
        out, _ = S.pick(row(PIS, cvar_ci=0.01), 3, "menu")
        self.assertEqual(len(out), 3)


class GateAges(unittest.TestCase):
    def test_ages_follow_the_last_age(self):
        self.assertEqual(G.gate_ages({"last_age": 104}), (80.0, 90.0, 104.0))
        self.assertEqual(G.gate_ages({}), (80.0, 90.0, 100.0))


if __name__ == "__main__":
    unittest.main()
