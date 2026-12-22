"""D-034: is this client's income picture CONFIRMED by the client or an upper bound?  (persona schema 0.13.0 fields)
A result is 'complete' only when nothing the tax figures lean on is a stand-in:
  - a self-employed person with earnings but no `annual_net_profit`   -> the gross is taken as the profit (upper bound: overstates the tax)
  - a self-employed person whose `qbi_eligible` is not stated           -> no 20% QBI deduction is taken (overstates the tax)
  - a rental / business / royalty stream with an amount but no `net_annual_amount` -> the amount is taken as net taxable income (overstates the tax if it is really gross)
Unconfirmed clients are still answered; they are labelled and counted apart."""
from __future__ import annotations


def income_basis(persona: dict) -> dict:
    hh = persona.get("household") or {}
    unconf, stated = [], []
    for who in ("primary", "spouse"):
        p = hh.get(who)
        if not p:
            continue
        ei = p.get("earned_income") or {}
        if ei.get("self_employed") and (ei.get("annual_gross") or 0) > 0:
            if ei.get("annual_net_profit") is None:
                unconf.append(f"se_profit_not_stated:{who}")
            else:
                stated.append(f"se_profit:{who}")
            if p.get("qbi_eligible") is None:
                unconf.append(f"qbi_eligibility_not_stated:{who}")
    for i, s in enumerate((persona.get("retirement") or {}).get("other_income") or []):
        if s.get("type") in ("rental", "business", "royalties") and (s.get("annual_amount") or 0) > 0:
            if s.get("net_annual_amount") is None:
                unconf.append(f"{s['type']}_net_not_stated:{i}")
            else:
                stated.append(f"{s['type']}_net:{i}")
        if s.get("type") == "rental" and (s.get("net_annual_amount") or 0) < 0:
            if s.get("active_participation") is None and s.get("material_participation") is not True:
                unconf.append(f"rental_loss_active_participation_not_stated:{i}")                     # no special allowance is given (leans against the client)
            if (s.get("personal_use_days") or 0) > 0:
                unconf.append(f"rental_loss_personal_use_days_not_checked:{i}")                         # the vacation-home limit (280A) is not in our data: the loss may be overstated
    return {"complete": not unconf, "unconfirmed": unconf, "stated": stated,
            "label": "complete" if not unconf else "upper bound (profit = gross / amount taken as net where the client did not say)"}
