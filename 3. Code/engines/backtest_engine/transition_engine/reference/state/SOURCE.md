# state_income_tax_2026.json: where it comes from

| | |
|---|---|
| What | The tax team's 2026 state resident income-tax parameters (50 states and DC): rate schedule per filing status, standard-deduction model and amounts, exemption model and amounts, starting point, and the hand-encoded overrides already merged in (Illinois exemption cliff, Kansas per-return exemption, Massachusetts starting point) |
| Source | The user's team repository, branch `tax_person3`, commit `5409ace641bfd4142a897b09a2fd3578552ced2d` |
| Path in that branch | `annual_tax_engine/annual_tax/state_tax/data/state_income_tax_2026.json` |
| SHA-256 | `718c345f051aba111a29d8f3ebd0e946f29f122f68bc7a3c03fd993609dbbb56` (166,990 bytes) |
| Copied | 15 Nov 2026, unchanged, by this engine's build session |
| Authority to add it | The user, 14-15 Nov 2026 (answer to Q49: "Yes, use the team's state parameters"). `reference/` is otherwise closed (CLAUDE.md rule 1); this is the one data item the user reopened |
| Used by | `src/transition/statetax.py`, replacing the old state step (federal taxable income taxed at the state schedule, no state deduction or exemption) |
| Not used | The team's state calculator code (Decimal, refuses when a parameter is missing). This engine ports the arithmetic to floats for the solver, and where a parameter is missing it uses a labelled default and a flag instead of refusing |

Known gaps in the data (the engine flags each use of a default, never a silent zero):
- MI, UT and VT have no 2026 standard deduction in the file: the old model (federal taxable income) is used and flagged.
- Most states give schedules and deductions for `single` and `mfj` only: `hoh` and `mfs` use `single`, `qss` uses `mfj`, flagged.
- Social Security is assumed exempt in every state (as before); the age-65 / blind allowance counts the persona's people aged 65 or over and does not model blindness.
- Capital gains special treatment (e.g. Massachusetts parts), local income tax, state AMT and surtaxes are not modelled.


## 17 Nov 2026 update (D135): `state_income_tax_2026_17nov.json`

| | |
|---|---|
| What | The annual tax engine's state dataset after its 17 Nov 2026 update: every cell of our final tax package that is a usable, unconditional state fact (tiers 1-6) is loaded. Against the 15 Nov file used before: 96 more cells (non-joint standard deductions, personal exemptions and rate schedules, deduction-side age and blindness additions), and 8 values corrected (Arizona standard deduction 15,750 / 31,500 where 8,350 / 16,700 had been withdrawn; the official 2026 schedules of North Dakota, Vermont and West Virginia in place of 2025 figures) |
| Source | the team's repository copy `INTEGRATION_2026-11-17/tax_engine/annual_tax_engine_v2/annual_tax/state_tax/data/state_income_tax_2026.json` (change log: `_update_log/CHANGES.md` there) |
| SHA-256 | `8dd02310c796c4eb6a794c9638844a6aa1f3d20e5253653cb45dd181b8c03c8a` |
| Copied | 17 Nov 2026, unchanged |
| Authority to add it | The user, 17 Nov 2026: "update it for the latest CI and persona and parameters" (this reopens `reference/`; see D135) |
| Used by | `src/transition/statetax.py` (ported the same day: starting points, deduction-side age additions) |
| Kept | the 15 Nov files beside it, unread, as the audit trail |


## 21 Nov 2026 update (D160): `state_income_tax_2026_21nov.json`, `state_senior_rules_2026.json`, `state_social_security_rules_2026.json`

| | |
|---|---|
| What | The annual tax engine V5's state dataset (identical in V4), its senior-rules file (CT, NC and NY added: kind `none_by_law`) and its compiled Social Security rules file (new) |
| Source | the project's tax engine V5 (branch `tax_engine_versions`, folder `tax_engine_V5/annual_tax/state_tax/data/`) |
| SHA-256 of `state_income_tax_2026_21nov.json` | `64bfc02974e53078ce6d080292ec0fd108f002432b55f9d6e17f00ce9730c861` |
| Copied | 21 Nov 2026, unchanged |
| Authority | The user, 21 Nov 2026: "update the transition engine with the new tax laws as well" (reopens `reference/`; see D159, D160) |
| Used by | `src/transition/statetax.py` (`ss_subtraction`, the `none_by_law` senior kind) and `src/transition/taxmodel.py` |
| Kept | the 17 Nov and 15 Nov files beside it, unread, as the audit trail |
