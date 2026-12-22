"""Intake validation (build item R1, spec section 4 rule 1): an ILLEGAL client record is rejected with reasons; a LEGAL null is handled by the engine (default + band + flag).

"Legal" = the CI passes `reference/ci/schema/ci.schema.json` (JSON Schema 2020-12) AND `reference/ci/validators/rules.py` (`check`: arithmetic and cross-field rules).
The schema runs first; `rules.check` indexes keys directly, so it only runs when the schema passed, and any exception it raises is reported as a rejection (never a crash).
Both reference files are frozen: they are loaded by path and never copied or edited. The validator is built once per process (building it costs more than checking a record).
If `jsonschema` is not installed the schema step is skipped and that is REPORTED (a note), never silent.
"""
import importlib.util
import json
import os

REF = os.path.join(os.path.dirname(__file__), "..", "..", "reference", "ci")
MAX_REASONS = 12                 # reasons quoted in the status text; the full list is returned too

_S = {}


def _load():
    if _S:
        return _S
    spec = importlib.util.spec_from_file_location("ci_rules_frozen", os.path.join(REF, "validators", "rules.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _S["rules"] = mod
    try:
        from jsonschema import Draft202012Validator
        with open(os.path.join(REF, "schema", "ci.schema.json"), encoding="utf-8") as f:
            schema = json.load(f)
        _S["validator"] = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    except ImportError:
        _S["validator"] = None
    return _S


def validate_ci(ci, persona):
    """-> (errors, notes). errors empty = the record is legal. notes = things the caller must see (a skipped step)."""
    s = _load()
    errors, notes = [], []
    if s["validator"] is None:
        notes.append("intake: jsonschema is not installed, the schema check was SKIPPED (only rules.check ran)")
    else:
        for e in s["validator"].iter_errors(ci):
            where = "/" + "/".join(str(p) for p in e.absolute_path)
            errors.append("schema %s: %s" % (where, e.message[:140]))
            if len(errors) >= 50:
                break
    if errors:
        return errors, notes
    try:
        errors += ["rules: " + p for p in s["rules"].check(ci, persona)]
    except Exception as e:                                         # a record the rules cannot even read is not legal
        errors.append("rules: rules.check raised %s: %s" % (type(e).__name__, str(e)[:120]))
    # D143 (stress round 3, seed 30xxxxx, `odd_values` damaged twin): the frozen validator checks duplicate account ids and holding ids but not lot ids; the plan, the ledger and the independent
    # verification key lots by their id, so two lots of one holding with the same id would be silently merged. The engine adds this one rule of its own (the frozen files stay untouched).
    try:
        for a in ci.get("accounts") or []:
            for h in a.get("holdings") or []:
                seen = set()
                for lot in h.get("lots") or []:
                    lid = lot.get("lot_id")
                    if lid in seen:
                        errors.append("rules(engine): duplicate lot_id %r in holding %s" % (lid, h.get("holding_id")))
                    seen.add(lid)
    except Exception:
        pass                                                        # a record this odd has already failed the schema or the rules above
    return errors, notes


def reason_text(errors):
    head = "; ".join(errors[:MAX_REASONS])
    return "illegal client record rejected at intake (%d problem%s): %s%s" % (len(errors), "" if len(errors) == 1 else "s", head, " ..." if len(errors) > MAX_REASONS else "")
