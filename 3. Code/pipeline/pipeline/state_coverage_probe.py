"""STATE TAX COVERAGE PROBE across state x filing status x age (D-016): which (state, filing, age) the tax engine's state calculator resolves, and why not when it does not.

    _venv\\Scripts\\python.exe pipeline\\state_coverage_probe.py [--out reports/STATE_COVERAGE_<tag>.csv] [--tag before]

It drives the projection team's adapter (retirement_engine/retirement/tax_real.py + persona_converter.py, read from git branch origin/retirement_engine into a temp folder at run time; their code is not copied into
our tree) on OUR local copy of the tax engine, with persona variants built from two real client files (single, married joint). Nothing is edited.
"""
import argparse, copy, csv, json, os, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
ENG = (ROOT.parent / "INTEGRATION_2026-11-17" / "tax_engine" / "annual_tax_engine_v2").resolve()
CL = (ROOT.parent / "CLIENTS_100_2026-11-16").resolve()
REPO = (ROOT.parent / "repository").resolve()
STATES = "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split()
AGES = [45, 64, 66, 78]


def fetch_adapter(tmp):
    pkg = Path(tmp) / "retirement"
    pkg.mkdir(parents=True, exist_ok=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    for f in ("tax_real", "persona_converter"):
        out = subprocess.run(["git", "-C", str(REPO), "show", f"origin/retirement_engine:retirement_engine/retirement/{f}.py"], capture_output=True, check=True).stdout
        (pkg / f"{f}.py").write_bytes(out)


def set_age(p, age, who):
    pe = p["household"].get(who)
    if isinstance(pe, dict):
        pe["date_of_birth"] = f"{2026 - age}-06-15"


def facts(person, filing, age, year=2027):
    retired = age >= 65
    f = {"filing_status": filing, "state": None, "ages": [], "year": year, "early_events": [], "wages": 0.0, "pre_tax_contributions": 0.0, "social_security": 0.0, "other_income_taxable": 0.0,
         "interest": 6181.0, "ordinary_dividends": 298.0, "qualified_dividends": 2985.0, "tax_exempt_interest": 0.0, "capital_gain_distributions": 0.0, "short_term_gain": 0.0, "long_term_gain": 6000.0,
         "tax_deferred_withdrawals_taxable": 0.0, "roth_withdrawals_taxable": 0.0, "annuity_income_taxable": 0.0, "excluded_wealth_withdrawals": 0.0, "early_withdrawal_base": 0.0,
         "carry_short_loss": 0.0, "carry_long_loss": 0.0}
    if retired:
        f["social_security"], f["tax_deferred_withdrawals_taxable"] = 30000.0, 40000.0
    else:
        f["wages"] = 80000.0
    return f


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="probe")
    a = ap.parse_args()
    tmp = tempfile.mkdtemp(prefix="lpl_adapter_")
    fetch_adapter(tmp)
    sys.path[:0] = [tmp, str(ENG)]
    os.chdir(ENG)
    from retirement.tax_real import RealTax                                   # noqa: E402
    from retirement import persona_converter                                  # noqa: E402
    templates = {"single": json.load(open(CL / "personas" / "CL005.json", encoding="utf-8")), "married_joint": json.load(open(CL / "personas" / "CL001.json", encoding="utf-8"))}
    rows = []
    rts = {}
    for filing, tpl in templates.items():
        rts[filing] = RealTax(copy.deepcopy(tpl), {"last_age": 100})
    t0 = time.time()
    for filing, tpl in templates.items():
        rt = rts[filing]
        for st in STATES:
            for age in AGES:
                p = copy.deepcopy(tpl)
                p["household"]["state"], p["household"]["retirement_state"], p["household"]["local_jurisdiction"] = st, None, None
                set_age(p, age, "primary")
                set_age(p, age, "spouse")
                rt.persona = persona_converter.persona_to_0_9(p, 100)
                rt.cache, rt.notes = {}, set()
                f = facts(None, filing, age)
                f["state"] = st
                try:
                    out = rt(f)
                    status, tax, why = out["detail"].get("state_status"), out["state_tax"], "; ".join(sorted(rt.notes))[:260]
                except Exception as e:                                          # federal refusal
                    status, tax, why = "FEDERAL_REFUSED", None, str(e)[:260]
                rows.append({"state": st, "filing": filing, "age": age, "resolved": tax is not None, "state_tax": tax, "status": status, "reason": why})
    out_csv = ROOT / "reports" / f"STATE_COVERAGE_{a.tag}.csv"
    with open(out_csv, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} cases in {time.time()-t0:.0f} s -> {out_csv}")
    for filing in templates:
        line = []
        for age in AGES:
            ok = sum(1 for r in rows if r["filing"] == filing and r["age"] == age and r["resolved"])
            line.append(f"age {age}: {ok}/51")
        print(f"{filing:14s}", "  ".join(line))


if __name__ == "__main__":
    main()
