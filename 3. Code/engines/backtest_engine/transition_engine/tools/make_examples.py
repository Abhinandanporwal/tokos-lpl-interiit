"""Regenerate examples/*.json: a minimal request (CI + weights, persona looked up), a full request (persona, moves, several proposals, options) and the answer to the minimal one.
    python tools/make_examples.py
All clients are synthetic (the 54 reference personas, hand-built accounts). tests/test_gateway.py prices every example, so they cannot go stale."""
import copy
import json
import os
import sys
import warnings

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.abspath(os.path.join(HERE, ".."))
for p in (os.path.join(ENGINE, "src"), os.path.join(ENGINE, "tests")):
    sys.path.insert(0, p)
warnings.filterwarnings("ignore")


def main():
    import catalogue as C
    from transition import gateway as G
    out = os.path.join(ENGINE, "examples")
    os.makedirs(out, exist_ok=True)
    p = copy.deepcopy(C.PERSONAS["P17"])
    x = p["wealth"]["investable_wealth"]
    a = round(0.6 * x, 2)
    ci = C.ci_of(p, [C.taxable("A1", [("VTI", [(a, 0.7, 900)]), ("AGG", [(round(x - a, 2), 0.95, 900)])])])
    minimal = {"request_id": "example-minimal", "ci": ci, "pi": {"weights": {"VTI": 0.5, "AGG": 0.3, "VXUS": 0.2}}}
    json.dump(minimal, open(os.path.join(out, "request_minimal.json"), "w", encoding="utf-8"), indent=1)
    p2 = C.persona("P20", state="TN", income=210000)
    ci2 = C.ci_of(p2, [C.taxable("A1", [("VTI", [(150000.0, 0.6, 900), (50000.0, 0.9, 200)]), ("AGG", [(80000.0, 0.95, 900)])]), C.ira("A2", [("VTI", 120000.0)]), C.bank("A5", 40000.0)])
    full = {"request_id": "example-full", "ci": ci2, "persona": p2, "moves": [{"type": "roth_conversion", "account_id": "A2", "fraction": 0.25}],
            "pis": [{"label": "growth tilt", "weights": {"VTI": 0.55, "VXUS": 0.25, "AGG": 0.2}}, {"label": "income tilt", "weights": {"VTI": 0.3, "AGG": 0.5, "VXUS": 0.1}, "cash_weight": 0.1},
                    {"label": "same as the client holds, no Roth conversion", "weights": {"VTI": 0.6, "AGG": 0.4}, "moves": []}],
            "annuity": "keep", "options": {"mode": "exact", "bands": True, "record": False, "verify": True}}
    json.dump(full, open(os.path.join(out, "request_full.json"), "w", encoding="utf-8"), indent=1)
    ans = G.price(minimal)
    ans["results"][0]["result"] = {k: ans["results"][0]["result"][k] for k in ("status", "grand_total_cost", "total_one_off_cost", "moves_cost", "by_category", "dollars_by_product", "plan", "flags", "checks")}   # the full result is long; the keys shown are the ones to read first
    json.dump(ans, open(os.path.join(out, "response_minimal.json"), "w", encoding="utf-8"), indent=1)
    print("wrote", sorted(os.listdir(out)), "| minimal request status", ans["status"], "cost", ans["results"][0]["summary"]["grand_total_cost"])


if __name__ == "__main__":
    main()
