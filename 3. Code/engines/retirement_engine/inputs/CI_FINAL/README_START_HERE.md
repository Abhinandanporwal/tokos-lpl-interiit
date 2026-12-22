# START HERE: CI (current investment) schema, final version 2026-11-15 (schema 0.1.0)

- `schema/CI_SCHEMA.md`: what a CI record is, the rules, the JSON Schema and the change log (section 11); `schema/ci.schema.json` is the same schema; `schema/build_schema.py` generates both (edit the builder, not the JSON).
- `validators/rules.py`: the arithmetic and cross-field rules; `tests/test_ci_schema.py`: 33 tests (run `python -m unittest discover -s tests` from this folder with plain `python`; needs the `jsonschema` package).
- `CI_ARCHITECTURE.md`: how the CI generator and the proposed-investment stage will use it (not built). `reference/`: the proxy register and source facts.

15 Nov additions: annuity income terms, indexed and index-linked annuities (client-supplied terms; the return is a labelled assumption flagged "return not modelled from data"), a qualified-opportunity-fund flag, and an annuity start age and date consistency rule. Latest (15 Nov): the documents name persona schema 0.12.0, which no longer carries a plan-until age, a per-person life expectancy or the derived funded ratio and label; no CI field, rule or test changed. No CI records exist yet, so the label stays 0.1.0. Eight design decisions from 12 Nov are still marked "[Me, recommended; not confirmed]" in section 9. Team-only; not tax, legal or investment advice.
