"""EQUIVALENCE + SPEED test of tax_fast against the engine's own run_persona_ci (D-015).
    _venv\Scripts\python.exe pipeline\test_tax_fast.py [N clients] [--all]
For each client and scenario the official call (engine untouched) is run FIRST, then the memoised path (cold, then warm); the full JSON outputs must be identical."""
import json, os, sys, time, statistics as st
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
ENG = os.path.abspath(os.path.join(ROOT, "..", "INTEGRATION_2026-11-17", "tax_engine", "annual_tax_engine_v2"))
CLD = os.path.abspath(os.path.join(ROOT, "..", "CLIENTS_100_2026-11-16"))
sys.path.insert(0, ENG); os.chdir(ENG)
from annual_tax.engine import AnnualTaxEngine
from annual_tax.event_adapter import context_for_engine
from annual_tax.persona_ci_bridge import build_from_persona_ci
import tax_fast

def attest(**o):
    b = {'coverage': {'complete': True, 'income_sources': ['earnings', 'capital'], 'source_id': 'coverage-attestation'}, 'wash_status': {'coverage_start': '2026-10-01', 'coverage_end': '2027-01-31', 'source_id': 'wash-review'},
         'income': {'scope_supported': True, 'source_id': 'annual-income'}, 'deduction': {'method': 'basic_standard', 'eligible': True, 'itemized_amount': None, 'source_id': 'deduction-review'},
         'tax_computation': {'rate_schedule_applicable': True, 'worksheet_applicable': True, 'source_id': 'worksheet-review'}, 'niit': {'applicability': 'not_applicable', 'magi': None, 'investment_income': None, 'source_id': 'niit-review'},
         'credits': {'nonrefundable_eligible': '0', 'source_id': 'credits-review'}, 'other_taxes': {'pre_credit': '0', 'post_credit_excluding_niit': '0', 'complete': True, 'source_id': 'other-taxes-review'}}
    b.update(o); return b

def main():
    allc = "--all" in sys.argv
    n = 100 if allc else int((sys.argv[1:] or ["10"])[0])
    ids = [f"CL{k:03d}" for k in range(1, 101)]
    ids = ids if allc else ids[::max(1, 100 // n)][:n]
    eng = AnnualTaxEngine(); CTX = context_for_engine(eng, 2026)
    cases = []
    for cid in ids:
        per = json.load(open(f"{CLD}/personas/{cid}.json", encoding="utf-8")); ci = json.load(open(f"{CLD}/ci/{cid}_ci.json", encoding="utf-8"))
        lots = build_from_persona_ci(per, ci, [], CTX, attest(), eng.policy)["opening_state"]["lots"]
        ev = []
        if lots:
            l = lots[0]
            ev = [{'event_id': 'e1', 'event_type': 'sale', 'owner_id': l['owner_id'], 'account_id': l['account_id'], 'asset_id': l['asset_id'], 'effective_date': '2026-12-01', 'units': str(float(l['units']) / 2), 'gross_proceeds': '2000'}]
        for name, e, a in (("sale", ev, attest()), ("no_events", [], attest()), ("ss_niit", ev, attest(social_security={'benefits_received': '20000', 'adjustments_all_deductible_in_worksheet': True, 'source_id': 'ssa-1099'}, niit={'applicability': 'computed', 'magi': None, 'investment_income': '1000', 'source_id': 'niit-review'}))):
            cases.append((cid, name, per, ci, e, a))
    ref, t_ref = [], []
    for cid, name, per, ci, e, a in cases:
        t = time.perf_counter(); r = tax_fast.run(eng, per, ci, e, CTX, a); t_ref.append(time.perf_counter() - t); ref.append(json.dumps(r, sort_keys=True, default=str))
    tax_fast.install()
    cold, warm, bad = [], [], []
    for (cid, name, per, ci, e, a), want in zip(cases, ref):
        t = time.perf_counter(); r1 = tax_fast.run(eng, per, ci, e, CTX, a); cold.append(time.perf_counter() - t)
        t = time.perf_counter(); r2 = tax_fast.run(eng, per, ci, e, CTX, a); warm.append(time.perf_counter() - t)
        for r in (r1, r2):
            if json.dumps(r, sort_keys=True, default=str) != want:
                bad.append((cid, name))
    status = {}
    for want in ref:
        s = json.loads(want)["status"]; status[s] = status.get(s, 0) + 1
    ms = lambda v: f"median {1000*st.median(v):.0f} ms, mean {1000*st.mean(v):.0f} ms, max {1000*max(v):.0f} ms"
    print(f"{len(cases)} cases ({len(ids)} clients x 3 scenarios); statuses of the official answers: {status}")
    print("official (engine untouched):", ms(t_ref)); print("fast, cold client:", ms(cold)); print("fast, same client again:", ms(warm))
    print("IDENTICAL outputs:", not bad, "| mismatches:", bad[:10], "|", tax_fast.stats())

if __name__ == "__main__":
    main()
