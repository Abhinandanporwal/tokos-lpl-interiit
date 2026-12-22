"""Sanity check of comparison results: finds numbers that cannot be right before anyone reads them.

    python tools/sanity_check.py <comparison.json or a folder searched recursively> [...]

Exit code 0 = no ERROR (warnings are printed), 1 = at least one ERROR. Checks, for every result and every candidate:
  ERROR  a NaN or infinite number anywhere in the result
  ERROR  a probability (success, legacy, lifetime success, funded shares) outside 0..1
  ERROR  a negative wealth figure (end wealth percentiles, medians)
  ERROR  a decision without a verdict, or a switch to a candidate that fails a gate
  WARN   a back-test growth rate outside -30%..+40% a year (possible, but worth a look)
  WARN   an end age below 100 (the planning rule is the later of 100 and the mortality horizon)
  WARN   a criterion that could not be evaluated ('unknown') for a candidate whose engines both ran
  WARN   a switch whose typical gain is larger than its moved dollars could earn at the US equity rate over the horizon
Nothing here is tuned to a client; every bound is a property any result must have, or a wide plausibility band.
"""
import json
import math
import sys
from pathlib import Path

EQUITY_REAL = 0.0692          # the projection's US market real return (RE-36), used only for the plausibility bound of a gain
PROB_KEYS = ("success_probability", "legacy_probability", "lifetime_success", "funded_share")
WEALTH_KEYS = ("terminal_wealth_median", "terminal_wealth_p10", "terminal_wealth_p90", "terminal_wealth_mean")


def walk_numbers(o, path=""):
    if isinstance(o, dict):
        for k, v in o.items():
            yield from walk_numbers(v, path + "/" + str(k))
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from walk_numbers(v, "%s[%d]" % (path, i))
    elif isinstance(o, float):
        yield path, o


def check(doc):
    errors, warns = [], []
    for p, x in walk_numbers(doc):
        if not math.isfinite(x):
            errors.append("non-finite number at %s" % p)
    st = doc.get("settings") or {}
    try:
        if float(st.get("last_age", 100)) < 100:
            warns.append("end age %s is below 100" % st.get("last_age"))
    except (TypeError, ValueError):
        warns.append("end age not a number: %r" % st.get("last_age"))
    cands = doc.get("candidates") or []
    for c in cands:
        lab, rt, bt = c.get("label"), c.get("rt") or {}, c.get("bt") or {}
        for k in PROB_KEYS:
            v = rt.get(k)
            if isinstance(v, (int, float)) and not (-1e-9 <= v <= 1 + 1e-9):
                errors.append("%s: %s = %r outside 0..1" % (lab, k, v))
        for k in WEALTH_KEYS:
            v = rt.get(k)
            if isinstance(v, (int, float)) and v < -1e-6:
                errors.append("%s: %s = %r is negative" % (lab, k, v))
        g = bt.get("after_tax_cagr")
        if isinstance(g, (int, float)) and not (-0.30 <= g <= 0.40):
            warns.append("%s: back-test growth %.1f%% a year is outside -30..+40%%" % (lab, 100 * g))
        mv = c.get("moved_value")
        if isinstance(mv, (int, float)) and mv < -1e-6:
            errors.append("%s: moved_value %r is negative" % (lab, mv))
    sel = (doc.get("decision") or {}).get("selected") or {}
    if not sel.get("verdict"):
        errors.append("the decision has no verdict")
    by = {c.get("label"): c for c in cands}
    for lab, pp in (sel.get("per_pi") or {}).items():
        c = by.get(lab) or {}
        ran = (c.get("rt") or {}).get("status") == "ok" and (c.get("bt") or {}).get("status") == "ok"
        unk = [r["crit"] for r in pp.get("rows") or [] if r.get("status") == "unknown"]
        if ran and unk:
            warns.append("%s: criteria not evaluated although both engines ran: %s" % (lab, ", ".join(unk)))
    if sel.get("verdict") == "switch":
        w = by.get(sel.get("winner")) or {}
        if not (w.get("gate") or {}).get("pass", True):
            errors.append("switch to %s, which fails a gate" % sel.get("winner"))
        rows = {r["crit"]: r for r in ((sel.get("per_pi") or {}).get(sel.get("winner")) or {}).get("rows") or []}
        gain, moved = (rows.get("wealth") or {}).get("d"), w.get("moved_value")
        cl = doc.get("client") or {}
        if gain is not None and moved and cl.get("age") is not None:
            years = max(0.0, float(st.get("last_age", 100)) - float(cl["age"]))
            bound = moved * ((1 + EQUITY_REAL) ** years - 1)
            if gain > bound:
                warns.append("switch gain %.0f exceeds what the %.0f moved could earn at the equity rate over %.0f years (%.0f): read the paths before presenting it" % (gain, moved, years, bound))
    return errors, warns


def main(argv):
    files = []
    for a in argv:
        p = Path(a)
        files += sorted(p.rglob("comparison.json")) if p.is_dir() else [p]
    bad = 0
    for f in files:
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            print("ERROR %s: unreadable (%s)" % (f, e))
            bad += 1
            continue
        errors, warns = check(doc)
        bad += bool(errors)
        print("%s %s: %d error(s), %d warning(s)" % ("ERROR" if errors else "ok   ", f.parent.name, len(errors), len(warns)))
        for x in errors:
            print("    ERROR", x)
        for x in warns:
            print("    warn ", x)
    print("%d result(s), %d with errors" % (len(files), bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
