"""Models for simulating future prices. Each one produces a SCENARIO SET; the engine reads nothing else (INTERFACES.md, PRICE_MODEL_SPEC.md).

A scenario set is a dict:
  model, paths, years, seed,
  class_return[path][year] -> {asset class: return above inflation for that year}
  class_return_monthly[path][year][month] -> {asset class: return above inflation for that month}   (OPTIONAL, RE-144; month 0 = January)
      When given it is authoritative and the twelve months of a year must compound to that year's class_return (checked, tolerance 1e-6).
      If class_return is missing it is derived by compounding. Inflation stays yearly. Rebalancing runs on the monthly array.
  inflation[path][year]    -> that year's inflation rate
  income_yield             -> {asset class: yearly income as a share of value}  (may be empty)
  excluded_wealth_class, fees_already_in_returns, notes

Only the fixed-rate model exists so far. The baseline Monte Carlo (PRICE_MODEL_BASELINE.md) is not built.
Inflation is separate from the return model: it comes from config/inflation.json (RE-100)."""
import csv
import hashlib
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"


def _load(name):
    return json.loads((CONFIG / name).read_text(encoding="utf-8"))


def inflation_series(case, years):
    """(list of yearly inflation rates, notes). case: 'path_a' or one of the constant comparison cases in config/inflation.json."""
    cfg = _load("inflation.json")
    if case == "default":
        case = cfg["default"]
    if case not in cfg or case.startswith("_") or case == "default":
        raise ValueError("inflation case %r is not in config/inflation.json (choose from %s)" % (case, [k for k in cfg if not k.startswith("_") and k != "default"]))
    spec = cfg[case]
    if isinstance(spec, (int, float)):
        return [float(spec)] * years, ["inflation: a constant %.2f%% a year (comparison case '%s', not the team's path)" % (100 * spec, case)]
    path = ROOT / spec["file"]
    raw = path.read_bytes()
    digest = hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()       #: after CRLF -> LF, so a Windows checkout is not reported as a changed file
    rows = list(csv.DictReader(raw.decode("utf-8").splitlines()))
    ns = [int(r["projection_year"]) for r in rows]
    if ns != list(range(1, len(rows) + 1)):
        raise ValueError("inflation file %s: projection_year is not 1, 2, 3, ..." % spec["file"])
    rates = [float(r[spec["rate_column"]]) for r in rows]
    if not all(-0.5 < r < 1.0 for r in rates):
        raise ValueError("inflation file %s holds a rate outside -50%% to +100%%" % spec["file"])
    if years > len(rates):
        raise ValueError("the inflation path covers %d projection years (to about %d) but this run needs %d: a younger client or a later last age needs a longer path, "
                         "which is not invented here" % (len(rates), 2026 + len(rates), years))
    notes = ["inflation: the team's Path A (start 3.93%% settling to 2.40%% a year), file %s, sha256 %s..." % (spec["file"].split("/")[-1], digest[:12])]
    if digest != spec["expected_sha256"]:
        notes.append("WARNING: the inflation file differs from the version reviewed on 16 Nov 2026 (expected sha256 %s...); INFLATION_REVIEW.md may not apply" % spec["expected_sha256"][:12])
    return rates[:years], notes


TABLES = {"equilibrium": "equilibrium_real_return", "borrowed_long_run": "real_return", "ten_year_window": "ten_year_window_real_return"}
TABLE_NOTES = {"equilibrium": "asset-class returns are the equilibrium averages of RE-168: cash + beta x the market premium, on the path generator's own risk, anchored on the US market and cash figures of RE-36 (crypto compounds below zero: its swing outweighs its premium)",
               "borrowed_long_run": "asset-class returns are the borrowed long-run averages of RE-36 (not confirmed; one figure for every share class, 0 for gold and crypto)",
               "ten_year_window": "asset-class returns are each class's own 2016-2026 average, a window the data itself shows to be unusually good for shares (RE-95)"}


def table_values(table):
    """the yearly compound real average of every class in one of the tables of config/fixed_rates.json"""
    if table not in TABLES:
        raise ValueError("return table must be one of %s" % sorted(TABLES))
    return dict(_load("fixed_rates.json")[TABLES[table]])


def arithmetic_spec(cfg, table="equilibrium") -> dict:
    """ (path generator, RE-36h): classes whose expected return is DEFINED as another class's and is an ARITHMETIC mean (the expected value of a yearly
    return), not a compound rate: crypto = cash. Applies to the equilibrium and the borrowed tables; empty for the ten-year-window table (a scenario only)."""
    return dict(cfg.get("arithmetic_anchor") or {}) if table in ("equilibrium", "borrowed_long_run") else {}


def resolve_anchors(rr: dict, cfg: dict, table: str = "equilibrium", given=()) -> dict:
    """Fill the returns of the classes defined by another class (arithmetic_spec) from that class's value in rr. A class the caller gave explicitly (`given`)
    keeps the caller's value (and is still read as an arithmetic mean)."""
    rr = dict(rr)
    for c, sp in arithmetic_spec(cfg, table).items():
        if c not in given:
            src = sp["equals"]
            if rr.get(src) is None:
                raise ValueError("arithmetic_anchor: class %s is defined as equal to %s, which has no average return" % (c, src))
            rr[c] = rr[src]
    return rr


def fixed_rate(years, inflation_case="default", real_return=None, inflation=None, income_yield=None, table="equilibrium", monthly=False):
    """One path on which every asset class earns the same return every year. For hand-checkable tests and first results.
    table: "equilibrium" (RE-168, the default), "borrowed_long_run" (RE-36, not confirmed) or "ten_year_window" (each class's own 2016-2026 average; the fund fees
    are already inside those figures, so they are not subtracted again).
    inflation: a number gives a constant rate (tests); otherwise inflation_case selects the series (default: the team's Path A).
    monthly: also give class_return_monthly, the same return every month ((1 + r) ** (1/12) - 1), so that the monthly engine can run on it."""
    cfg = _load("fixed_rates.json")
    rr = table_values(table) if real_return is None else dict(real_return)
    rr = resolve_anchors(rr, _load("fixed_rates.json"), table, () if real_return is None else tuple(real_return))     #: crypto = cash (arithmetic)
    if inflation is None:
        infl, infl_notes = inflation_series(inflation_case, years)
    else:
        infl, infl_notes = [float(inflation)] * years, ["inflation: a constant %.2f%% a year given by the caller" % (100 * float(inflation))]
    extreme = ["%s %.1f%% a year for %d years is a factor of %s" % (k, 100 * v, years, format((1 + v) ** years, ",.0f")) for k, v in sorted(rr.items()) if v > 0.12]
    infl_notes = infl_notes + (["WARNING: a fixed rate this high held for the whole run makes any holding in that class grow absurdly (%s): the wealth figures of this run "
                                "only illustrate the 2016-2026 window and are not a result (RE-109)" % "; ".join(extreme)] if extreme else [])
    out = {
        "model": "fixed_rate", "paths": 1, "years": years, "seed": None,
        "class_return": [[rr] * years], "inflation": [infl],
        "income_yield": dict(cfg["income_yield"]) if income_yield is None else dict(income_yield),
        "excluded_wealth_class": cfg["excluded_wealth_class"], "fees_already_in_returns": table == "ten_year_window",
        "notes": ["fixed-rate price model: one path, no randomness",
                  TABLE_NOTES[table]] + infl_notes,
    }
    if monthly:
        month = {k: (1 + v) ** (1.0 / 12) - 1 for k, v in rr.items()}
        out["class_return_monthly"] = [[[month] * 12 for _ in range(years)]]
    return out


def check_monthly(scen):
    """Checks the optional monthly array of a scenario set (shape, classes, and that each year compounds to the yearly return), and derives class_return from it if missing."""
    m = scen.get("class_return_monthly")
    if m is None:
        return
    paths, years = scen["paths"], scen["years"]
    if len(m) < paths:
        raise ValueError("class_return_monthly has %d paths, %d are needed" % (len(m), paths))
    derived = []
    for p in range(paths):
        if len(m[p]) < years:
            raise ValueError("class_return_monthly path %d covers %d years, %d are needed" % (p, len(m[p]), years))
        row = []
        for y in range(years):
            if len(m[p][y]) != 12:
                raise ValueError("class_return_monthly[%d][%d] must hold twelve months, it holds %d" % (p, y, len(m[p][y])))
            grown = {c: 1.0 for c in m[p][y][0]}
            for month in m[p][y]:
                if set(month) != set(grown):
                    raise ValueError("class_return_monthly[%d][%d]: the months do not all give the same asset classes" % (p, y))
                for c in grown:
                    grown[c] *= 1 + month[c]
            yearly = {c: g - 1 for c, g in grown.items()}
            if scen.get("class_return") is not None:
                given = scen["class_return"][p][y]
                bad = [c for c in given if c not in yearly or abs(yearly[c] - given[c]) > 1e-6]
                if bad:
                    raise ValueError("class_return_monthly[%d][%d] does not compound to class_return for %s: the monthly array is authoritative, so give consistent figures" % (p, y, bad[:3]))
            row.append(yearly)
        derived.append(row)
    if scen.get("class_return") is None:
        scen["class_return"] = derived
