# Supplied-material examples

Four additional source-derived completion-template pairs are in `samples/P01`, `samples/P04`, `samples/P23`, and `samples/P48`. Each includes `persona.json`, `ci.json`, a result, and a source/missing-field checklist. See [input format guide](../docs/INPUT_FORMATS.md). Complete blank shapes and exact extracted contracts are in `input_formats`. Null placeholders are deliberately invalid wherever the original contract requires a known nonnullable value. These are not fabricated complete records.

`P01.documented_fragment.json` contains only exact supported facts from Persona/PERSONAS.md: schema 0.9.0 in the header, P01 married-joint/IL in Table 1, and the universal valuation date, tax year and full-year residency statement above the table. The full P01 record is now supplied at `Persona/records/P01.json`; this fragment is kept because it is what the prose document alone states, and the engine must refuse on it. It is deliberately incomplete and is not the missing P01 JSON record. No rounded $K table amount was converted into a supposedly exact record, and ages were not converted into invented dates of birth.

`empty_ci_validation_probe.json` is an empty-object required-field boundary probe of the supplied CI schema. It is not a supplied portfolio or a fabricated client holding. No portfolio records or PI/transaction schemas were found in CI_PI. The CLI pair demonstrates actionable `needs_input` output, saved in outputs/documented_fragment.result.json.

`policy_boundary_probe.py` constructs an internal boundary directly from the supplied 2026 Medicare upper/lower limit parameter, not from invented client facts. Its output in outputs/medicare_boundary.result.json is a conditional monthly table lookup, not an annual health liability or a complete scenario. The copied source references include actual source years and verification labels.

Full valid end-to-end sample records cannot be provided from this bundle without inventing missing records. Use your own complete objects in the supplied contracts for new scenarios. Even then, annual realization completeness remains unsupported until the contract is extended upstream.
