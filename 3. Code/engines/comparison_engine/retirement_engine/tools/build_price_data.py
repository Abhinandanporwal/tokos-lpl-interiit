"""Price model layer 1: writes price_model_out/class_monthly_real_returns.csv and DATA_LAYER_COVERAGE.md.
Run from the project folder: python -I tools/build_price_data.py   (needs inputs/ASSET_DATA_V2, see SETUP_DATA.md)"""
import csv
import math
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from retirement import price_data as pdm  # noqa: E402

OUT = ROOT / "price_model_out"


def stats(r):
    v = [r[m] for m in sorted(r)]
    n = len(v)
    comp = math.prod(1 + x for x in v) ** (12 / n) - 1
    mean = sum(v) / n
    vol = math.sqrt(sum((x - mean) ** 2 for x in v) / (n - 1)) * math.sqrt(12)
    w12 = min(math.prod(1 + x for x in v[i:i + 12]) - 1 for i in range(n - 11)) if n >= 12 else float("nan")
    return n, comp, vol, min(v), w12


def main():
    res, prods, flags = pdm.class_real_returns(ROOT / "inputs" / "ASSET_DATA_V2")
    months = sorted({m for r in res.values() for m in r})
    classes = list(res)
    OUT.mkdir(exist_ok=True)
    with open(OUT / "class_monthly_real_returns.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["month"] + classes)
        for m in months:
            w.writerow([m] + [f"{res[c][m]:.6f}" if m in res[c] else "" for c in classes])
    L = ["# Price model, layer 1: data coverage report", "",
         f"Representatives only (O-27 start, one fund per class). Window {pdm.FIRST_MONTH} to {pdm.LAST_MONTH}. "
         "Monthly **real** total returns: (month-end close + payments dated in the month) / previous month-end close, "
         "deflated by the month's CPIAUCSL change. One price source and one payment source per product. "
         "These are measurements of the 2016 to 2026 window, not forecasts and not adopted inputs.", "",
         "| Class | Product | Price field | Months | First | Compound a year | Swing a year | Worst month | Worst 12 months |",
         "|---|---|---|---|---|---|---|---|---|"]
    for c in classes:
        n, comp, vol, wm, w12 = stats(res[c])
        L.append(f"| {c} | {pdm.REPRESENTATIVES[c]} | {prods[c]['price_field']} | {n} | {min(res[c])} | "
                 f"{comp:+.1%} | {vol:.1%} | {wm:+.1%} | {w12:+.1%} |")
    L += ["", "## Payments (per product)", "",
          "| Class | Used | Catalogue count | Date fallback | From components | Filled from second source | Still blank | Dates with several rows |",
          "|---|---|---|---|---|---|---|---|"]
    for c in classes:
        r = prods[c]["report"]
        L.append(f"| {c} | {len(prods[c]['payments'])} | {r['catalogue_payments']} | {r['pay_date_fallback']} | "
                 f"{r['pay_from_components']} | {r['pay_filled_from_second_source']} | {r['pay_still_blank']} | "
                 f"{r['pay_dates_with_several_rows']} |")
    flags += [f"{c} ({pdm.REPRESENTATIVES[c]}): {prods[c]['report']['pay_still_blank']} payment months have a row but no amount in any "
              "source; counted as no payment (unknown, not verified; the second source also omits them)"
              for c in classes if prods[c]["report"]["pay_still_blank"]]
    L += ["", "The catalogue count can exceed the used count where it counts date variants of one payment "
          "(ex date and record date). A product with no payments (gold, bitcoin) pays none.", "",
          "## Flags", ""] + ([f"- {f}" for f in flags] or ["- none"])
    (OUT / "DATA_LAYER_COVERAGE.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("wrote", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
