"""Assemble the sourced 2026 state resident rule dataset from research records.

Input: `outputs/state_research/research_group*.json`, each an object keyed by
jurisdiction in the research schema. Output:
`annual_tax/state_tax/data/state_income_tax_2026.json` in the engine schema.

The transform is mechanical and lossless in one direction only: prose fields
describing provisions the calculator does not itself apply are carried into
`provisions` with `represented_in_calculation: false`, so a reader can never
mistake a recorded provision for an applied one. Phase-out mechanics that
prose cannot express are hand-encoded in OVERRIDES and reviewed individually.

Run from the project root:
    python -B tools/build_state_rules.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESEARCH = ROOT / 'outputs' / 'state_research'
TARGET = ROOT / 'annual_tax' / 'state_tax' / 'data' / 'state_income_tax_2026.json'
OVERRIDE_FILE = ROOT / 'annual_tax' / 'state_tax' / 'data' / 'state_rule_overrides_2026.json'
STATUSES = ('single', 'mfj', 'mfs', 'hoh', 'qss')

EVIDENCE = {'primary': 'verified_primary', 'secondary': 'verified_secondary',
            'mixed': 'verified_secondary'}

# Research prose fields that describe a rule the calculator does not apply
# itself. The caller supplies their effect through additions/subtractions.
PROVISION_FIELDS = (
    ('social_security_treatment', 'social_security_treatment'),
    ('retirement_income_provisions', 'retirement_income_exclusions'),
    ('capital_gains_treatment', 'capital_gains_treatment'),
    ('surtaxes_or_recapture', 'surtax_or_benefit_recapture'),
    ('filing_threshold_note', 'filing_threshold'),
)


def _clean(value):
    """Normalise a research money/rate string, or None."""
    if value is None:
        return None
    text = str(value).strip().replace(',', '').replace('$', '')
    if not text or text.lower() in ('null', 'none', 'n/a', 'na'):
        return None
    return text


def _status_map(raw):
    if not isinstance(raw, dict):
        return None
    mapped = {status: _clean(raw.get(status)) for status in STATUSES}
    return None if all(v is None for v in mapped.values()) else mapped


def _bands(raw):
    if not isinstance(raw, list) or not raw:
        return None
    out = []
    for row in raw:
        if not isinstance(row, list) or len(row) != 3:
            return None
        out.append([_clean(row[0]) or '0', _clean(row[1]), _clean(row[2])])
    return out


def _deduction(record):
    amounts = _status_map(record.get('standard_deduction'))
    extra = record.get('additional_standard_deduction_age65_or_blind') or {}
    known = bool(record.get('standard_deduction_exists'))
    spec = {'model': 'fixed' if (amounts or known) else 'none',
            'itemized_allowed': bool(record.get('itemized_deductions_allowed', True))}
    if amounts:
        spec['amounts'] = amounts
    elif known:
        # The state grants one; this year's figure is not in the source. Refuse
        # rather than tax the whole base as though no deduction existed.
        spec['amounts'] = {status: None for status in STATUSES}
    # The research field is named after the federal standard deduction add-on,
    # but every state record we hold describes an *exemption* granted by the
    # state's own statute. Carry the figure into the note and let a reviewed
    # override place it under exemptions, where the calculator applies it.
    per_person = _clean(extra.get('per_person')) if isinstance(extra, dict) else None
    notes = [str(record.get('standard_deduction_note') or '')]
    if per_person:
        notes.append(f'Reported age-65 or blindness allowance of {per_person} per person: '
                     f'{extra.get("note", "") if isinstance(extra, dict) else ""}')
    note = ' '.join(n for n in notes if n.strip()).strip()
    if note:
        spec['note'] = note
    return spec


def _exemptions(record):
    """Build the exemption side, which a state may grant on its own.

    Georgia and New York grant a dependent exemption and no personal one, so a
    missing personal amount must not discard the dependent amount with it.
    Doing that previously turned "the tables state no personal exemption" into
    the affirmative and false claim that the state grants no exemptions at all.
    """
    amounts = _status_map(record.get('personal_exemption'))
    credits = _status_map(record.get('personal_credit'))
    dependent_credit = _clean(record.get('dependent_credit'))
    dependent_amount = _clean(record.get('dependent_exemption'))
    # Choose the side the *personal* allowance sits on first. A state can grant
    # a personal exemption as an amount and still have a separate dependent
    # credit: letting the credit decide would discard the exemption, which it
    # did for Massachusetts ($4,400/$8,800) and Maine ($5,300/$10,600).
    if amounts:
        spec, personal, dependent = {'model': 'amount'}, amounts, dependent_amount
    elif credits:
        spec, personal, dependent = {'model': 'credit'}, credits, dependent_credit
    elif dependent_amount:
        spec, personal, dependent = {'model': 'amount'}, None, dependent_amount
    elif dependent_credit:
        spec, personal, dependent = {'model': 'credit'}, None, dependent_credit
    else:
        return {'model': 'none'}
    if personal:
        spec['personal'] = personal
    if record.get('personal_exemption_exists') and not personal:
        # Known to exist, value not stated for this year: refuse rather than
        # tax as though the state granted nothing.
        spec['personal'] = {status: None for status in STATUSES}
    if dependent:
        spec['dependent'] = dependent
    # A per-dependent credit can coexist with an amount-model exemption.
    if spec['model'] == 'amount' and dependent_credit and dependent_credit != dependent:
        spec['dependent_credit'] = dependent_credit
    phaseout = record.get('exemption_or_credit_phaseout')
    if isinstance(phaseout, dict) and phaseout.get('description'):
        spec['note'] = str(phaseout['description'])
    return spec


def _provisions(record):
    out = []
    for field, code in PROVISION_FIELDS:
        value = record.get(field)
        if not value or str(value).strip().lower() in ('null', 'none', 'n/a'):
            continue
        out.append({'code': code, 'description': str(value).strip(),
                    'authority': (record.get('authorities') or [''])[0],
                    'represented_in_calculation': False})
    return out


STRUCTURES = ('none', 'flat', 'graduated')
STARTING_POINTS = ('federal_agi', 'federal_taxable_income', 'state_gross_income')

# Pure vocabulary: the same concept under another common name. Anything that is
# a judgement about a state's law instead of a synonym stays out of this map and
# is reported for a reviewed override.
STRUCTURE_ALIASES = {'progressive': 'graduated', 'graduated': 'graduated',
                     'flat': 'flat', 'none': 'none'}
STARTING_POINT_ALIASES = {
    'federal_agi': 'federal_agi',
    'federal_adjusted_gross_income': 'federal_agi',
    'federal_taxable_income': 'federal_taxable_income',
    'state_gross_income': 'state_gross_income',
}


def local_income_tax(record):
    """Disclose an uncalculated local liability unless a review says otherwise.

    Whether a state's localities tax income is not reliably readable out of a
    prose sentence: "no city imposes one" and "not thereby shown to have none"
    both contain the word none, and a sentence that mentions a levy may be
    describing a different tax. So the default is to disclose, and a jurisdiction
    is marked as having no local income tax only by a reviewed override in
    data/state_rule_overrides_2026.json.
    """
    prose = str(record.get('local_income_tax')
                or record.get('local_individual_income_tax') or '').strip()
    return {'applies': True, 'description': prose or 'Not stated in the source record.'}


def _normalise(record):
    """Apply synonym mappings in place; leave anything ambiguous untouched."""
    structure = str(record.get('structure', '')).strip().lower()
    if structure in STRUCTURE_ALIASES:
        record['structure'] = STRUCTURE_ALIASES[structure]
    start = str(record.get('starting_point', '')).strip().lower()
    if start in STARTING_POINT_ALIASES:
        record['starting_point'] = STARTING_POINT_ALIASES[start]
    return record


def normalisation_needed(code, record):
    """Research values the engine's vocabulary cannot express without a decision.

    Reported rather than mapped: collapsing 'flat with a surtax and separate
    rates per class of income' into 'flat' is a judgement about that state's
    law, and it belongs in a reviewed override, not in a silent default.
    """
    issues = []
    if not record.get('has_individual_income_tax'):
        return issues
    if record.get('structure') not in STRUCTURES:
        issues.append(f'{code}.structure = {record.get("structure")!r}')
    if record.get('starting_point') not in STARTING_POINTS:
        issues.append(f'{code}.starting_point = {record.get("starting_point")!r}')
    return issues


def convert(code, record):
    taxes = bool(record.get('has_individual_income_tax'))
    evidence = EVIDENCE.get(str(record.get('verified', '')).lower(), 'unverified')
    spec = {'state': code, 'tax_year': 2026, 'has_individual_income_tax': taxes,
            'structure': record.get('structure') if taxes else 'none',
            'authorities': [a for a in (record.get('authorities') or []) if isinstance(a, str) and a.strip()],
            'evidence_status': evidence,
            'unverified': [str(u) for u in (record.get('unverified') or [])],
            'local_income_tax': local_income_tax(record),
            'notes': ' '.join(str(record.get(k, '')) for k in
                              ('starting_point_note', 'brackets_note', 'notes_for_engine') if record.get(k)).strip()}
    if taxes:
        spec['starting_point'] = record.get('starting_point')
        spec['brackets'] = {status: _bands((record.get('brackets') or {}).get(status)) for status in STATUSES}
        spec['standard_deduction'] = _deduction(record)
        spec['exemptions'] = _exemptions(record)
        fed = record.get('federal_income_tax_deduction') or {}
        spec['federal_income_tax_deduction'] = {
            'allowed': bool(fed.get('allowed')),
            'caps': _status_map(fed.get('caps')) if fed.get('caps') else None,
            'note': str(fed.get('note') or '')}
        spec['provisions'] = _provisions(record)
    else:
        spec['provisions'] = [
            {'code': item.get('name', 'other_state_level_tax').replace(' ', '_'),
             'description': json.dumps(item, sort_keys=True)[:900],
             'authority': (item.get('sources') or [''])[0] if isinstance(item.get('sources'), list) else '',
             'represented_in_calculation': False}
            for item in (record.get('other_state_level_individual_taxes') or [])
            if isinstance(item, dict) and item.get('applies_2026')]
        if record.get('basis_for_no_income_tax'):
            spec['notes'] = (spec['notes'] + ' ' + str(record['basis_for_no_income_tax'])).strip()
    return spec


def deep_merge(base, patch):
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            deep_merge(base[key], value)
        else:
            base[key] = value
    return base


def main():
    files = sorted(RESEARCH.glob('research_group*.json'))
    if not files:
        print('No research records found in', RESEARCH)
        return 1
    states, discrepancies, seen, needs_override = {}, [], {}, []
    for path in files:
        data = json.loads(path.read_text(encoding='utf-8'))
        discrepancies.extend(data.get('_discrepancies') or [])
        for code, record in data.items():
            if code.startswith('_'):
                continue
            if code in seen:
                print(f'  duplicate jurisdiction {code} in {path.name} and {seen[code]}')
                return 1
            seen[code] = path.name
            record = _normalise(record)
            needs_override.extend(normalisation_needed(code, record))
            states[code] = convert(code, record)
    overrides = json.loads(OVERRIDE_FILE.read_text(encoding='utf-8')) if OVERRIDE_FILE.is_file() else {}
    applied = []
    for code, patch in overrides.items():
        if code.startswith('_'):
            continue
        if code not in states:
            print(f'  override for absent jurisdiction {code}')
            return 1
        deep_merge(states[code], patch)
        applied.append(code)
    payload = {'format_version': 1, 'dataset_id': 'state-resident-income-tax-2026-v1',
               'law_year': 2026, 'states': dict(sorted(states.items()))}
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(json.dumps(payload, indent=1, sort_keys=False) + '\n', encoding='utf-8')
    report = RESEARCH / 'research_discrepancies.json'
    report.write_text(json.dumps(discrepancies, indent=2), encoding='utf-8')
    print(f'wrote {TARGET.relative_to(ROOT)} with {len(states)} jurisdictions')
    print(f'overrides applied: {", ".join(applied) or "none"}')
    if needs_override:
        print('research values outside the engine vocabulary, each needing a reviewed override:')
        for item in needs_override:
            print('  ', item)
    print(f'research discrepancies recorded: {len(discrepancies)} -> {report.relative_to(ROOT)}')
    sys.path.insert(0, str(ROOT))
    from annual_tax.state_tax.rules import load_state_rules
    ruleset = load_state_rules(TARGET)
    print('dataset validates;', len(ruleset.rules), 'jurisdictions, id', ruleset.identity[:16])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
