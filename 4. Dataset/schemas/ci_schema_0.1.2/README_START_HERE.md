# START HERE: CI (current investment) schema, final version 2026-11-15 (schema 0.1.0)

- `schema/CI_SCHEMA.md`: what a CI record is, the rules, the JSON Schema and the change log (section 11); `schema/ci.schema.json` is the same schema; `schema/build_schema.py` generates both (edit the builder, not the JSON).
- `validators/rules.py`: the arithmetic and cross-field rules; `tests/test_ci_schema.py`: 33 tests (run `python -m unittest discover -s tests` from this folder with plain `python`; needs the `jsonschema` package).
- `CI_ARCHITECTURE.md`: how the CI generator and the proposed-investment stage will use it (not built). `reference/`: the proxy register and source facts.

15 Nov additions: annuity income terms, indexed and index-linked annuities (client-supplied terms; the return is a labelled assumption flagged "return not modelled from data"), a qualified-opportunity-fund flag, and an annuity start age and date consistency rule. Latest (15 Nov): the documents name persona schema 0.12.0, which no longer carries a plan-until age, a per-person life expectancy or the derived funded ratio and label; no CI field, rule or test changed. No CI records exist yet, so the label stays 0.1.0. Eight design decisions from 12 Nov are still marked "[recommended; not confirmed]" in section 9. Not tax, legal or investment advice.

**30 Nov 2026: schema 0.1.1** (additive: `schema_version` is the enum 0.1.0, 0.1.1; the indexed-annuity amendment D1 of the team member is part of it). Every 0.1.0 record stays valid. See `schema/CI_SCHEMA.md` (changelog) and `../CHANGES_2026-11-30_schemas.md`.

**1 Dec 2026: schema 0.1.2** (additive: `schema_version` is the enum 0.1.0, 0.1.1, 0.1.2). Two OPTIONAL fields of `account_facts.annuity`: `interim_surrender_value` (the cash surrender value the insurer quotes for a full surrender today, USD, after every charge it applies) and `interim_value_date`. Every 0.1.0 and 0.1.1 record stays valid. A quote must be positive, not on an annuitised contract and not dated after the valuation date. See `schema/CI_SCHEMA.md`.
