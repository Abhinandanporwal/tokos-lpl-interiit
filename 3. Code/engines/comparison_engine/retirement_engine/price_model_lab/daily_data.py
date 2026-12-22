"""Price model lab, daily data: aligned NOMINAL daily total returns of the 11 representative classes.

Same single-source rules as retirement/price_data.py (one price source and one payment source per product, blank = unknown).
Daily steps (lab L-34): returns are measured between consecutive COMMON dates (dates on which every one of the 11 products
has a price), so every class's return covers the same interval (a Monday return spans the weekend for all classes, which
matters because bitcoin trades seven days a week). A payment is added on the first common date on or after its ex date.
Nominal, not real: inflation is a separate path in the engine and monthly CPI cannot be split into days.
"""
import bisect
import pathlib
import sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from retirement import price_data as pdm  # noqa: E402

FIRST_DATE, LAST_DATE = "2016-11-10", "2026-10-30"   # last full month ends 2026-10 (same cut as the monthly data)
JUMP = 0.25       # a daily move beyond +-25% is reported; if the next day reverses it to within REVERSAL it is a bad print (L-36)
REVERSAL = 0.05


def class_daily_returns(root, representatives=pdm.REPRESENTATIVES):
    """-> (dates [str], classes [str], R array days x classes of simple daily total returns, report dict)."""
    tickers = sorted(set(representatives.values()))
    prods = pdm.load_products(root, tickers)
    common = sorted(set.intersection(*(set(p["prices"]) for p in prods.values())))
    common = [d for d in common if FIRST_DATE <= d <= LAST_DATE]
    classes = list(representatives)
    P = np.array([[prods[representatives[c]]["prices"][d] for c in classes] for d in common])
    glitches = []
    while True:  # a move above JUMP that is almost fully reversed the next day is a bad print: drop that date for all classes
        r = P[1:] / P[:-1] - 1
        hit = [(i + 1, j) for i, j in zip(*np.where(np.abs(r[:-1]) > JUMP))
               if abs((1 + r[i, j]) * (1 + r[i + 1, j]) - 1) < REVERSAL]
        if not hit:
            break
        i, j = hit[0]
        glitches.append((common[i], classes[j], float(r[i - 1, j]), float(r[i, j])))
        common, P = common[:i] + common[i + 1:], np.delete(P, i, axis=0)
    D = np.zeros_like(P)
    for j, c in enumerate(classes):
        for d, a in prods[representatives[c]]["payments"]:
            i = bisect.bisect_left(common, d)
            if 0 < i < len(common):   # a payment before the first or after the last common date is outside the window
                D[i, j] += a
    R = (P[1:] + D[1:]) / P[:-1] - 1
    rep = {"common_dates": len(common), "first": common[0], "last": common[-1],
           "dropped_dates_by_product": {t: len(p["prices"]) - len(set(p["prices"]) & set(common)) for t, p in prods.items()},
           "dropped_bad_prints": glitches,
           "jumps": [(common[i + 1], classes[j], float(R[i, j])) for i, j in zip(*np.where(np.abs(R) > JUMP))]}
    return common[1:], classes, R, rep
