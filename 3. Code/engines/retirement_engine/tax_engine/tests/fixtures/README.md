# Current synthetic Persona test fixture

`persona_current.json` is a user-authorized invented household, not a supplied client record. It was copied exactly from the current generated `examples/ci010/01/persona.json` when making the test fixture self-contained. Its schema version is the current supplied Persona 0.5.0 contract. Its existing synthetic provenance is retained.

The fixture loader reads only this file beside the tests. It does not discover earlier examples, inspect an absolute Desktop directory, or fall back to any earlier record/schema. `make_case` independently constructs a current nested CI 0.1.0 test record and reconciles its current balances against this Persona in memory.

Original copied-file SHA-256: `6acd69a449d7e89b1e6b9a170f581528758c038b2e4cccbb93c4abcb7f1fc0dd`.
