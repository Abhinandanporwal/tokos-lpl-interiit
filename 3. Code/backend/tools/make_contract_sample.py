"""Build a sample run in the shape PROPOSAL_FIELDS.md describes.

    .venv-api/Scripts/python.exe tools/make_contract_sample.py SOURCE_RUN_ID

The investor proposal is written against the engine team's newer artifacts.
The server now runs them -- optimiser V24, retirement V27, comparison V33 (3
Dec 2026) -- so `scorecard[].kind`, `figures.retirement`, `figures.backtest`,
`criteria` and `provenance.seeds` come from a real run. Runs made before the
upgrade still lack them, which is what this sample is for.

So an older run cannot verify the page. This
builds one sample run in the new shape, carrying the REAL numbers of an
existing run wherever they exist, so the layout, the sentence rules and the
charts can be checked now and the only thing left to change later is where
the data comes from.

It writes to `jobs/r_sample_contract`, which is clearly not a client run, and
never touches the source run.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = "r_sample_contract"


def q(x):
    """A Quantity or a plain number -> float or None."""
    if isinstance(x, dict):
        x = x.get("value")
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        raise SystemExit(__doc__.strip().splitlines()[2].strip())
    src = ROOT / "jobs" / argv[1]
    if not src.is_dir():
        raise SystemExit(f"no such run: {src}")

    raw_cmp = json.loads((src / "comparison" / "result.json").read_text(encoding="utf-8"))
    persona = json.loads((src / "input" / "persona.json").read_text(encoding="utf-8"))
    ci = json.loads((src / "input" / "ci.json").read_text(encoding="utf-8"))

    cands = raw_cmp.get("candidates") or []
    dec = raw_cmp.get("decision") or {}
    sel = dec.get("selected") or {}
    per_pi = (sel.get("per_pi") or {})

    def entry(c: dict, kind: str) -> dict:
        rt = c.get("rt") or {}
        bt = c.get("bt") or {}
        fan = rt.get("fan") or {}
        rows = ((per_pi.get(c.get("label")) or {}).get("rows") or []) if kind != "current" else []
        return {
            "kind": kind,
            "label": c.get("label"),
            "break_even_age": None,          # V31 will carry this
            "criteria": [
                {"crit": r.get("crit"), "status": r.get("status"),
                 "a": r.get("a"), "b": r.get("b"), "d": r.get("d"), "se": r.get("se"),
                 "worst_age": r.get("worst_age"), "best_age": r.get("best_age")}
                for r in rows if isinstance(r, dict)
            ],
            "paired_vs_ci": {"lifetime_tax_lower_share": None},
            "wealth_difference_by_age": {"ages": fan.get("ages"), "middle": None},
            "figures": {
                "day0": {
                    "amount": (c.get("day0_cost") or {}).get("amount"),
                    "share_of_value": (c.get("day0_cost") or {}).get("share_of_value"),
                    "by_category": (c.get("day0_cost") or {}).get("by_category") or {},
                },
                "tax": {"day0_tax": ((c.get("day0_cost") or {}).get("by_category") or {}).get("tax")},
                "placement_gap_usd": None,
                "retirement": {
                    "paths": rt.get("paths"),
                    "last_age": rt.get("last_age"),
                    # V25 splits the fan into gross and after-tax. Today's
                    # engine returns one fan; it is carried as the after-tax
                    # one, which is what the page leads with, and the gross
                    # fan is left absent rather than duplicated -- a copy
                    # would draw two identical lines and imply they differ.
                    "wealth_fan_after_tax": {
                        "ages": fan.get("ages"), "middle": fan.get("p50"),
                        "lowest_tenth": fan.get("p10"), "highest_tenth": fan.get("p90"),
                    },
                    "wealth_fan": None,
                    "success_by_age": rt.get("money_left_at"),
                    "cashflow_by_age": rt.get("cashflow_by_age"),
                    "yearly_amount": {"middle": rt.get("avg_spendable_median")},
                    "need_covered_share": rt.get("need_covered_share"),
                    "essential_spending_met": None,
                    "if_it_runs_out_age": {"middle": rt.get("depletion_age_median")},
                    "withdrawals_by_pool_median": rt.get("withdrawals_by_pool_median"),
                    "lifetime_tax_federal_median": rt.get("lifetime_tax_federal_median"),
                    "lifetime_tax_state_median": rt.get("lifetime_tax_state_median"),
                    "lifetime_costs_median": rt.get("lifetime_costs_median"),
                    "lifetime_tax_and_costs_median": rt.get("lifetime_tax_and_costs_median"),
                    "success_probability": rt.get("success_probability"),
                    "unfunded_share": rt.get("unfunded_share_mean"),
                    "wealth_at_last_age_after_tax": {"middle": rt.get("terminal_wealth_median")},
                },
                "backtest": {
                    "window": bt.get("window"),
                    "start_value": bt.get("start_value"),
                    "end_value_after_tax": bt.get("end_value_after_tax"),
                    "allocation_start": bt.get("allocation_start"),
                    "charts": bt.get("charts"),
                    "fees_paid": bt.get("fees_paid"),
                    "fee_and_cost_drag": bt.get("fee_and_cost_drag"),
                    "tax_drag": bt.get("tax_drag"),
                    "cagr_net_fees": bt.get("cagr_net_fees"),
                    "max_drawdown": bt.get("max_drawdown"),
                    "locked_share": bt.get("locked_share"),
                    "locked_frees_on": bt.get("locked_frees_on"),
                    "stress": bt.get("stress"),
                },
            },
        }

    current = next((c for c in cands if c.get("kind") == "current"), None)
    advisor = next((c for c in cands if c.get("kind") in ("advisor", "proposal")
                    and "pi" in str(c.get("label", "")).lower()), None)
    if advisor is None:
        advisor = next((c for c in cands if c is not current), None)
    # The optimiser's own pick: the best non-advisor proposal the run carried.
    optimiser = next((c for c in cands if c is not current and c is not advisor), None)

    scorecard = []
    if current:
        scorecard.append(entry(current, "current"))
    if advisor:
        scorecard.append(entry(advisor, "advisor"))
    if optimiser:
        scorecard.append(entry(optimiser, "optimiser"))

    settings = raw_cmp.get("settings") or {}
    out_cmp = {
        "decision": {
            "verdict": sel.get("verdict"),
            "winner_id": "CI00" if sel.get("winner") == "Current (CI)" else "PI01",
            "winner_label": sel.get("winner"),
            "confidence": (dec.get("confidence") or {}).get("grade"),
            "reason": sel.get("reason"),
        },
        "scorecard": scorecard,
        "rebalancing_rule": raw_cmp.get("rebalancing_rule"),
        "provenance": {
            "paths": settings.get("paths"),
            "last_age": settings.get("last_age"),
            "seeds_run": 1,
            "seeds": {"basis": "a single simulation seed"},
            "backtest_window": ((current or {}).get("bt") or {}).get("window", {}).get("label"),
            "mode": settings.get("mode"),
        },
    }

    # decision.json: the final portfolio, from the CI's own accounts.
    accounts = [
        {"label": a.get("account_type", "").replace("_", " ").title(),
         "owner": (a.get("owner") or "").title() or None,
         "value_before": a.get("value")}
        for a in (ci.get("accounts") or [])
    ]
    out_dec = {
        "final_portfolio": {
            "kind": "current" if sel.get("verdict") in ("keep", "no_suitable_candidate") else "proposed",
            "total_value": ci.get("total_value"),
            "sleeves_before": ((current or {}).get("bt") or {}).get("allocation_start"),
            "sleeves_after": ((advisor or {}).get("bt") or {}).get("allocation_start"),
            "accounts": accounts,
            "trades": [],
        }
    }

    dst = ROOT / "jobs" / SAMPLE
    (dst / "artifacts").mkdir(parents=True, exist_ok=True)
    (dst / "input").mkdir(parents=True, exist_ok=True)
    (dst / "artifacts" / "comparison.json").write_text(json.dumps(out_cmp, indent=1, default=str), encoding="utf-8")
    (dst / "artifacts" / "decision.json").write_text(json.dumps(out_dec, indent=1, default=str), encoding="utf-8")
    shutil.copy(src / "input" / "persona.json", dst / "input" / "persona.json")
    shutil.copy(src / "input" / "ci.json", dst / "input" / "ci.json")
    # The artifact endpoint refuses a run that is not complete.
    (dst / "state.json").write_text(json.dumps({
        "run_id": SAMPLE, "status": "complete",
        "note": "a SAMPLE in the PROPOSAL_FIELDS.md shape, built by tools/make_contract_sample.py; not a client run",
    }), encoding="utf-8")

    print(f"wrote {dst}")
    print(f"  scorecard kinds : {[s['kind'] for s in scorecard]}")
    print(f"  verdict         : {out_cmp['decision']['verdict']}")
    print(f"  criteria on advisor: {len(scorecard[1]['criteria']) if len(scorecard) > 1 else 0}")
    print(f"  fan ages        : {len((((scorecard[0]['figures']['retirement'] or {}).get('wealth_fan_after_tax') or {}).get('ages')) or [])}")
    print(f"  accounts        : {len(accounts)}")
    print()
    print(f"open: /client-proposal/?run={SAMPLE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
