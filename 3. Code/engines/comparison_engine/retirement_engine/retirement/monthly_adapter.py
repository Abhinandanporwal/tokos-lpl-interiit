"""Reads the MONTHLY price paths of the path generator  into the projection engine (RE-155, the owner's change that the  README announced).

The generator writes class_return[path][month][class] (real) and inflation[path][month], month 1 = the month after the valuation date.  The engine works in calendar years, year 1 = the year after the valuation
date (RE-15), and accepts an OPTIONAL monthly array class_return_monthly[path][year][month] (RE-144) that must compound to the yearly return.  So:
  * months before the first January are dropped (the rest of the valuation year is not projected, exactly as the yearly generator  started in January: the  README, section 2);
  * each complete calendar year gives  class_return = prod(1 + r_month) - 1  per class,  inflation = prod(1 + i_month) - 1,  and the twelve monthly returns as class_return_monthly (rebalancing runs on them);
  * the last month of the generator is December of the year the primary person reaches last_age, so no partial last year is left.
The yearly numbers are the monthly ones compounded, so nothing is re-estimated."""
from __future__ import annotations

import math


def monthly_to_yearly(scen):
    if scen.get("frequency") != "monthly":
        raise ValueError("not a monthly scenario set")
    fm = scen["first_month"]
    y0, m0 = int(fm["year"]), int(fm["month"])
    n = int(scen["months"])
    skip = 0 if m0 == 1 else 13 - m0                       # months until the first January
    first_year = y0 if m0 == 1 else y0 + 1
    if (n - skip) % 12 != 0:
        raise ValueError("the monthly set does not end in December (%d months after the first January): it cannot be cut into whole years" % (n - skip))
    years = (n - skip) // 12
    if years <= 0:
        raise ValueError("the monthly set holds no complete calendar year")
    cr_m, infl_m = scen["class_return"], scen["inflation"]
    classes = list(cr_m[0][0].keys())
    class_return, class_return_monthly, inflation = [], [], []
    for p in range(scen["paths"]):
        yr_ret, yr_months, yr_infl = [], [], []
        for t in range(years):
            lo = skip + 12 * t
            months = [cr_m[p][lo + k] for k in range(12)]
            yr_months.append([dict(m) for m in months])
            yr_ret.append({c: math.prod(1.0 + m[c] for m in months) - 1.0 for c in classes})
            yr_infl.append(math.prod(1.0 + float(infl_m[p][lo + k]) for k in range(12)) - 1.0)
        class_return.append(yr_ret)
        class_return_monthly.append(yr_months)
        inflation.append(yr_infl)
    notes = list(scen.get("notes") or []) + [
        "monthly set read by the engine: %d month(s) before the first January dropped, %d calendar years from %d, each year = its twelve monthly returns compounded (monthly array kept for rebalancing)" % (skip, years, first_year)]
    return {"model": scen.get("model", "path_generator_v2"), "frequency": "yearly with monthly array", "paths": scen["paths"], "years": years, "first_year": first_year, "seed": scen.get("seed"), "first_path": scen.get("first_path", 0),
            "class_return": class_return, "class_return_monthly": class_return_monthly, "inflation": inflation, "income_yield": scen.get("income_yield", {}),
            "excluded_wealth_class": scen["excluded_wealth_class"], "fees_already_in_returns": scen.get("fees_already_in_returns", False), "notes": notes, "settings": scen.get("settings", {})}
