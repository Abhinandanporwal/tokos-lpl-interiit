"""M0 -- Intake and validation (version 3.1: nested CI schema 0.1.0).

Takes the persona (schema 0.9.0 in; 0.6.0 in v4.3), the CI and the advisor PI (both CI schema 0.1.0, nested accounts -> holdings -> lots)
as JSON, validates them, checks them against each other and derives what later modules need.

Checks, in the order of STEP4_ARCHITECTURE_v3.1 section 4 (any failure stops the run)
  1-2  JSON Schema: persona vs PERSONA_SCHEMA.md; CI and PI vs ci.schema.json
  3-8  hard rules from the team's validators/rules.py (holding / lot / account sums, tax bucket vs account type,
       fact blocks, lots, exit terms, income shares, wealth reconciliation, persona links)
  9    exclusion labels map to data folders 01-08
  10   preferences known / unknown from the persona's unknown_fields
  11   derived facts and the lot table
  12   PI scale factor (the converted PI already equals the CI total: user decision 13 Nov 2026)
Held-away and restricted accounts are kept for wealth but locked (M3 cannot trade them, M4 never prices them).
"""
from __future__ import annotations

import importlib.util
import math
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from . import horizon_rule as _hr, synth_link as _sl
from .synthetic import val


class IntakeError(ValueError):
    """Raised when an input fails schema validation, a hard rule, or names an unknown exclusion label."""


def _rules_module(ci_schema_dir):
    spec = importlib.util.spec_from_file_location("ci_rules", Path(ci_schema_dir) / "validators" / "rules.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def earned_income_of(person: dict) -> float:
    """D-034 (persona schema 0.13.0): a self-employed person's income is the NET PROFIT the client stated (earned_income.annual_net_profit); not stated -> the gross, as before"""
    ei = (person or {}).get("earned_income") or {}
    net = ei.get("annual_net_profit")
    if ei.get("self_employed") and net is not None:
        return max(0.0, float(net))                       # D-035: a LOSS (negative) is taken as 0 income here: the optimiser's own yearly tax (M4) cannot deduct it (leans against the client); the transition engine, which prices Day 0, does
    return float(ei.get("annual_gross") or 0.0)


def other_income_net(streams) -> list:
    """D-034: a rental, business or royalty stream carries the client's own taxable (net) amount when stated (other_income[].net_annual_amount), replacing annual_amount; otherwise unchanged"""
    out = []
    for s in streams or []:
        s = dict(s)
        if s.get("type") in ("rental", "business", "royalties") and s.get("net_annual_amount") is not None:
            s["annual_amount"] = max(0.0, float(s["net_annual_amount"]))       # D-035: a loss is taken as 0 here (M4 has no passive-loss rules)
        out.append(s)
    return out


def validate_inputs(persona: dict, ci: dict, pi: dict, persona_schema: dict, ci_schema: dict, ci_schema_dir) -> list:
    """Schema + hard-rule validation of the three inputs; returns check rows, raises IntakeError on any failure."""
    from jsonschema import Draft202012Validator
    rows, problems = [], []
    # v4.2 optional PI (owner, 15 Nov 2026): pi=None = run on the persona and the CI only (no advisor PI supplied)
    for name, obj, sch in (("persona", persona, persona_schema), ("CI", ci, ci_schema), ("advisor PI", pi, ci_schema)):
        if obj is None:
            rows.append((f"{name} JSON passes its schema", True, "not supplied: run without an advisor PI"))
            continue
        known = ((sch.get("properties") or {}).get("schema_version") or {}).get("enum") if name != "persona" else None
        if known and obj.get("schema_version") not in known:                  #: say what is wrong in one sentence (an older CI_FINAL package in the data root), not a list of schema errors
            msg = (f"declares CI schema {obj.get('schema_version')!r}, but the CI_FINAL package in the data root only knows {known}: use a CI_FINAL package that knows it "
                   f"(0.1.2, the insurer's quoted surrender value: data/schemas_2026-12-01/CI_FINAL_0.1.2.zip on the project's main branch)")
            rows.append((f"{name} JSON passes its schema", False, msg))
            problems.append(f"{name}: {msg}")
            continue
        errs = sorted(Draft202012Validator(sch).iter_errors(obj), key=lambda e: list(e.path))
        detail = "valid" if not errs else "; ".join(f"/{'/'.join(map(str, e.path))}: {e.message[:120]}" for e in errs[:5])
        rows.append((f"{name} JSON passes its schema", not errs, detail))
        if errs:
            problems.append(f"{name}: {detail}")
    if problems:
        raise IntakeError("Schema validation failed -- " + " | ".join(problems))
    rules = _rules_module(ci_schema_dir)
    for name, obj in (("CI", ci), ("advisor PI", pi)):
        if obj is None:
            continue
        pr = rules.check(obj, persona)
        rows.append((f"{name} passes the hard rules (rules.py: sums, buckets, blocks, lots, exit terms, income, "
                     f"wealth reconciliation, persona links)", not pr, "; ".join(pr) or "all rules pass"))
        if pr:
            problems.append(f"{name}: {'; '.join(pr)}")
    if problems:
        raise IntakeError("Hard-rule validation failed -- " + " | ".join(problems))
    return rows


def normalise_label(s: str) -> str:
    return " ".join(s.lower().replace("&", "and").split())


def check_exclusions(labels: list, cfg: dict) -> dict:
    """Map each exclusion label to a data folder; an unmatched label stops the run (user decision)."""
    known = cfg["exclusion_domains"]
    out, bad = {}, []
    for lab in labels:
        k = normalise_label(lab)
        if k in known:
            out[lab] = known[k]
        else:
            bad.append(lab)
    if bad:
        raise IntakeError(f"Exclusion label(s) {bad} do not name one of the data's asset classes: "
                          f"{sorted(set(known))}")
    return out


def _is_unknown(persona: dict, pointer: str) -> bool:
    return pointer in set(persona.get("unknown_fields", []))

FILING_MAP = {"married_joint": "mfj", "married_filing_jointly": "mfj", "mfj": "mfj",
              "single": "single", "head_of_household": "hoh", "hoh": "hoh",
              "married_separate": "mfs", "married_filing_separately": "mfs", "mfs": "mfs",
              "qualifying_surviving_spouse": "qss", "qss": "qss"}
# schema 0.1.0 tax bucket -> bucket names used in M1-M8 (after_tax_deferred_growth = the new non-qualified annuity bucket)
BUCKET = {"taxable": "taxable", "tax_deferred": "tax_deferred", "tax_free": "tax_free",
          "after_tax_deferred_growth": "nq_annuity"}
ANNUITY_PRODUCTS = {"fixed_annuity", "variable_annuity", "income_annuity", "indexed_annuity"}   #: + indexed (CI_FINAL)
#: indexed / index-linked contracts: the asset data holds no index-crediting terms (CI_SCHEMA.md, 15 Nov), so their
# return cannot be modelled from data: they are kept (locked) and flagged, never sold or priced as another annuity
UNMODELLED_ANNUITY = {"indexed_annuity"}
UNMODELLED_ANNUITY_TYPES = {"fixed_indexed", "index_linked"}


@dataclass
class IntakeResult:
    household: dict
    lots: pd.DataFrame
    cashflows: pd.DataFrame
    pi_holdings: pd.DataFrame
    checks: list = field(default_factory=list)
    flags: dict = field(default_factory=dict)
    accounts: pd.DataFrame = None
    pi_accounts: pd.DataFrame = None
    annuities: dict = field(default_factory=dict)
    blends: dict = field(default_factory=dict)   #  sweep fix X5a: ticker-less holding -> CI labelled_proxy blend


def _years_between(d0: date, d1: date) -> int:
    """Whole calendar years from d0 to d1 (anniversary rule)."""
    return d1.year - d0.year - ((d1.month, d1.day) < (d0.month, d0.day))


def _anniv(d0: date, k: int) -> date:
    try:
        return d0.replace(year=d0.year + k)
    except ValueError:                  # 29 Feb in a non-leap year: the anniversary is 1 March
        return date(d0.year + k, 3, 1)


def _age(dob: str, on: str) -> float:
    """Calendar age: exactly 65.0 on the 65th birthday ( audit: days / 365.25 gave 64.999 on it)."""
    d0, d1 = date.fromisoformat(dob), date.fromisoformat(on)
    n = _years_between(d0, d1)
    last, nxt = _anniv(d0, n), _anniv(d0, n + 1)
    return n + (d1 - last).days / (nxt - last).days


def _is_long(acq: date, vd: date) -> bool:
    """IRC 1222: long-term = held MORE than one year (a sale on the one-year anniversary is still short-term)."""
    n = _years_between(acq, vd)
    return n > 1 or (n == 1 and (vd.month, vd.day) != (acq.month, acq.day))


def _is_deposit(h: dict) -> bool:
    return h["product_type"] in ("bank_deposit", "cd") or str(h.get("exposure_class", "")).startswith("bank_deposit")


def instrument_id(h: dict) -> str:
    """Instrument id used in M1-M8: the ticker; a money-market sweep without ticker -> CASH_SWEEP; else the holding id."""
    t = h["product_ref"].get("ticker")
    if t:
        return t
    if h["product_type"] == "money_market_fund" and h["exposure_class"] == "cash_and_t_bills":
        return "CASH_SWEEP"
    # v3.2 (R8, no P02 hardcoding): bank deposits and CDs have a deposit rate, no price series: they use the cash pathway
    # (cash sleeve, the cash proxy series, bank interest); a CD's early-withdrawal terms stay on its own lot
    if h["product_type"] == "bank_deposit" or str(h.get("exposure_class", "")).startswith("bank_deposit"):
        return "CASH_SWEEP"
    return h["holding_id"]


_BLEND_TERM = re.compile(r"^\s*([A-Za-z0-9.\-]+)\s*(?:\*\s*([0-9.]+))?\s*$")


def proxy_blend(h: dict) -> dict | None:
    """ sweep fix X5a: a ticker-less holding whose CI performance_source is a labelled proxy ("SHY*0.599+IEF*0.401" or
    "SHY", schema-defined) moves like that blend of tickers: {ticker: weight} (weights normalised), else None."""
    ps = h.get("performance_source") or {}
    if h["product_ref"].get("ticker") or ps.get("kind") != "labelled_proxy" or not ps.get("series_ref"):
        return None
    w = {}
    for term in str(ps["series_ref"]).split("+"):
        m = _BLEND_TERM.match(term)
        if not m:
            return None
        w[m.group(1)] = w.get(m.group(1), 0.0) + float(m.group(2) or 1.0)
    tot = sum(w.values())
    return {k: v / tot for k, v in w.items()} if tot > 0 else None


def exit_rate_today(ex: dict, valuation_date: str) -> float:
    """Exit charge that would apply to a sale on the valuation date (schedule year counted from anchor_date)."""
    if ex["kind"] == "none":
        return 0.0
    vd = date.fromisoformat(valuation_date)
    if ex["end_date"] and vd >= date.fromisoformat(ex["end_date"]):
        return 0.0
    if not ex["schedule"]:
        return 0.0
    yr = 1 if not ex["anchor_date"] else max(_years_between(date.fromisoformat(ex["anchor_date"]), vd), 0) + 1
    rate, best = 0.0, -1.0
    for s in ex["schedule"]:            # the entry with the highest from_year <= contract year (list order is not assumed)
        if s["from_year"] <= yr and s["from_year"] > best:
            rate, best = s["rate"], s["from_year"]
    return float(rate)


def annuity_max_schedule(asset_root, rd) -> list:
    """Highest surrender charge any printed catalogue schedule charges in each contract year (ASSET_DATA_V2
    other_tables/10_Annuities/.../compare_long.csv, rows 'Surrender charges: N-year'); the team's annuity exit-cost
    note (15 Nov 2026, section 2) uses it as the default when a contract's own schedule is missing."""
    f = Path(asset_root) / "other_tables" / "10_Annuities" / "annuity_terms" / "fidelity_deferred_fixed_rates_by_state" / "compare_long.csv"
    c = rd.csv(f)
    out = []
    for v in c.loc[c.row_label.str.lower().str.startswith("surrender charges", na=False), "value_as_printed"].dropna():
        for k, r in enumerate(re.findall(r"(\d+(?:\.\d+)?)\s*%", str(v))):
            out[k:k + 1] = [max(out[k] if k < len(out) else 0.0, float(r) / 100)]
    return out


def annuity_exit_defaults(lots: pd.DataFrame, ann: dict, vd: str, max_sched: list, persona: dict | None = None, cfg: dict | None = None) -> None:
    """v4 annuity_exit_defaults (team annuity exit-cost note, 15 Nov 2026, decisions D108 / D109): a surrender-charge
    annuity with missing terms is priced with a labelled default at the 'against' case instead of being unsellable,
    `kind: none` on an annuity is treated as terms missing (D109), the free-withdrawal share is taken off the charged
    amount (0% when missing), and the MVA / bonus recapture stay flagged and uncosted (D110)."""
    vdd = date.fromisoformat(vd)
    top = max(max_sched) if max_sched else 0.0
    for i, l in lots[lots.is_annuity.astype(bool) & (lots.exit_basis != "not_surrenderable")].iterrows():
        a = ann.get(l.instrument) or {}
        ex = a.get("exit_terms") or {}
        # optengine fix (CHANGES.md): exit_basis wrote "... no schedule or rate is in the record: lot not sold" for the
        # missing terms; this function prices the lot and makes it sellable, so that flag is dropped (v4.3 kept it)
        flags = [f for f in str(l.exit_flags or "").split("; ") if f and not f.startswith("market value")
                 and not f.endswith("no schedule or rate is in the record: lot not sold")]
        _q, _val = a.get("interim_surrender_value"), float(a.get("value") or 0.0)
        if _q is not None and _val > 0 and 0 < float(_q) <= _val * (1 + 1e-9):               #  (CI 0.1.2): the insurer's QUOTED cash surrender value is the whole exit cost (schedule, bonus recapture and market value adjustment are inside it)
            _fee = max(0.0, 1.0 - float(_q) / _val)
            flags = [f for f in flags if not f.startswith(("range:", "unpriced:", "assumed: exit schedule", "assumed: bonus", "assumed: market value"))]
            flags.append("assumed: the insurer's QUOTED cash surrender value $%s is the amount received: the exit cost is %.2f%% of the value (it replaces the schedule, the bonus recapture and the market value adjustment)" % (format(float(_q), ",.0f"), 100 * _fee))
            lots.loc[i, ["exit_fee_pct", "exit_basis", "sellable"]] = [_fee, "quote", True]
            lots.loc[i, "exit_flags"] = "; ".join(flags)
            continue
        elif _q is not None:
            flags.append("needs_input: the quoted cash surrender value %r is zero, negative or above the stated contract value $%.2f: not used, the schedule estimate stands" % (_q, _val))
        if ex.get("market_value_adjustment"):
            flags.append("range: market value adjustment may add or subtract, not costed (exit cost excludes the MVA)")
        if a.get("bonus_recapture") is not False:
            flags.append("unpriced: bonus recapture " + ("unknown (null in the CI)" if a.get("bonus_recapture") is None
                         else "applies") + ": a surrender may trigger it, the cost is NOT counted")
        kind = "surrender_charge" if ex.get("kind") == "none" else ex.get("kind")
        if ex.get("kind") == "none":
            flags.append("assumed: annuity recorded as kind none (no charge and not known look the same): priced as terms missing (D109)")
        if kind != "surrender_charge":
            if not ex.get("schedule"):
                lots.loc[i, ["exit_fee_pct", "exit_basis", "sellable"]] = [0.0, "assumed", True]
                flags.append(f"exit_terms_incomplete: {kind} with no schedule, counted as $0")
            lots.loc[i, "exit_flags"] = "; ".join(flags)
            continue
        if ex.get("end_date") and vdd >= date.fromisoformat(ex["end_date"]):
            rate, basis = 0.0, "schedule"
        elif ex.get("schedule") and ex.get("anchor_date"):
            rate, basis = exit_rate_today(ex, vd), "schedule"
        elif ex.get("schedule"):
            rate, basis = max(float(s["rate"]) for s in ex["schedule"]), "assumed"
            flags.append(f"assumed: anchor date missing: the highest rate of the contract's own schedule ({rate:.0%}) is charged (leans against the transition; favours band 0%)")
        elif ex.get("anchor_date"):
            yr = max(_years_between(date.fromisoformat(ex["anchor_date"]), vdd), 0) + 1
            rate, basis = (max_sched[yr - 1] if yr <= len(max_sched) else 0.0), "assumed"
            flags.append(f"assumed: schedule missing: contract year {yr} priced at the catalogue's per-year maximum ({rate:.0%})"
                         + (" (no catalogue schedule runs that long: no charge)" if yr > len(max_sched) else "")
                         + " (leans against the transition; favours band 0%)")
        else:
            rate, basis = top, "assumed"
            flags.append(f"assumed: schedule and anchor date missing: the highest rate in the catalogue ({top:.0%}) is charged (leans against the transition; favours band 0%)")
        free = ex.get("free_withdrawal_pct")
        if free is None and rate > 0:
            flags.append("assumed: free-withdrawal share missing: 0% (against case; favours 10%)")
        extra = 0.0
        if (cfg or {}).get("annuity_synth", True) and _sl.available():                    #  (lead's decision of 29 Nov 2026): the SYNTHETIC package fills what the record lacks, labelled
            try:
                acct = {"account_facts": {"annuity": {k: v for k, v in a.items() if k not in ("exit_terms", "value", "expense_ratio", "account_id", "owner", "product_type", "holding_id")}}}
                hold = {"holding_id": a.get("holding_id") or l.instrument, "exit_terms": ex, "product_type": a.get("product_type"), "market_value": a.get("value")}
                cc = _sl.complete(acct, hold, vd, persona, "against")
                if str((cc.get("sources") or {}).get("schedule", "")).startswith("synthetic"):
                    rate, basis = float(cc["surrender_rate"]["against"]), "assumed"
                    flags = [f for f in flags if not f.startswith(("assumed: schedule", "assumed: anchor date missing"))]
                    flags.append(f"assumed: exit schedule missing: the default of its contract type ({cc.get('annuity_type')}) charges {rate:.0%} in this contract year [{_sl.LABEL}] (leans against the transition; favours band 0%)")
                bf = cc.get("bonus_recapture_share_of_premium")
                if bf:
                    prem = float(a.get("investment_in_contract") or a.get("value") or 0.0)
                    extra += float(bf) * prem / max(float(a.get("value") or 1.0), 1e-9)
                    flags = [f for f in flags if not f.startswith("unpriced: bonus recapture")]
                    flags.append(f"assumed: bonus recapture COUNTED: {float(bf):.2%} of the premium is taken back (vesting by contract year) [{_sl.LABEL}]")
                m = cc.get("mva")
                if m and m.get("factor") is not None and ex.get("market_value_adjustment") is not False:
                    f_ = float(m["factor"])
                    f_ = min(f_, rate) if f_ > 0 else f_                                      # a positive adjustment is limited to the surrender charge
                    extra += -f_ * (1 - float(free or 0.0))
                    flags = [f for f in flags if not f.startswith("range: market value adjustment")]
                    flags.append(f"assumed: market value adjustment {f_:+.2%} of the amount above the free share COUNTED from the Treasury curve history [{_sl.LABEL}]")
                if cc.get("rider"):
                    flags.append(f"info: a surrender forfeits an income rider worth about ${cc['rider'].get('forfeit') or 0:,.0f} (low {cc['rider'].get('forfeit_low') or 0:,.0f}, high {cc['rider'].get('forfeit_high') or 0:,.0f}): a value given up, NOT added to the cost [{_sl.LABEL}]")
            except Exception as e:                                                             # a missing or broken package must never break a run
                flags.append(f"assumed: the synthetic annuity package could not complete this contract ({type(e).__name__}); V11 defaults used")
        # shortcut: the contract is surrendered whole, so the charge is rate x (1 - free share) on the current value (+: bonus recapture and MVA, never below 0)
        lots.loc[i, ["exit_fee_pct", "exit_basis", "sellable"]] = [max(0.0, rate * (1 - float(free or 0.0)) + extra), basis, True]
        lots.loc[i, "exit_flags"] = "; ".join(flags)


CONTRIB_BUCKET = {"traditional_401k": "tax_deferred", "after_tax_401k": "tax_deferred", "traditional_ira": "tax_deferred",
                  "nondeductible_ira": "tax_deferred", "employer_match": "tax_deferred", "sep_or_solo_401k": "tax_deferred",
                  "simple_ira": "tax_deferred", "roth_401k": "tax_free", "roth_ira": "tax_free", "hsa": "tax_free",
                  "taxable_savings": "taxable"}   # education_529 is not the client's retirement money; left out
# shortcut: after-tax 401(k) / non-deductible IRA money sits in tax_deferred without its own basis (taxed in full later)


def _ramp(x: float, lo_hi) -> float:
    """1 below the phase-out start, 0 above its end, linear in between."""
    lo, hi = lo_hi
    return 1.0 if x <= lo else (0.0 if x >= hi else (hi - x) / (hi - lo))


def contributions(p: dict, who: str, unknown: list, cfg: dict, ctx: dict) -> dict:
    """v4 Q&A 23 (owner 15 Nov 2026): one person's yearly savings until retirement, today's dollars, by M6 bucket.
    1 The client's own contributions: persona fields. When the persona lists them as unknown and the person is covered by a
      workplace plan: SYNTHETIC, the generator's convention at its midpoints (generator_V2_1.py: 401(k) U(3%, 12%) of pay
      capped at the 402(g) limit, employer match U(0%, 5%)), i.e. 7.5% and 2.5%; nothing otherwise.
    2 Money invested from income (PARAMETERS.md: separate from 1; the engine decides where it goes): IRA room left after the
      client's own IRA contributions first -- Roth to the extent the MAGI phase-out allows, else traditional (deductible to
      the extent its phase-out allows, the rest non-deductible = after-tax basis) -- then taxable.
    Limits and phase-outs: config v4 (copied from TAX_DATA_STANDARD federal_facts 2026, each cited there).
    ctx: {"fs", "magi", "age", "spouse_covered"}."""
    v4 = cfg.get("v4", {})
    ei = p.get("earned_income") or {}
    gross = earned_income_of(p)
    out = {"who": who, "retirement_age": float(p["retirement_age"]), "real_growth": float(ei.get("real_growth_rate") or 0.0),
           "taxable": 0.0, "tax_deferred": 0.0, "tax_free": 0.0, "td_basis_add": 0.0, "basis": "persona"}
    c0 = dict(p.get("contributions") or {})
    unk = any(u.startswith(f"/household/{who}/contributions/") for u in unknown)
    if gross > 0 and unk and not any(float(v or 0) for v in c0.values()) and p.get("covered_by_workplace_plan"):
        c0["traditional_401k"] = min(gross * float(v4.get("contribution_401k_rate_when_unknown", 0.075)),
                                     float(v4.get("elective_deferral_limit", 24500.0)))
        c0["employer_match"] = gross * float(v4.get("employer_match_rate_when_unknown", 0.025))
        out["basis"] = "SYNTHETIC"
    for k, b in CONTRIB_BUCKET.items():
        out[b] += float(c0.get(k) or 0.0)
    out["td_basis_add"] = float(c0.get("after_tax_401k") or 0.0) + float(c0.get("nondeductible_ira") or 0.0)
    pre_tax = sum(float(c0.get(k) or 0.0) for k in ("traditional_401k", "sep_or_solo_401k", "simple_ira", "hsa"))
    nif = p.get("new_investment_from_income") or {}
    x = float(nif.get("amount") or 0.0) * (gross if nif.get("basis") == "percent_of_earned_income" else 1.0)
    out["new_money"] = {"amount": x}
    if x > 0:
        key = "mfj" if ctx.get("fs") in ("mfj", "qss") else (ctx.get("fs") or "single")
        lim = float(v4.get("ira_contribution_limit", 7500.0)) + (float(v4.get("ira_catchup_50", 1100.0)) if (ctx.get("age") or 0) >= 50 else 0.0)
        room = max(lim - sum(float(c0.get(k) or 0.0) for k in ("traditional_ira", "roth_ira", "nondeductible_ira")), 0.0)
        room = min(room, gross)                                       # IRA contributions need compensation
        magi = float(ctx.get("magi") or 0.0)
        roth = min(x, room) * _ramp(magi, v4.get("roth_phaseout", {}).get(key, (0.0, 0.0)))
        trad = min(x - roth, room - roth)
        if p.get("covered_by_workplace_plan"):
            ded = _ramp(magi, v4.get("trad_ira_deduction_phaseout_covered", {}).get(key, (0.0, 0.0)))
        elif ctx.get("spouse_covered") and key == "mfj":
            ded = _ramp(magi, v4.get("trad_ira_deduction_phaseout_spouse_covered", (0.0, 0.0)))
        else:
            ded = 1.0
        taxable = x - roth - trad
        out["tax_free"] += roth
        out["tax_deferred"] += trad
        out["td_basis_add"] += trad * (1 - ded)
        pre_tax += trad * ded
        out["taxable"] += taxable
        out["new_money"].update(roth_ira=roth, traditional_ira=trad, deductible_share=ded, taxable=taxable)
    out["taxable_wages"] = max(gross - pre_tax, 0.0)   # v4 income_in_brackets (M6 working-year tax base)
    return out

def exit_basis(h: dict, facts: dict, valuation_date: str, syn: dict | None) -> tuple[float, str, list]:
    """v4 (owner note 14 Nov 2026): tell 'no charge' apart from 'charge unknown'. Returns (rate today, basis, flags).
    basis: schedule (printed schedule in exit_terms) | stated_none (kind none) | derived_from_record (CD penalty =
    months of interest x deposit rate, both in the client record) | synthetic (labelled SYNTHETIC rate) |
    not_surrenderable (income annuity or annuitised contract: no cash surrender value) | unknown (no number anywhere;
    the lot is not sold until a SYNTHETIC rate is given -- COSTS_V2 X05: 'use a LABELLED assumption and say so')."""
    ex, flags = h["exit_terms"], []
    ann = (facts or {}).get("annuity") or {}
    if h["product_type"] == "income_annuity" or ann.get("annuitised") is True:
        return 0.0, "not_surrenderable", ["annuity cannot be surrendered (income annuity or annuitised)"]
    if ex.get("market_value_adjustment"):
        flags.append("market value adjustment applies but is not quantified (not in the data)")
    if ex["kind"] == "none":
        return 0.0, "stated_none", flags
    if ex["end_date"] and date.fromisoformat(valuation_date) >= date.fromisoformat(ex["end_date"]):
        return 0.0, "schedule", flags          # the charge period is over
    if ex["schedule"]:
        return exit_rate_today(ex, valuation_date), "schedule", flags
    bank = (facts or {}).get("bank") or {}
    if ex["kind"] == "early_withdrawal_penalty" and bank.get("early_withdrawal_penalty_months") and bank.get("rate") is not None:
        return float(bank["early_withdrawal_penalty_months"]) / 12 * float(bank["rate"]), "derived_from_record", flags
    if syn and syn.get("exit_charge_rate_when_unknown", {}).get("value") is not None:
        return float(syn["exit_charge_rate_when_unknown"]["value"]), "synthetic", flags + ["exit charge rate is SYNTHETIC"]
    return 0.0, "unknown", flags + [f"{ex['kind']} applies but no schedule or rate is in the record: lot not sold"]


def _synth_annuity_terms(acct: dict, h: dict, vd: str) -> dict:
    """ (1 Dec 2026), items O4 and O5 of the engine update plan: what the synthetic annuity package says about a HELD variable or indexed annuity, for the market model.
    variable: the fund mix the contract holds (the client's own labelled blend if the CI has one, else the package's default allocation, said so) and the contract charges that come off its return:
              M&E + administration + the rider fee, plus the sub-account fee only when the allocation is the package's default (the same rule as retirement: a stated allocation pays its own funds' fees,
              the optimiser subtracts them like any fund's expense ratio).
    indexed:  the crediting terms (the client's stated cap / participation / buffer first, else the package's solved terms) and the contract charges; only ONE-year terms are modelled (a one-year scenario can credit them).
    Returns {} when the package is not available or cannot read the contract: the old behaviour (0% for a variable annuity, indexed contracts locked) then stands, with its flag."""
    an = (acct.get("account_facts") or {}).get("annuity") or {}
    typ = an.get("annuity_type")
    if typ not in ("variable", "fixed_indexed", "index_linked") or not _sl.available():
        return {}
    try:
        cc = _sl.complete(acct, h, vd, None, "base")
    except Exception as e:                                                       # never break an intake: the old rule stands
        return {"synth_error": "%s: %s" % (type(e).__name__, str(e)[:120])}
    src = cc.get("sources") or {}
    ch = an.get("annual_charges") or {}
    rider = float(ch["rider"]) if isinstance(ch.get("rider"), (int, float)) else 0.0
    out = {}
    if typ == "variable":
        own = proxy_blend(h)                                                      # the CI's own labelled blend (X5a parser), when it states one
        blend = own or cc.get("va_blend")
        fees = cc.get("va_fees") or {}
        if blend and fees:
            unknown_alloc = own is None and str(src.get("va_blend", "")).startswith("synthetic default")
            out.update(va_blend=dict(blend), va_blend_source=("the CI's labelled blend" if own else src.get("va_blend")), va_unknown_allocation=bool(unknown_alloc),
                       va_contract_charge=float(fees.get("mortality_and_expense") or 0.0) + float(fees.get("administrative") or 0.0) + rider + (float(fees.get("subaccount") or 0.0) if unknown_alloc else 0.0),
                       va_rider_fee=rider)
    else:
        t = cc.get("index_terms")
        if isinstance(t, dict) and isinstance(t.get("strategy"), dict):
            years = int(t["strategy"].get("term_years") or 1)
            charge = sum(float(ch[k]) for k in ("mortality_and_expense", "administrative", "rider", "subaccount") if isinstance(ch.get(k), (int, float)))
            out.update(index_terms=t, index_terms_source=src.get("index_terms"), index_term_years=years, index_contract_charge=charge)
    return out


def _frames(record: dict, syn: dict | None = None, synth_on: bool = True) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Lot table (one row per lot), account table, and the annuity facts by instrument."""
    vd = record["valuation_date"]
    lots, accts, ann = [], [], {}
    for a in record["accounts"]:
        bucket = BUCKET[a["tax_bucket"]]
        locked = a["scope"] != "in_scope"
        pf = a.get("plan_fee") or {}      #  (CI_FINAL): employer plan's own yearly fee; null = unknown, never 0
        accts.append({"account_id": a["account_id"], "account_type": a["account_type"], "bucket": bucket, "owner": a["owner"],
                      "registration": a["registration"], "scope": a["scope"], "locked": locked, "value": a["value"],
                      "advisory_fee": a["advisory_fee"]["rate"],
                      "plan_fee_rate": pf.get("rate"), "plan_fee_amount": pf.get("annual_amount"),
                      "plan_fee_known": pf.get("rate") is not None or pf.get("annual_amount") is not None})
        a_type = ((a.get("account_facts") or {}).get("annuity") or {}).get("annuity_type")
        ret = a["account_facts"]["retirement"] or {}
        for h in a["holdings"]:
            if "annuity" in str(h["product_type"]) and h["product_type"] not in ANNUITY_PRODUCTS:
                raise IntakeError(f"{h['holding_id']}: product type {h['product_type']!r} is an annuity type optengine does not "
                                  "map (add it to ANNUITY_PRODUCTS with its treatment)")
            qof = ((h.get("tax_flags") or {}).get("qof") or {})
            hold_lock, hold_flags = False, []
            if qof.get("flag"):              #: taxing the deferred QOF gain is new tax logic: keep the lot, flag it
                hold_lock = True
                hold_flags.append(f"qualified opportunity fund (deferred gain {qof.get('deferred_gain')}, invested "
                                  f"{qof.get('investment_date')}): kept, not sold (deferral not modelled)")
            syn_terms = _synth_annuity_terms(a, h, vd) if (synth_on and h["product_type"] in ANNUITY_PRODUCTS) else {}
            if h["product_type"] in UNMODELLED_ANNUITY or (h["product_type"] in ANNUITY_PRODUCTS and a_type in UNMODELLED_ANNUITY_TYPES):
                if syn_terms.get("index_terms") is not None and syn_terms.get("index_term_years") == 1:         #  O5: a one-year crediting term is modelled scenario by scenario: the contract is no longer locked
                    hold_flags.append(f"info: {a_type} annuity modelled from the synthetic index crediting terms ({syn_terms.get('index_terms_source')}), one-year term: its return is the credit of each scenario's index return; "
                                      f"sellable at its exit price [{_sl.LABEL}]")
                else:
                    hold_lock = True
                    why = ("a crediting term of %s years cannot be credited from one-year scenarios" % syn_terms["index_term_years"]) if syn_terms.get("index_terms") is not None else "no index terms in the asset data and no synthetic terms"
                    hold_flags.append(f"{a_type or h['product_type']} annuity: return not modelled ({why}): kept, not sold")
            inst = instrument_id(h)
            ex = h["exit_terms"]
            ex_today, ex_basis, ex_flags = exit_basis(h, a["account_facts"], vd, syn)
            if h["product_type"] in ANNUITY_PRODUCTS and a["account_facts"]["annuity"] is not None:
                ann[inst] = dict(a["account_facts"]["annuity"], value=h["market_value"], expense_ratio=h["costs"]["expense_ratio_gross"] or 0.0,
                                 exit_terms=ex, account_id=a["account_id"], owner=a["owner"], product_type=h["product_type"], holding_id=h["holding_id"], **syn_terms)
            for l in h["lots"]:
                acq = l["acquisition_date"]
                held_days = (date.fromisoformat(vd) - date.fromisoformat(acq)).days if acq else None
                mv = float(l["market_value"])
                basis = l["basis_total"]
                taxable = bucket == "taxable"
                gain = (mv - float(basis)) if (taxable and basis is not None) else 0.0
                lot_flags = []
                if taxable and basis is None:    #  audit: gain 0 would sell it tax-free; like a missing investment in contract, not sold
                    lot_flags.append("basis unknown: the tax on a sale cannot be priced: lot not sold (a SYNTHETIC basis is the owner's option)")
                if taxable and not acq:
                    lot_flags.append("acquisition date missing: counted as short-term (against case)")
                lots.append({
                    "lot_id": l["lot_id"], "holding_id": h["holding_id"], "account_id": a["account_id"],
                    "account_type": a["account_type"], "account_bucket": bucket, "owner": a["owner"], "scope": a["scope"],
                    "locked": locked or hold_lock, "product_type": h["product_type"], "exposure_class": h["exposure_class"],
                    "data_domain": h["data_domain"], "holding_name": h["holding_name"], "instrument": inst,
                    "value": mv, "basis": None if basis is None else float(basis), "basis_status": l["basis_status"],
                    "gain": gain, "gain_fraction": (gain / mv) if (taxable and mv > 0) else 0.0,
                    "acquisition_date": acq, "held_days": held_days,
                    "term": ("long" if acq and _is_long(date.fromisoformat(acq), date.fromisoformat(vd)) else "short") if taxable else "n/a",
                    # v3.2 (flaw M0-1): a missing expense ratio stays missing (looked up in M1/M2), never 0
                    "expense_ratio": (float(h["costs"]["expense_ratio_gross"] or h["costs"]["expense_ratio_net"])
                                      if (h["costs"]["expense_ratio_gross"] or h["costs"]["expense_ratio_net"]) is not None else np.nan),
                    "exit_fee_pct": ex_today, "exit_kind": ex["kind"], "exit_end_date": ex["end_date"],
                    "exit_basis": ex_basis, "exit_flags": "; ".join(ex_flags + hold_flags + lot_flags), "exit_fee_pct_v33": exit_rate_today(ex, vd),
                    "sellable": ex_basis not in ("not_surrenderable", "unknown") and not (taxable and basis is None),
                    "taxable_on_sale": taxable,
                    # v3.2: IRC 1091 look-back: a purchase of the same security in the last 30 days disallows a loss sale
                    "bought_within_30d": (h.get("tax_flags") or {}).get("purchased_within_30_days"),
                    # D-032: the CI's own statement that the holding is a collectible (True / False / None = not stated): read by TransitionTaxModel, which then follows the transition engine's rule (stated wins, else the ticker list)
                    "collectible_stated": (h.get("tax_flags") or {}).get("collectible"),
                    "prior_year_end_balance": ret.get("prior_year_end_balance"), "after_tax_basis": ret.get("after_tax_basis"),
                    "performance_kind": h["performance_source"]["kind"], "is_annuity": h["product_type"] in ANNUITY_PRODUCTS,
                    # v4 deposit_rate (generator review 14 Nov 2026): a bank deposit / CD keeps its recorded rate (account_facts.bank)
                    "deposit_rate": (float(bk["rate"]) if (bk := (a["account_facts"].get("bank") or {})).get("rate") is not None
                                     else np.nan) if _is_deposit(h) else np.nan,
                    "deposit_months": (max((date.fromisoformat(bk["maturity_date"]) - date.fromisoformat(vd)).days / 30.44, 0.0)
                                       if _is_deposit(h) and (a["account_facts"].get("bank") or {}).get("maturity_date") else np.nan),
                    "deposit_kind": ("cd" if h["product_type"] == "cd" else "savings")
                                    if _is_deposit(h) else None,
                })
    return pd.DataFrame(lots), pd.DataFrame(accts), ann


def wash_sale_from_lots(lots: pd.DataFrame, vd: str) -> list:
    """ audit (IRC 1091, Rev. Rul. 2008-5): the CI flag `purchased_within_30_days` is per holding, but a purchase of the same
    security in ANY of the client's accounts (IRA, spouse, joint) in the 30 days before the valuation date also disallows a loss
    sale. Sets bought_within_30d True on every lot whose instrument has ANOTHER lot acquired 0-30 days before `vd`; returns those
    lot ids. A flag already True stays True; no recent purchase leaves the recorded flag (null = not flagged) unchanged."""
    acq = pd.to_datetime(lots.acquisition_date, errors="coerce")
    recent = (pd.Timestamp(date.fromisoformat(vd)) - acq).dt.days.between(0, 30) & lots.deposit_kind.isna()
    # a top-up inside an IRA / 401k makes no new lot, its only trace is the holding flag (outputs audit O16): a lot already
    # flagged in another account also counts as a recent purchase of that security
    recent = recent | (lots.bought_within_30d.fillna(False).astype(bool) & lots.deposit_kind.isna())
    hit = []
    for i, l in lots[lots.deposit_kind.isna()].iterrows():
        if (recent & (lots.instrument == l.instrument) & (lots.lot_id != l.lot_id)).any():
            hit.append(l.lot_id)
    lots.loc[lots.lot_id.isin(hit), "bought_within_30d"] = True
    return hit


def household_contributions(persona: dict, cfg: dict, magi: float | None = None) -> list:
    """Yearly contributions per person (v4 Q&A 23). magi None = the household's gross earned income less stated pre-tax
    deferrals (M0 has no investment income yet); the pipeline passes M4's AGI when v4.magi_agi is on."""
    hh, vd = persona["household"], persona["valuation_date"]
    prim, sp = hh["primary"], hh.get("spouse")
    if magi is None:
        magi = sum(earned_income_of(q)
                   - sum(float((q.get("contributions") or {}).get(k) or 0.0)
                         for k in ("traditional_401k", "sep_or_solo_401k", "simple_ira", "hsa"))
                   for q in (prim, sp) if q)
    return [contributions(p, w, persona.get("unknown_fields", []), cfg,
                          {"fs": FILING_MAP.get(hh["filing_status"]), "age": _age(p["date_of_birth"], vd),
                           "spouse_covered": (bool(sp and sp.get("covered_by_workplace_plan")) if w == "primary"
                                              else bool(prim.get("covered_by_workplace_plan"))),
                           "magi": magi})
            for p, w in ((prim, "primary"), (sp, "spouse")) if p]


def run_m0(persona: dict, ci: dict, pi: dict, syn: dict, cfg: dict, persona_schema: dict | None = None,
           ci_schema: dict | None = None, ci_schema_dir=None, ann_max_schedule: list | None = None) -> IntakeResult:
    """optengine: `cfg` is the v4.3-shaped view (config.to_v43_view); the catalogue's annuity maximum schedule is passed
    explicitly (v4.3 kept it in a private config key)."""
    checks = []
    if persona_schema is not None and ci_schema is not None:
        checks += validate_inputs(persona, ci, pi, persona_schema, ci_schema, ci_schema_dir)
    excl_map = check_exclusions(persona["profile"]["exclusions"], cfg)
    checks.append(("Exclusion labels name data asset classes", True,
                   ", ".join(f"{k} -> folder {v}" for k, v in excl_map.items()) or "none stated"))
    vd = persona["valuation_date"]
    hh = persona["household"]
    prim, sp = hh["primary"], hh.get("spouse")

    # ---------------- cross-checks (rules.py already enforces sums; these are logged for the report)
    wealth = float(persona["wealth"]["investable_wealth"])
    lots, accts, ann_ci = _frames(ci, syn, bool(cfg.get("annuity_synth", True)))
    wash_derived = wash_sale_from_lots(lots, vd)
    def _r_exp(_dict):                                                        #  O4 (fixed annuities only): the client's crediting rate while guaranteed, then the synthetic renewal rule; VA and indexed stay at the base constant (their exposure is not modelled here)
        if not (cfg.get("annuity_synth", True) and _sl.available()):
            return
        for _inst, _a in _dict.items():
            try:
                if (_a.get("annuity_type") or ("fixed" if _a.get("product_type") == "fixed_annuity" else None)) == "fixed":
                    _cc = _sl.complete({"account_facts": {"annuity": {k: v for k, v in _a.items() if k not in ("exit_terms", "value", "expense_ratio", "account_id", "owner", "product_type", "holding_id")}}},
                                       {"holding_id": _a.get("holding_id") or _inst, "exit_terms": _a.get("exit_terms") or {}, "product_type": _a.get("product_type"), "market_value": _a.get("value")}, vd, None, "base")
                    if _cc.get("crediting_rate") is not None:
                        _a["r_expected"], _a["r_expected_source"] = float(_cc["crediting_rate"]), (_cc.get("sources") or {}).get("crediting_rate")
            except Exception:
                pass
    _r_exp(ann_ci)
    blends = {h["holding_id"]: {"weights": proxy_blend(h), "label": (h.get("performance_source") or {}).get("proxy_label") or "",
                                "product_type": h["product_type"], "exposure_class": h["exposure_class"]}
              for rec in (ci, pi) if rec for a in rec["accounts"] for h in a["holdings"]
              if instrument_id(h) == h["holding_id"] and proxy_blend(h)}
    #  sweep fix X5c: every sale is keyed by lot_id, so a repeated lot id would merge two lots' sales silently
    dup = sorted(set(lots.lot_id[lots.lot_id.duplicated()]))
    if dup:
        raise IntakeError(f"CI lot ids are not unique: {', '.join(map(str, dup[:10]))} (each lot needs its own lot_id)")
    if pi is not None:
        pi_h, pi_accts, ann_pi = _frames(pi, syn, bool(cfg.get("annuity_synth", True)))
    else:                                   # v4.2 optional PI: empty PI tables with the CI tables' columns
        pi_h, pi_accts, ann_pi = lots.iloc[0:0].copy(), accts.iloc[0:0].copy(), {}
    _r_exp(ann_pi)                          #: the PI's annuity facts overwrite the CI's in the merged dict, so they carry the expected crediting too
    if not cfg.get("v4", {}).get("exit_basis_rule"):   # v3.3 behaviour for regression runs: schedule rate only, all sellable
        lots["exit_fee_pct"], lots["sellable"] = lots["exit_fee_pct_v33"], True
    elif cfg.get("v4", {}).get("annuity_exit_defaults") and ann_max_schedule is not None:
        annuity_exit_defaults(lots, ann_ci, vd, ann_max_schedule, persona=persona, cfg=cfg)
    ci_total = float(ci["total_value"])
    pi_total = float(pi["total_value"]) if pi is not None else None
    checks.append(("CI total value + excluded value = persona investable wealth",
                   ci["wealth_reconciliation"]["pass"], f"{ci_total:,.2f} + {ci['wealth_reconciliation']['excluded_value']:,.2f} vs {wealth:,.2f}"))
    if pi is not None:
        checks.append(("PI total value = persona investable wealth", abs(pi_total - wealth) <= 0.01, f"{pi_total:,.2f} vs {wealth:,.2f}"))
    else:
        checks.append(("Advisor PI supplied", True, "no: run on the persona and the CI only (no 'Advisor PI' candidate, no PI-tracking)"))
    checks.append(("Lot table sums to CI total", abs(lots.value.sum() - ci_total) <= 0.01, f"{lots.value.sum():,.2f}"))
    pis = [pi] if pi is not None else []
    checks.append(("Persona, CI and PI refer to the same persona" if pis else "Persona and CI refer to the same persona",
                   ci["persona_id"] == persona["persona_id"] and all(x["persona_id"] == ci["persona_id"] for x in pis), ci["persona_id"]))
    checks.append(("Valuation dates agree", ci["valuation_date"] == vd and all(x["valuation_date"] == vd for x in pis), vd))
    fs = FILING_MAP.get(hh["filing_status"])
    checks.append(("Filing status recognised", fs is not None, hh["filing_status"]))
    checks.append(("Plan-until age (removed from the persona in 0.12.0: a stated convention is used when absent)", True,
                   str(persona["retirement"].get("horizon_age")) if persona["retirement"].get("horizon_age") is not None else "absent: the planning horizon convention applies (INTEGRATED D-001)"))
    tl = lots[lots.account_bucket == "taxable"]
    checks.append(("Every taxable lot has a basis and an acquisition date",
                   bool(tl.basis.notna().all() and tl.acquisition_date.notna().all()),
                   ", ".join(tl[tl.basis.isna() | tl.acquisition_date.isna()].lot_id) or "ok"))
    locked = accts[accts.locked]
    checks.append(("Held-away / restricted accounts locked", True,
                   ", ".join(f"{r.account_id} ({r.scope})" for _, r in locked.iterrows()) or "none in this CI"))
    pi_scale = 1.0
    if pi is not None:
        checks.append(("PI scale factor to the CI total (step 12 of M0)", True,
                       f"{pi_scale:.4f}: the PI is used as given (total {pi_total:,.2f}); no rescaling"))

    # ---------------- household profile
    age_p = _age(prim["date_of_birth"], vd)
    age_s = _age(sp["date_of_birth"], vd) if sp else None
    from .rmd_rule import start_age as rmd_start_age
    rmd_age, rmd_source, rmd_assumption = rmd_start_age(prim["date_of_birth"])
    persona_rmd_age = (persona.get("derived") or {}).get("required_withdrawal_age")
    if persona_rmd_age is not None:
        rmd_age = int(persona_rmd_age)
    # INTEGRATED D-001 (17 Nov 2026): the persona no longer carries a plan-until age (0.12.0: the client cannot know it). The planning horizon is then a stated CONVENTION, age `horizon_default_age`
    # (default 100: the oldest age the required-distribution tables of our own data cover without extrapolation); a persona that still carries the field keeps it.
    _ha = persona["retirement"].get("horizon_age")
    plan_age = float(_ha) if _ha is not None else float(cfg.get("horizon_default_age", 100.0))
    # v3.2 (flaw M0-4, architecture T3.3): horizon = the later of the plan-until age, the last survivor's life
    # expectancy (in the primary's age) and age 90 (problem statement checkpoint), when cfg['horizon_rule'] says so
    le_p = prim.get("life_expectancy_age")
    le_s_in_p = (sp["life_expectancy_age"] + (age_p - age_s)) if (sp and sp.get("life_expectancy_age") and age_s) else None
    if cfg.get("horizon_rule", "plan_le_90") == "plan_le_90":
        horizon_age = max(x for x in (plan_age, le_p, le_s_in_p, 90.0) if x is not None)
    else:
        horizon_age = plan_age
    #  (lead's decision of 29 Nov 2026): the planning horizon is the client's MORTALITY horizon H (annuitant basis, the age at which the chance that someone in the household is still alive
    # falls to 10%), from the synthetic package; without the package the convention above stays. A persona that states its own horizon_age keeps it.
    horizon_source, horizon_H = ("persona" if _ha is not None else "convention"), None
    if _ha is None and cfg.get("annuity_synth", True):
        try:
            horizon_H = _hr.horizon(_sl.synth(), persona, vd)
        except Exception:
            horizon_H = None
        if horizon_H is not None:
            horizon_age, horizon_source = float(max(horizon_H, int(age_p) + 1)), "mortality (%s)" % _hr.LABEL
    risk_limit_derived = persona["risk"]["max_tolerable_loss"] is None
    risk_L = 0.0 if risk_limit_derived else persona["risk"]["max_tolerable_loss"]
    # IRC 63(f) / 151(d)(5): 65 or older before the close of the tax year, so age on 31 Dec of the tax year, not on the valuation date
    ty = int(persona.get("tax_year", cfg["tax_year"]))
    ye = f"{ty}-12-31"
    # owner-approved (16 Nov 2026, audit Q4): married filing separately = the primary's own return: the spouse's wages, ages and
    # deferrals stay out of the tax figures (joint-owned income is still taxed in full on it, flagged)
    mfs = fs == "mfs" and sp is not None
    tax_people = (prim,) if mfs else tuple(q for q in (prim, sp) if q)
    n65 = sum(1 for q in tax_people if _age(q["date_of_birth"], ye) >= 65)
    household = {
        "persona_id": persona["persona_id"],
        "valuation_date": vd,
        "tax_year": persona.get("tax_year", cfg["tax_year"]),
        "filing_status": fs,
        "state": hh["state"],
        "local_jurisdiction": hh.get("local_jurisdiction"),
        # v3.2 (state-tax bug 13): a move at retirement switches the state rule file from the retirement year on
        "retirement_state": hh.get("retirement_state") or (((hh.get("planned_move") or {}).get("new_state")
                                                            or (hh.get("planned_move") or {}).get("to_state"))      # to_state: schema 0.6.0
                                                           if isinstance(hh.get("planned_move"), dict) else None),
        "n_dependents": len(hh.get("dependents") or []),
        "age_primary": round(age_p, 2),
        "age_spouse": round(age_s, 2) if age_s else None,
        "n_people": 2 if sp else 1,

        "n_age65plus": n65,
        "retirement_age_primary": prim["retirement_age"],
        "retirement_age_spouse": sp["retirement_age"] if sp else None,
        "horizon_age": horizon_age,
        "H_years": round(horizon_age - age_p, 2),
        "rmd_start_age": rmd_age,
        "rmd_start_age_source": rmd_source,
        "rmd_start_age_assumption": bool(rmd_assumption),
        "loss_limit_source": "derived_from_current_portfolio" if risk_limit_derived else "persona",
        "wages_total": earned_income_of(prim) + (earned_income_of(sp) if sp and not mfs else 0.0),
        # v4 staged 2-year (owner 15 Nov 2026): next year's wages from the persona (real growth; 0 once retired)
        "wages_next_year": sum(earned_income_of(q) * (1 + float(q["earned_income"].get("real_growth_rate") or 0.0))
                               for q in tax_people if _age(q["date_of_birth"], vd) + 1 < float(q["retirement_age"])),
        "pretax_contributions": sum(float(v or 0) for k, v in prim["contributions"].items()
                                    if k in ("traditional_401k", "traditional_ira", "sep_or_solo_401k", "simple_ira"))
                                + (sum(float(v or 0) for k, v in sp["contributions"].items()
                                       if k in ("traditional_401k", "traditional_ira", "sep_or_solo_401k", "simple_ira")) if sp and not mfs else 0.0),
        "income_need": float(persona["retirement"]["income_need"]["annual_amount"]),
        "income_need_basis": persona["retirement"]["income_need"]["basis"],
        "withdrawal_rate": persona["retirement"]["withdrawal_rate"],
        "ss_primary": float(prim["social_security"]["annual_benefit_at_claim_age"] or 0),
        "ss_spouse": float(sp["social_security"]["annual_benefit_at_claim_age"] or 0) if sp else 0.0,
        "ss_claim_age_primary": prim["social_security"]["claim_age"],
        "risk_direction": persona["risk"]["change_vs_current"],     # schema 0.6.0 answer: less / same / more
        "risk_tolerance": cfg["risk_direction_bridge"][persona["risk"]["change_vs_current"]],   # bridge level (config, user 14 Nov)
        "L": float(risk_L),
        "liquidity_needs": persona["liquidity"]["needs"],
        "emergency_reserve": float(persona["liquidity"]["emergency_reserve"] or 0),
        "cash_available_for_taxes": float(persona["liquidity"]["cash_available_for_taxes"] or 0),
        "max_lockup_years": persona["liquidity"]["max_lockup_years"],
        "deduction_method": persona["tax_inputs"]["deduction_method"],
        "itemized_amount": persona["tax_inputs"]["itemized_amount"],
        "cl_carry_st": float(persona["tax_inputs"]["capital_loss_carryover_short_term"] or 0),
        "cl_carry_lt": float(persona["tax_inputs"]["capital_loss_carryover_long_term"] or 0),
        "above_the_line": float(persona["tax_inputs"]["above_the_line_adjustments"] or 0),
        "exclusions": persona["profile"]["exclusions"],
        "allow_next_year_realization": persona["transition_preferences"]["allow_next_year_realization"],
        "max_tax_this_year": persona["transition_preferences"]["max_tax_this_year"],
        "investable_wealth": wealth,
        "unknown_fields": persona.get("unknown_fields", []),
        "life_expectancy_primary": prim.get("life_expectancy_age"),
        "life_expectancy_spouse": sp.get("life_expectancy_age") if sp else None,
        "dob_primary": prim["date_of_birth"], "dob_spouse": sp["date_of_birth"] if sp else None,
        "ss_claim_age_spouse": sp["social_security"]["claim_age"] if sp else None,
        "essential_spending_share": persona["retirement"].get("essential_spending_share"),
        "survivor_spending_fraction": persona["retirement"].get("survivor_spending_fraction"),
        "checkpoint_ages": list(persona["retirement"].get("checkpoint_ages") or (_hr.checkpoints(horizon_H) if horizon_H is not None else [])),
        "horizon_source": horizon_source, "horizon_H": horizon_H,
        "guaranteed_income_preference": persona["profile"].get("guaranteed_income_preference"),
        "legacy_goal_amount": persona["retirement"].get("legacy_goal_amount"),
        "legacy_importance": persona["retirement"].get("legacy_importance"),
        "withdrawal_start_age": persona["retirement"]["withdrawal_start_age"],
        "pi_scale_factor": pi_scale,
        "other_income": other_income_net(persona["retirement"].get("other_income")),     # v4 fix M6 (read by M6)
        # v4 D5: share of the tax-deferred money held in employer plans (IRC 72(t)(2)(A)(v) age-55 separation exception)
        # v4 (15 Nov 2026): persona separation_from_service_age drives the rule-of-55 exemption (retirement age if null);
        # after-tax basis in the tax-deferred accounts (CI lots' after_tax_basis; Form 8606 / IRC 408(d)(2) pro-rata in M6)
        "separation_age_primary": (prim.get("separation_from_service_age") if prim.get("separation_from_service_age") is not None
                                   else prim["retirement_age"]),
        "td_after_tax_basis": float(pd.to_numeric(lots.loc[lots.account_bucket == "tax_deferred", "after_tax_basis"],
                                                  errors="coerce").fillna(0.0).sum()) if "after_tax_basis" in lots else 0.0,
        "plan_share_tax_deferred": (float(lots.value[(lots.account_bucket == "tax_deferred") & lots.account_type.astype(str).str.startswith("plan_")].sum())
                                    / max(float(lots.value[lots.account_bucket == "tax_deferred"].sum()), 1e-9)),
        # v4 Q&A 23 (owner 15 Nov 2026): yearly contributions per person until retirement (M6)
        # MAGI here = earned income less pre-tax deferrals; with v4.magi_agi the pipeline redoes this with M4's AGI
        "contributions": household_contributions(persona, cfg) if cfg.get("v4", {}).get("contributions") else [],
        "health_costs": persona["retirement"].get("health_costs"),                  # v4 fix M6: read, not yet used (owner)
        "client_inflation_rate": persona["profile"].get("client_inflation_rate"),   # v4 fix M6: read, not yet used (owner)
    }
    # ---------------- v4 D4 (owner, 14 Nov 2026): a non-qualified annuity may be surrendered (not annuitised, not locked);
    # its gain (value - investment in contract) is ordinary income, plus 10% before 59.5 (IRC 72(q), TAX_DATA_STANDARD
    # law_index ANN-FED-IRC72.Q); the surrender charge is its exit_fee_pct
    lots["annuity_gain_fraction"], lots["annuity_early_rate"] = 0.0, 0.0
    if cfg.get("v4", {}).get("annuity_surrender"):
        for i, l in lots[(lots.account_bucket == "nq_annuity") & lots.is_annuity.astype(bool)].iterrows():
            a = ann_ci.get(l.instrument) or {}
            iic, hv = a.get("investment_in_contract"), float(a.get("value") or 0.0)
            if iic is None and hv > 0 and cfg["v4"].get("annuity_exit_defaults"):   # note sec. 2: against case = basis 0
                iic = 0.0
                lots.loc[i, "exit_flags"] = (str(l.exit_flags or "") + "; assumed: investment in contract missing: basis 0% (against case; favours 100%)").strip("; ")
            if iic is None or hv <= 0:
                lots.loc[i, "sellable"] = False          # no basis in the record: the tax cannot be priced
                lots.loc[i, "exit_flags"] = (str(l.exit_flags or "") + "; investment_in_contract missing: not surrendered").strip("; ")
                continue
            lots.loc[i, "annuity_gain_fraction"] = max(1.0 - float(iic) / hv, 0.0)
            age_o = household["age_spouse"] if (l.owner == "spouse" and household.get("age_spouse") is not None) else household["age_primary"]
            lots.loc[i, "annuity_early_rate"] = float(cfg["v4"].get("early_withdrawal_rate", 0.10)) if age_o < 59.5 else 0.0
    # ---------------- v3: persona preferences for M1, each with a known/unknown status
    wsa = persona["retirement"]["withdrawal_start_age"]
    prefs = {
        "risk_tolerance": {"value": cfg["risk_direction_bridge"][persona["risk"]["change_vs_current"]],
                           "known": not _is_unknown(persona, "/risk/change_vs_current")},
        "max_tolerable_loss": {"value": persona["risk"]["max_tolerable_loss"],
                               "known": not _is_unknown(persona, "/risk/max_tolerable_loss")},
        "investment_experience": {"value": persona["profile"]["investment_experience"],
                                  "known": not _is_unknown(persona, "/profile/investment_experience")},
        "investment_objectives": {"value": list(persona["profile"]["investment_objectives"]),
                                  "known": not _is_unknown(persona, "/profile/investment_objectives")},
        "exclusions": {"value": excl_map, "known": not _is_unknown(persona, "/profile/exclusions")},
        "liquidity_needs": {"value": list(persona["liquidity"]["needs"]), "known": not _is_unknown(persona, "/liquidity/needs")},
        "withdrawal_start_age": {"value": wsa, "known": wsa is not None and not _is_unknown(persona, "/retirement/withdrawal_start_age")},
    }
    household["preferences"] = prefs
    household["years_to_withdrawal"] = round(wsa - age_p, 2) if wsa is not None else None
    near = [n for n in prefs["liquidity_needs"]["value"] if n["years_from_now"] <= cfg["liquidity_need_years"]]
    household["near_liquidity_need"] = float(sum(n["amount"] for n in near))
    household["retirement_accounts_accessible"] = age_p >= cfg["retirement_access_age"]   # primary's age (user decision)
    acc = lots[~lots.locked & ((lots.account_bucket == "taxable") | (household["retirement_accounts_accessible"] &
                                                                   lots.account_bucket.isin(["tax_deferred", "tax_free"])))].value.sum()
    # v3.2 (assumption, logged): an emergency cash reserve of N months of spending (6 retired / 3 working) joins the
    # liquidity reserve M3 must keep in CASH: bank deposits, CDs and money-market funds (since 4 Dec 2026; v3 sold the whole cash sweep; persona reserve field is 0)
    em = cfg.get("emergency_reserve_months", {})
    months = em.get("retired" if age_p >= household["retirement_age_primary"] else "working", 0)
    rule_reserve = float(months / 12.0 * household["income_need"])
    # owner-approved (16 Nov 2026, audit Q3): the larger of the stated reserve and the months rule (was: the rule only)
    household["emergency_reserve"] = max(rule_reserve, float(persona["liquidity"]["emergency_reserve"] or 0))
    rule_reserve_ = rule_reserve
    household["near_liquidity_need"] = household["near_liquidity_need"] + household["emergency_reserve"]
    household["accessible_value"] = float(acc)
    checks.append((f"Liquidity needs within {cfg['liquidity_need_years']}y fit in accessible accounts",
                   household["near_liquidity_need"] <= acc + 1e-6,
                   f"need {household['near_liquidity_need']:,.0f} vs accessible {acc:,.0f}"))

    # ---------------- yearly cash flows (today's dollars) to the horizon, for M5/M6 later
    rows = []
    a0 = int(age_p)
    for a in range(a0, int(horizon_age) + 1):
        working = a < household["retirement_age_primary"]
        ss = (household["ss_primary"] if a >= household["ss_claim_age_primary"] else 0.0) + \
             (household["ss_spouse"] if sp and (a - a0 + (age_s or 0)) >= sp["social_security"]["claim_age"] else 0.0)
        need = 0.0 if working else household["income_need"]
        rows.append({"age_primary": a, "working": working, "wages": household["wages_total"] if working else 0.0,
                     "income_need": need, "social_security": ss, "funding_gap": max(need - ss, 0.0)})
    cashflows = pd.DataFrame(rows)

    unpriced = sorted({l for l in lots.instrument if l.startswith("H") and l[1:].isdigit() and l not in blends})
    if unpriced and not set(unpriced) <= set(ann_ci):
        raise IntakeError(f"CI holdings {', '.join(x for x in unpriced if x not in ann_ci)} have no ticker, no price series and no "
                          "proxy rule (only money-market sweeps, bank deposits and annuities are handled without a ticker)")
    # v3.2 (flaw M0-2): critical cross-checks stop the run instead of only being logged
    crit = set(cfg.get("m0_critical_checks", []))
    failed = [f"{n} ({d})" for n, ok, d in checks if not ok and n in crit]
    if failed:
        raise IntakeError("Critical intake check failed -- " + " | ".join(failed))
    wr = persona["retirement"].get("withdrawal_rate")
    if wr and wealth > 0 and household["income_need"] > 0:
        gap0 = max(household["income_need"] - household["ss_primary"] - household["ss_spouse"], 0.0)
        implied = gap0 / wealth
        if abs(implied - wr) > 0.5 * wr:
            checks.append(("Income need agrees with the withdrawal rate (need wins, v3.2)", False,
                           f"need - SS = {gap0:,.0f} = {implied:.1%} of wealth vs withdrawal_rate {wr:.1%}: the income need is used"))
    prov_syn = [p["field"] for p in ci["provenance"] if p["source_type"] in ("synthetic", "team_assumption")] + \
               [f"PI:{p['field']}" for p in (pi or {}).get("provenance", []) if p["source_type"] in ("synthetic", "team_assumption")]
    flags = {
        "synthetic_or_assumed_fields": prov_syn,
        "advisor_pi_supplied": pi is not None,          # v4.2 optional PI
        "unknown_fields": household["unknown_fields"],
        "risk_limit_is_placeholder": False,
        "risk_limit_was_missing": risk_limit_derived,
        "loss_limit_source": household["loss_limit_source"],
        "infeasible_need": bool((cashflows.funding_gap.max() > 0.15 * wealth) if len(cashflows) else False),
        "risk_limit_note": "M3 loss limit L is derived from current portfolio CVaR95" if risk_limit_derived else "",
    }
    notes = []                         #  audit: assumptions that were silent before, stated once here
    if persona_rmd_age is not None and int(persona_rmd_age) != rmd_start_age(prim["date_of_birth"])[0]:
        notes.append(f"persona states required withdrawal age {int(persona_rmd_age)}, the shared rule gives {rmd_start_age(prim['date_of_birth'])[0]}; the persona age applies to the primary")
    if rmd_assumption:
        notes.append("1959 RMD start age 73 is an assumption because the final rule is reserved; the proposed-rule age is used")
    if wash_derived:
        notes.append(f"wash sale: {len(wash_derived)} lot(s) share a security with a purchase in the last 30 days in another lot/account: "
                     f"a loss sale of them is disallowed ({', '.join(map(str, wash_derived[:8]))})")
    if mfs:
        notes.append("filing status married_separate (owner-approved reading, 16 Nov 2026): the tax figures use the primary's wages, "
                     "ages and deferrals only; joint-owned income is still taxed in full on this return (no split rule in the data) "
                     "and dependants are counted once")
    st_reserve = float(persona["liquidity"]["emergency_reserve"] or 0)
    if st_reserve > rule_reserve_ + 1.0:
        notes.append(f"emergency reserve: the stated {st_reserve:,.0f} exceeds the months rule ({rule_reserve_:,.0f}) "
                     "and is kept back (larger of the two; owner-approved 16 Nov 2026)")
    if persona["retirement"]["income_need"]["basis"] == "after_tax":
        notes.append("income need is stated after tax: A6 uses it as stated; the retirement tax rate and the TIPS floor use the "
                     "pre-tax equivalent (need + the tax on it, solved by iteration; owner-approved 16 Nov 2026)")
    if hh.get("school_district"):
        notes.append(f"school district {hh['school_district']} is named: read where the state's local tax is a school-district surtax "
                     "(Iowa); in other states it is not used")
    late65 = [w for w, q in (("primary", prim), ("spouse", sp)) if q and _age(q["date_of_birth"], vd) < 65 <= _age(q["date_of_birth"], ye)]
    if late65:
        notes.append(f"{', '.join(late65)} turn(s) 65 before the end of tax year {ty}: the federal 65+ amounts apply (state rules still "
                     "use the age on the valuation date)")
    if blends:
        flags["proxy_blends"] = {k: f"{v['product_type']} moves like {v['weights']} (CI labelled proxy {v['label']!r}; "
                                    "held only, never bought; SYNTHETIC proxy)" for k, v in blends.items()}
    res = IntakeResult(household=household, lots=lots, cashflows=cashflows, pi_holdings=pi_h, checks=checks, flags=flags,
                       accounts=accts, pi_accounts=pi_accts, annuities={**ann_ci, **ann_pi}, blends=blends)
    res.assumption_notes = notes       # not a dataclass field: step 1 puts it on the profile's flags (the v4.3 oracle tree stays comparable)
    return res
