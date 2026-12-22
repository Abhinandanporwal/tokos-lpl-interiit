"""Bring a persona or CI record up to the supplied 2026-11-15 contracts.

Persona moves 0.5.0 -> 0.9.0 (details below). The CI contract is the harder of
the two to notice: **its version string stays `0.1.0` while required fields are
added**, so a stale CI record passes every version check and then fails deep in
schema validation. The 15 Nov additions are `accounts[].plan_fee` (the
workplace plan's own yearly charge, which is neither the advisory fee nor the
funds' expense ratios), `holdings[].tax_flags.qof` (a qualified opportunity
fund deferral) and, on an annuity account, thirteen fields describing the
income the contract pays and the terms of an indexed one. All are added here as
"nothing claimed": `null` amounts, an empty payout table and `indexed_terms`
null, which is what a non-indexed contract must carry.


The supplied persona package moved 0.5.0 -> 0.9.0 in four steps. Only two of
them change an existing field; the rest add tax facts the engine's tables could
already use but nothing was asking the client for:

| Change | Schema | Why |
|---|---|---|
| `risk.tolerance` (five-level label) removed, `risk.change_vs_current` (`less`/`same`/`more`) added | 0.6.0 | a direction against the portfolio the client already holds, not an abstract label |
| `contributions.health_fsa`, `contributions.trump_account` | 0.9.0 | a salary-reduction election lowers taxable wages; 8 federal rows on the second |
| `disabled_for_state_purposes`, `service_connected_disability_rating` | 0.9.0 | 57 state disability rows and 26 disabled-veteran rows |
| `aotc_years_claimed` (filers and dependents) | 0.9.0 | the four-tax-year limit of 26 USC 25A(b)(2) |
| `household.other_state_residence_facts` | 0.9.0 | statutory residency: days in a state and a place of abode, 16 rows in 14 states |
| `tax_inputs.adoption_expenses` | 0.9.0 | the adoption credit, 4 federal rows |
| `wealth.annual_rent_paid` | 0.9.0 | renters' credits in HI, MD, MO, MT and ND |

Every field is **required** under 0.9.0, so a 0.5.0 record is invalid until all
of them are present. This program adds them with the values that claim nothing:
zero for a contribution or expense the record never stated, `null` for rent
(unknown is not zero), an empty list for other-state residence, and `false` /
`null` / `0` for the disability and education-credit facts. A real client fact
must overwrite them; they are a shape, not an answer.

`risk.change_vs_current` cannot be derived from the retired label -- "moderate"
says nothing about a direction of change -- so a record that carries the old
field is migrated to `same` and the substitution is reported. Review it.

A record is recognised by its own keys: `ci_id` means a CI snapshot, anything
else is treated as a persona.

    python -I tools/migrate_persona_records.py <file> [<file>...]
    python -I tools/migrate_persona_records.py --check <file> [<file>...]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

TARGET_VERSION = '0.9.0'
#: Added to every person record (the filer and the spouse, when present).
PERSON_FIELDS = {'disabled_for_state_purposes': False,
                 'service_connected_disability_rating': None,
                 'aotc_years_claimed': 0}
CONTRIBUTION_FIELDS = {'health_fsa': 0, 'trump_account': 0}
DEPENDENT_FIELDS = {'aotc_years_claimed': 0}
HOUSEHOLD_FIELDS = {'other_state_residence_facts': []}
TAX_INPUT_FIELDS = {'adoption_expenses': 0}
WEALTH_FIELDS = {'annual_rent_paid': None}
#: No direction can be read out of the retired five-level label.
DEFAULT_RISK_DIRECTION = 'same'


def fill(block, defaults, where, notes):
    for name, value in defaults.items():
        if name not in block:
            block[name] = value
            notes.append('%s.%s = %r' % (where, name, value))


def migrate(record):
    """Return (changed_record, notes). The record is modified in place."""
    notes = []
    if record.get('schema_version') != TARGET_VERSION:
        notes.append('schema_version %s -> %s' % (record.get('schema_version'), TARGET_VERSION))
        record['schema_version'] = TARGET_VERSION

    risk = record.get('risk')
    if isinstance(risk, dict) and 'change_vs_current' not in risk:
        retired = risk.pop('tolerance', None)
        risk['change_vs_current'] = DEFAULT_RISK_DIRECTION
        notes.append('risk.tolerance=%r removed; risk.change_vs_current=%r SUBSTITUTED, review it'
                     % (retired, DEFAULT_RISK_DIRECTION))
    elif isinstance(risk, dict):
        risk.pop('tolerance', None)

    household = record.get('household')
    if isinstance(household, dict):
        fill(household, HOUSEHOLD_FIELDS, 'household', notes)
        for owner in ('primary', 'spouse'):
            person = household.get(owner)
            if not isinstance(person, dict):
                continue
            fill(person, PERSON_FIELDS, 'household.' + owner, notes)
            contributions = person.get('contributions')
            if isinstance(contributions, dict):
                fill(contributions, CONTRIBUTION_FIELDS, 'household.%s.contributions' % owner, notes)
        for index, dependent in enumerate(household.get('dependents') or []):
            if isinstance(dependent, dict):
                fill(dependent, DEPENDENT_FIELDS, 'household.dependents[%d]' % index, notes)

    if isinstance(record.get('tax_inputs'), dict):
        fill(record['tax_inputs'], TAX_INPUT_FIELDS, 'tax_inputs', notes)
    if isinstance(record.get('wealth'), dict):
        fill(record['wealth'], WEALTH_FIELDS, 'wealth', notes)
    return record, notes


#: Added to every account. A plan fee belongs only to an employer-plan account,
#: so an unknown one is null on both limbs rather than zero.
ACCOUNT_FIELDS = {'plan_fee': {'annual_amount': None, 'rate': None}}
TAX_FLAG_FIELDS = {'qof': {'flag': False, 'deferred_gain': None, 'investment_date': None}}
#: `indexed_terms` must be null unless the annuity type is indexed, and an
#: empty `payout_rate_by_age` is the contract table nobody supplied.
ANNUITY_FIELDS = {'guaranteed_minimum_crediting_rate': None, 'premium_bonus_rate': None,
                  'annuitant': None, 'income_start_age': None, 'annual_income_amount': None,
                  'payout_option': None, 'period_certain_years': None, 'survivor_percent': None,
                  'income_cola': {'kind': None, 'fixed_rate': None},
                  'rider_rollup_rate': None, 'rider_rollup_end_age': None,
                  'payout_rate_by_age': [], 'indexed_terms': None}


def migrate_ci(record):
    """Return (changed_record, notes) for a CI snapshot. Modified in place."""
    notes = []
    if record.get('persona_schema_version') not in (None, TARGET_VERSION):
        notes.append('persona_schema_version %s -> %s'
                     % (record['persona_schema_version'], TARGET_VERSION))
        record['persona_schema_version'] = TARGET_VERSION
    for index, account in enumerate(record.get('accounts') or []):
        if not isinstance(account, dict):
            continue
        where = 'accounts[%d]' % index
        fill(account, ACCOUNT_FIELDS, where, notes)
        annuity = (account.get('account_facts') or {}).get('annuity')
        if isinstance(annuity, dict):
            fill(annuity, ANNUITY_FIELDS, where + '.account_facts.annuity', notes)
        for position, holding in enumerate(account.get('holdings') or []):
            flags = holding.get('tax_flags') if isinstance(holding, dict) else None
            if isinstance(flags, dict):
                fill(flags, TAX_FLAG_FIELDS, '%s.holdings[%d].tax_flags' % (where, position), notes)
    return record, notes



def write_lf(path, text):
    """Write with LF endings whatever the platform.

    `state_income_tax_2026.json` is hashed to produce `ruleset_id`, and the
    engine's `.gitattributes` stores it with LF. Letting the platform choose
    would make the same content hash differently on Windows and Linux.
    """
    with open(path, 'w', encoding='utf-8', newline='\n') as stream:
        stream.write(text)

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('files', nargs='+', type=Path)
    parser.add_argument('--check', action='store_true', help='report without writing')
    args = parser.parse_args(argv)

    stale = 0
    for path in args.files:
        original = path.read_text(encoding='utf-8')
        loaded = json.loads(original)
        record, notes = (migrate_ci if 'ci_id' in loaded else migrate)(loaded)
        if not notes:
            print('%s: already current' % path)
            continue
        stale += 1
        print('%s: %d change%s' % (path, len(notes), '' if len(notes) == 1 else 's'))
        for note in notes:
            print('  ' + note)
        if not args.check:
            write_lf(path, json.dumps(record, indent=2) + '\n')
    return 1 if args.check and stale else 0


if __name__ == '__main__':
    sys.exit(main())
