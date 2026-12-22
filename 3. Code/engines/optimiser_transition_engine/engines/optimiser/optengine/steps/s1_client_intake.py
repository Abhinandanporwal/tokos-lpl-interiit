"""Step 1: client intake (spec section 5). Validation (persona schema 0.9.0, CI schema 0.1.0, the team's rules.py hard
rules, persona gates and exclusion mapping), the lot table and the household profile. Ported from v4.3 M0
(optengine/lib/m0_intake.py) and pipeline.fill_deposit_rates; D9 deposits (own instruments) are applied here.

A failed schema / hard / critical check raises IntakeError listing every problem.
"""
from __future__ import annotations

import json

from ..config import get, to_v43_view
from ..contracts import ClientProfile, LotBook
from ..data_bundle import PATHS
from ..lib.io_utils import schema_from_md
from ..lib.m0_intake import IntakeError, annuity_max_schedule, run_m0   # noqa: F401  (IntakeError re-exported)


def schemas(rd) -> tuple[dict, dict]:
    p = schema_from_md(rd.path(PATHS["persona_schema_md"]), rd)
    c = json.loads(rd.text(rd.path(PATHS["ci_schema_dir"]) / "schema" / "ci.schema.json"))
    rd.note(rd.path(PATHS["ci_schema_dir"]) / "validators" / "rules.py")   # executed by validate_inputs: hashed too
    return p, c


def run(rd, persona: dict, ci: dict, syn: dict, cfg: dict, fdic: dict | None = None):
    """Returns (ClientProfile, LotBook, intake). `intake` is the ported M0 IntakeResult the later ported steps read."""
    view = to_v43_view(cfg)
    p_schema, c_schema = schemas(rd)
    ams = annuity_max_schedule(rd.path(PATHS["asset_root"]), rd) if get(cfg, "intake.annuity_exit_defaults") else None
    intake = run_m0(persona, ci, None, syn, view, p_schema, c_schema, rd.path(PATHS["ci_schema_dir"]), ann_max_schedule=ams)
    if get(cfg, "intake.deposits.own_instrument"):
        from .deposits import apply_d9   # noqa: PLC0415
        apply_d9(intake, ci, fdic, cfg)
    return profile_of(intake, persona), LotBook(lots=intake.lots, accounts=intake.accounts, annuities=intake.annuities,
                                                raw_ci=ci), intake


def profile_of(intake, persona: dict) -> ClientProfile:
    return ClientProfile(persona_id=persona["persona_id"], valuation_date=persona["valuation_date"],
                         household=intake.household, cashflows=intake.cashflows,
                         flags={**intake.flags, "intake_assumptions": list(getattr(intake, "assumption_notes", []))}, checks=intake.checks,
                         raw=persona)
