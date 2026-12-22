"""One configuration for optengine (PROMPT rule 3): core limits, grids, and every strategy's switch next to its settings.

Values are ported unchanged from Step 4 v4.3 `prior Step 4 configuration file` (previous owner decision: port from v4.3). Each value
keeps its provenance in a comment; SYNTHETIC gap-fillers live in data/synthetic_data.json, not here.
`V43_KEY_MAP` maps every v4.3 key to its optengine key (or to an out-of-scope reason), so a regression run uses identical
settings: `from_v43(v43_cfg)` builds an optengine config from a v4.3 one. tests/test_config.py checks the map is complete.
"""
from __future__ import annotations

import copy
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"           # reference/ + synthetic_data.json (copied from v4.3)

DEFAULT_CONFIG = {
    "run": {
        "tax_year": 2026,
        "seed": 20261110,                         # M2 scenario seed (v4.3 "seed")
    },
    # ---------------------------------------------------------------- step 1: client intake
    "intake": {
        "critical_checks": ["CI total value + excluded value = persona investable wealth", "Lot table sums to CI total",
                            "Persona and CI refer to the same persona", "Valuation dates agree", "Filing status recognised"],
        "horizon_rule": "plan_le_90",             # horizon = max(plan-until age, last survivor LE, 90)
        "checkpoints": [60, 70, 80, 90],
        "emergency_reserve_months": {"retired": 6, "working": 3},
        "retirement_access_age": 59.5,
        "liquidity_need_years": 3,                # a need within 3 years -> reserve funds (step 4) + reserve floor (core LP)
        "enforce_locked": True,                   # v4 fix: held-away / restricted lots cannot be sold (v4.3 default False;
                                                  #   on in every v4.3 "all strategies" run and the spec's check_book)
        "exit_basis_rule": True,                  # exit charge labelled by source; not-surrenderable / unknown lots unsellable
        "annuity_surrender": True,                # D4: a non-qualified annuity may be surrendered (gain ordinary + 72(q))
        "early_withdrawal_rate": 0.10,            # 72(q) additional tax on an annuity gain before 59.5 (federal_facts
                                                  #   early_distribution; v4.3 v4.early_withdrawal_rate, read by M0)
        "annuity_exit_defaults": True,            # D108-D110 (team annuity exit-cost note): missing terms priced at the
                                                  #   "against" case, labelled assumed; MVA / bonus flagged, $0
        "annuity": {"crediting_rate_base": 0.0, "payout_fixed_dollars": True, "contract_semantics": "withdrawal_benefit",
                    "income_start_age": 67},
        "cash_for_taxes": False,                  #  (OPT-01): the owner's decision of 14 Nov 2026, as the transition engine (Config.use_outside_cash_for_tax = False): the tax comes out of the investable portfolio. True = R11 (persona cash_available_for_taxes pays first)
        "need_adjustments": True,                 # R9 / R10: health costs and client inflation (A6 cash flows)
        "need_includes_health": True,             # S9 (owner 15 Nov 2026, option 1): income_need already includes health costs
        "other_income": True,                     # M6 fix: persona other income from start to end age (A6 cash flows)
        "other_income_taxable_fraction_when_null": 1.0,
        "liquidity_events": True,                 # liquidity needs spent in their year (A6 cash flows)
        "td_after_tax_basis": True,               # Form 8606 after-tax basis in tax-deferred accounts
        "contributions": {                        # Q&A 23: yearly savings until retirement (profile; A6 cash flows)
            "on": True,
            "rate_401k_when_unknown": 0.075,      # SYNTHETIC midpoint of generator U(3%, 12%)
            "employer_match_when_unknown": 0.025, # SYNTHETIC midpoint of generator U(0%, 5%)
            "ira_limit": 7500.0, "ira_catchup_50": 1100.0, "elective_deferral_limit": 24500.0,   # federal_facts 2026
            "roth_phaseout": {"mfj": (242000.0, 252000.0), "single": (153000.0, 168000.0), "hoh": (153000.0, 168000.0),
                              "mfs": (0.0, 10000.0)},
            "trad_ira_deduction_phaseout_covered": {"mfj": (129000.0, 149000.0), "single": (81000.0, 91000.0),
                                                    "hoh": (81000.0, 91000.0), "mfs": (0.0, 10000.0)},
            "trad_ira_deduction_phaseout_spouse_covered": (242000.0, 252000.0),
            "magi_is_agi": True,                  # phase-outs on the tax model's AGI (was wages only)
        },
        "deposits": {                             # D9 (owner 15 Nov 2026): each deposit / CD is its own instrument DEP_<holding_id>
            "own_instrument": True,               # False = v4.3 mapping to CASH_SWEEP (regression of steps 1-5 before D9)
            "fdic_series": "{n} month CD <100M | National Rate",
            "fdic_terms_months": [1, 3, 6, 12, 24, 36, 48, 60],
        },
    },
    # ---------------------------------------------------------------- step 2: market data
    "market_data": {
        "asset_window_start": "2016-11-01",
        "asset_window_end": "2026-10-31",
        "jump_repair_threshold": 0.40,
        "include_groups": ["funds", "single_stocks", "crypto", "single_reits", "currency_etfs"],
        "proxy_domains": {"VFIFX": "02", "CASH_SWEEP": "05"},
        "cpi_series": "CUUR0000SA0",
    },
    # ---------------------------------------------------------------- step 3: tax and cost models
    "tax": {
        "year_preference": "2026_any_source",
        "source_tiebreak": "loop",
        "community_property_states": ["AZ", "CA", "ID", "LA", "NV", "NM", "TX", "WA", "WI"],
        "wash_sale_exact": True,
        "model": "old",                           # D-032 (19 Nov 2026): "old" = M4 for everything (v4.3); "transition" = the SWITCH-YEAR tax from the transition engine's taxmodel (interfaces/transition_tax.py)
        "loop": {"tol_abs": 50.0, "tol_rel": 0.01, "max_iter": 4, "bump_size": 1000.0},   # exact-tax re-pricing loop
    },
    "costs": {
        "case": "base",                           # COSTS_V2 band: favours | base | against
        "advisory_fee_new": None,                 # None = COSTS_V2 rule A01 (1.00%) on moved assets
        "account_closure_fee": True,              # C03 / C04 $125 per account sold out
    },
    # ---------------------------------------------------------------- step 4: universe screening
    "screening": {
        "min_history_months": 36, "er_cap": 0.0050, "min_adv_usd": 5_000_000, "cluster_corr": 0.95, "keep_per_sleeve": 2,
        "history_guard": {"on": True, "pre_selection": True, "raw_start_overrides": {"SGOV": "2020-06"}},  # R15: no new buy may start after the CI back-test window
        "risk_rule_d1": True,                     # D1: no per-fund volatility cap (the CI-relative rule judges books)
        "target_date_rule": True,                 # G3 (16 Nov): name + 20xx vintage -> sleeve target_date (False = v4.3)
        "exposure_screen": True,                  # G2 / OQ6 (16 Nov): sleeve-table check + no-exposure funds not bought
        "risk_table": {
            "conservative":            {"vol_cap": 0.12, "single_stocks": False, "crypto": False, "silver_commodities": False},
            "moderately_conservative": {"vol_cap": 0.18, "single_stocks": False, "crypto": False, "silver_commodities": False},
            "moderate":                {"vol_cap": 0.30, "single_stocks": True,  "crypto": False, "silver_commodities": True},
            "moderately_aggressive":   {"vol_cap": 0.50, "single_stocks": True,  "crypto": True,  "silver_commodities": True},
            "aggressive":              {"vol_cap": None, "single_stocks": True,  "crypto": True,  "silver_commodities": True},
        },
        "risk_direction_bridge": {"less": "conservative", "same": "moderate", "more": "moderately_aggressive"},
        "risk_order": ["conservative", "moderately_conservative", "moderate", "moderately_aggressive", "aggressive"],
        "vol_cap_exempt_sleeves": ["cash", "treasury_short", "treasury_intermediate", "treasury_long", "tips", "us_short_bond",
                                   "us_aggregate", "us_corporate_ig", "us_high_yield", "muni_bonds", "intl_bonds"],
        "silver_commodity_sleeves": ["silver", "commodities"],
        "experience_gates": {"beginner": ["single_stocks", "single_reits", "crypto", "silver_commodities", "currency_etfs"],
                             "intermediate": ["crypto"], "advanced": []},
        "horizon_stricter_years": 5,
        "reserve_sleeves": ["cash"],                   # 4 Dec 2026 (project owner): only cash is an emergency reserve (it was cash, short Treasuries and short bonds)
        "reserve_excludes_etfs": True,                 # ... and cash means bank deposits, CDs and money-market funds: an ETF, even a T-bill ETF, is not (its price moves, it settles in a day or two)
        "min_reserve_funds": 2,
        "objective_rules": {"low_cost": {"er_mult": 2.0}, "tax_efficiency": {"drag_mult": 2.0},
                            "capital_preservation": {"vol_coef": 0.10}, "income": {"aftertax_yield_coef": 0.25},
                            "growth": {"hist_return_coef": 0.10}, "liquidity": {"etf_only": True, "min_adv_usd": 50_000_000},
                            "legacy": {}},
        "exclusion_domains": {"equities and indices": "01", "etfs and mutual funds": "02", "nominal bonds and treasuries": "03",
                              "tips": "04", "cash and t-bills": "05", "gold and commodities": "06", "bitcoin and ethereum": "07",
                              "listed real estate": "08", "listed real estate (reit or fund)": "08"},
        "funds_only_buys": True,                  # single stocks held or sold, never bought
        "plan_menu_401k_restricted": False,
        "step12": {
            "pool_size_K": 6, "c1_drag_weight": {"taxable": 1.0, "tax_deferred": 0.0, "tax_free": 0.0}, "c1_er_weight": 1.0,
            "c2_weight": 1.0, "c3_weight": 1.0, "c3_wait_if_ends_within_years": 1.0, "c4_tie_break_bp": 5.0,
            "p1_tax_exempt_min_fed_rate": 0.24, "p2_horizon_clamp_years": [3.0, 15.0],
            "p2_vol_weight_by_age": [[0, 50, 0.00], [50, 65, 0.05], [65, 200, 0.10]],
            "p3_tiers_usd": [250_000, 1_000_000], "p3_n_per_sleeve": [1, 2, 3], "p3_stocks_bonds_only_top_tier": True,
            "p4_yield_weight": 0.25, "p4_payout_weight": 0.25, "buckets": ["taxable", "tax_deferred", "tax_free"],
        },
    },
    # ---------------------------------------------------------------- step 5: market model
    "market_model": {"lw_target": "constant_correlation", "bl_tau": 0.05, "block_mean_months": 12,
                     "n_scen_grid": 2000, "n_scen_eval": 10000,
                     # owner G2b: equity share of a target-date fund with no equity weight in the data = a vintage glide (SYNTHETIC)
                     "sleeve_equity_glide": {"far": 0.90, "at_vintage": 0.50, "years": 25.0},
                     #  (30 Nov 2026): the SAME long-run averages the decider (retirement_engine_V18, path generator) uses, so the
                     # optimiser does not buy what the decider then marks down. Black-Litterman's market prior gives every sleeve a premium
                     # from its covariance with the market (bitcoin about 7.6% a year above cash, the HIGHEST of the universe, gold about 3%);
                     # neither has cash flows, so neither has a premium the market prices. "cash": expected return = the 3-month bill;
                     # "real_compound": compound real return `value` + 5-year breakeven inflation + half the variance (arithmetic mean).
                     "expected_return_anchors": {"bitcoin": {"rule": "cash"},
                                                 "gold": {"rule": "real_compound", "value": 0.01},
                                                 "silver": {"rule": "real_compound", "value": 0.01},
                                                 "commodities": {"rule": "real_compound", "value": 0.01},
                                                 # an instrument with no sleeve (a held spot coin, kind 'excluded') is matched by its CI domain
                                                 "_by_domain": {"07": "bitcoin", "06": "gold"}}},
    # ---------------------------------------------------------------- core LP (shared by every strategy)
    "core": {
        # owner G1 (16 Nov 2026): what each CI-schema account type can hold. holds_funds False -> placement passes its
        # proceeds to a fund-capable account of the same owner and pot (OQ1); plan_menu True -> eligibility is a plan menu
        # (reported; placement still splits pro rata: shortcut in core/placement.py). A type not listed here is treated
        # as fund-capable and flagged on the PI.
        "account_types": {
            **{t: {"holds_funds": True, "plan_menu": False} for t in (
                "taxable_brokerage", "traditional_ira", "roth_ira", "rollover_ira", "sep_ira", "simple_ira", "hsa",
                "utma_ugma", "inherited_ira", "inherited_roth_ira")},
            **{t: {"holds_funds": True, "plan_menu": True} for t in (
                "plan_401k_traditional", "plan_401k_roth", "plan_403b", "plan_457b_governmental", "plan_457b_nongovernmental",
                "education_529", "able")},
            **{t: {"holds_funds": False, "plan_menu": False} for t in (
                "bank_deposit", "annuity_qualified", "annuity_nonqualified", "equity_compensation")},
        },
        "cvar_alpha": 0.95,
        "max_single_fund_buy": 0.40, "max_single_stock": 0.05, "max_stocks_total": 0.20, "max_crypto": 0.05,
        "dedupe_l1_share": 0.01,                  # kind-aware: staged plans are never compared with their parent
        "settle_book": True,                      # book = CI + cash for taxes - tax - cost
        "direction": True,                        # volatility-direction cone vs the CI (optimise mode)
        "less_dispersion_factor": 0.90,           # k for "less" (calibrated 15 Nov 2026 on 9 personas; owner to confirm)
        "less_keeps_lower_risk": True,            # "less" clients also keep options with lower CVaR and no gain
        "reserve_soft_floor": True,               # $10 / $ penalty on a liquidity-reserve shortfall
        "lp_highs_first": True, "lazy_cone": True, "warm_start_repricing": False,
        "solvers": ["HIGHS", "CLARABEL", "SCS"],  # fallback order (PROMPT rule 12)
        "risk_rule": {"no_worse_than_held": True, "held_tol": 0.005, "n_boot": 1000, "interval": 0.95, "min_weeks": 104,   # D1 rule (v4.3 risk_rule.test defaults)
                      "min_cap_weeks": 52,        #  (OPT-04): with fewer than min_weeks common weeks the direction test is not measured, but from this many weeks the loss limit is still checked
                      "seed": 20261113},          # v4.3 passed m6.seed (the simulation seed) to the rule's bootstrap
    },
    # ---------------------------------------------------------------- step 6: strategies (switch next to settings)
    "strategies": {
        "a1_cvar_options": {"on": True, "gamma_grid": [0.5, 1.0, 2.0, 4.0, 8.0], "m_grid": [0.0, 0.25, 0.5, 1.0],
                            "max_options": 5},
        "a7_risk_matched": {"on": True, "max_options": 3, "risk_cap_at_ci": True}, # A7: cap at CI CVaR; D1 checks weekly risk
        "a8_fee_swap": {"on": True, "lam": 25.0},
        "a9_location": {"on": True, "lam": 25.0},
        "a10_inplan": {"on": False, "max_plans": 10, "max_menu_funds": 12},
        "benchmark_60_40": {"on": True, "lam": 0.1},
        "benchmark_equal_weight": {"on": True, "lam": 0.1},
        "benchmark_target_date": {"on": True, "lam": 0.1},     # v4.3 default off ("rarely buildable"); D7: run_all runs every one
        "a3_hrp": {"on": True, "lambdas": [5.0, 25.0, 100.0]}, # v4.3 default off; D7 includes it
        "a3_erc": {"on": True, "lambdas": [5.0, 25.0, 100.0]},
        "a5_glide_path": {"on": True, "lam": 25.0,              # glide settings moved here from v4.3 cfg["m5"]["glide"]
                          "glide": [{"name": "S25 to 30%", "S": 25, "e_R": 0.30}, {"name": "S25 to 40%", "S": 25, "e_R": 0.40},
                                    {"name": "S15 to 30%", "S": 15, "e_R": 0.30}, {"name": "S15 to 40%", "S": 15, "e_R": 0.40}]},
        "a4_tips_floor": {"on": True, "floor_shares": [1.0, 0.8], "gamma": 2.0, "m": 1.0},
        "staged_transition": {"on": True, "min_tax_usd": 1000.0, "min_saving_usd": 100.0, "bracket_tol": 0.005,
                              "year2": "flat"},
        "staged_half_split": {"on": True,                      # owner 15 Nov 2026: 11th strategy (v4.3 'Staged 2-year')
                              "second_year_tickets": True},     # v4.3 staged_tickets
        "a6_goals_dp": {"on": True, "n_portfolios": 15, "n_wealth": 300, "n_scen": 2000, "wealth_max_mult": 3.0,
                        "tax": "average"},
    },
    "finishers": {
        "default": "relax_round",                 # D7; "milp" or None per run; never both on one book
        "relax_round": {"top_n": 3, "min_trade_usd": 250.0, "drop_ci_copies": True},
        "milp": {"scenarios": 500, "time_limit_s": 30, "rel_gap": 0.005, "min_trade_usd": 250.0, "max_funds": None,
                 "relax_first": True},            # v4.3 relax_and_round inside the MILP finish; False = timed MILP only
    },
}

OUT_OF_SCOPE = "out of scope: M5-M8 / advisor PI (PROMPT section 2)"

# v4.3 key -> optengine key (dotted), or OUT_OF_SCOPE / a reason string starting with "out of scope" or "constant".
V43_KEY_MAP = {
    "tax_year": "run.tax_year", "seed": "run.seed",
    "asset_window_start": "market_data.asset_window_start", "asset_window_end": "market_data.asset_window_end",
    "jump_repair_threshold": "market_data.jump_repair_threshold", "include_groups": "market_data.include_groups",
    "proxy_domains": "market_data.proxy_domains", "cpi_series": "market_data.cpi_series",
    "tax_year_preference": "tax.year_preference", "tax_source_tiebreak": "tax.source_tiebreak",
    "community_property_states": "tax.community_property_states", "v4.wash_sale_exact": "tax.wash_sale_exact",
    "engine_tol_abs": "tax.loop.tol_abs", "engine_tol_rel": "tax.loop.tol_rel", "engine_max_iter": "tax.loop.max_iter",
    "bump_size": "tax.loop.bump_size",
    "cost_case": "costs.case", "advisory_fee_new": "costs.advisory_fee_new",
    "v4.account_closure_fee": "costs.account_closure_fee",
    "min_history_months": "screening.min_history_months", "er_cap": "screening.er_cap", "min_adv_usd": "screening.min_adv_usd",
    "cluster_corr": "screening.cluster_corr", "keep_per_sleeve": "screening.keep_per_sleeve",
    "risk_table": "screening.risk_table", "risk_direction_bridge": "screening.risk_direction_bridge",
    "risk_order": "screening.risk_order", "vol_cap_exempt_sleeves": "screening.vol_cap_exempt_sleeves",
    "silver_commodity_sleeves": "screening.silver_commodity_sleeves", "experience_gates": "screening.experience_gates",
    "horizon_stricter_years": "screening.horizon_stricter_years", "reserve_sleeves": "screening.reserve_sleeves", "reserve_excludes_etfs": "screening.reserve_excludes_etfs",
    "min_reserve_funds": "screening.min_reserve_funds", "objective_rules": "screening.objective_rules",
    "exclusion_domains": "screening.exclusion_domains", "funds_only_buys": "screening.funds_only_buys",
    "plan_menu_401k_restricted": "screening.plan_menu_401k_restricted", "v4.risk_rule_d1": "screening.risk_rule_d1",
    **{f"step12.{k}": f"screening.step12.{k}" for k in (
        "pool_size_K", "c1_drag_weight", "c1_er_weight", "c2_weight", "c3_weight", "c3_wait_if_ends_within_years",
        "c4_tie_break_bp", "p1_tax_exempt_min_fed_rate", "p2_horizon_clamp_years", "p2_vol_weight_by_age", "p3_tiers_usd",
        "p3_n_per_sleeve", "p3_stocks_bonds_only_top_tier", "p4_yield_weight", "p4_payout_weight", "buckets")},
    "expected_return_anchors": "market_model.expected_return_anchors", "lw_target": "market_model.lw_target", "bl_tau": "market_model.bl_tau", "block_mean_months": "market_model.block_mean_months",
    "n_scen_grid": "market_model.n_scen_grid", "n_scen_eval": "market_model.n_scen_eval",
    "cvar_alpha": "core.cvar_alpha", "max_single_fund_buy": "core.max_single_fund_buy",
    "max_single_stock": "core.max_single_stock", "max_crypto": "core.max_crypto", "max_stocks_total": "core.max_stocks_total",
    "dedupe_l1_share": "core.dedupe_l1_share", "v4.settle_book": "core.settle_book", "v4.m3_direction": "core.direction",
    "v4.m3_less_dispersion_factor": "core.less_dispersion_factor", "v4.less_keeps_lower_risk": "core.less_keeps_lower_risk",
    "v4.reserve_soft_floor": "core.reserve_soft_floor", "v4.lp_highs_first": "core.lp_highs_first",
    "v4.lazy_cone": "core.lazy_cone", "v4.warm_start_repricing": "core.warm_start_repricing",
    "m6.seed": "core.risk_rule.seed",
    "v4.dedupe_after_finish": "constant: always on in optengine (check_book + kind-aware dedupe run on every final book)",
    "v4.tracking": "constant: tracking mode is part of the core solver (on)",
    "m0_critical_checks": "intake.critical_checks", "horizon_rule": "intake.horizon_rule", "checkpoints_default": "intake.checkpoints",
    "emergency_reserve_months": "intake.emergency_reserve_months", "retirement_access_age": "intake.retirement_access_age",
    "liquidity_need_years": "intake.liquidity_need_years", "v4.enforce_locked": "intake.enforce_locked",
    "v4.exit_basis_rule": "intake.exit_basis_rule", "v4.annuity_surrender": "intake.annuity_surrender",
    "v4.annuity_exit_defaults": "intake.annuity_exit_defaults",
    "v4.early_withdrawal_rate": "intake.early_withdrawal_rate",
    "annuity.crediting_rate_base": "intake.annuity.crediting_rate_base", "annuity.payout_fixed_dollars": "intake.annuity.payout_fixed_dollars",
    "annuity.contract_semantics": "intake.annuity.contract_semantics", "annuity.income_start_age": "intake.annuity.income_start_age",
    "annuity.crediting_rate_tornado": OUT_OF_SCOPE,
    "v4.cash_for_taxes": "intake.cash_for_taxes", "v4.need_adjustments": "intake.need_adjustments",
    "v4.need_includes_health": "intake.need_includes_health", "v4.other_income": "intake.other_income",
    "v4.other_income_taxable_fraction_when_null": "intake.other_income_taxable_fraction_when_null",
    "v4.liquidity_events": "intake.liquidity_events", "v4.td_after_tax_basis": "intake.td_after_tax_basis",
    "v4.contributions": "intake.contributions.on",
    "v4.contribution_401k_rate_when_unknown": "intake.contributions.rate_401k_when_unknown",
    "v4.employer_match_rate_when_unknown": "intake.contributions.employer_match_when_unknown",
    "v4.ira_contribution_limit": "intake.contributions.ira_limit", "v4.ira_catchup_50": "intake.contributions.ira_catchup_50",
    "v4.elective_deferral_limit": "intake.contributions.elective_deferral_limit",
    "v4.roth_phaseout": "intake.contributions.roth_phaseout",
    "v4.trad_ira_deduction_phaseout_covered": "intake.contributions.trad_ira_deduction_phaseout_covered",
    "v4.trad_ira_deduction_phaseout_spouse_covered": "intake.contributions.trad_ira_deduction_phaseout_spouse_covered",
    "v4.magi_agi": "intake.contributions.magi_is_agi",
    "v4.deposit_rate": "replaced by D9: intake.deposits.own_instrument (v4.3's CASH_SWEEP fee adjustment is not ported)",
    "v4.cd_maturity": "replaced by D9: intake.deposits.own_instrument (rate until maturity, then the FDIC term rate)",
    "gamma_grid": "strategies.a1_cvar_options.gamma_grid", "m_grid": "strategies.a1_cvar_options.m_grid",
    "max_options": "strategies.a1_cvar_options.max_options",
    "v4.benchmarks": "strategies.benchmark_60_40.on | strategies.benchmark_equal_weight.on",
    "v4.benchmark_target_date": "strategies.benchmark_target_date.on",
    "v4.a3_hrp_erc": "strategies.a3_hrp.on | strategies.a3_erc.on",
    "v4.tracking_lambdas": "strategies.a3_hrp.lambdas | strategies.a3_erc.lambdas",
    "v4.a5_glide": "strategies.a5_glide_path.on", "m5.glide": "strategies.a5_glide_path.glide",
    "v4.a4_floor": "strategies.a4_tips_floor.on", "v4.a4_floor_shares": "strategies.a4_tips_floor.floor_shares",
    "v4.a4_gamma": "strategies.a4_tips_floor.gamma",
    "v4.staged": "strategies.staged_transition.on", "v4x.staged.min_tax_usd": "strategies.staged_transition.min_tax_usd",
    "v4x.staged.min_saving_usd": "strategies.staged_transition.min_saving_usd",
    "v4x.staged.bracket_tol": "strategies.staged_transition.bracket_tol", "v4x.staged.year2": "strategies.staged_transition.year2",
    "v4.staged_two_year": "strategies.staged_half_split.on", "v4.staged_tickets": "strategies.staged_half_split.second_year_tickets",
    "v4.a6_goals_dp": "strategies.a6_goals_dp.on",
    **{f"v4x.goals_dp.{k}": f"strategies.a6_goals_dp.{k}" for k in ("n_portfolios", "n_wealth", "n_scen", "wealth_max_mult", "tax")},
    "v4.relax_round": "finishers.default == 'relax_round'",
    **{f"v4x.relax_round.{k}": f"finishers.relax_round.{k}" for k in ("top_n", "min_trade_usd", "drop_ci_copies")},
    "v4.m3_milp": "finishers.default == 'milp'", "v4.milp_scenarios": "finishers.milp.scenarios",
    "v4.milp_time_limit_s": "finishers.milp.time_limit_s", "v4.milp_rel_gap": "finishers.milp.rel_gap",
    "v4.milp_min_trade_usd": "finishers.milp.min_trade_usd", "v4.milp_max_funds": "finishers.milp.max_funds",
    "v4.relax_and_round": "finishers.milp.relax_first",
    # out of scope (simulation, decision, report, advisor PI)
    **{k: OUT_OF_SCOPE for k in (
        "m5.withdrawal_rules", "m5.withdrawal_orders", "m5.bracket_fill_top_rate", "m5.guardrails", "m5.roth_conversion_options",
        "m6.need_basis", "m6.n_paths", "m6.block_mean_months", "m6.backtest_windows_years", "m6.history_source",
        "m6.n_paths_policy_search", "m6.rebalance_taxable_realises_gains", "m7.primary_metric", "m7.switch_se_multiple",
        "m7.resample_min_win_share", "m7.n_resamples", "m7.resample_what", "m7.resample_mode", "m7.infeasible_ci_rule",
        "m7.breakeven_test", "m7.holdout", "m7.holdout_seed_offset", "m7.infeasible_need_p", "m7.advisory_fee_band",
        "m7.crra_gamma", "m7.beta", "m7.label_full_if_all_ci_sold", "m7.tornado", "v4.client_report", "v4.pi_exit_costs",
        "v4.plan_first_55", "v4.income_in_brackets", "v4.early_withdrawal_tax",
        "v4.early_withdrawal_age", "v4.correlated_mean_shifts", "v4.win_share_ties_half", "v4.ci_direction_exempt",
        "v4.no_infeasible_winner", "v4.saturation_tie_rule", "v4.saturation_band", "v4.allocator_policy_search",
        "v4.roth_in_m3", "v4.a2_crra", "v4.pi_tracking", "v4.pi_track", "v4x.pi_track.lams", "v4x.pi_track.by",
        "v4x.pi_track.dedupe_l1_share")},
}


def get(cfg: dict, dotted: str):
    d = cfg
    for k in dotted.split("."):
        d = d[k]
    return d


def put(cfg: dict, dotted: str, value) -> None:
    d = cfg
    *head, last = dotted.split(".")
    for k in head:
        d = d.setdefault(k, {})
    d[last] = value


def merged(overrides: dict | None = None) -> dict:
    """DEFAULT_CONFIG with dotted overrides, e.g. {"strategies.a3_hrp.on": False}."""
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    for k, v in (overrides or {}).items():
        parent, _, leaf = k.rpartition(".")
        if leaf not in (get(cfg, parent) if parent else cfg):   # a typo must not create a silent new key
            raise KeyError(f"unknown config key: {k}")
        put(cfg, k, v)
    return cfg


def _flat_v43(v43: dict) -> dict:
    out = {}
    for k, v in v43.items():
        if k in ("v4", "m5", "m6", "m7", "step12", "annuity") and isinstance(v, dict):
            out.update({f"{k}.{kk}": vv for kk, vv in v.items()})
        elif k == "v4x" and isinstance(v, dict):
            out.update({f"v4x.{p}.{kk}": vv for p, d in v.items() for kk, vv in d.items()})
        elif not str(k).startswith("_"):
            out[k] = v
    return out


def from_v43(v43: dict) -> tuple[dict, list]:
    """An optengine config with the same settings as a v4.3 config; returns (cfg, notes on keys not carried)."""
    cfg, notes = copy.deepcopy(DEFAULT_CONFIG), []
    for k, v in _flat_v43(v43).items():
        tgt = V43_KEY_MAP.get(k)
        if tgt is None:
            notes.append(f"{k}: not in V43_KEY_MAP")
        elif tgt.startswith(("out of scope", "constant", "replaced by")):
            continue
        elif tgt == "finishers.default == 'relax_round'":
            if v:
                put(cfg, "finishers.default", "relax_round")
        elif tgt == "finishers.default == 'milp'":
            if v:
                put(cfg, "finishers.default", "milp")
        elif " | " in tgt:
            for t in tgt.split(" | "):
                put(cfg, t, v)
        elif k == "m5.glide":
            put(cfg, tgt, [g for g in v if g.get("S") is not None])   # the "no glide" row is an M5 policy, not a target
        else:
            put(cfg, tgt, v)
    # D9: v4.3 with deposit_rate off maps deposits to CASH_SWEEP = optengine with own_instrument off (identical, the phase-2
    # gate). v4.3's deposit_rate method itself is not ported: with it on, optengine applies D9 and the gap is measured.
    if not _flat_v43(v43).get("v4.deposit_rate"):
        put(cfg, "intake.deposits.own_instrument", False)
    else:
        notes.append("v4.3 deposit_rate on: optengine applies D9 instead (a measured difference, not identical)")
    # G2 / G3 (16 Nov) are optengine decisions v4.3 never had: off when reproducing a v4.3 config (the parity gates)
    put(cfg, "screening.target_date_rule", False)
    put(cfg, "screening.exposure_screen", False)
    if _flat_v43(v43).get("v4.relax_round") and _flat_v43(v43).get("v4.m3_milp"):
        notes.append("v4.3 had both relax_round and m3_milp on: optengine runs one finisher per book (milp kept)")
    if not _flat_v43(v43).get("v4.relax_round") and not _flat_v43(v43).get("v4.m3_milp"):
        put(cfg, "finishers.default", None)
    return cfg, notes


# v4.3 keys whose value the ported code (optengine/lib) must see although optengine itself owns the behaviour
_VIEW_FIXED = {"v4.dedupe_after_finish": True, "v4.tracking": True,
               "v4.deposit_rate": False, "v4.cd_maturity": False}   # deposits: optengine's own D9 code (step 1 / step 5)


def to_v43_view(cfg: dict) -> dict:
    """The v4.3-shaped settings the ported modules in optengine/lib read (`cfg["er_cap"]`, `cfg["v4"]["..."]`), computed
    from optengine's one config: the inverse of V43_KEY_MAP. A pure function, built per call and passed explicitly; it holds
    no private keys (PROMPT rule 2). Out-of-scope keys are absent."""
    flat = {}
    for k, tgt in V43_KEY_MAP.items():
        if k in _VIEW_FIXED:
            flat[k] = _VIEW_FIXED[k]
        elif tgt.startswith(("out of scope", "constant", "replaced by")):
            continue
        elif tgt == "finishers.default == 'relax_round'":
            flat[k] = get(cfg, "finishers.default") == "relax_round"
        elif tgt == "finishers.default == 'milp'":
            flat[k] = get(cfg, "finishers.default") == "milp"
        elif k == "m5.glide":
            flat[k] = [{"name": "no glide", "S": None, "e_R": None}] + copy.deepcopy(get(cfg, tgt))
        else:
            flat[k] = copy.deepcopy(get(cfg, tgt.split(" | ")[0]))
    view: dict = {}
    for k, v in flat.items():
        head, _, rest = k.partition(".")
        if head == "v4x" and rest:
            p, _, kk = rest.partition(".")
            view.setdefault("v4x", {}).setdefault(p, {})[kk] = v
        elif head in ("v4", "m5", "step12", "annuity") and rest:
            view.setdefault(head, {})[rest] = v
        else:
            view[k] = v
    return view
