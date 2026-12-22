# START HERE: persona and parameter files, final version 2026-11-15 (schema 0.12.0)

- PARAMETERS.md: what we ask the client (14 tables), the backend assumptions, and "Data alignment (15 Nov 2026)" (what the tax engine table tests, what was added, what was not).
- PERSONA_SCHEMA.md: the record layout and the JSON Schema (also as schema/persona.schema.json); change log in section 6.
- PERSONAS.md: the 54 synthetic personas, methods, assumptions and coverage.
- records/: the 54 records (P01.json to P54.json, all_personas.json, README, SUMMARY).
- tests/test_schema.py: 32 tests (run with plain python -m unittest discover -s tests from this folder; needs the jsonschema package).
- data_alignment/: the map of tax-engine rows to parameters (tax_engine_parameter_map_15nov.csv) and the coverage summary; the scripts that patched the records read working folders that are not part of this pack and are not included.

Latest changes (15 Nov): schema 0.10.0 removed the question that asked the client the age until which the money must last (retirement.horizon_age), because the client would not know it; the engine is meant to report the probability that the money lasts to chosen ages instead, and those reporting ages are not stored in the records. Schema 0.11.0 removed the per-person life expectancy (life_expectancy_age) for the same reason, and schema 0.12.0 removed the derived funded ratio and label (derived.funded_ratio, derived.funded_label; they were never filled). Also (15 Nov, no version change): the existing field estate_and_giving.spouse_is_sole_beneficiary now has a description (it is the sole-beneficiary input for choosing the Joint and Last Survivor Table of the required-distribution tables, together with the two dates of birth) and is listed in unknown_fields for the 34 couples with no named beneficiary (one household-level yes/no; it does not say whose accounts). The older notes in these files that mention either field are history.

Not included: the downloaded Federal Reserve survey file the personas were calibrated on (data/raw; public, re-downloadable; the source is named in PERSONAS.md), the Python cache and the archived duplicate of an old combined file. All persona values are synthetic and labelled. Not tax, legal or investment advice.
