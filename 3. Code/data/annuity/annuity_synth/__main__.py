"""Command line:
  python -m annuity_synth tables    [--date D] [--out DIR] [--no-history]
  python -m annuity_synth validate  [--report FILE]
  python -m annuity_synth horizon   PERSONA_JSON [--date D]
  python -m annuity_synth complete  CI_JSON [--persona PERSONA_JSON]
  python -m annuity_synth test-cis  --client-set DIR [--out DIR] [--max-templates N]
Common: --data-root DIR (else $ANNUITY_SYNTH_DATA_ROOT, else the folder that holds this package), --config DIR."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import Synth


def main(argv=None):
    ap = argparse.ArgumentParser(prog="annuity_synth")
    ap.add_argument("--data-root")
    ap.add_argument("--config")
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("tables"); t.add_argument("--date"); t.add_argument("--out"); t.add_argument("--no-history", action="store_true")
    v = sub.add_parser("validate"); v.add_argument("--report")
    h = sub.add_parser("horizon"); h.add_argument("persona"); h.add_argument("--date")
    c = sub.add_parser("complete"); c.add_argument("ci"); c.add_argument("--persona")
    tc = sub.add_parser("test-cis"); tc.add_argument("--client-set", required=True); tc.add_argument("--out"); tc.add_argument("--max-templates", type=int)
    a = ap.parse_args(argv)
    s = Synth(a.data_root, a.config)
    if a.cmd == "tables":
        from .tables import build
        files = build(s, a.date, Path(a.out) if a.out else None, history=not a.no_history)
        print(f"{len(files)} tables written for {a.date or s.market.latest_date}")
    elif a.cmd == "validate":
        from .validate import run
        ok, n, C = run(s, Path(a.report) if a.report else s.cfg.dir.parent / "VALIDATION_REPORT.md")
        for name, o, d in C:
            if not o:
                print("FAIL:", name, d)
        print(f"{ok}/{n} checks pass")
        raise SystemExit(0 if ok == n else 1)
    elif a.cmd == "horizon":
        p = json.loads(Path(a.persona).read_text(encoding="utf-8"))
        recs = p if isinstance(p, list) else [p]
        print(json.dumps([s.longevity.report(s.household(r, a.date)) for r in recs], indent=1))
    elif a.cmd == "complete":
        ci = json.loads(Path(a.ci).read_text(encoding="utf-8"))
        pers = json.loads(Path(a.persona).read_text(encoding="utf-8")) if a.persona else None
        out = [s.contracts.complete_contract(acc, h_, ci["valuation_date"], pers) for acc in ci["accounts"]
               if acc["account_type"].startswith("annuity") for h_ in acc["holdings"]]
        print(json.dumps(out, indent=1, default=str))
    elif a.cmd == "test-cis":
        from .cases import CaseBuilder
        d = Path(a.client_set)
        cif = next(d.rglob("all_ci.json")); pf = cif.with_name("all_personas.json")
        load = lambda f: (lambda x: x if isinstance(x, list) else list(x.values()))(json.loads(f.read_text(encoding="utf-8")))
        cis, res = CaseBuilder(s).build(load(cif), {p["persona_id"]: p for p in load(pf)}, validate=True, max_templates=a.max_templates)
        out = Path(a.out or "annuity_test_cis"); out.mkdir(parents=True, exist_ok=True)
        for ci in cis:
            (out / f"{ci['ci_id']}.json").write_text(json.dumps(ci, indent=1), encoding="utf-8")
        (out / "results.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
        print(f"{len(cis)} test CIs written to {out}; " + ", ".join(f"{k} {sum(r['status'] == k for r in res)}" for k in ("pass", "fail", "not applicable")))


if __name__ == "__main__":
    main()
