"""Form 8606 pro-rata rule for the owner's traditional IRAs (user 14 Nov, Q42: "yes we need to change ours").

For one owner and one year ALL traditional IRAs are one contract and ALL distributions of the year (RMD, a distribution that pays tax, conversions to a Roth) share ONE ratio:
        ratio = min(1, round(after-tax basis / line 9, 3)),   line 9 = year-end value + distributions + conversions
        non-taxable part of an amount = amount x ratio;  taxable part = amount x (1 - ratio)
Line 9 equals the owner's traditional IRA total BEFORE the transition (what leaves is added back, what stays is the year-end value), plus any employer plan rolled into an IRA by this
move set (a rollover raises the year-end value), less only the costs paid inside the IRAs (second order, not modelled: flagged). So it is a function of the CI and the move set, priced once.
The ratio is rounded to 3 places half-up, exactly as `tax_engine_v1` does (retirement.py), so the two agree to the cent when both start from the same line 9 and basis.
The after-tax basis falls by every non-taxable part. Unknown basis counts as 0 (the whole amount taxable: leans against the transition), flagged.
"""
from decimal import ROUND_HALF_UP, Decimal

PRETAX_IRA = {"traditional_ira", "rollover_ira", "sep_ira", "simple_ira"}
PLAN_PRETAX = {"plan_401k_traditional", "plan_403b", "plan_457b_governmental", "plan_457b_nongovernmental"}


def owner_of(a):
    return a["owner"] if a["owner"] in ("primary", "spouse") else "primary"


def ratio(basis, line9):
    """min(1, basis / line 9) rounded to 3 places half-up (the tax engine's rule); 0 when there is no basis or no balance"""
    if not basis or basis <= 0 or not line9 or line9 <= 0:
        return 0.0
    return float(min(Decimal(1), (Decimal(str(basis)) / Decimal(str(line9))).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)))


def owner_ratios(ci, moves, flags):
    """{owner: {"ratio", "basis", "line9", "basis_unknown"}} for every owner who has a traditional IRA (or a plan rolled over by `moves`) with a balance.
    Every traditional IRA of the owner counts, whatever its scope (an IRA held away is still part of the owner's aggregate)."""
    rolled = {m.get("account_id") for m in (moves or []) if m.get("type") == "rollover"}
    acc = {}
    for a in ci["accounts"]:
        if a["account_type"] in PRETAX_IRA or (a["account_type"] in PLAN_PRETAX and a["account_id"] in rolled):
            o = acc.setdefault(owner_of(a), {"basis": 0.0, "line9": 0.0, "basis_unknown": False})
            o["line9"] += a["value"]
            b = (a["account_facts"].get("retirement") or {}).get("after_tax_basis")
            if b is None:
                o["basis_unknown"] = True
            else:
                o["basis"] += b
    out = {}
    for who, o in acc.items():
        o["ratio"] = ratio(o["basis"], o["line9"])
        out[who] = o
        if o["basis_unknown"]:
            flags.append("range:after-tax basis (Form 8606) unknown on an IRA of the %s: 0 assumed for it, so its share of every distribution and conversion is taxable (leans against the transition)" % who)
        if o["ratio"] > 0:
            flags.append("assumed:Form 8606 pro-rata for the %s: ONE ratio %.3f (after-tax basis %.2f / traditional IRA total %.2f incl. plans rolled in) applies to the RMD, any distribution that pays tax and every Roth conversion; "
                         "costs paid inside the IRAs are not subtracted from line 9" % (who, o["ratio"], o["basis"], o["line9"]))
    return out


def reduce_basis(ci, who, nontaxable):
    """lower the owner's after-tax basis by `nontaxable` (the basis that left with the non-taxable parts), spread over the owner's remaining traditional IRAs in proportion to their
    current basis (the aggregate is one pot; the CI keeps it per account). Never below 0 and never above an account's value."""
    accs = [a for a in ci["accounts"] if a["account_type"] in PRETAX_IRA and owner_of(a) == who and (a["account_facts"].get("retirement") or {}).get("after_tax_basis") is not None]
    tot = sum(a["account_facts"]["retirement"]["after_tax_basis"] for a in accs)
    if nontaxable <= 0 or tot <= 0:
        return
    keep = max(0.0, tot - nontaxable) / tot
    for a in accs:
        r = a["account_facts"]["retirement"]
        r["after_tax_basis"] = round(min(r["after_tax_basis"] * keep, a["value"]), 2)


def settle_basis(ci, who, basis_before, nontaxable):
    """after the MOVES: the owner's basis pot is `basis_before` less the non-taxable parts taken out; spread what is left over the owner's remaining traditional IRAs that carry a known
    basis, in proportion to their value (an account fully converted or distributed has left the CI, so its share of the pot is spread over the others)."""
    if nontaxable <= 0:
        return
    left = max(0.0, basis_before - nontaxable)
    accs = [a for a in ci["accounts"] if a["account_type"] in PRETAX_IRA and owner_of(a) == who and (a["account_facts"].get("retirement") or {}).get("after_tax_basis") is not None]
    tv = sum(a["value"] for a in accs)
    for a in accs:
        a["account_facts"]["retirement"]["after_tax_basis"] = round(min(left * a["value"] / tv, a["value"]), 2) if tv > 0 else 0.0
