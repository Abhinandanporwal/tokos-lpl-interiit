"""A deliberately UNOPTIMISED client: the scattered portfolio people actually have.

    .venv-api/Scripts/python.exe tools/make_messy.py   ->  samples/messy_*.json

What makes this one move rather than retain, and why each choice is there:

  * Nine single stocks and no bond at all, so there is obvious room to improve.
  * $210,000 sitting in cash, which earns almost nothing and is pure drag.
  * Every position was bought RECENTLY, so the embedded gains are small and
    selling is cheap. The other sample is the opposite case -- a huge Apple
    gain makes the tax bill larger than the benefit, and the engine says keep.
    Cost of moving is what decides these, far more than the proposed return.
  * One position (Ford) is under water: selling it is a tax SAVING.
  * A generous loss tolerance, because the risk rule has a hard cap -- if the
    portfolio's own worst back-test fall exceeds it, the current portfolio
    fails its own rule and "retain" stops being available at all.
  * Single filer, so no spouse-owned accounts and no spouse date of birth.
"""

from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.normalise.ci import build_ci            # noqa: E402
from app.normalise.persona import build_persona  # noqa: E402

OUT = ROOT / "samples"
VDATE = "2026-11-19"

DRAFT = {
    "date_of_birth": "1968-09-30",          # 58
    "spouse_date_of_birth": "",
    "filing_status": "single",
    "state": "CA",
    "employment_status": "employee",
    "annual_gross": "180000",
    "retirement_age": "65",
    "withdrawal_start_age": "65",
    "income_need": "72000",
    "income_need_basis": "pre_tax",
    "investable_wealth": "660000",
    "risk_change": "same",
    "max_tolerable_loss": "45",
    "cash_for_taxes": "25000",
    "flags": ["concentrated_position"],
}


def lot(i, date, value, basis, status="known"):
    return {"lot_id": f"L{i}", "acquisition_date": date, "how_acquired": "purchase",
            "units": None, "market_value": str(value),
            "basis_total": None if basis is None else str(basis), "basis_status": status}


def holding(hid, name, ticker, product, lots, exposure=None):
    h = {"holding_id": hid, "holding_name": name, "ticker": ticker,
         "product_type": product,
         "market_value": str(sum(int(x["market_value"]) for x in lots)), "lots": lots}
    # Stated, not guessed: "etf" alone would make a gold fund read as US large
    # cap, which skews the mix and loses the 28% collectibles treatment.
    if exposure:
        h["exposure_class"] = exposure
    return h


def account(aid, atype, bucket, holdings):
    return {"account_id": aid, "account_type": atype, "tax_bucket": bucket,
            "owner": "primary", "scope": "in_scope",
            "value": str(sum(int(h["market_value"]) for h in holdings)),
            "facts": [], "holdings": holdings}


ACCOUNTS = [
    account("BRK-RANDOM", "taxable_brokerage", "taxable", [
        holding("H1", "Tesla Inc.", "TSLA", "stock", [
            lot(1, "2024-11-05", 78000, 71000)]),
        holding("H2", "NVIDIA Corp.", "NVDA", "stock", [
            lot(2, "2025-03-12", 64000, 59000)]),
        holding("H3", "Ford Motor Co.", "F", "stock", [
            lot(3, "2024-02-20", 22000, 31000)]),        # under water on purpose
        holding("H4", "Coca-Cola Co.", "KO", "stock", [
            lot(4, "2023-07-14", 26000, 24000)]),
        holding("H5", "Intel Corp.", "INTC", "stock", [
            lot(5, "2025-01-09", 18000, 21000)]),        # also under water
        holding("H6", "Walt Disney Co.", "DIS", "stock", [
            lot(6, "2024-09-03", 17000, 16000)]),
        holding("H7", "SPDR Gold Shares", "GLD", "etf", [
            lot(7, "2025-05-22", 45000, 42000)],
                exposure="gold_and_commodities"),        # a collectible for tax
        holding("H8", "Cash and money market", None, "money_market_fund", [
            lot(8, None, 210000, 210000)]),              # idle, the biggest drag
    ]),
    account("401K-OLD-JOB", "plan_401k_traditional", "tax_deferred", [
        holding("H9", "Fidelity Blue Chip Growth", "FBGRX", "mutual_fund", [
            lot(9, None, 120000, None, "not_applicable")]),
    ]),
    account("ROTH-SMALL", "roth_ira", "tax_free", [
        holding("H10", "AT&T Inc.", "T", "stock", [
            lot(10, None, 60000, None, "not_applicable")]),
    ]),
]


def main() -> int:
    OUT.mkdir(exist_ok=True)
    persona = build_persona(DRAFT, persona_id="P_MESSY_01", valuation_date=VDATE)
    ci = build_ci(ACCOUNTS, persona_id=persona["persona_id"], valuation_date=VDATE,
                  investable_wealth=DRAFT["investable_wealth"])
    (OUT / "messy_persona.json").write_text(json.dumps(persona, indent=2), encoding="utf-8")
    (OUT / "messy_ci.json").write_text(json.dumps(ci, indent=2), encoding="utf-8")

    total = ci["total_value"]
    cash = 210000
    print("  wrote samples/messy_persona.json")
    print("  wrote samples/messy_ci.json")
    print()
    print(f"  total        ${total:,.0f}   ({len(ACCOUNTS)} accounts, "
          f"{sum(len(a['holdings']) for a in ACCOUNTS)} holdings)")
    print(f"  cash drag    ${cash:,.0f}  = {cash / total:.0%} of the portfolio")
    print(f"  bonds        $0")
    print(f"  reconciles   {ci['wealth_reconciliation']['pass']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
