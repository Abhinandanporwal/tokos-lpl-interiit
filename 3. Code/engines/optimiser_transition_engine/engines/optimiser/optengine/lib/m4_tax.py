"""M4 -- Tax layer, built only from the team tax data (: TAX_DATA_FINAL current_values.csv; v4.3: TAX_DATA_STANDARD).

What it does
  * `TaxData` reads the fact tables and picks one value per parameter with the agreed rule:
    the 2026 value from any source; if none, the latest earlier year; ties broken in favour of the
    verified `loop` rows. Every value used is logged (param, year, source, is_fallback).
  * `TaxCalculator.annual_tax` computes one year's federal + state tax for a household:
    ordinary brackets, standard deduction (+65 add-on), capital-gain netting and the loss limit,
    preferential-rate stacking (0 / 15 / 20 %), NIIT, Social Security taxation, state brackets or
    flat rate with the state's treatment of retirement income, Social Security, capital gains
    and muni interest.
  * `marginal_rates` uses the bump method (+$1,000 of each income type) for the optimizer.
  * `price_trades` prices any trade list exactly: tax(base + realised gains) - tax(base).

Not modelled (flagged in every result): AMT, local income tax, IRMAA, Additional Medicare Tax,
credits, itemized-deduction detail beyond a given total, wash-sale disallowance.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from .state_tax import NOT_MODELLED_STATE, load_rule, local_default_rate, state_tax
from .synthetic import val

FS_NAME = {"mfj": "married_filing_joint", "single": "single", "hoh": "head_of_household",
           "mfs": "married_filing_separ", "qss": "married_filing_joint"}
NOT_MODELLED = ["AMT", "IRMAA", "Additional Medicare Tax", "tax credits",
                "wash-sale disallowance", "itemized-deduction components",
                "28% collectibles rate on gold-ETF (IAU) gains at a future sale", "tax on unrealised gains at the horizon"]


class TaxDataError(ValueError):
    """A tax fact the calculator needs is missing or inconsistent in the tax table (never filled silently)."""


#  (owner, 15 Nov 2026, decision T1 "filtered rows + hand map"): facts the TAX_DATA_FINAL table keeps under another
# (topic, parameter) than v4.3's TAX_DATA_STANDARD tax-team rows. Cross-checked with param_crosswalk.csv where it has a
# row, and pinned through dropped_tax_team_rows.csv "represented_by" (advisor review, 15 Nov 2026). Values identical.
ALIASES = {
    "senior deduction per person": [("FED-02", r"^senior_deduction$")],                      # E010954
    "senior deduction phase-out rate": [("FED-09", r"^senior_deduction_phaseout_rate$")],    # E011383
    "senior deduction phase-out start": [("FED-02", r"^senior_phaseout_threshold$")],        # E010957 / E010958
    "capital loss limit": [("ST-03", r"^capital_loss_limit$")],                              # E013716 / E013720 (undated)
}
LOW_QUALITY_TIER = 7        # tiers 7-9 = tax team, unverified; 10-11 = ASSUMED (ENGINE_README)


class TaxData:
    """Selects tax facts from TAX_DATA_FINAL tax/ENGINE/current_values.csv (; v4.3 read TAX_DATA_STANDARD/tables).

    Rows used (decision T1): not evidence-only, not superseded, value not blank / "null". Per fact: the 2026 value, else the
    latest earlier year (v4.3 rule); then ONE source family (never mixed within a multi-row fact such as a schedule),
    preferring recommended rows, then the lower tier. Every value used is logged with its row ids, tier, recommended flag
    and caveat; a fact read from a row of tier >= 7 or not recommended is listed by `quality_flags`."""

    def __init__(self, tables_dir: str | Path, tax_year: int = 2026, tiebreak: str = "loop", *, rd):
        self.rd = rd                     # optengine: the DataBundle (reads hashed for run.json)
        cv = rd.csv(Path(tables_dir) / "current_values.csv", dtype=str, keep_default_na=False, encoding="utf-8-sig")
        use = cv[(cv.evidence_only != "1") & (cv.superseded_by == "") & ~cv.value.isin(["", "null"])]
        t = use.assign(value_std=use.value, value_raw=use.value_as_printed, source=use.source_family,
                       is_fallback=use.is_fallback_year, tier_n=pd.to_numeric(use.tier, errors="coerce").fillna(99))
        self.fed = t[t.jurisdiction == "FED"]
        self.state = t[(t.jurisdiction != "FED") & ~t.jurisdiction.str.contains(":")]
        self.local = t[t.jurisdiction.str.contains(":")]          # "<ST>:<name>" rows (v4.3 local_facts.csv)
        self.year, self.tiebreak = str(tax_year), tiebreak       # tiebreak kept for the v4.3 signature; not used
        self.tables_dir = Path(tables_dir)
        self.used: list[dict] = []

    def pick(self, table: str, jurisdiction: str, topic: str, param_regex: str,
             filing_statuses=("all",), condition_regex: str | None = None, label: str | None = None,
             allow_blank: bool = False) -> pd.DataFrame:
        """Rows for one parameter after the year rule and the one-source rule (may be several rows, e.g. brackets);
        tries the  aliases of `label` when the v4.3 name has no row."""
        df = self.fed if table == "federal" else self.state
        tries = [(topic, param_regex)] + ALIASES.get(label or "", [])
        x, used_topic = df.iloc[0:0], topic
        for tp, rx in tries:
            x = df[(df.jurisdiction == jurisdiction) & (df.topic_id == tp) & df.param.str.match(rx)
                   & df.filing_status.isin(filing_statuses)]
            if condition_regex:
                x = x[x.condition.str.contains(condition_regex, regex=True)]
            if len(x):
                used_topic = tp
                break
        if x.empty:
            self.used.append({"label": label or param_regex, "jurisdiction": jurisdiction, "topic": topic, "status": "not found"})
            return x
        years = sorted({y for y in x.tax_year if y.isdigit()}, reverse=True)
        earlier = [y for y in years if y <= self.year]
        yr = self.year if self.year in years else (earlier[0] if earlier else "undated")
        x = x[x.tax_year == yr] if yr != "undated" else x[~x.tax_year.str.isdigit()]
        # one source family per fact: recommended first, then the best tier, then the most rows (a complete schedule)
        fam = x.groupby("source").agg(rec=("recommended", lambda v: (v == "1").mean()), tier=("tier_n", "min"),
                                      n=("row_id", "size"))
        best = fam.sort_values(["rec", "tier", "n"], ascending=[False, True, False]).index[0]
        x = x[x.source == best].sort_values(["recommended", "tier_n", "row_id"], ascending=[False, True, True])
        r0 = x.iloc[0]
        self.used.append({"label": label or param_regex, "jurisdiction": jurisdiction, "topic": used_topic,
                          "param": r0.param, "filing_status": r0.filing_status, "tax_year": yr,
                          "source": r0.source, "is_fallback": r0.is_fallback, "value": r0.value_std or r0.value_raw,
                          "n_rows": len(x), "status": "ok" if used_topic == topic else "ok (alias)",
                          "row_ids": ",".join(x.row_id), "tier": int(x.tier_n.max()),
                          "recommended": bool((x.recommended == "1").all()),
                          "caveat": "; ".join(sorted({c for c in x.caveat if c}))})
        return x

    def one(self, *a, **k) -> float | None:
        x = self.pick(*a, **k)
        return float(x.value_std.iloc[0]) if len(x) else None

    def schedule(self, topic: str, fs: str, label: str) -> list:
        """: the federal ordinary schedule [(upper, rate),...] from bracket_rate + bracket_lower / bracket_upper rows
        (the 2026 records state the thresholds as lower bounds for single / mfj and as upper bounds for mfs / hoh / qss).
        Rates and thresholds both rise, so they are paired in order; any mismatch stops the run (no silent schedule)."""
        rt = self.pick("federal", "FED", topic, r"^bracket_rate$", (fs,), label=f"{label} rate")
        if rt.empty:
            raise TaxDataError(f"{label} ({fs}): no bracket_rate rows")
        # the bounds come from the SAME tax year and source family as the rates (never another year's schedule)
        same = self.fed[(self.fed.topic_id == topic) & (self.fed.filing_status == fs) & (self.fed.tax_year == rt.tax_year.iloc[0])
                        & (self.fed.source == rt.source.iloc[0])]
        lo, up = same[same.param == "bracket_lower"], same[same.param == "bracket_upper"]
        self.used.append({"label": f"{label} bounds", "jurisdiction": "FED", "topic": topic, "param": "bracket_lower/upper",
                          "filing_status": fs, "tax_year": rt.tax_year.iloc[0], "source": rt.source.iloc[0],
                          "value": f"{len(lo)} lower, {len(up)} upper", "n_rows": len(lo) + len(up), "status": "ok",
                          "row_ids": ",".join(list(lo.row_id) + list(up.row_id)),
                          "tier": int(max(lo.tier_n.max() if len(lo) else 0, up.tier_n.max() if len(up) else 0)),
                          "recommended": bool(((lo.recommended == "1").all()) and ((up.recommended == "1").all())), "caveat": ""})
        rates = sorted(float(v) for v in rt.value_std)
        thr = sorted({float(v) for v in lo.value_std if float(v) > 0}) or sorted({float(v) for v in up.value_std})
        if not rates or len(thr) != len(rates) - 1:
            raise TaxDataError(f"{label} ({fs}): {len(rates)} rates but {len(thr)} thresholds (rows {','.join(rt.row_id)})")
        if any(b <= a for a, b in zip(rates, rates[1:])) or any(b <= a for a, b in zip(thr, thr[1:])):
            raise TaxDataError(f"{label} ({fs}): rates or thresholds do not rise")
        if len(lo) and len(up) and not {float(v) for v in up.value_std} <= set(thr):
            raise TaxDataError(f"{label} ({fs}): a stated upper bound is not one of the thresholds")
        return [(thr[k], rates[k]) for k in range(len(thr))] + [(math.inf, rates[-1])]

    def used_table(self) -> pd.DataFrame:
        return pd.DataFrame(self.used).drop_duplicates(subset=["label", "jurisdiction", "topic"], keep="last")

    def quality_flags(self) -> list:
        """Facts read from rows of tier >= 7 (unverified / assumed) or not recommended (shown with every result)."""
        u = self.used_table()
        if "tier" not in u:
            return []
        u = u[u.status != "not found"]
        bad = u[(u.tier >= LOW_QUALITY_TIER) | (~u.recommended.astype(bool))]
        return [f"{r.label} ({r.jurisdiction}): tier {r.tier}, recommended {r.recommended}, rows {r.row_ids}"
                for r in bad.itertuples()]


@dataclass
class TaxParams:
    filing_status: str
    state: str
    brackets: list                      # [(upper, rate)], last upper = inf
    std_deduction: float
    add65: float
    ltcg_0_upper: float
    ltcg_15_upper: float
    ltcg_rates: tuple                   # (0, 15%, 20%)
    loss_limit: float
    niit_rate: float
    niit_threshold: float
    ss_base: float
    ss_adj_base: float
    ss_max_share: float
    # v3.2: state fields below are unused (state tax = state_tax.py on the compiled rule files); kept for compatibility
    state_brackets: list = field(default_factory=list)
    state_exemption_per_person: float = 0.0
    state_ret_fraction: float = 1.0
    state_ss_fraction: float = 1.0
    state_cg_as_ordinary: bool = True
    state_muni_fraction: float = 1.0
    state_treasury_fraction: float = 1.0
    state_muni_in_state_fraction: float | None = None
    local_rate: float = 0.0
    local_note: str = ""
    senior_ded: float = 0.0
    senior_phaseout_rate: float = 0.0
    senior_phaseout_start: float = math.inf
    senior_last_year: int = 0
    state_ex_per_person: bool = False
    state_ex65: float = 0.0
    state_ex_agi_cutoff: float = math.inf
    notes: list = field(default_factory=list)


def _row_index(cond: str) -> int:
    m = re.search(r"(\d+)", cond)
    return int(m.group(1)) if m else 0


def load_tax_params(td: TaxData, fs: str, state: str, syn: dict) -> TaxParams:
    notes = []
    fsn = FS_NAME[fs]
    fsl = (fs, "all")
    # v3.2: TAX_DATA_STANDARD has no QSS rows for these; federal law: surviving spouse uses the joint amounts
    # (IRC 1(j)(2)(A), 1(h), 63(f)) but is not a joint return for the OBBBA senior phase-out ($75k, single amount)
    fs_j = "mfj" if fs == "qss" else fs
    fs_s = "single" if fs == "qss" else fs
    # ---- ordinary brackets
    brackets = td.schedule("FED-01", fs, label="ordinary bracket")      #  assembler (v4.3 keyed rows by a condition digit)
    # ---- deductions
    std = td.one("federal", "FED", "FED-02", rf"^standard_deduction(_{fsn}\w*)?$", (fs,), label="standard deduction")
    add65 = td.one("federal", "FED", "FED-02", rf"^additional_standard_deduction_{fsn}\w*$", (fs_j,), label="add. std deduction 65+") or 0.0
    # ---- preferential rates
    t0 = td.one("federal", "FED", "FED-01", rf"^preferential_income_bracket_0_upper_{fsn}", (fs_j,), label="LTCG 0% upper")
    t15 = td.one("federal", "FED", "FED-01", rf"^preferential_income_bracket_0_15_upper_{fsn}", (fs_j,), label="LTCG 15% upper")
    lt_r = r"^long_term_capital_gain_qualified_dividend_rate_cg_rate_{0}_"
    r0 = td.one("federal", "FED", "FED-03", lt_r.format(0), ("other", "all"), label="LTCG 0% rate")
    r15 = td.one("federal", "FED", "FED-03", lt_r.format(15), ("other", "all"), label="LTCG 15% rate")
    r20 = td.one("federal", "FED", "FED-03", lt_r.format(20), ("other", "all"), label="LTCG 20% rate")
    # ---- OBBBA senior deduction (per person 65+, phased out above MAGI threshold, sunsets)
    sen = td.one("federal", "FED", "FED-02", r"^senior_deduction_per_person$", ("all",), label="senior deduction per person") or 0.0
    sen_rate = td.one("federal", "FED", "FED-02", r"^senior_deduction_phaseout_rate$", ("all",), label="senior deduction phase-out rate") or 0.0
    sen_start = td.one("federal", "FED", "FED-02", r"^senior_deduction_phaseout_start$", (fs_s,), label="senior deduction phase-out start") or math.inf
    sen_sunset = td.one("federal", "FED", "FED-02", r"^senior_deduction_sunset_after$", ("all",), label="senior deduction last year") or 0
    #  (owner F1, 15 Nov 2026): TAX_DATA_FINAL has no qss row for the loss limit or the NIIT threshold; a surviving
    # spouse uses the joint rows (IRC 1211(b) $3,000; IRC 1411(b)(1)), logged as a filing-status mapping
    fs_q = fs_j if fs == "qss" else fs
    if fs == "qss":
        notes.append("qss: capital-loss limit and NIIT threshold read from the joint rows (IRC 1211(b), 1411(b)(1))")
    loss = td.one("federal", "FED", "FED-03", rf"^capital_loss_limit_{fsn}", (fs_q,), label="capital loss limit")
    # ---- NIIT
    niit_r = td.one("federal", "FED", "FED-04", r"^niit_rate$", ("all",), label="NIIT rate")
    niit_t = td.one("federal", "FED", "FED-04", r"^niit_threshold$", (fs_q,), label="NIIT threshold")
    # ---- Social Security taxation
    ssb = td.one("federal", "FED", "FED-07", r"^base_amount$", (fs,), label="SS base amount")
    ssa = td.one("federal", "FED", "FED-07", r"^adjusted_base_amount$", (fs,), label="SS adjusted base")
    ssm = td.one("federal", "FED", "FED-07", r"^taxable_share_max_pct$", ("all",), label="SS max taxable share")
    #: no silent default for a missing federal fact (v4.3's `or 0.0` / `or 3000.0` would hide a changed table)
    need = {"standard deduction": std, "LTCG 0% upper": t0, "LTCG 15% upper": t15, "LTCG 15% rate": r15,
            "LTCG 20% rate": r20, "capital loss limit": loss, "NIIT rate": niit_r, "NIIT threshold": niit_t,
            "SS base amount": ssb, "SS adjusted base": ssa, "SS max taxable share": ssm}
    missing = [k for k, v in need.items() if v is None] + ([] if sen else ["senior deduction per person"])
    if missing:
        raise TaxDataError(f"federal facts missing for filing status {fs}: {', '.join(missing)}")
    if fs == "mfs":     # owner-approved reading, 16 Nov 2026 (audit Q6): the table has no mfs row; MFS gets no senior deduction
        sen = 0.0
        notes.append("mfs: no senior deduction (owner-approved reading, 16 Nov 2026: the table has no mfs phase-out row; "
                     "confirm against the law)")
    # v3.2: the state part lives in reference/state_rules/rules/<ST>.json and state_tax.py (no state lookups here)
    return TaxParams(
        filing_status=fs, state=state, brackets=brackets, std_deduction=std or 0.0, add65=add65,
        ltcg_0_upper=t0, ltcg_15_upper=t15, ltcg_rates=(r0 or 0.0, r15, r20),
        senior_ded=sen, senior_phaseout_rate=sen_rate, senior_phaseout_start=sen_start, senior_last_year=int(sen_sunset),
        loss_limit=loss or 3000.0,
        niit_rate=niit_r, niit_threshold=niit_t, ss_base=ssb, ss_adj_base=ssa, ss_max_share=ssm,
        state_brackets=[], state_exemption_per_person=0.0, state_ret_fraction=1.0, state_ss_fraction=1.0,
        state_cg_as_ordinary=True, state_muni_fraction=1.0, notes=notes)


def _bracket_tax(taxable: float, brackets: list) -> float:
    tax, lower = 0.0, 0.0
    for upper, rate in brackets:
        if taxable <= lower:
            break
        tax += (min(taxable, upper) - lower) * rate
        lower = upper
    return tax


def _state_bracket_tax(income: float, sb: list) -> float:
    tax = 0.0
    for i, (lo, rate) in enumerate(sb):
        hi = sb[i + 1][0] if i + 1 < len(sb) else math.inf
        if income > lo:
            tax += (min(income, hi) - lo) * rate
    return tax


class TaxCalculator:
    """One-year household tax from the selected TAX_DATA_STANDARD parameters."""

    def __init__(self, p: TaxParams, household: dict, year: int = 2026, state_rule: dict | None = None, local_rate: float = 0.0):
        """`year` is the year being taxed (only the senior-deduction sunset depends on it). v3.2: the state part is
        computed by `state_tax.state_tax` from the compiled rule file for the household's state (all 51)."""
        self.p, self.hh, self.year = p, household, year
        if state_rule is None:           # optengine: rules are read through the DataBundle by the caller (step 3)
            raise ValueError("TaxCalculator needs state_rule (load it with state_tax.load_rule(state, rd))")
        self.rule = state_rule
        self.local_rate = local_rate

    def net_gains(self, st: float, lt: float) -> tuple[float, float, float]:
        """Schedule D netting with carryovers. Returns (net ST taxed as ordinary, net LT preferential, loss deduction)."""
        st -= self.hh.get("cl_carry_st", 0.0)
        lt -= self.hh.get("cl_carry_lt", 0.0)
        if st >= 0 and lt >= 0:
            return st, lt, 0.0
        if st < 0 and lt >= 0:
            n = st + lt
            return (0.0, n, 0.0) if n >= 0 else (0.0, 0.0, min(-n, self.p.loss_limit))
        if st >= 0 and lt < 0:
            n = st + lt
            return (n, 0.0, 0.0) if n >= 0 else (0.0, 0.0, min(-n, self.p.loss_limit))
        return 0.0, 0.0, min(-(st + lt), self.p.loss_limit)

    def ss_taxable(self, ss: float, other_agi: float, muni: float) -> float:
        p = self.p
        if ss <= 0:
            return 0.0
        prov = other_agi + muni + 0.5 * ss
        if prov <= p.ss_base:
            return 0.0
        if prov <= p.ss_adj_base:
            return min(0.5 * ss, 0.5 * (prov - p.ss_base))
        return min(p.ss_max_share * ss,
                   p.ss_max_share * (prov - p.ss_adj_base) + min(0.5 * ss, 0.5 * (p.ss_adj_base - p.ss_base)))

    def annual_tax(self, inc: dict) -> dict:
        """inc keys: wages, interest, treasury_interest, nonqual_div, qual_div, st_gain, lt_gain, muni_interest,
        ira_dist, ss_benefits (dollars for the year)."""
        p, hh = self.p, self.hh
        g = lambda k: float(inc.get(k, 0.0))
        net_st, net_lt, loss_ded = self.net_gains(g("st_gain"), g("lt_gain"))
        other = (g("wages") - hh.get("pretax_contributions", 0.0) - hh.get("above_the_line", 0.0) + g("interest") + g("treasury_interest")
                 + g("nonqual_div") + g("qual_div") + net_st + net_lt - loss_ded + g("ira_dist"))
        ss_tx = self.ss_taxable(g("ss_benefits"), other, g("muni_interest"))
        agi = other + ss_tx
        n65 = hh.get("n_age65plus", 0)
        ded = p.std_deduction + p.add65 * n65
        if hh.get("deduction_method") == "itemized" and hh.get("itemized_amount"):
            ded = max(ded, float(hh["itemized_amount"]))
        senior = 0.0
        if n65 and self.year <= p.senior_last_year:
            senior = max(0.0, p.senior_ded * n65 - p.senior_phaseout_rate * max(0.0, agi - p.senior_phaseout_start))
        ded += senior
        taxable = max(0.0, agi - ded)
        pref = min(taxable, g("qual_div") + net_lt)
        ord_taxable = taxable - pref
        fed_ord = _bracket_tax(ord_taxable, p.brackets)
        # preferential stacking: pref income sits on top of ordinary taxable income
        lo, hi = ord_taxable, ord_taxable + pref
        b0, b15 = p.ltcg_0_upper, p.ltcg_15_upper
        in0 = max(0.0, min(hi, b0) - lo)
        in15 = max(0.0, min(hi, b15) - max(lo, b0))
        in20 = max(0.0, hi - max(lo, b15))
        fed_pref = in0 * p.ltcg_rates[0] + in15 * p.ltcg_rates[1] + in20 * p.ltcg_rates[2]
        nii = max(0.0, g("interest") + g("treasury_interest") + g("nonqual_div") + g("qual_div") + net_st + net_lt - loss_ded)
        niit = p.niit_rate * min(nii, max(0.0, agi - p.niit_threshold))
        # state + local (v3.2: one generic calculator for all 51 jurisdictions)
        st = state_tax(self.rule, p.filing_status, ages=state_ages(self.rule, hh),
                       wages=g("wages") - hh.get("pretax_contributions", 0.0), interest=g("interest"),
                       nonqual_div=g("nonqual_div"), qual_div=g("qual_div"), net_st=net_st, net_lt=net_lt, loss_ded=loss_ded,
                       muni_in=g("muni_interest_in_state"), muni_out=g("muni_interest"), ira=g("ira_dist"), pension=g("pension"),
                       ss_gross=g("ss_benefits"), ss_fed_taxable=ss_tx, fed_agi=agi, fed_deduction=ded,
                       fed_tax=fed_ord + fed_pref, n_dep=hh.get("n_dependents", 0), local_rate=self.local_rate)
        state_tax_v, local_tax, st_taxable = float(st["state_tax"]), float(st["local_tax"]), float(st["state_taxable"])
        ex = float(st["parts"]["deductions"])
        total = fed_ord + fed_pref + niit + state_tax_v + local_tax
        return {"agi": agi, "taxable_income": taxable, "ordinary_taxable": ord_taxable, "preferential_income": pref,
                "federal_ordinary_tax": fed_ord, "federal_preferential_tax": fed_pref, "niit": niit,
                "deduction": ded, "senior_deduction": senior, "state_exemption": ex, "state_taxable": st_taxable, "state_tax": state_tax_v, "local_tax": local_tax, "total_tax": total,
                "net_st": net_st, "net_lt": net_lt, "loss_deduction": loss_ded, "ss_taxable": ss_tx}


def base_income(household: dict, lots: pd.DataFrame, char_yields: dict) -> dict:
    """Current-year income before any transition: wages + expected distributions of taxable holdings."""
    inc = {"wages": household["wages_total"], "interest": 0.0, "treasury_interest": 0.0, "nonqual_div": 0.0, "qual_div": 0.0,
           "st_gain": 0.0, "lt_gain": 0.0, "muni_interest": 0.0, "ira_dist": 0.0, "ss_benefits": 0.0}
    for _, l in lots[lots.account_bucket == "taxable"].iterrows():
        y = char_yields[l.instrument]
        inc["qual_div"] += l.value * y["qualified"]
        inc["nonqual_div"] += l.value * y["nonqual_div"]
        inc["interest"] += l.value * y["interest"]
        inc["treasury_interest"] += l.value * y.get("treasury_interest", 0.0)
        inc["muni_interest"] += l.value * y["tax_exempt"]
        inc["lt_gain"] += l.value * y["lt_dist"]
        inc["st_gain"] += l.value * y["st_dist"]
    return inc


_LOCAL_FS = {"single": "single", "mfs": "single", "hoh": "hoh", "mfj": "mfj", "qss": "mfj"}


def apply_local_tax(params: TaxParams, td: TaxData, state: str, local: str | None, fs: str | None = None,
                    income: float | None = None) -> TaxParams:
    """Local income tax from the local rows of current_values.csv when the persona names a jurisdiction (table key
    "ST:Place", or a bare "Place"); a flat resident rate applied to state taxable income. Not found -> 0, logged.
    Owner-approved (16 Nov 2026, audit Q8): where the place has a resident rate PER BRACKET for the filing status (New York City:
    resident_rate rows paired in order with bracket_lower rows), the row of the bracket holding `income` is used and its row id is
    named in the note; `income` is a proxy (earnings less pre-tax deferrals, or the spending need)."""
    if not local:
        return params
    lf = td.local                    #: the local rows of current_values.csv
    key = local if local.upper().startswith(f"{state.upper()}:") else f"{state}:{local}"
    x = lf[lf.jurisdiction.str.lower() == key.lower()]
    # resident rows only: the nonresident rates of the same place must never be charged to a resident
    x = x[x.param.str.contains(r"income_tax_rate|resident.*rate|flat_rate", regex=True) & ~x.param.str.contains("nonresident")
          & (x.value_std != "")]
    if x.empty:
        params.local_note = f"local jurisdiction {local}: no resident income-tax rate in local_facts.csv; 0 used"
        return params
    row = x.sort_values("tax_year", kind="stable").iloc[-1]       # rate and note come from the same row
    fsn = _LOCAL_FS.get(fs or "")
    if fsn and income is not None:
        rr = lf[(lf.jurisdiction.str.lower() == key.lower()) & (lf.param == "resident_rate") & (lf.filing_status == fsn)
                & (lf.value_std != "")].sort_values("row_id")
        lo = lf[(lf.jurisdiction.str.lower() == key.lower()) & (lf.param == "bracket_lower") & (lf.filing_status == fsn)
                & (lf.value_std != "")].assign(v=lambda d: pd.to_numeric(d.value_std)).sort_values("v")
        if len(rr) > 1 and len(rr) == len(lo) and rr.tax_year.nunique() == 1:
            k = int((lo.v.to_numpy() <= float(income)).sum()) - 1
            row = rr.iloc[max(k, 0)]
            params.local_rate = float(row.value_std)
            params.local_note = (f"local {local}: bracket rate {params.local_rate:.5f} (row {row.row_id}, {row.tax_year}) for {fsn} "
                                 f"income proxy {float(income):,.0f} (owner-approved bracket reading, 16 Nov 2026)")
            return params
    params.local_rate = float(row.value_std)
    params.local_note = f"local {local}: rate {params.local_rate:.4f} ({row.param}, {row.tax_year})"
    return params


def federal_bracket_rate(calc: TaxCalculator, base: dict) -> float:
    """Federal ordinary bracket rate at the household's base-year ordinary taxable income (used by step 12 term P1)."""
    o = calc.annual_tax(base)["ordinary_taxable"]
    lower = 0.0
    for upper, rate in calc.p.brackets:
        if o <= upper:
            return rate
        lower = upper
    return calc.p.brackets[-1][1]


def bracket_top(params: TaxParams, rate: float) -> float:
    """Upper end (taxable income) of the federal bracket with this rate."""
    for upper, r in params.brackets:
        if abs(r - rate) < 1e-9:
            return upper
    raise KeyError(rate)


def marginal_rates(calc: TaxCalculator, base: dict, bump: float = 1000.0) -> dict:
    """Bump method: extra tax per extra dollar of each income type, federal + state + NIIT."""
    t0 = calc.annual_tax(base)["total_tax"]
    out = {}
    for key, inc_key in (("ordinary", "interest"), ("treasury", "treasury_interest"), ("qualified", "qual_div"), ("lt_gain", "lt_gain"),
                         ("st_gain", "st_gain"), ("muni", "muni_interest")):
        b = dict(base)
        b[inc_key] = b.get(inc_key, 0.0) + bump
        out[key] = (calc.annual_tax(b)["total_tax"] - t0) / bump
    return out


def retirement_tax_rate(calc_ret: TaxCalculator, household: dict, bump: float = 1000.0) -> dict:
    """tau_ret: marginal tax on one more dollar of 401(k)/IRA withdrawal in a typical retirement year."""
    ss = household["ss_primary"] + household["ss_spouse"]
    need = household["income_need"]
    base = {"wages": 0.0, "ss_benefits": ss, "ira_dist": max(need - ss, 0.0)}
    t0 = calc_ret.annual_tax(base)
    b = dict(base)
    b["ira_dist"] += bump
    t1 = calc_ret.annual_tax(b)
    return {"tau_ret": (t1["total_tax"] - t0["total_tax"]) / bump, "retirement_year_tax": t0,
            "assumed_income": base}


def price_trades(calc: TaxCalculator, base: dict, lots: pd.DataFrame, sells: dict, wash_sale: bool = False) -> dict:
    """Exact tax of a trade list: tax(base + realised gains) - tax(base).

    sells: {lot_id: dollars sold}. Only taxable-account lots realise gains.
    wash_sale (v4 fix M10): a loss on a lot whose security was bought within 30 days is disallowed (IRC 1091 look-back,
    the same rule M3 applies); the loss moves into the new lot's basis, which is not tracked.
    """
    st = lt = 0.0
    ann_ord = ann_pen = 0.0
    detail = []
    for lid, s in sells.items():
        if s <= 1e-6:
            continue
        l = lots.set_index("lot_id").loc[lid]
        g = l.gain_fraction * s if l.taxable_on_sale else 0.0
        af = float(l.get("annuity_gain_fraction") or 0.0)     # v4 D4: non-qualified annuity surrender
        if af > 0:
            ann_ord += af * s
            ann_pen += af * s * float(l.get("annuity_early_rate") or 0.0)
        w = l.get("bought_within_30d")
        if wash_sale and g < 0 and pd.notna(w) and bool(w):     # same rule as M3 (null = not flagged)
            g = 0.0
        if l.taxable_on_sale:
            if l.term == "long":
                lt += g
            else:
                st += g
        detail.append({"lot_id": lid, "sold": s, "realised_gain": g, "term": l.term, "taxable": bool(l.taxable_on_sale)})
    t0 = calc.annual_tax(base)
    b = dict(base)
    b["st_gain"] = b.get("st_gain", 0.0) + st
    b["lt_gain"] = b.get("lt_gain", 0.0) + lt
    b["interest"] = b.get("interest", 0.0) + ann_ord      # v4 D4: annuity gain = ordinary income (also NII for NIIT)
    t1 = calc.annual_tax(b)
    keys = ["federal_ordinary_tax", "federal_preferential_tax", "niit", "state_tax", "total_tax"]
    inc = {k: t1[k] - t0[k] for k in keys}
    if ann_pen:                                            # v4 D4: IRC 72(q) 10% additional tax (federal)
        inc["federal_ordinary_tax"] += ann_pen
        inc["total_tax"] += ann_pen
    return {"realised_st": st, "realised_lt": lt, "lots": detail, "annuity_ordinary": ann_ord, "annuity_72q": ann_pen,
            "tax_increase": inc, "base_tax": t0, "after_tax": t1}


def local_rate_for(td: TaxData, state: str, local: str | None, rule: dict, school_district: str | None = None,
                   fs: str | None = None, income: float | None = None) -> tuple[float, str]:
    """v3.2 (user decision 13 Nov 2026): the named jurisdiction's rate when the persona names one; otherwise, in a state
    whose local income tax is mandatory statewide, the state's default (median) local rate; otherwise 0.
    Owner-approved (16 Nov 2026, audit Q7): where the state's local tax is a school-district surtax on state tax (Iowa) and the
    persona names its district (table key "ST:Name school district"), that district's latest surtax rate replaces the median."""
    if local:
        p = apply_local_tax(TaxParams(**{**_EMPTY_PARAMS, "state": state}), td, state, local, fs, income)
        return p.local_rate, p.local_note
    mode = rule.get("local", {}).get("mode", "none")
    if mode == "statewide_default":
        if school_district and rule["local"]["base"] == "state_tax":
            x = td.local[(td.local.jurisdiction.str.lower() == school_district.lower())
                         & (td.local.param == "school_district_surtax_rate") & (td.local.value_std != "")]
            if len(x):
                r = x.sort_values("tax_year", kind="stable").iloc[-1]
                return float(r.value_std), (f"{school_district}: school-district surtax {float(r.value_std):.4f} (row {r.row_id}, "
                                            f"{r.tax_year}; owner-approved reading, 16 Nov 2026)")
            note0 = f"school district {school_district} not in the table; "
            rate, note = local_default_rate(state, rule["local"]["base"], td.local)
            return rate, note0 + note
        return local_default_rate(state, rule["local"]["base"], td.local)
    if mode == "named_only":
        return 0.0, f"{state}: local income tax only in named cities/counties; none named, 0 used"
    return 0.0, f"{state}: no local income tax"


def state_ages(rule: dict, hh: dict) -> tuple:
    """Ages the state calculator tests. Owner-approved (16 Nov 2026, audit Q5): a rule file with "age_basis": "year_end" is
    tested at the age on 31 December of the tax year (household keys age_*_ye); every other rule keeps the valuation-date age.
    Married filing separately uses the primary only (audit Q4)."""
    from .m0_intake import _age
    p, sp = hh.get("age_primary", 65), hh.get("age_spouse")
    if rule.get("age_basis") == "year_end" and not hh.get("ages_at_valuation") and hh.get("dob_primary"):
        ye = f"{hh['tax_year']}-12-31"
        p = _age(hh["dob_primary"], ye)
        sp = _age(hh["dob_spouse"], ye) if hh.get("dob_spouse") else None
    return (p, None if is_mfs_return(hh) else sp)


def is_mfs_return(hh: dict) -> bool:
    """Married filing separately with a spouse on record: the household's tax figures are the primary's own (audit Q4)."""
    return hh.get("filing_status") == "mfs" and bool(hh.get("dob_spouse"))


_EMPTY_PARAMS = dict(filing_status="single", state="", brackets=[], std_deduction=0.0, add65=0.0, ltcg_0_upper=0.0,
                     ltcg_15_upper=0.0, ltcg_rates=(0, 0, 0), loss_limit=3000.0, niit_rate=0.0, niit_threshold=0.0, ss_base=0.0,
                     ss_adj_base=0.0, ss_max_share=0.85, state_brackets=[], state_exemption_per_person=0.0, state_ret_fraction=1.0,
                     state_ss_fraction=1.0, state_cg_as_ordinary=True, state_muni_fraction=1.0)
