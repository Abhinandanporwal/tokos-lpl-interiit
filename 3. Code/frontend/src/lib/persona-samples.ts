/* GENERATED from Persona/records/all_personas.json (schema 0.9.0).
 * Four of the 54 real records, chosen for spread across filing status, state,
 * age and risk direction. Regenerate with tools/gen_persona_samples.py.
 */
import type { Draft } from "./store";

export const PERSONA_SAMPLES: { persona_id: string; label: string; draft: Draft }[] =
[
  {
    "persona_id": "P01",
    "label": "<50 couple employee IL",
    "draft": {
      "date_of_birth": "1986-03-15",
      "spouse_date_of_birth": "1988-07-21",
      "filing_status": "married_joint",
      "state": "IL",
      "employment_status": "employee",
      "retirement_age": "67",
      "withdrawal_start_age": "67",
      "spending_mode": "amount",
      "withdrawal_rate": "",
      "social_security": "",
      "ss_claim_age": "",
      "risk_change": "same",
      "max_tolerable_loss": "20",
      "annual_gross": "103000",
      "income_need": "120000",
      "income_need_basis": "pre_tax",
      // Matches the sample household on the next step. The engine refuses a CI
      // whose total does not reconcile with this figure, so the two demo
      // records have to describe the same client.
      "investable_wealth": "2200000",
      "cash_for_taxes": "0",
      "flags": []
    }
  },
  {
    "persona_id": "P14",
    "label": "73+ couple retired SC",
    "draft": {
      "date_of_birth": "1951-03-15",
      "spouse_date_of_birth": "1953-11-04",
      "filing_status": "married_joint",
      "state": "SC",
      "employment_status": "retired",
      "retirement_age": "65",
      "withdrawal_start_age": "65",
      "spending_mode": "amount",
      "withdrawal_rate": "",
      "social_security": "",
      "ss_claim_age": "",
      "risk_change": "same",
      "max_tolerable_loss": "20",
      "annual_gross": "0",
      "income_need": "63000",
      "income_need_basis": "pre_tax",
      "investable_wealth": "212000",
      "cash_for_taxes": "0",
      "flags": []
    }
  },
  {
    "persona_id": "P23",
    "label": "<50 parent employee TX",
    "draft": {
      "date_of_birth": "1985-03-15",
      "spouse_date_of_birth": "",
      "filing_status": "head_of_household",
      "state": "TX",
      "employment_status": "employee",
      "retirement_age": "67",
      "withdrawal_start_age": "67",
      "spending_mode": "amount",
      "withdrawal_rate": "",
      "social_security": "",
      "ss_claim_age": "",
      "risk_change": "more",
      "max_tolerable_loss": "30",
      "annual_gross": "192000",
      "income_need": "145000",
      "income_need_basis": "pre_tax",
      "investable_wealth": "137000",
      "cash_for_taxes": "0",
      "flags": [
        "dependent_care"
      ]
    }
  },
  {
    "persona_id": "P42",
    "label": "<50 couple self-employed ID",
    "draft": {
      "date_of_birth": "1985-03-15",
      "spouse_date_of_birth": "1984-02-09",
      "filing_status": "married_joint",
      "state": "ID",
      "employment_status": "self_employed",
      "retirement_age": "70",
      "withdrawal_start_age": "70",
      "spending_mode": "amount",
      "withdrawal_rate": "",
      "social_security": "",
      "ss_claim_age": "",
      "risk_change": "same",
      "max_tolerable_loss": "20",
      "annual_gross": "436000",
      "income_need": "503000",
      "income_need_basis": "pre_tax",
      "investable_wealth": "1603000",
      "cash_for_taxes": "0",
      "flags": [
        "dependent_care"
      ]
    }
  }
];
