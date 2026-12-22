"""complete_contract(): read ANY CI annuity account (CI schema 0.1.0) and return every term an engine needs, each
labelled 'client record' or 'synthetic default', plus flags. The client's own value always wins; a synthetic value
fills only what the record lacks. Also the bonus-recapture rule and the default exit schedules."""
from __future__ import annotations

import datetime as dt

from .config import Config


def contract_year(anchor, on) -> int | None:
    if not anchor:
        return None
    a = dt.date.fromisoformat(str(anchor)[:10])
    o = dt.date.fromisoformat(str(on)[:10])
    return int((o - a).days // 365.25) + 1


def bonus_recapture_share(contract_yr: int, surrender_years: int) -> float:
    if not surrender_years or contract_yr is None:
        return 0.0
    return max(0.0, 1.0 - (contract_yr - 1) / surrender_years) if contract_yr <= surrender_years else 0.0


class Contracts:
    def __init__(self, synth):
        self.s = synth
        self.cfg: Config = synth.cfg
        self.sched = self.cfg.c["exit_schedules"]
        self.ex = self.cfg.a["exit_defaults"]

    def default_schedule(self, annuity_type: str):
        e = self.sched.get(annuity_type) or {}
        return e.get("schedule"), e

    def complete_contract(self, account: dict, holding: dict, valuation_date: str, persona: dict | None = None,
                          band: str = "base") -> dict:
        an = (account.get("account_facts") or {}).get("annuity") or {}
        ex = holding.get("exit_terms") or {}
        typ = an.get("annuity_type") or {"variable_annuity": "variable", "fixed_annuity": "fixed", "income_annuity": "immediate_income",
                                         "indexed_annuity": "fixed_indexed"}.get(holding.get("product_type"), "fixed")
        flags, src = [], {}
        out = {"holding_id": holding.get("holding_id"), "annuity_type": typ, "value": holding.get("market_value"),
               "qualified": an.get("qualified"), "valuation_date": valuation_date}
        # ---- surrenderability
        income_type = typ in ("immediate_income", "deferred_income") or holding.get("product_type") == "income_annuity"
        if income_type or an.get("annuitised") is True:
            out["surrenderable"] = False
            flags.append("not surrenderable: income annuity or annuitised")
        elif an.get("annuitised") is None:
            out["surrenderable"] = None
            flags.append("needs_input: annuitised status unknown")
        else:
            out["surrenderable"] = True
        # ---- surrender schedule
        own = [r["rate"] for r in sorted(ex.get("schedule") or [], key=lambda r: r["from_year"])]
        while own and own[-1] == 0:          # a closing 0% row marks the end of the schedule, not a charging year
            own.pop()
        anchor = ex.get("anchor_date") or an.get("issue_date")
        cy = contract_year(anchor, valuation_date)
        if own:
            sched, src["schedule"] = own, "client record"
        elif ex.get("kind") == "none" and typ in ("variable", "fixed", "fixed_indexed", "index_linked"):
            sched, _ = self.default_schedule(typ)
            src["schedule"] = "synthetic default (exit kind 'none' cannot be told from unknown on an annuity)"
            flags.append(f"assumed: exit kind none on a {typ} annuity priced with the default {typ} schedule; may be a no-charge product")
        else:
            sched, _ = self.default_schedule(typ)
            src["schedule"] = "synthetic default" if sched else "none"
            if sched:
                flags.append(f"assumed: surrender schedule missing, default {typ} schedule used")
        out["schedule"] = sched
        out["contract_year"] = cy
        if sched and cy is None:
            rate = max(sched)
            flags.append("assumed: contract year unknown, highest rate of the schedule charged")
        elif sched:
            rate = sched[cy - 1] if cy <= len(sched) else 0.0
        else:
            rate = 0.0
        if ex.get("end_date") and str(ex["end_date"]) < str(valuation_date):
            rate = 0.0
        favours = 0.0 if src.get("schedule", "").startswith("synthetic") else rate
        out["surrender_rate"] = {"favours": favours, "base": rate, "against": rate}
        fw = ex.get("free_withdrawal_pct")
        out["free_withdrawal_pct"] = fw if fw is not None else self.ex["free_withdrawal_when_unknown"][{"low": "favours", "high": "against"}.get(band, "base")]
        src["free_withdrawal_pct"] = "client record" if fw is not None else "synthetic default"
        # ---- MVA
        mva_applies = ex.get("market_value_adjustment")
        if mva_applies is None:
            mva_applies = bool((self.sched.get(typ) or {}).get("mva"))
            src["mva_applies"] = "synthetic default"
        gp = an.get("guarantee_period_years") or (len(sched) if sched else None)
        if mva_applies and an.get("issue_date") and gp:
            m = self.s.fixed.mva_factor(an["issue_date"], gp, valuation_date)
            out["mva"] = m
            if self.cfg.a["fixed_and_mva"]["mva_positive_limited_to_surrender_charge"] and m["factor"] > rate:
                out["mva"]["factor_limited"] = rate
        elif mva_applies:
            out["mva"] = None
            flags.append("range: MVA applies but the issue date or guarantee period is unknown")
        # ---- bonus recapture
        bonus = an.get("premium_bonus_rate")
        if an.get("bonus_recapture") is not False and bonus:
            share = bonus_recapture_share(cy, len(sched or []))
            out["bonus_recapture_share_of_premium"] = bonus * share
        elif an.get("bonus_recapture") is None and typ in ("fixed_indexed", "variable"):
            flags.append("unknown: bonus recapture flag null and no bonus rate; not charged")
        # ---- return model by type
        vd = valuation_date
        if typ == "variable":
            cat = None
            out["va_blend"] = self.s.va.blend(cat, band)
            out["va_fees"] = self.s.va.contract_fees(None, an.get("annual_charges"))
            src["va_blend"] = "synthetic default allocation (the CI holds no subaccount allocation)"
        elif typ in ("fixed_indexed", "index_linked"):
            it = an.get("indexed_terms") or {}
            strat = dict(self.s.indexed.default_strategy(typ))
            given = {k: it.get(k) for k in ("cap", "participation_rate", "spread", "buffer", "floor") if it.get(k) is not None}
            solved = self.s.indexed.solve_terms(vd, strat)
            terms = dict(solved or {})
            if "cap" in given:
                terms["cap"] = given["cap"]
            if "participation_rate" in given:
                terms["participation"] = given["participation_rate"]
            if "spread" in given:
                terms["spread"] = given["spread"]
            if "buffer" in given:
                terms["strategy"] = {**terms.get("strategy", strat), "method": "buffer", "buffer": given["buffer"]}
            if "floor" in given and typ == "index_linked" and given["floor"] < 0:
                terms["strategy"] = {**terms.get("strategy", strat), "method": "floor", "floor": given["floor"]}
            out["index_terms"] = terms
            src["index_terms"] = "client record" if given else "synthetic solved terms on the valuation date"
            if not given:
                flags.append("assumed: crediting terms unknown, default strategy solved from the option budget")
        elif typ == "fixed":
            cr = an.get("crediting_rate")
            past = bool(an.get("issue_date") and gp and contract_year(an["issue_date"], vd) > gp)
            if cr is not None and not past:
                out["crediting_rate"], src["crediting_rate"] = cr, "client record"
            else:
                out["crediting_rate"] = self.s.fixed.renewal_rate(vd, band, an.get("guaranteed_minimum_crediting_rate"))
                src["crediting_rate"] = "synthetic renewal rule" if past else "synthetic renewal rule (rate unknown)"
        # ---- guaranteed income (riders and income annuities)
        if persona is not None:
            from .longevity import household_from_persona
            h = household_from_persona(persona, self.cfg, vd)
            ann_age = h.spouse_age if an.get("annuitant") == "spouse" and h.spouse_age else h.primary_age
            joint = h.spouse_age if (an.get("payout_option") == "joint_and_survivor" and h.spouse_age) else None
            if income_type or an.get("annuitised"):
                inc = an.get("annual_income_amount")
                start = an.get("income_start_age") or ann_age
                if inc:
                    out["income_value"] = self.s.income.value_of_income(vd, inc, ann_age, joint_age=joint, survivor_pct=an.get("survivor_percent") or 1.0,
                                                                        certain_years=an.get("period_certain_years") or 0,
                                                                        option="period_certain" if an.get("payout_option") == "period_certain" else "life_only",
                                                                        defer_years=max(0, round(start - ann_age)))
                else:
                    rate = self.s.income.payout_rate(vd, start if start > ann_age else ann_age, defer_years=0)
                    out["income_estimate"] = {"annual_income": (holding.get("market_value") or 0) * rate, "payout_rate": rate,
                                              "source": "synthetic payout rate (income amount unknown)"}
                    flags.append("assumed: income amount unknown, estimated from the synthetic payout rate")
            elif (an.get("income_rider_value") or 0) > 0 or (an.get("annual_charges") or {}).get("rider"):
                fam = self.s.glwb.family_of(typ)
                bb = an.get("income_rider_value") or holding.get("market_value") or 0.0
                fw_age = an.get("income_start_age") or max(ann_age, self.cfg.c["glwb_families"][fam]["earliest_age"])
                out["rider"] = self.s.glwb.forfeit_value(vd, holding.get("market_value") or 0.0, benefit_base=bb, current_age=ann_age,
                                                         first_withdrawal_age=fw_age, joint_age=joint, family=fam,
                                                         contract_table=an.get("payout_rate_by_age") or None)
                src["rider"] = "client record table" if an.get("payout_rate_by_age") else "synthetic GLWB family table"
        out["sources"], out["flags"] = src, flags
        out["label"] = "synthetic (SYNTHETIC_ANNUITY_LONGEVITY): terms not in the client record are labelled assumptions"
        return out
