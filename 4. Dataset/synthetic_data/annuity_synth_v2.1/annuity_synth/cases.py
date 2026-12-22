"""Generate annuity test CIs from ANY client set: every case in config/test_cases.json applied to every client that
holds an annuity account (and a living spouse when the case needs one). Only that account's annuity facts and its
holding change; values are computed by rules, not typed.
    python -m annuity_synth test-cis --client-set DIR [--out DIR] [--max-templates N]"""
from __future__ import annotations

import copy
import datetime as dt
import importlib.util
import json
from pathlib import Path

from .config import get_path


def _years_from(d: str, n: float) -> str:
    return (dt.date.fromisoformat(d[:10]) + dt.timedelta(days=round(365.25 * n))).isoformat()


def _sched(rates):
    return [{"from_year": i + 1, "rate": float(r)} for i, r in enumerate(rates)] + ([{"from_year": len(rates) + 1, "rate": 0.0}] if rates else [])


class CaseBuilder:
    def __init__(self, synth, cases_file: Path | None = None):
        self.s = synth
        self.spec = json.loads(Path(cases_file or synth.cfg.dir / "test_cases.json").read_text(encoding="utf-8"))

    # ------------------------------------------------------------------ value rules
    def _resolve(self, v, ctx):
        if isinstance(v, dict):
            return {k: self._resolve(x, ctx) for k, x in v.items()}
        if isinstance(v, list):
            return [self._resolve(x, ctx) for x in v]
        if not (isinstance(v, str) and v.startswith("$")):
            return v
        rule, _, arg = v[1:].partition(":")
        s, vd, val = self.s, ctx["vd"], ctx["value"]
        if rule == "date":
            return _years_from(vd, float(arg.rstrip("y")))
        if rule == "value_x":
            return round(val * float(arg), 2)
        if rule == "schedule":
            if arg in s.va.classes:
                return list(s.va.classes[arg]["surrender"])
            return list(s.cfg.c["exit_schedules"][arg]["schedule"] or [])
        if rule == "fee":
            cls, layer = arg.split(".")
            return s.va.classes[cls][layer]
        if rule == "rider_fee":
            return s.cfg.c["va_rider_fees"][arg]["rate"]
        if rule == "glwb_rollup":
            return s.glwb.fam[arg]["rollup_simple"]
        if rule == "glwb_table":
            return [{"from_age": a, "rate": r} for a, r in s.glwb.fam[arg]["single_rate_by_age"]]
        if rule == "cap":
            t = s.indexed.solve_terms(vd, arg)
            return None if t is None or t["cap"] is None else round(t["cap"], 4)
        if rule == "renewal_rate":
            return round(s.fixed.renewal_rate(vd), 4)
        if rule == "investment_in_contract":
            return ctx["annuity"].get("investment_in_contract")
        if rule == "blend":
            return " ".join(f"{t}:{w:g}" for t, w in s.va.blend(arg).items())[:80]
        if rule == "payout_rate":
            age = ctx["primary_age"]
            if arg == "life_only":
                r = s.income.payout_rate(vd, age)
            elif arg.startswith("joint100"):
                r = s.income.payout_rate(vd, age, joint_age=ctx["spouse_age"], survivor_pct=1.0, cola=0.02 if "cola2" in arg else None)
            elif arg.startswith("period_certain_"):
                r = s.income.payout_rate(vd, age, option="period_certain", certain_years=int(arg.split("_")[-1]))
            else:
                raise ValueError(arg)
            return round(val * r, 2)
        if rule == "unknown":
            return f"/accounts/{ctx['acct_index']}{arg}"
        raise ValueError(f"unknown rule ${rule}")

    # ------------------------------------------------------------------ apply one case
    def apply(self, ci: dict, persona: dict, case: dict) -> dict | None:
        ci = copy.deepcopy(ci)
        idx = next((i for i, a in enumerate(ci["accounts"]) if a["account_type"].startswith("annuity")), None)
        if idx is None:
            return None
        acct = ci["accounts"][idx]
        an = acct["account_facts"]["annuity"]
        h = acct["holdings"][0]
        hh = self.s.household(persona, ci.get("valuation_date"))
        if case.get("needs_spouse") and hh.spouse_age is None:
            return None
        ctx = {"vd": ci["valuation_date"], "value": float(acct["value"]), "annuity": an, "acct_index": idx,
               "primary_age": hh.primary_age, "spouse_age": hh.spouse_age}
        ci["ci_id"] = f"{ci['ci_id']}-{case['id']}"[:40]
        ci["variant_id"] = f"annuity_test_{case['id']}"
        ci["origin"] = "boundary"
        ci["generation"]["tier"] = "hand_specified"
        ci["generation"]["generator_version"] = "annuity_synth.cases"
        for k, v in (case.get("account") or {}).items():
            acct[k] = v
        a_over = dict(case.get("annuity") or {})
        if a_over.pop("clear_fixed", False):
            an.update(self.spec["cleared_fixed_fields"])
        an.update(self._resolve(a_over, ctx))
        hold = case.get("holding")
        if hold == "$income_holding":
            hold = copy.deepcopy(self.spec["income_holding"])
        hold = dict(hold or {})
        proxy = hold.pop("proxy", None)
        et = hold.pop("exit_terms", None) or case.get("exit_terms")
        h["holding_name"] = case["title"][:80]
        h.update(hold)
        if proxy:
            reason = self._resolve(proxy["reason"], ctx)
            if proxy.get("indexed"):
                reason = self.spec["proxy_reason_prefix_indexed"] + reason
            h["performance_source"] = {"kind": "labelled_proxy", "series_ref": None, "first_date": self.s.market.first_date,
                                       "proxy_label": self._resolve(proxy["label"], ctx), "proxy_reason": reason[:400],
                                       "distribution_data_tier": None, "data_tier_label": "C"}
        if et == "none":
            h["exit_terms"] = {"kind": "none", "applies_to": None, "anchor_date": None, "end_date": None, "schedule": [],
                               "free_withdrawal_pct": None, "market_value_adjustment": None}
        elif isinstance(et, dict):
            e = self._resolve(et, ctx)
            rates = e.get("schedule") or []
            end = e.get("end") or (_years_from(e["anchor"], len(rates)) if e.get("anchor") and rates else None)
            h["exit_terms"] = {"kind": e["kind"], "applies_to": "both", "anchor_date": e.get("anchor"), "end_date": end,
                               "schedule": _sched(rates), "free_withdrawal_pct": e.get("free"), "market_value_adjustment": e.get("mva")}
        if case.get("unknown_fields"):
            ci["unknown_fields"] = sorted(set(ci.get("unknown_fields", []) + self._resolve(case["unknown_fields"], ctx)))
        return ci

    # ------------------------------------------------------------------ all templates x all cases, validated
    def build(self, all_ci, personas: dict, validate: bool = True, max_templates: int | None = None):
        root = self.s.market.root
        dm = self.s.cfg.c["data_map"]
        validator = rules = None
        if validate:
            import jsonschema
            schema = json.loads((root / dm["ci_schema"]).read_text(encoding="utf-8"))
            validator = jsonschema.validators.validator_for(schema)(schema)
            sp = importlib.util.spec_from_file_location("ci_rules", root / dm["ci_rules"])
            rules = importlib.util.module_from_spec(sp)
            sp.loader.exec_module(rules)
        templates = [c for c in all_ci if any(a["account_type"].startswith("annuity") for a in c["accounts"]) and c["persona_id"] in personas]
        if max_templates:
            templates = templates[:max_templates]
        out, results = [], []
        for t in templates:
            for case in self.spec["cases"]:
                ci = self.apply(t, personas[t["persona_id"]], case)
                if ci is None:
                    results.append({"template": t["ci_id"], "case": case["id"], "status": "not applicable"})
                    continue
                errs = []
                if validate:
                    errs = [f"{list(e.path)}: {e.message[:160]}" for e in validator.iter_errors(ci)][:3] + list(rules.check(ci, personas[t["persona_id"]]))[:3]
                results.append({"template": t["ci_id"], "case": case["id"], "status": "pass" if not errs else "fail", "errors": errs})
                out.append(ci)
        return out, results
