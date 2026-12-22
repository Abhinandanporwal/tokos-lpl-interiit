"""Tests for personas/schema/persona.schema.json (schema 0.12.0; synced with PERSONA_SCHEMA.md on 15 Nov 2026).

The fixture below is a TEST FIXTURE ONLY. It follows the record shape of a saved persona (P08: single filer, employee)
with every value replaced by a made-up number. It is not a showcase persona and not the PS reference scenario.
The earlier version of this file tested schema 0.1.0 with a different record shape.

Run from the personas/ folder:  python -m unittest discover -s tests -v
Needs the `jsonschema` package (run with plain `python`, not `python -I`).
"""
import copy
import json
import pathlib
import re
import unittest

from jsonschema import Draft202012Validator

PERSONAS = pathlib.Path(__file__).resolve().parent.parent
SCHEMA_PATH = PERSONAS / "schema" / "persona.schema.json"
SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA, format_checker=Draft202012Validator.FORMAT_CHECKER)


def person(dob="1976-03-15", retirement_age=62, income=95_000, employment="employee"):
    return {
        "date_of_birth": dob,
        "retirement_age": retirement_age,
        "earned_income": {"annual_gross": income, "real_growth_rate": 0.01, "self_employed": False},
        "social_security": {"claim_age": 67, "annual_benefit_at_claim_age": 30_000, "benefit_at_full_retirement_age": None},
        "new_investment_from_income": {"basis": "fixed_dollars", "amount": None},
        "contributions": {"traditional_401k": 12_000, "roth_401k": 0, "after_tax_401k": 0, "traditional_ira": 0,
                          "roth_ira": 0, "taxable_savings": 3_000, "employer_match": 4_000, "sep_or_solo_401k": 0,
                          "simple_ira": 0, "hsa": 0, "education_529": 0, "nondeductible_ira": 0,
                          "health_fsa": 0, "trump_account": 0},
        "tax_residency_status": "us_citizen",
        "employment_status": employment,
        "is_blind": False,
        "can_be_claimed_as_dependent": False,
        "has_valid_ssn": True,
        "covered_by_workplace_plan": True,
        "plan_features": {"allows_after_tax_contributions": None, "accepts_incoming_rollovers": None},
        "prior_year_fica_wages": None,
        "separation_from_service_age": None,
        "disabled_or_terminally_ill": False,
        "disabled_for_state_purposes": False,
        "aotc_years_claimed": 0,
        "service_connected_disability_rating": None,
        "military_status": "none",
        "five_percent_owner_of_employer": False,
        "business_entity_type": None,
        "qbi_eligible": None,
        "last_indirect_rollover_date": None,
        "rmd_taken_this_year": None,
        "health": {"coverage_before_medicare": "employer", "enrolled_in_medicare": False, "hsa_eligible": False,
                   "ltc_insurance_policy": False, "ltc_annual_premium": 0},
        "work_locality": None,
    }


def dependant(age=9):
    return {"age": age, "relationship": "child", "annual_support_cost": 0, "supported_until_age": 22,
            "special_needs": False, "claimed_as_tax_dependent": True, "months_lived_with_client": 12,
            "full_time_student": False, "own_gross_income": 0, "us_citizen_or_resident": True,
            "custody_nights_per_year": None, "aotc_years_claimed": 0}


def fixture_single():
    return {
        "schema_version": "0.12.0",
        "persona_id": "TEST-001",
        "label": "Test fixture, single filer",
        "origin": "realistic",
        "generation": {"tier": "realistic_pool", "log_density": None, "density_percentile": None,
                       "passes_realism_checklist": None, "coverage_cell": None},
        "seed": 1,
        "valuation_date": "2026-11-07",
        "tax_year": 2026,
        "household": {
            "filing_status": "single", "state": "TX", "retirement_state": None, "dependents": [],
            "primary": person(), "spouse": None, "full_year_state_resident": True,
            "local_jurisdiction": None, "school_district": None, "other_state_income_states": [], "other_state_residence_facts": [],
            "planned_move": None, "spouse_death_year": None, "mfs_facts": None, "unmarried_partner": False,
        },
        "retirement": {
            "withdrawal_start_age": 62, "withdrawal_rate": 0.04,
            "income_need": {"annual_amount": 70_000, "basis": "after_tax"},
            "checkpoint_ages": [],
            "spending_pattern": "constant_real", "legacy_goal_amount": 0, "other_income": [],
            "health_costs": {"annual_before_medicare": 0, "annual_after_medicare": 0},
            "legacy_importance": "none", "pension_lump_sum_offered": None,
            "survivor_spending_fraction": None, "essential_spending_share": None,
        },
        "wealth": {"investable_wealth": 600_000, "home_equity": 150_000, "mortgage_balance": 0,
                   "other_debts": 0, "other_assets": 20_000, "home_value": 150_000, "annual_property_tax": 0,
                   "mortgage_interest_rate": None, "mortgage_payoff_year": None,
                   "homestead_exemption_claimed": False, "plans_to_sell_home": False,
                   "home_purchase_date": None, "home_cost_basis": None, "home_main_home_periods": [],
                   "home_exclusion_last_used": None, "other_debts_interest_rate": None, "annual_rent_paid": None},
        "risk": {"change_vs_current": "same", "max_tolerable_loss": 0.25},
        "profile": {"investment_experience": "intermediate", "investment_objectives": [], "exclusions": [],
                    "guaranteed_income_preference": "none", "client_inflation_rate": None},
        "liquidity": {"needs": [], "emergency_reserve": 20_000, "max_lockup_years": None, "cash_available_for_taxes": 0},
        "tax_inputs": {"deduction_method": "standard", "itemized_amount": None, "itemized_components": None,
                       "capital_loss_carryover_short_term": 0, "capital_loss_carryover_long_term": 0,
                       "above_the_line_adjustments": 0, "magi_current_year_estimate": None, "magi_prior_year": None,
                       "magi_two_years_ago": None, "tax_exempt_interest": 0, "prior_year_agi": None,
                       "prior_year_total_tax": None, "expected_withholding": 0, "estimated_payments_made": 0,
                       "suspended_passive_losses": 0, "nol_carryover": 0, "charitable_carryover": 0,
                       "student_loan_interest_paid": 0, "education_expenses_paid": 0, "dependent_care_expenses": 0,
                       "adoption_expenses": 0},
        "flags": {k: False for k in ["employer_stock", "concentrated_position", "expected_inheritance",
                                     "dependent_care", "widowed_or_divorced", "health_driven_early_retirement",
                                     "phased_retirement", "planned_state_move", "short_life_expectancy",
                                     "business_sale_expected", "equity_compensation", "foreign_income_or_assets"]},
        "estate_and_giving": {"has_will": False, "has_trust": False, "prior_taxable_gifts_total": 0,
                              "planned_annual_gifts": 0, "beneficiary_relationship": "none_designated",
                              "beneficiary_age": None, "spouse_is_sole_beneficiary": False,
                              "expected_inheritance": None, "annual_charitable_giving": 0,
                              "qcd_or_daf_interest": False, "heirs_expected_marginal_rate": None},
        "life_events": [],
        "transition_preferences": {"max_wait_days": None, "allow_next_year_realization": True, "max_tax_this_year": None},
        "derived": {k: None for k in ["risk_capacity", "risk_profile_conflict", "required_withdrawal_age", "marginal_federal_bracket", "capital_gains_rate",
                                      "niit_exposed", "state_marginal_rate"]},
        "provenance": [{"field": "/retirement/withdrawal_rate", "source_type": "team_assumption",
                        "confidence": "low", "source": "team assumption", "note": "test"}],
        "unknown_fields": [],
    }


def fixture_couple():
    d = fixture_single()
    d["household"]["filing_status"] = "married_joint"
    d["household"]["spouse"] = person(dob="1978-07-01", retirement_age=65, income=60_000)
    return d


OTHER_INCOME = {"type": "pension", "owner": "primary", "annual_amount": 0.0, "start_age": 65.0, "end_age": None, "inflation_indexed": False, "taxable_fraction": None,
                "after_tax_basis": None, "source_state": None, "foreign_source_country": None, "sponsor_type": None, "material_participation": None,
                "personal_use_days": None, "qualified": None, "state_exempt": None, "withholding": 0.0}


def errors(doc):
    return [e.message for e in VALIDATOR.iter_errors(doc)]


class SchemaTests(unittest.TestCase):
    def test_schema_itself_is_valid(self):
        Draft202012Validator.check_schema(SCHEMA)

    def test_fixtures_are_valid(self):
        self.assertEqual(errors(fixture_single()), [])
        self.assertEqual(errors(fixture_couple()), [])

    def test_married_joint_needs_spouse(self):
        d = fixture_single()
        d["household"]["filing_status"] = "married_joint"
        self.assertTrue(errors(d), "married_joint with spouse null must fail")
        d["household"]["spouse"] = person(dob="1978-07-01", retirement_age=65, income=60_000)
        self.assertEqual(errors(d), [])

    def test_single_must_not_have_spouse(self):
        d = fixture_single()
        d["household"]["spouse"] = person()
        self.assertTrue(errors(d))

    def test_head_of_household_needs_dependent(self):
        d = fixture_single()
        d["household"]["filing_status"] = "head_of_household"
        self.assertTrue(errors(d), "head_of_household without a dependent must fail")
        d["household"]["dependents"] = [dependant(9)]
        self.assertEqual(errors(d), [])

    def test_surviving_spouse_needs_dependent(self):
        d = fixture_single()
        d["household"]["filing_status"] = "qualifying_surviving_spouse"
        self.assertTrue(errors(d))
        d["household"]["dependents"] = [dependant(14)]
        self.assertEqual(errors(d), [])

    def test_married_separate_needs_mfs_facts_and_spouse_is_optional(self):
        d = fixture_single()
        d["household"]["filing_status"] = "married_separate"
        self.assertTrue(errors(d), "married_separate without mfs_facts must fail")
        d["household"]["mfs_facts"] = {"lived_apart_all_year": False, "spouse_itemizes": False}
        self.assertEqual(errors(d), [])
        d["household"]["spouse"] = person()
        self.assertEqual(errors(d), [])
        e = fixture_single()                       # mfs_facts only allowed for married_separate
        e["household"]["mfs_facts"] = {"lived_apart_all_year": False, "spouse_itemizes": False}
        self.assertTrue(errors(e))

    def test_itemized_needs_amount_or_components(self):
        d = fixture_single()
        d["tax_inputs"]["deduction_method"] = "itemized"
        self.assertTrue(errors(d))
        d["tax_inputs"]["itemized_amount"] = 31_000
        self.assertEqual(errors(d), [])
        d["tax_inputs"]["itemized_amount"] = None
        comp_schema = [v for v in SCHEMA["properties"]["tax_inputs"]["properties"]["itemized_components"]["oneOf"] if v.get("type") == "object"][0]
        d["tax_inputs"]["itemized_components"] = {k: 0 for k in comp_schema["properties"]}
        self.assertEqual(errors(d), [])

    def test_unknown_field_rejected(self):
        d = fixture_single()
        d["name"] = "Jane Doe"          # PII must not slip in
        self.assertTrue(errors(d))

    def test_missing_required_field_rejected(self):
        d = fixture_single()
        del d["risk"]["change_vs_current"]
        self.assertTrue(errors(d))

    def test_bad_enum_and_ranges_rejected(self):
        for mutate in (
            lambda d: d["household"].__setitem__("state", "ZZ"),
            lambda d: d["risk"].__setitem__("change_vs_current", "yolo"),
            lambda d: d["risk"].__setitem__("change_vs_current", "moderate"),   # the five-level label of 0.5.0 is gone
            lambda d: d["risk"].__setitem__("max_tolerable_loss", 0),           # a loss limit of 0 is not allowed
            lambda d: d["retirement"].__setitem__("withdrawal_rate", 1.5),
            lambda d: d["household"]["primary"]["social_security"].__setitem__("claim_age", 60),
            lambda d: d["wealth"].__setitem__("investable_wealth", -1),
            lambda d: d.__setitem__("valuation_date", "06/11/2026"),     # not an ISO date
        ):
            d = copy.deepcopy(fixture_single())
            mutate(d)
            self.assertTrue(errors(d), f"expected a validation error for {mutate}")

    def test_stress_and_boundary_origins(self):
        d = fixture_single()
        for origin, tier in (("stress", "stress_pool"), ("boundary", "boundary_set"), ("curated", "realistic_pool")):
            d["origin"] = origin
            d["generation"]["tier"] = tier
            self.assertEqual(errors(d), [], origin)
        d["origin"] = "generated"       # old value, no longer allowed
        self.assertTrue(errors(d))

    def test_unrealistic_but_valid_persona_is_accepted(self):
        """The schema checks structure, not realism: extreme values must validate."""
        d = fixture_single()
        d["wealth"]["investable_wealth"] = 40_000_000
        d["retirement"]["withdrawal_rate"] = 0.15
        d["retirement"]["income_need"]["annual_amount"] = 3_000_000
        d["household"]["primary"]["date_of_birth"] = "1996-01-01"
        self.assertEqual(errors(d), [])

    def test_no_plan_until_age_and_reporting_ages_are_optional(self):
        """Schema 0.10.0: there is no plan-until age (the question was removed on 15 Nov 2026), so a record carrying `horizon_age` fails;
        reporting ages stay optional (empty is valid)."""
        d = fixture_single()
        self.assertEqual(errors(d), [])                       # fixture: no plan-until age, no reporting ages
        d["retirement"]["checkpoint_ages"] = [65, 72]
        self.assertEqual(errors(d), [])
        d["retirement"]["horizon_age"] = 100                  # the removed field is rejected (unknown field)
        self.assertTrue(errors(d))
        d = fixture_single()
        d["retirement"]["checkpoint_ages"] = [65, 65]         # duplicates
        self.assertTrue(errors(d))
        d["retirement"]["checkpoint_ages"] = [130]            # beyond the tool's maximum age
        self.assertTrue(errors(d))

    def test_derived_values_allowed_once_computed(self):
        d = fixture_single()
        d["derived"].update(risk_capacity="medium", required_withdrawal_age=75)
        self.assertEqual(errors(d), [])


class NewFieldTests(unittest.TestCase):
    """The ten fields added on 7 Nov 2026 (tax-database review and the client's own inflation rate)."""

    REMOVERS = [
        ("household.school_district", lambda d: d["household"].pop("school_district")),
        ("person.plan_features", lambda d: d["household"]["primary"].pop("plan_features")),
        ("spouse.plan_features", lambda d: d["household"]["spouse"].pop("plan_features")),
        ("person.work_locality", lambda d: d["household"]["primary"].pop("work_locality")),
        ("spouse.work_locality", lambda d: d["household"]["spouse"].pop("work_locality")),
        ("contributions.after_tax_401k", lambda d: d["household"]["primary"]["contributions"].pop("after_tax_401k")),
        ("wealth.home_purchase_date", lambda d: d["wealth"].pop("home_purchase_date")),
        ("wealth.home_cost_basis", lambda d: d["wealth"].pop("home_cost_basis")),
        ("wealth.home_main_home_periods", lambda d: d["wealth"].pop("home_main_home_periods")),
        ("wealth.home_exclusion_last_used", lambda d: d["wealth"].pop("home_exclusion_last_used")),
        ("profile.client_inflation_rate", lambda d: d["profile"].pop("client_inflation_rate")),
        ("plan_features.accepts_incoming_rollovers", lambda d: d["household"]["primary"]["plan_features"].pop("accepts_incoming_rollovers")),
    ]

    def test_every_new_field_is_required(self):
        for label, remove in self.REMOVERS:
            d = fixture_couple()
            remove(d)
            self.assertTrue(errors(d), f"removing {label} must be rejected (fixed schema)")

    def test_wrong_types_and_ranges_rejected(self):
        for label, mutate in (
            ("school_district as number", lambda d: d["household"].__setitem__("school_district", 5)),
            ("work_locality too long", lambda d: d["household"]["primary"].__setitem__("work_locality", "x" * 81)),
            ("plan feature as text", lambda d: d["household"]["primary"]["plan_features"].__setitem__("accepts_incoming_rollovers", "yes")),
            ("extra key in plan_features", lambda d: d["household"]["primary"]["plan_features"].__setitem__("extra", True)),
            ("negative after-tax contribution", lambda d: d["household"]["primary"]["contributions"].__setitem__("after_tax_401k", -1)),
            ("client inflation above 1", lambda d: d["profile"].__setitem__("client_inflation_rate", 2)),
            ("client inflation as text", lambda d: d["profile"].__setitem__("client_inflation_rate", "3%")),
            ("home period without 'to'", lambda d: d["wealth"].__setitem__("home_main_home_periods", [{"from": "2010-01-01"}])),
            ("bad home purchase date", lambda d: d["wealth"].__setitem__("home_purchase_date", "not-a-date")),
            ("negative home cost basis", lambda d: d["wealth"].__setitem__("home_cost_basis", -5)),
        ):
            d = fixture_couple()
            mutate(d)
            self.assertTrue(errors(d), f"{label} must be rejected")

    def test_legal_values_accepted(self):
        for label, mutate in (
            ("client inflation 0.0 is a real value, not 'unset'", lambda d: d["profile"].__setitem__("client_inflation_rate", 0.0)),
            ("client inflation 4.5%", lambda d: d["profile"].__setitem__("client_inflation_rate", 0.045)),
            ("plan features true", lambda d: d["household"]["primary"]["plan_features"].update(allows_after_tax_contributions=True, accepts_incoming_rollovers=True)),
            ("plan features false", lambda d: d["household"]["spouse"]["plan_features"].update(allows_after_tax_contributions=False, accepts_incoming_rollovers=False)),
            ("open-ended main-home period", lambda d: d["wealth"].__setitem__("home_main_home_periods", [{"from": "2010-01-01", "to": None}])),
            ("home-sale facts filled", lambda d: d["wealth"].update(plans_to_sell_home=True, home_purchase_date="2010-06-01", home_cost_basis=210_000, home_exclusion_last_used="2015-01-01")),
            ("work locality and school district named", lambda d: (d["household"]["primary"].__setitem__("work_locality", "test city"), d["household"].__setitem__("school_district", "test district"))),
        ):
            d = fixture_couple()
            mutate(d)
            self.assertEqual(errors(d), [], label)


class TaxFieldTests(unittest.TestCase):
    """The six additions of 15 Nov 2026 (schema 0.7.0): fields that rows of the tax engine table test and the client had not been asked."""

    def test_new_fields_are_required(self):
        for label, remove in (
            ("contributions.health_fsa", lambda d: d["household"]["primary"]["contributions"].pop("health_fsa")),
            ("spouse contributions.trump_account", lambda d: d["household"]["spouse"]["contributions"].pop("trump_account")),
            ("wealth.annual_rent_paid", lambda d: d["wealth"].pop("annual_rent_paid")),
            ("tax_inputs.adoption_expenses", lambda d: d["tax_inputs"].pop("adoption_expenses")),
            ("household.other_state_residence_facts", lambda d: d["household"].pop("other_state_residence_facts")),
        ):
            d = fixture_couple(); remove(d)
            self.assertTrue(errors(d), f"removing {label} must be rejected")

    def test_bad_values_rejected(self):
        for label, mutate in (
            ("negative FSA", lambda d: d["household"]["primary"]["contributions"].__setitem__("health_fsa", -1)),
            ("negative rent", lambda d: d["wealth"].__setitem__("annual_rent_paid", -1)),
            ("rent as text", lambda d: d["wealth"].__setitem__("annual_rent_paid", "1000")),
            ("negative adoption expenses", lambda d: d["tax_inputs"].__setitem__("adoption_expenses", -1)),
            ("days above 366", lambda d: d["household"].__setitem__("other_state_residence_facts", [{"state": "NY", "days_in_state_this_year": 367, "maintains_abode": True}])),
            ("bad state code", lambda d: d["household"].__setitem__("other_state_residence_facts", [{"state": "ZZ", "days_in_state_this_year": 10, "maintains_abode": True}])),
            ("missing abode flag", lambda d: d["household"].__setitem__("other_state_residence_facts", [{"state": "NY", "days_in_state_this_year": 10}])),
            ("sponsor type outside the list", lambda d: d["retirement"].__setitem__("other_income", [dict(OTHER_INCOME, sponsor_type="church")])),
        ):
            d = fixture_couple(); mutate(d)
            self.assertTrue(errors(d), f"{label} must be rejected")

    def test_legal_values_accepted(self):
        for label, mutate in (
            ("FSA and Trump account amounts", lambda d: d["household"]["primary"]["contributions"].update(health_fsa=3_000, trump_account=1_000)),
            ("a renter", lambda d: d["wealth"].update(home_value=0, home_equity=0, annual_rent_paid=18_000)),
            ("adoption expenses", lambda d: d["tax_inputs"].__setitem__("adoption_expenses", 12_000)),
            ("a second home", lambda d: d["household"].__setitem__("other_state_residence_facts", [{"state": "NY", "days_in_state_this_year": 120, "maintains_abode": True}])),
            ("railroad pension", lambda d: d["retirement"].__setitem__("other_income", [dict(OTHER_INCOME, sponsor_type="railroad")])),
        ):
            d = fixture_couple(); mutate(d)
            self.assertEqual(errors(d), [], label)


class DisabilityFieldTests(unittest.TestCase):
    """Two person fields added on 15 Nov 2026 (schema 0.8.0)."""

    def test_required_and_typed(self):
        for f in ("disabled_for_state_purposes", "service_connected_disability_rating"):
            d = fixture_couple(); d["household"]["primary"].pop(f); self.assertTrue(errors(d), f)
        for label, mutate in (
            ("rating above 100", lambda d: d["household"]["primary"].__setitem__("service_connected_disability_rating", 101)),
            ("negative rating", lambda d: d["household"]["spouse"].__setitem__("service_connected_disability_rating", -1)),
            ("flag as text", lambda d: d["household"]["primary"].__setitem__("disabled_for_state_purposes", "yes")),
        ):
            d = fixture_couple(); mutate(d); self.assertTrue(errors(d), label)

    def test_legal_values(self):
        d = fixture_couple()
        d["household"]["primary"].update(disabled_for_state_purposes=True, military_status="veteran", service_connected_disability_rating=70)
        d["household"]["spouse"].update(service_connected_disability_rating=0)
        self.assertEqual(errors(d), [])


class AotcYearsTests(unittest.TestCase):
    """The education-credit years field added on 15 Nov 2026 (schema 0.9.0)."""

    def test_required_on_person_and_dependant(self):
        d = fixture_couple(); d["household"]["dependents"] = [dependant()]
        self.assertEqual(errors(d), [])
        d["household"]["primary"].pop("aotc_years_claimed"); self.assertTrue(errors(d))
        d = fixture_couple(); d["household"]["dependents"] = [dependant()]; d["household"]["dependents"][0].pop("aotc_years_claimed"); self.assertTrue(errors(d))

    def test_range(self):
        for v in (-1, 5, 1.5, "2"):
            d = fixture_couple(); d["household"]["primary"]["aotc_years_claimed"] = v; self.assertTrue(errors(d), v)
        for v in (0, 4):
            d = fixture_couple(); d["household"]["spouse"]["aotc_years_claimed"] = v; self.assertEqual(errors(d), [], v)


class NoLifeExpectancyTests(unittest.TestCase):
    """Schema 0.11.0: the per-person life expectancy was removed on 15 Nov 2026, so a person carrying it is rejected;
    the unrelated `flags.short_life_expectancy` stays valid."""

    def test_removed_field_is_rejected(self):
        d = fixture_couple(); self.assertEqual(errors(d), [])
        for who in ("primary", "spouse"):
            d = fixture_couple(); d["household"][who]["life_expectancy_age"] = 85.0
            self.assertTrue(errors(d), who)

    def test_short_life_expectancy_flag_stays(self):
        d = fixture_single(); d["flags"]["short_life_expectancy"] = True
        self.assertEqual(errors(d), [])


class NoFundedFieldsTests(unittest.TestCase):
    """Schema 0.12.0: `derived.funded_ratio` and `derived.funded_label` were removed on 15 Nov 2026, so a record carrying either is rejected."""

    def test_removed_fields_are_rejected(self):
        d = fixture_single(); self.assertEqual(errors(d), [])
        for k, v in (("funded_ratio", 1.05), ("funded_label", "on_target")):
            d = fixture_single(); d["derived"][k] = v; self.assertTrue(errors(d), k)


class SoleBeneficiaryFieldTests(unittest.TestCase):
    """15 Nov 2026: `estate_and_giving.spouse_is_sole_beneficiary` is the sole-beneficiary input of the Joint and Last Survivor Table; it is a required boolean with a description,
    and the records of couples whose beneficiary is `none_designated` list it as unknown (the default false is not a client answer)."""

    def test_boolean_required_and_described(self):
        d = fixture_couple(); self.assertEqual(errors(d), [])
        d["estate_and_giving"]["spouse_is_sole_beneficiary"] = True; self.assertEqual(errors(d), [])
        for bad in ("yes", None, 1):
            d = fixture_couple(); d["estate_and_giving"]["spouse_is_sole_beneficiary"] = bad; self.assertTrue(errors(d), bad)
        d = fixture_couple(); d["estate_and_giving"].pop("spouse_is_sole_beneficiary"); self.assertTrue(errors(d))
        desc = SCHEMA["properties"]["estate_and_giving"]["properties"]["spouse_is_sole_beneficiary"]["description"]
        self.assertIn("Joint and Last Survivor Table", desc); self.assertIn("unknown_fields", desc)

    def test_unknown_only_where_false_is_a_default(self):
        import glob, os
        n = 0
        for f in sorted(glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "records", "P[0-9][0-9].json"))):
            r = json.load(open(f, encoding="utf-8")); has = "/estate_and_giving/spouse_is_sole_beneficiary" in r["unknown_fields"]
            self.assertEqual(has, r["household"]["spouse"] is not None and r["estate_and_giving"]["beneficiary_relationship"] == "none_designated", r["persona_id"]); n += has
        self.assertEqual(n, 34)


class SyncTests(unittest.TestCase):
    """Guards against the drift that left this file at 0.1.0 while the other schema documents moved on."""

    def test_json_file_equals_the_block_in_persona_schema_md(self):
        md = PERSONAS / "PERSONA_SCHEMA.md"
        if not md.exists():
            self.skipTest("PERSONA_SCHEMA.md not found")
        block = re.search(r"```json\n(.*?)\n```", md.read_text(encoding="utf-8"), re.S).group(1)
        self.assertEqual(json.loads(block), SCHEMA, "persona.schema.json differs from the schema in PERSONA_SCHEMA.md")

    def test_saved_persona_records_validate(self):
        files = sorted((PERSONAS / "records").glob("P[0-9][0-9].json"))
        if not files:
            self.skipTest("no persona records found")
        for f in files:
            self.assertEqual(errors(json.loads(f.read_text(encoding="utf-8"))), [], f.name)


if __name__ == "__main__":
    unittest.main()
