"""The whole path the browser takes, against the real engine.

POST a run, poll it the way `pollRun` does, print every log line as it
arrives, then read the artifacts back.

    .venv-api/Scripts/python.exe tests/test_integrated_http.py [quick|full]
"""

from __future__ import annotations

import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.request

BASE = os.environ.get("API_BASE", "http://127.0.0.1:8000")
MODE = (sys.argv[1] if len(sys.argv) > 1 else "quick")
HERE = pathlib.Path(__file__).resolve().parent
FIX = pathlib.Path(
    os.environ.get("FIXTURE_DIR", "engines/optimiser/tests/fixtures_final/GEN_4300")
)


def call(method: str, path: str, body=None):
    req = urllib.request.Request(
        BASE + path, method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read().decode()
            return r.status, (json.loads(raw) if raw.strip().startswith(("{", "[")) else raw)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}")


# What the browser holds after the persona and portfolio steps -- the flat
# draft and the accounts tree, verbatim in shape. This is the production path:
# the server normalises both, so a failure here is a failure a user would hit.
DRAFT = {
    "date_of_birth": "1968-03-14", "spouse_date_of_birth": "",
    "filing_status": "married_joint", "state": "TX",
    "employment_status": "employee", "annual_gross": "140000",
    "retirement_age": "65", "withdrawal_start_age": "66",
    "income_need": "72000", "income_need_basis": "after_tax",
    "investable_wealth": "1165000", "risk_change": "same",
    "max_tolerable_loss": "25", "cash_for_taxes": "", "flags": [],
}

ACCOUNTS = [
    {"account_id": "BRK-1", "account_type": "taxable_brokerage", "tax_bucket": "taxable",
     "owner": "primary", "scope": "in_scope", "value": "980000", "facts": [],
     "holdings": [
         {"holding_id": "H1", "holding_name": "Vanguard Total Stock Market",
          "ticker": "VTI", "product_type": "etf", "market_value": "680000",
          "lots": [
              {"lot_id": "L1", "acquisition_date": "2014-03-12", "how_acquired": "purchase",
               "units": None, "market_value": "400000", "basis_total": "150000",
               "basis_status": "known"},
              {"lot_id": "L2", "acquisition_date": "2021-11-19", "how_acquired": "purchase",
               "units": None, "market_value": "280000", "basis_total": "240000",
               "basis_status": "known"}]},
         {"holding_id": "H2", "holding_name": "iShares Core US Aggregate Bond",
          "ticker": "AGG", "product_type": "etf", "market_value": "300000",
          "lots": [{"lot_id": "L3", "acquisition_date": "2019-05-02",
                    "how_acquired": "purchase", "units": None, "market_value": "300000",
                    "basis_total": "295000", "basis_status": "known"}]}]},
    {"account_id": "ROTH-1", "account_type": "roth_ira", "tax_bucket": "tax_free",
     "owner": "primary", "scope": "in_scope", "value": "185000", "facts": [],
     "holdings": [
         {"holding_id": "H3", "holding_name": "Vanguard S&P 500", "ticker": "VOO",
          "product_type": "etf", "market_value": "185000",
          "lots": [{"lot_id": "L4", "acquisition_date": "2016-01-15",
                    "how_acquired": "purchase", "units": None, "market_value": "185000",
                    "basis_total": None, "basis_status": "not_applicable"}]}]},
]


def main() -> int:
    status, started = call("POST", "/v1/runs", {
        "persona": DRAFT, "accounts": ACCOUNTS, "proposals": [], "mode": MODE,
    })
    if status != 200:
        print("POST /v1/runs failed:", status, started)
        return 1
    run_id = started["run_id"]
    print(f"run {run_id}  cached={started.get('cached')}  mode={MODE}\n")

    seen, t0, last_stage = 0, time.time(), None
    while True:
        _, s = call("GET", f"/v1/runs/{run_id}?since={seen}")
        seen = s.get("log_total", seen)
        for line in s.get("log", []):
            ev = line.get("event")
            if ev == "stage":
                print(f"  [{line.get('elapsed_s', 0):6.1f}s] "
                      f"{line.get('done')}/{line.get('total')}  {line.get('stage')}")
            else:
                print(f"  [{line.get('elapsed_s', 0):6.1f}s] {ev} "
                      f"{ {k: v for k, v in line.items()
                           if k not in ('t', 'event', 'elapsed_s')} }")
        if s["status"] in ("complete", "failed"):
            print(f"\nfinished: {s['status']} in {time.time() - t0:.0f}s")
            if s["status"] == "failed":
                print("error:", s.get("error"))
                return 1
            break
        if time.time() - t0 > 2400:
            print("gave up after 40 minutes")
            return 1
        time.sleep(1.2)

    _, dec = call("GET", f"/v1/runs/{run_id}/artifact/decision.json")
    _, cands = call("GET", f"/v1/runs/{run_id}/artifact/candidates.json")
    _, man = call("GET", f"/v1/runs/{run_id}/artifact/manifest.json")

    print("\n--- decision ---")
    print(json.dumps(dec, indent=1)[:900])
    print(f"\n--- {len(cands)} candidates ---")
    for c in cands:
        q = c["cost_to_switch"]
        n = c["net_benefit"]
        print(f"  {c['id']} {c['family']:<11} {c['label'][:34]:<34} "
              f"cost={q['value'] or q['caveat']:<14} net={n['value'] or n['caveat']:<14} "
              f"{'CHOSEN' if c['is_chosen'] else ''}")
    print("\n--- manifest ---")
    print(json.dumps(man, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
