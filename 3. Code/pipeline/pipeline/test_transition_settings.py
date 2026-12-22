""": the settings every pricing call of the chain sends to the transition engine, and the record of a client with no usable proposal. Hand-made SYNTHETIC rows; no engine runs."""
import contextlib
import io
import json
import re
import tempfile
import unittest
from pathlib import Path

import e2e_select
import integrated

HERE = Path(__file__).resolve().parent


class TheSettings(unittest.TestCase):
    def test_what_is_sent(self):
        o = integrated.transition_options(bands=False)
        self.assertEqual((o["mode"], o["detail"], o["bands"], o["min_completion"]), ("exact", "summary", False, 0.90))
        self.assertEqual(o["config"], {"placement": "follow_record", "time_budget": 300.0, "time_limit": 60.0})
        full = integrated.transition_options("full", record=False)
        self.assertEqual((full["detail"], full["record"], full["config"]), ("full", False, o["config"]))

    def test_a_caller_cannot_change_the_shared_settings(self):
        integrated.transition_options()["config"]["placement"] = "household"
        self.assertEqual(integrated.TRANSITION_CONFIG["placement"], "follow_record")

    def test_no_pricing_call_of_the_chain_writes_its_own_options(self):
        for name, calls in (("integrated.py", 3), ("feedback.py", 1), ("route_report.py", 1)):
            text = (HERE / name).read_text(encoding="utf-8")
            self.assertEqual(len(re.findall(r'"options": transition_options\(', text)), calls, name)
            self.assertEqual(re.findall(r'"options": \{', text), [], name)

    def test_the_completion_share_is_kept_per_proposal(self):
        got = integrated._summ({"status": "ok", "trusted": False, "summary": {"completion_share": 0.5, "grand_total_cost": 1.0}, "warnings": [{"code": "pi_partly_carried_out"}]})
        self.assertEqual((got["completion_share"], got["trusted"], got["warnings"]), (0.5, False, ["pi_partly_carried_out"]))


def pi(label, **over):
    return dict({"label": label, "status": "ok", "cost": 10.0, "trusted": True, "feasible": True, "eligible": True, "warnings": [], "advantage": {"10": 1.0}, "cvar": 0.1, "r_net": 0.05}, **over)


class AClientWithNoUsableProposal(unittest.TestCase):
    def test_the_reasons_are_named(self):
        self.assertEqual(e2e_select.why_not_eligible(pi("a", trusted=False, warnings=["plans_kept_unchanged", "pi_partly_carried_out"])), "not trusted: pi_partly_carried_out")
        self.assertEqual(e2e_select.why_not_eligible(pi("a", status="infeasible", cost=None, error="infeasible")), "not priced: infeasible (infeasible)")
        self.assertEqual(e2e_select.why_not_eligible(pi("a", feasible=False)), "fails the client's own risk rule")

    def test_the_record_counts_them_and_recommends_nothing(self):
        row = {"pis": [pi("a", trusted=False, eligible=False, warnings=["pi_partly_carried_out"], completion_share=0.4), pi("b", trusted=False, eligible=False, warnings=["pi_partly_carried_out"], completion_share=0.7),
                       pi("c", feasible=False, eligible=False)], "all_pi_docs": {}, "choice": {"reason": "x"}}
        r = e2e_select.no_proposal_record("C1", row, None)
        self.assertEqual((r["status"], r["recommendation"], r["why"], r["proposals"], r["highest_completion_share_not_trusted"]), ("no_usable_proposal", None, "no eligible proposal", 3, 0.7))
        self.assertEqual(r["reasons"], {"not trusted: pi_partly_carried_out": 2, "fails the client's own risk rule": 1})

    def test_a_client_without_a_finished_row(self):
        r = e2e_select.no_proposal_record("C2", None, {"errors": ["optimiser: boom"]})
        self.assertEqual((r["why"], r["errors"], r["recommendation"]), ("no finished optimiser row for this client", ["optimiser: boom"], None))

    def test_a_row_marked_not_ok_that_holds_proposals_still_gets_reasons(self):
        failed = {"errors": [], "choice": {"fallback": "no PI could be priced with a trusted verdict"},
                  "pis": [pi("a", status="infeasible", cost=None, eligible=False, trusted=False, error="infeasible", error_message="account ACC02 would have to hold more"),
                          {"label": "b", "status": "no_pi_file", "cost": None, "trusted": False}]}
        r = e2e_select.no_proposal_record("C1", None, failed)
        self.assertEqual((r["why"], r["optimiser_row_marked_not_ok"], r["proposals"]), ("no eligible proposal", True, 2))
        self.assertEqual(r["reasons"], {"not priced: infeasible (infeasible)": 1, "not priced: no_pi_file": 1})
        self.assertEqual(r["engine_message_examples"], {"not priced: infeasible (infeasible)": "a: account ACC02 would have to hold more"})
        self.assertEqual(r["optimiser_says"], "no PI could be priced with a trusted verdict")

    def run_select(self, rows, ids):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            for sub, name in (("personas", "%s.json"), ("ci", "%s_ci.json")):
                (d / "clients" / sub).mkdir(parents=True)
                for c in ids:
                    (d / "clients" / sub / (name % c)).write_text(json.dumps({"household": {}}), encoding="utf-8")
            (d / "rows.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                e2e_select.main(["--rows", str(d / "rows.jsonl"), "--clients-dir", str(d / "clients"), "--ids", ",".join(ids), "--out", str(d / "out")])
            return json.loads((d / "out" / "no_usable_proposal.json").read_text(encoding="utf-8")), json.loads((d / "out" / "selection.json").read_text(encoding="utf-8"))

    def test_the_selection_step_writes_the_record(self):
        good = {"kind": "client", "ok": True, "client": "C1", "pis": [pi("a")], "all_pi_docs": {"a": {}}, "cvar_ci": 0.2, "r_ci": 0.01, "choice": {}}
        bad = {"kind": "client", "ok": True, "client": "C2", "pis": [pi("a", trusted=False, eligible=False, warnings=["pi_placement_differs"])], "all_pi_docs": {}, "cvar_ci": 0.2, "r_ci": 0.01, "choice": {}}
        crashed = {"kind": "client", "ok": False, "client": "C3", "errors": ["optimiser: boom"]}
        none, sel = self.run_select([good, bad, crashed], ["C1", "C2", "C3"])
        self.assertEqual([x["client"] for x in sel], ["C1"])
        self.assertEqual([(x["client"], x["why"]) for x in none], [("C2", "no eligible proposal"), ("C3", "no finished optimiser row for this client")])
        self.assertEqual(none[1]["errors"], ["optimiser: boom"])

    def test_the_record_is_an_empty_list_when_every_client_has_a_proposal(self):
        good = {"kind": "client", "ok": True, "client": "C1", "pis": [pi("a")], "all_pi_docs": {"a": {}}, "cvar_ci": 0.2, "r_ci": 0.01, "choice": {}}
        self.assertEqual(self.run_select([good], ["C1"])[0], [])


if __name__ == "__main__":
    unittest.main()
