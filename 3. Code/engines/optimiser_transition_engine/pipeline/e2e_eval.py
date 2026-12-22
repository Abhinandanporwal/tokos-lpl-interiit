"""END-TO-END EVALUATION of the chosen PI against its CI (master-engine track, D-042): back-test (design period only) AND the retirement projection on the same simulated futures.

    python pipeline/e2e_eval.py ROWS.jsonl --arm C --clients-dir loop/campaign/J83 --out loop/logs/e2e_J83.jsonl --paths 20 [--limit 5] [--skip-projection]

Per client: (1) bt_pair_eval logic (design period Dec 2016 to Oct 2024, current transition engine), (2) the  yearly path generator (one scenario set per client, seed fixed, the SAME set for the CI and the PI), (3) retirement.project for the CI and for the PI with that set.
The retirement engine and the generator are the branch copies in MASTER_ENGINE_2026-11-19/work (copies of REPO_BRANCHES, read-only originals).  A projection needs about 15 to 40 s per path and portfolio (the real tax engine is called every year)."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT.parent
W = PROJECT / "MASTER_ENGINE_2026-11-19" / "work"
CL = PROJECT / "CLIENTS_100_2026-11-16"
sys.path.insert(0, str(ROOT / "pipeline"))


def load_client(base, clients_dir):
    if base.startswith("CL"):
        return (json.load(open(CL / "ci" / f"{base}_ci.json", encoding="utf-8")), json.load(open(CL / "personas" / f"{base}.json", encoding="utf-8")))
    d = Path(clients_dir)
    return (json.load(open(d / "c" / f"{base}.json", encoding="utf-8")), json.load(open(d / "p" / f"{base}.json", encoding="utf-8")))


def to_0120(persona):
    """the retirement engine's persona converter (to the tax engine's 0.9.0) handles 0.12.0 only: a 0.13.0 persona is cut back to 0.12.0 by removing the optional fields that only 0.13.0 has (net profit, SE health insurance, QBI fields, real estate professional, net rental amount, active participation). A projection of such a client therefore uses gross figures where the client stated net ones (REVIEW_LOG M-016)"""
    import copy
    p = copy.deepcopy(persona)
    if p.get("schema_version") != "0.13.0":
        return p
    p["schema_version"] = "0.12.0"
    hh = p.get("household") or {}
    people = [hh.get("primary"), hh.get("spouse")] + list(hh.get("dependents") or [])
    for q in people:
        if not isinstance(q, dict):
            continue
        for k in ("qbi_w2_wages", "qbi_unadjusted_basis", "qbi_specified_service", "real_estate_professional"):
            q.pop(k, None)
        ei = q.get("earned_income")
        if isinstance(ei, dict):
            ei.pop("annual_net_profit", None)
            ei.pop("se_health_insurance_premiums", None)
    for o in ((p.get("retirement") or {}).get("other_income") or []):
        if isinstance(o, dict):
            o.pop("net_annual_amount", None)
            o.pop("active_participation", None)
    return p


def make_scenarios(ci, persona, n_paths, seed, tag):
    """the  yearly path generator is a separate package that is ALSO called `retirement`: it is run as a subprocess (its own folder), and its scenario_set.json is read back"""
    import subprocess
    case = W / "cases" / tag
    case.mkdir(parents=True, exist_ok=True)
    (case / "ci.json").write_text(json.dumps(ci), encoding="utf-8")
    (case / "persona.json").write_text(json.dumps(persona), encoding="utf-8")
    out = W / "generated" / tag
    r = subprocess.run([sys.executable, "-I", "tools/generate_paths.py", str(case), "--paths", str(n_paths), "--seed", str(seed), "--last-age", "100", "--out", str(out)],
                       cwd=str(W / "pathgen_v1"), capture_output=True, text=True, timeout=1800)
    if r.returncode != 0 or not (out / "scenario_set.json").exists():
        raise RuntimeError("generator: " + (r.stderr or r.stdout)[-300:])
    return json.loads((out / "scenario_set.json").read_text(encoding="utf-8"))


def project_both(ci, pi, persona, n_paths, seed, tag="x"):
    """the same scenario set for both portfolios (RE-16: comparable only on the same markets)"""
    persona = to_0120(persona)
    scen = make_scenarios(ci, persona, n_paths, seed, tag)
    cwd = os.getcwd()
    os.chdir(str(W / "retirement"))
    sys.path.insert(0, str(W / "retirement"))
    try:
        import retirement
        res = {}
        for name, port in (("CI", ci), ("PI", pi)):
            t = time.time()
            r = retirement.project(persona, port, settings=None, scenario_set=scen, check_inputs=True)      # the retirement engine knows schema 0.12.0 (its input check refuses 0.13.0); the new optional fields are not used by it (REVIEW_LOG M-016)
            sm = r.get("summary") or {}
            res[name] = {"status": r.get("status"), "reason": r.get("reason") or str(r.get("problems") or r.get("errors") or "")[:200], "seconds": round(time.time() - t, 1),
                         "share_money_left": sm.get("share_of_paths_with_money_left_by_age"), "wealth_at_last_age": sm.get("wealth_at_last_age"),
                         "depletion_age_by_path": sm.get("depletion_age_by_path"), "any_shortfall": sm.get("share_of_paths_with_any_shortfall")}
        return res
    finally:
        os.chdir(cwd)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rows")
    ap.add_argument("--arm", default="C")
    ap.add_argument("--clients-dir", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--paths", type=int, default=20)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--skip-projection", action="store_true")
    ap.add_argument("--skip-backtest", action="store_true")
    a = ap.parse_args()
    a.rows, a.out = str(Path(a.rows).resolve()), str(Path(a.out).resolve())
    if a.clients_dir:
        a.clients_dir = str(Path(a.clients_dir).resolve())
    rows = [json.loads(l) for l in open(a.rows, encoding="utf-8")]
    rows = [r for r in rows if r.get("kind") == "client" and r["client"].endswith("__" + a.arm) and r.get("best_pi")]
    if a.limit:
        rows = rows[: a.limit]
    outp = Path(a.out)
    done = {json.loads(l)["client"] for l in outp.read_text(encoding="utf-8").splitlines() if l.strip()} if outp.exists() else set()
    bt = None
    with open(outp, "a", encoding="utf-8") as f:
        for r in rows:
            base = r["client"].rsplit("__", 1)[0]
            if base in done:
                continue
            ci, persona = load_client(base, a.clients_dir)
            rec = {"client": base, "choice": (r.get("choice") or {}).get("best"), "advantage10": (r.get("choice") or {}).get("best_advantage")}
            def _crypto(doc):
                return any("crypto" in str(h.get("exposure_class", "")).lower() or "bitcoin" in str(h.get("data_domain", "")).lower() or "ethereum" in str(h.get("data_domain", "")).lower()
                           for acc in doc.get("accounts", []) for h in acc.get("holdings", []))
            rec["holds_crypto"] = bool(_crypto(ci) or _crypto(r["best_pi"]))          # M-009: for such a client the projection is read by medians / percentiles only, never by the 'average' wealth
            if not a.skip_backtest:
                import bt_pair_eval as B
                try:
                    rec["backtest"] = B.pair(ci, r["best_pi"], persona)
                except Exception as e:  # noqa: BLE001
                    rec["backtest_error"] = repr(e)[:300]
            if not a.skip_projection:
                try:
                    rec["projection"] = project_both(ci, r["best_pi"], persona, a.paths, a.seed, tag=base)
                except Exception as e:  # noqa: BLE001
                    rec["projection_error"] = repr(e)[:300]
            f.write(json.dumps(rec, default=str) + "\n")
            f.flush()


if __name__ == "__main__":
    main()
