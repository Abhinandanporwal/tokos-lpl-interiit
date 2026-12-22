"""Load every usable state fact of the frozen TAX_DATA_FINAL package into the state rule dataset.

`tools/reconcile_current_values.py` fills an empty allowance cell only when the whole record agrees
on one reading of one document. That rule left 81 allowance cells and 50 rate-schedule cells empty
although `current_values.csv` holds an official figure for each, so the engine refused to compute
the tax of a head-of-household, married-separate or surviving-spouse filer in those states.

This tool applies the package's own stated convention ("2026 where an official 2026 document
exists, otherwise the latest earlier year, flagged", CONTEXT_AND_LIMITATIONS.md) cell by cell, with
guards that stop it putting a wrong number in:

* only `recommended` rows, never `evidence_only` or superseded ones;
* only tiers 1-6 (an official or derived-from-official source); tiers 7-9 are the tax team's
  unverified numbers and are listed, not applied;
* a cell that is conditional on who the filer is (birth year, spouse itemizing, a credit
  worksheet) is not a general allowance and is listed, not applied;
* a standard deduction already inside the starting point (federal taxable income states) is not
  needed and is not filled;
* a per-box schedule (number of age/blindness boxes checked) is accepted only if the zero-box
  amount is stated and every other amount equals the zero-box amount plus a constant step; the step
  becomes that status's age/blindness addition;
* a rate schedule is accepted only if it is one year, one document, complete, contiguous within a
  dollar, starts at zero and ends open; an older-year schedule that differs structurally from the
  state's own 2026 schedule is rejected as stale.

Every decision, applied or not, is written to `_update_log/` with its row ids, year and tier, and
every applied cell writes a note that travels with each result (`unverified_parameters`).

    python -I tools/apply_final_state_data.py             # report only
    python -I tools/apply_final_state_data.py --apply     # write the dataset
    python -I tools/apply_final_state_data.py --check     # non-zero if an applicable cell is still empty
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TABLE = ROOT / 'TAX_DATA_FINAL' / 'tax' / 'ENGINE' / 'current_values.csv'
TARGET = ROOT / 'annual_tax' / 'state_tax' / 'data' / 'state_income_tax_2026.json'
LOG = ROOT / '_update_log'
STATUSES = ('single', 'mfj', 'mfs', 'hoh', 'qss')
USABLE_TIERS = range(1, 7)          # tiers 1-6 are official or derived from official
GROUPS = {
    'standard_deduction': ('standard_deduction', 'state_standard_deduction'),
    'personal_exemption': ('personal_exemption', 'state_personal_exemption', 'personal_exemption_amount'),
}
RESTRICTIVE = ('born ', 'tier 2 ', 'tier 3 ', 'qualified exempt taxpayer', 'spouse claims',
               'spouse does not claim', 'claimed as a dependent', 'eligibility=conditional')
BOX = re.compile(r'boxes?\s+checked[^=]*=\s*(\d+)', re.I)
BRACKET = re.compile(r'bracket\s+(\d+)', re.I)


def number(text):
    try:
        return Decimal(str(text).strip())
    except Exception:
        return None


def money(value):
    value = Decimal(value)
    text = format(value.quantize(Decimal('0.000001')).normalize(), 'f')
    return text


def load_rows():
    with TABLE.open(encoding='utf-8-sig', newline='') as stream:
        rows = [r for r in csv.DictReader(stream)
                if r['recommended'] == '1' and r['evidence_only'] != '1' and not r['superseded_by']]
    index = defaultdict(list)
    for row in rows:
        index[(row['jurisdiction'], row['param'], row['filing_status'])].append(row)
    return rows, index


def rows_for(index, state, names, status):
    out = []
    for name in names:
        out += index[(state, name, status)]
    if not out:
        for name in names:
            out += index[(state, name, 'all')]
    return out


def note_once(state, prefix, note):
    notes = [n for n in state.get('unverified') or [] if not n.startswith(prefix)]
    notes.append(note)
    state['unverified'] = notes


def provenance(rows):
    years = sorted({r['tax_year'] for r in rows})
    tiers = sorted({int(r['tier']) for r in rows})
    ids = ';'.join(sorted({r['source_id'] for r in rows}))
    return years, tiers, ids


# ------------------------------------------------------------------ allowances
def decide_allowance(state_code, state, block, status, rows_all, index):
    """Return (action, amount, extra, reason, rows) for one empty allowance cell."""
    names = GROUPS[block]
    rows = rows_for(index, state_code, names, status)
    if block == 'standard_deduction':
        ded = state.get('standard_deduction') or {}
        if ded.get('model') == 'none':
            return 'skip', None, None, 'jurisdiction has no standard deduction', rows
        if ded.get('already_included_in_starting_point'):
            return 'skip', None, None, ('standard deduction is already inside the starting point '
                                        '(federal taxable income); no state amount is subtracted'), rows
    if not rows:
        return 'absent', None, None, 'TAX_DATA_FINAL has no recommended row for this cell', rows
    if block == 'personal_exemption':
        block_rec = state.get('exemptions') or {}
        if block_rec.get('per_return', True) and status == 'mfj':
            return 'skip', None, None, 'package states this per person, record per return', rows
    tiers = {int(r['tier']) for r in rows}
    if not tiers <= set(USABLE_TIERS):
        return 'reject_unverified', None, None, ('only tier %s rows (tax team, unverified)'
                                                 % sorted(tiers)), rows
    if any(m in (r['condition'] or '').lower() for r in rows for m in RESTRICTIVE):
        return 'reject_conditional', None, None, ('the figure depends on who the filer is: '
                                                  + '; '.join(sorted({(r['condition'] or '')[:70] for r in rows}))), rows
    values = {number(r['value']) for r in rows}
    if None in values:
        return 'reject_conditional', None, None, 'a value is not numeric', rows
    if len(values) == 1:
        return 'fill', values.pop(), None, None, rows
    # a status that has a "separate returns" amount and a "same return" amount (the District of
    # Columbia): the engine's married-filing-separately status is the separate-return filer
    if status == 'mfs':
        separate = [r for r in rows if 'separate return' in (r['condition'] or '').lower()
                    and 'same return' not in (r['condition'] or '').lower()]
        if len(separate) == 1 and len(rows) == 2 and any('same return' in (r['condition'] or '').lower() for r in rows):
            return 'fill', number(separate[0]['value']), None, None, separate
    # a per-box schedule
    boxed = {}
    for row in rows:
        match = BOX.search(row['condition'] or '')
        if match is None:
            return 'reject_conditional', None, None, 'several amounts with no box count to choose by', rows
        boxed[int(match.group(1))] = number(row['value'])
    if block != 'standard_deduction' or 0 not in boxed:
        return 'reject_conditional', None, None, 'a per-box schedule whose zero-box amount is not stated', rows
    ordered = sorted(boxed)
    steps = {boxed[b] - boxed[a] for a, b in zip(ordered, ordered[1:]) if b == a + 1}
    consecutive = all(b == a + 1 for a, b in zip(ordered, ordered[1:]))
    if not consecutive or len(steps) != 1:
        return 'reject_conditional', None, None, 'the per-box amounts do not step by one constant', rows
    step = steps.pop()
    published = box_addition(index, state_code, status)
    if published is not None and published != step:
        return 'reject_conditional', None, None, ('the per-box step %s disagrees with the published addition %s'
                                                  % (step, published)), rows
    return 'fill_boxes', boxed[0], step, None, rows


def box_addition(index, state_code, status):
    """The state's published addition per age or blindness box for one status, if one row states it."""
    rows = []
    for name in ('additional_standard_deduction_age65', 'additional_standard_deduction_age65_or_blind'):
        rows += [r for r in rows_for(index, state_code, (name,), status)
                 if int(r['tier']) in USABLE_TIERS and 'per box' in (r['condition'] or '').lower()]
    values = {number(r['value']) for r in rows}
    return values.pop() if len(values) == 1 else None


def allowances(data, rows_all, index):
    decisions = []
    for code, state in sorted(data['states'].items()):
        if not state['has_individual_income_tax']:
            continue
        for block, names in GROUPS.items():
            rec = state.get('standard_deduction' if block == 'standard_deduction' else 'exemptions') or {}
            amounts = rec.get('amounts') if block == 'standard_deduction' else rec.get('personal')
            if amounts is None:
                continue
            for status in STATUSES:
                if amounts.get(status) is not None:
                    continue
                action, amount, step, reason, rows = decide_allowance(code, state, block, status, rows_all, index)
                years, tiers, ids = provenance(rows)
                decisions.append({'state': code, 'block': block, 'status': status, 'action': action,
                                  'amount': None if amount is None else money(amount),
                                  'box_step': None if step is None else money(step),
                                  'years': '|'.join(years), 'tiers': '|'.join(map(str, tiers)),
                                  'source_ids': ids, 'reason': reason or ''})
    return decisions


def apply_allowances(data, decisions, index=None):
    changes = []
    boxed_states = {d['state'] for d in decisions if d['action'] == 'fill_boxes'}
    for item in decisions:
        if item['action'] not in ('fill', 'fill_boxes'):
            continue
        state = data['states'][item['state']]
        if item['block'] == 'standard_deduction':
            rec = state['standard_deduction']
            rec['amounts'][item['status']] = item['amount']
            if item['action'] == 'fill_boxes':
                by_status = rec.setdefault('age65_or_blind_by_status',
                                           {s: None for s in STATUSES})
                by_status[item['status']] = item['box_step']
        else:
            state['exemptions']['personal'][item['status']] = item['amount']
        year = item['years'].split('|')[-1]
        prefix = '%s %s: filled from' % (item['block'], item['status'])
        note_once(state, prefix,
                  '%s TAX_DATA_FINAL with the official value %s of tax year %s (tier %s, %s).%s%s'
                  % (prefix, item['amount'], item['years'], item['tiers'], item['source_ids'],
                     '' if year == '2026' else ' No 2026 figure was found, so an answer that uses '
                                              'this allowance is not 2026 law; the year travels with the result.',
                     (' The age or blindness addition per box checked is %s (the constant step of the '
                      'published per-box amounts).' % item['box_step']) if item['box_step'] else ''))
        changes.append('%s.%s.%s -> %s [%s]' % (item['state'], item['block'], item['status'],
                                                item['amount'], item['years']))
    # the statuses that already had an amount get the published per-box addition where one is stated
    for code in sorted(boxed_states):
        rec = data['states'][code]['standard_deduction']
        by_status = rec.setdefault('age65_or_blind_by_status', {s: None for s in STATUSES})
        for status in STATUSES:
            if by_status.get(status) is None and index is not None:
                published = box_addition(index, code, status)
                if published is not None:
                    by_status[status] = money(published)
                    changes.append('%s.age65_or_blind_by_status.%s -> %s (published per-box addition)'
                                   % (code, status, money(published)))
    # conditional figures stay out of the calculation but travel with every result
    for item in decisions:
        if item['action'] not in ('reject_conditional', 'reject_unverified'):
            continue
        state = data['states'][item['state']]
        prefix = '%s %s: not applied' % (item['block'], item['status'])
        note_once(state, prefix,
                  '%s: TAX_DATA_FINAL holds a figure (tax year %s, tier %s, %s) that is not applied because %s.'
                  % (prefix, item['years'], item['tiers'], item['source_ids'], item['reason']))
    return changes


# ------------------------------------------------------------------ schedules
def parse_schedules(rows):
    """{(state, status): {(year, stem): {n: {'lower','upper','rate'}}}} from ST-01 bracket rows."""
    out = defaultdict(lambda: defaultdict(lambda: defaultdict(dict)))
    for row in rows:
        if row['topic_id'] != 'ST-01' or row['param'] not in ('bracket_lower', 'bracket_upper', 'bracket_rate'):
            continue
        if row['filing_status'] not in STATUSES:
            continue
        match = BRACKET.search(row['condition'] or '')
        # A row that names no bracket is the first one: Montana prints "column 'Head of Household'"
        # for bracket 1 and "bracket 2 (over)" for the next. It counts only where no row names
        # bracket 1 explicitly (checked below).
        number_ = int(match.group(1)) if match else 0
        stem = re.sub(r'-V\d+$', '', row['source_id'])
        key = (row['jurisdiction'], row['filing_status'])
        setkey = (row['tax_year'], stem, row['tier'])
        RAW[(key, setkey)].append(row)
        slot = out[key][setkey][number_]
        if row['param'][8:] in slot:
            # two rows for one cell: harmless if they agree, ambiguous if they do not
            if number(slot[row['param'][8:]]['value']) != number(row['value']):
                slot[row['param'][8:] + '#dup'] = row
        else:
            slot[row['param'][8:]] = row
    for key, sets in out.items():
        for setkey, cells in sets.items():
            if 0 not in cells:
                continue
            if 1 not in cells:
                cells[1] = cells.pop(0)
                continue
            # an unnumbered lower bound whose value is the upper bound of bracket N-1 is bracket N's
            top = max(n for n in cells if n and 'rate' in cells[n])
            loose = cells.pop(0)
            lower = loose.get('lower')
            prior = cells.get(top - 1, {}).get('upper')
            if (lower is not None and prior is not None and 'lower' not in cells[top]
                    and number(lower['value']) == number(prior['value'])):
                cells[top]['lower'] = lower
            else:
                cells[0] = loose
                loose['#unplaced'] = True
    return out


RAW = defaultdict(list)
LOWER_TEXT = re.compile(r'(?<!not )(?:over|more than)\s*\$\s*([\d,]+)', re.I)


def keyed_by_lower(rows):
    """Bands for a schedule whose rows name each bracket by its lower bound in words.

    "Over $10,000 but not over $25,000", "band: more than $80,000, up to and including $160,000". A row
    that says "not over" / "up to and including" with no "over" / "more than" is the first bracket. The
    bracket's upper bound must agree with the next bracket's lower bound, or the set is refused.
    """
    cells = defaultdict(dict)
    for row in rows:
        text = row['condition'] or ''
        match = LOWER_TEXT.search(text)
        if match:
            start = Decimal(match.group(1).replace(',', ''))
        elif re.search(r'not over|up to and including', text, re.I):
            start = Decimal(0)
        else:
            return None, 'a row names no lower bound in words'
        slot = cells[start]
        name = row['param'][8:]
        if name in slot and number(slot[name]['value']) != number(row['value']):
            return None, 'two different rows for one bracket'
        slot[name] = row
    starts = sorted(cells)
    bands = []
    for i, start in enumerate(starts):
        cell = cells[start]
        if 'rate' not in cell:
            return None, 'the bracket starting at %s has no rate' % start
        rate = number(cell['rate']['value'])
        upper = number(cell['upper']['value']) if 'upper' in cell else None
        nxt = starts[i + 1] if i + 1 < len(starts) else None
        if nxt is None and upper is not None:
            return None, 'the last bracket has an upper bound'
        if nxt is not None and upper is not None and upper != nxt:
            return None, 'the upper bound %s does not meet the next lower bound %s' % (upper, nxt)
        if nxt is not None and upper is None:
            upper = nxt
        if 'lower' in cell and number(cell['lower']['value']) != start:
            return None, 'a lower-bound row disagrees with its own text'
        if rate is None or rate < 0 or rate >= 1:
            return None, 'a rate is not in [0, 1)'
        bands.append([money(start), None if upper is None else money(upper), money(rate)])
    if not bands or bands[0][0] != '0':
        return None, 'the schedule does not start at zero'
    return bands, None


def build_schedule(brackets):
    """Return (bands, reason). Bands are [lower, upper_or_None, rate] strings."""
    numbers = sorted(brackets)
    if numbers != list(range(1, len(numbers) + 1)):
        return None, 'bracket numbers are not 1..N'
    if any(key.endswith('#dup') or key == '#unplaced' for cell in brackets.values() for key in cell):
        return None, 'two rows claim one bracket cell, so the schedule is ambiguous'
    bands, previous_upper = [], None
    for n in numbers:
        cell = brackets[n]
        if 'rate' not in cell:
            return None, 'bracket %d has no rate' % n
        rate = number(cell['rate']['value'])
        # the first bracket of a published schedule starts at zero even when no row says so
        lower = (number(cell['lower']['value']) if 'lower' in cell
                 else (Decimal(0) if n == 1 else previous_upper))
        upper = number(cell['upper']['value']) if 'upper' in cell else None
        if rate is None or lower is None:
            return None, 'bracket %d is not numeric' % n
        if n == 1:
            if lower not in (Decimal(0), Decimal(1)):
                return None, 'first bracket does not start at 0 or 1'
            lower = Decimal(0)
        else:
            if abs(lower - previous_upper) > 1:
                return None, 'bracket %d does not follow bracket %d' % (n, n - 1)
            lower = previous_upper
        if upper is None and n != len(numbers):
            return None, 'bracket %d has no upper bound but is not last' % n
        if upper is not None and upper <= lower:
            return None, 'bracket %d upper does not exceed lower' % n
        if rate < 0 or rate >= 1:
            return None, 'bracket %d rate is outside [0, 1)' % n
        bands.append([money(lower), None if upper is None else money(upper), money(rate)])
        previous_upper = upper
    if bands[-1][1] is not None:
        return None, 'last bracket is not open-ended'
    return bands, None


def schedules(data, rows):
    parsed = parse_schedules(rows)
    decisions = []
    for code, state in sorted(data['states'].items()):
        if not state['has_individual_income_tax']:
            continue
        brackets = state.get('brackets') or {}
        for status in STATUSES:
            if brackets.get(status):
                continue
            sets = parsed.get((code, status))
            if not sets:
                continue
            best = None
            for (year, stem, tier), cells in sorted(sets.items(), key=lambda kv: (kv[0][0], -int(kv[0][2])), reverse=True):
                bands, reason = build_schedule(cells)
                if bands is None:
                    other, why = keyed_by_lower(RAW[((code, status), (year, stem, tier))])
                    if other is not None:
                        bands, reason = other, None
                if bands is None:
                    decisions.append({'state': code, 'status': status, 'action': 'reject', 'year': year, 'tier': tier,
                                      'source': stem, 'bands': None, 'reason': reason, 'derived_from': ''})
                    continue
                best = (year, stem, tier, bands)
                break
            if best is None:
                continue
            year, stem, tier, bands = best
            existing = [brackets[s] for s in STATUSES if brackets.get(s)]
            reference = brackets.get('single') or (existing[0] if existing else None)
            reason = ''
            action = 'apply'
            positive = {b[2] for b in bands if Decimal(b[2]) != 0}
            if int(tier) not in USABLE_TIERS:
                action, reason = 'reject', 'tier %s is the tax team\'s unverified numbers' % tier
            elif state.get('structure') == 'flat' and len(positive) > 1:
                action = 'reject'
                reason = ('the state is recorded as a flat tax (one positive rate) but this table has %d positive '
                          'rates (%s); the two records contradict each other and a person must decide which is right'
                          % (len(positive), ', '.join(sorted(positive))))
            elif reference is not None and bands[-1][2] != money(Decimal(reference[-1][2])):
                action = 'reject'
                reason = ('its top rate %s differs from the top rate %s of the state\'s own schedule for another '
                          'filing status; rates do not vary by filing status in this state, so one of the two '
                          'is from a different year or a different tax' % (bands[-1][2], reference[-1][2]))
            elif year != '2026' and reference is not None:
                top_new, top_old = bands[-1][2], reference[-1][2]
                if len(bands) != len(reference) or top_new != money(Decimal(top_old)):
                    action = 'reject'
                    reason = ('older-year schedule (%s) differs structurally from the state\'s own 2026 schedule '
                              '(%d bands, top rate %s against %d bands, top rate %s); loading it would put a '
                              'repealed rate table into 2026 law' % (year, len(bands), top_new, len(reference), top_old))
            decisions.append({'state': code, 'status': status, 'action': action, 'year': year, 'tier': tier,
                              'source': stem, 'bands': bands, 'reason': reason, 'derived_from': ''})
    # a schedule the dataset already holds, which the package replaces with an official 2026 one
    for code, state in sorted(data['states'].items()):
        if not state['has_individual_income_tax']:
            continue
        for status in STATUSES:
            current = (state.get('brackets') or {}).get(status)
            if not current:
                continue
            for (year, stem, tier), cells in sorted((parsed.get((code, status)) or {}).items()):
                if year != '2026' or int(tier) > 2:
                    continue            # only an official 2026 document replaces a value already held
                bands, reason = build_schedule(cells)
                if bands is None:
                    bands, reason = keyed_by_lower(RAW[((code, status), (year, stem, tier))])
                if bands is None:
                    continue
                same = [[money(Decimal(x)) if x is not None else None for x in band] for band in current]
                if same == bands:
                    continue
                if len(bands) != len(current) or len(bands) < 2:
                    decisions.append({'state': code, 'status': status, 'action': 'differs_not_replaced',
                                      'year': year, 'tier': tier, 'source': stem, 'bands': bands,
                                      'reason': ('the package schedule has %d band(s) and the record holds %d; the '
                                                 'record may fold a surtax or a lower band into its schedule, so a '
                                                 'person must decide' % (len(bands), len(current))),
                                      'derived_from': json.dumps(current)})
                    continue
                if state.get('structure') == 'flat' and len({b[2] for b in bands if Decimal(b[2]) != 0}) > 1:
                    continue
                decisions.append({'state': code, 'status': status, 'action': 'replace', 'year': year, 'tier': tier,
                                  'source': stem, 'bands': bands, 'reason': '', 'derived_from': json.dumps(current)})
    # a surviving-spouse schedule that the package's own rows say is the joint one
    for item in list(decisions):
        if item['action'] == 'reject' and item['status'] == 'qss' and item['bands']:
            state = data['states'][item['state']]
            joint = (state.get('brackets') or {}).get('mfj')
            cells = parsed.get((item['state'], 'qss'), {})
            printed = any('married filing jointly schedule' in (row['condition'] or '').lower()
                          for key in cells for row in RAW[((item['state'], 'qss'), key)])
            if joint and printed and ('structurally' in item['reason'] or 'top rate' in item['reason']):
                decisions.append({'state': item['state'], 'status': 'qss', 'action': 'apply_joint',
                                  'year': '2026', 'tier': item['tier'], 'source': item['source'],
                                  'bands': joint, 'reason': '', 'derived_from': 'mfj'})
    return decisions


def apply_schedules(data, decisions):
    changes = []
    done = set()
    for item in decisions:
        if item['action'] not in ('apply', 'apply_joint', 'replace'):
            continue
        key = (item['state'], item['status'])
        if key in done:
            continue
        done.add(key)
        state = data['states'][item['state']]
        state['brackets'][item['status']] = item['bands']
        if item['action'] == 'replace':
            note_once(state, 'rate schedule %s: replaced' % item['status'],
                      'rate schedule %s: replaced with the official 2026 schedule of TAX_DATA_FINAL (tier %s, %s); '
                      'the record held %s, which came from the project tax tables and is older or unverified.'
                      % (item['status'], item['tier'], item['source'], item['derived_from']))
            changes.append('%s.brackets.%s REPLACED -> %d bands [2026]' % (item['state'], item['status'], len(item['bands'])))
            continue
        if item['action'] == 'apply_joint':
            why = ('the package\'s own rows for this status say the surviving-spouse schedule is printed '
                   'under the married-filing-jointly schedule (an older tax year, source %s), so the state\'s 2026 '
                   'joint schedule is applied' % item['source'])
        else:
            why = ('official schedule of tax year %s (tier %s, %s)%s' % (
                item['year'], item['tier'], item['source'],
                '' if item['year'] == '2026' else '; no 2026 schedule was found, so an answer that uses it is '
                                                  'not 2026 law; the year travels with the result'))
        note_once(state, 'rate schedule %s: filled from' % item['status'],
                  'rate schedule %s: filled from TAX_DATA_FINAL, %s.' % (item['status'], why))
        changes.append('%s.brackets.%s -> %d bands [%s]' % (item['state'], item['status'], len(item['bands']), item['year']))
    return changes


# ------------------------------------------------------------------ age 65 / blindness additions
ADDITION_DEDUCTION = ('additional_standard_deduction_age65', 'additional_standard_deduction_age65_or_blind',
                      'additional_standard_deduction_aged_or_blind',
                      'additional_standard_deduction_age65_blind', 'standard_deduction_addition_age65_or_blind',
                      'age_or_blind_standard_deduction_addition', 'additional_standard_deduction_age_or_blind')
# the exemption side comes in two kinds: an amount that reduces the base (record model "amount") and a credit that
# reduces the tax (record model "credit"). A figure of one kind is never put into a record of the other.
ADDITION_EXEMPTION = ('additional_exemption_age65', 'additional_exemption_age65_or_blind', 'age65_or_blind_exemption_amount',
                      'age65_exemption_amount', 'exemption_age65_amount', 'age65_addition_amount',
                      'additional_exemption_age65_amount', 'additional_age65_exemption_amount',
                      'age65_additional_exemption_amount', 'additional_exemption_amount_age65',
                      'exemption_amount_senior_65plus', 'age_or_blindness_exemption_amount', 'senior_exemption_amount')
ADDITION_CREDIT = ('senior_exemption_credit_amount', 'credit_amount_age65')
#: conditions that make a figure something other than "this amount per box checked or person"
ADDITION_NOT_GENERAL = ('both spouses', 'one spouse', 'both are', 'no joint return',
                        'either or both', 'both taxpayers', 'footnote', 'can claim', 'only if')
#: "65 or over AND blind" is a count of boxes; "PDF prints aged and blind together" is only a remark about the printed form
AND_BLIND = re.compile(r'(65 or (over|older)|aged|age 65)\s+and\s+(is\s+)?blind(?!\s+together)', re.I)
#: a stated income test on the same allowance (Indiana's age exemption) makes it conditional
INCOME_TEST = re.compile(r'income_test|income_limit|agi_limit|magi_limit', re.I)
#: a blindness row that states a COMBINED amount (age and blind, both spouses) is not a separate blindness amount
COMBINED_NAME = ('and_blind', 'both_spouses', 'one_spouse', 'age_or_blind', 'aged_or_blind', 'age65_or_blind', 'age65_blind', 'age_blind')
#: a blindness figure that belongs to a property tax is not this state's income-tax blindness amount
NOT_INCOME_TAX = ('home', 'property', 'assessed', 'homestead')
# No staleness cutoff (user, 18 Nov 2026, matching the package's own convention): take the latest figure whatever its year and FLAG the year. An earlier version rejected anything older than 2024.


def box_count(condition):
    """Boxes (age or blindness) a printed schedule row stands for: both spouses doubles, 'and blind' doubles; None if the wording is not one of these."""
    text = (condition or '').lower()
    if any(m in text for m in ('footnote', 'can claim', 'only if', 'no joint return', 'either or both', 'per blind')):
        return None
    if not any(m in text for m in ('65 or over', 'blind', 'aged')):
        return None
    boxes = 1
    if 'both spouses' in text:
        boxes *= 2
    if AND_BLIND.search(text):
        boxes *= 2
    return boxes


def derive_box_step(rows):
    """One constant per-box addition from a published schedule (Maine: 1,650 married, 2,050 unmarried, doubling with each further box), or (None, why)."""
    steps, counts = set(), set()
    for row in rows:
        boxes = box_count(row['condition'])
        value = number(row['value'])
        if boxes is None or value is None:
            return None, 'the wording of a row is not a per-box schedule (%s)' % (row['condition'] or '')[:60]
        steps.add(value / boxes)
        counts.add(boxes)
    if len(counts) < 2:
        return None, 'one row is not a schedule (a step cannot be read from a single box count)'
    if len(steps) != 1:
        return None, 'the per-box amounts do not step by one constant'
    return steps.pop(), None


def as_status_map(value):
    """the record states the addition per status or as one scalar for every status (Illinois, Indiana)"""
    if value is None:
        return {}
    if isinstance(value, dict):
        return value
    return {status: value for status in STATUSES}


def has_income_test(index, code, params):
    """A stated income test on THIS allowance (a parameter named after one of the allowance's own names plus an income word); a test on another benefit of the state does not count."""
    return any(k[0] == code and INCOME_TEST.search(k[1]) and any(k[1].startswith(p) and k[1] != p for p in params) for k in index)


def additions(data, index):
    """Decisions for the age-65 / blindness addition of every state whose record does not hold a complete one."""
    decisions = []
    for code, state in sorted(data['states'].items()):
        if not state['has_individual_income_tax']:
            continue
        ded, exe = state.get('standard_deduction') or {}, state.get('exemptions') or {}
        if ded.get('additional_age65_or_blind') is not None:
            continue
        have_ded = as_status_map(ded.get('age65_or_blind_by_status'))
        have_exe = as_status_map(exe.get('age65_or_blind'))
        if have_ded and have_exe:
            continue
        for side, params in (('deduction', ADDITION_DEDUCTION), ('exemption', ADDITION_EXEMPTION + ADDITION_CREDIT)):
            if (side == 'deduction' and have_exe) or (side == 'exemption' and have_ded):
                continue                                   # one side only: the record states it on the other side already
            existing = have_ded if side == 'deduction' else have_exe
            per_status, years, ids, tiers, why = {}, set(), set(), set(), []
            flags = []
            year_of = {}                                   # the tax years of the rows each status's figure came from
            kind_wanted = {'amount': 'amount', 'credit': 'credit'}.get(exe.get('model')) if side == 'exemption' else None
            for status in STATUSES:
                if existing.get(status) is not None:
                    continue                               # a figure already stated for this status is never overwritten
                rows = [r for r in rows_for(index, code, params, status)]
                if side == 'exemption':
                    credit_rows = [r for r in rows if r['param'] in ADDITION_CREDIT]
                    amount_rows = [r for r in rows if r['param'] not in ADDITION_CREDIT]
                    if kind_wanted is None and rows:
                        why.append('%s: the record\'s exemption side is "%s", it cannot carry an age or blindness figure' % (status, exe.get('model')))
                        continue
                    rows = credit_rows if kind_wanted == 'credit' else amount_rows
                    if not rows and (credit_rows or amount_rows):
                        why.append('%s: the data states a %s, the record\'s exemptions are an %s'
                                   % (status, 'credit' if credit_rows else 'amount', kind_wanted))
                        continue
                dated = [int(r['tax_year']) for r in rows if r['tax_year'].isdigit()]
                if dated:
                    # the newest reading of the document: an older year is another law, not a second opinion
                    rows = [r for r in rows if r['tax_year'] == str(max(dated))]
                if not rows:
                    continue
                if not {int(r['tier']) for r in rows} <= set(USABLE_TIERS):
                    why.append('%s: only unverified rows' % status)
                    continue
                if has_income_test(index, code, params):
                    why.append('%s: the same allowance has a stated income test' % status)
                    continue
                older = [r['tax_year'] for r in rows if r['tax_year'].isdigit() and int(r['tax_year']) < 2026]
                if older:
                    flags.append('%s: tax year %s is older than 2026: applied as the latest available figure, flagged (the year travels with the result)' % (status, '/'.join(sorted(set(older)))))
                general = not any(m in (r['condition'] or '').lower() for r in rows for m in ADDITION_NOT_GENERAL)                     and not any(AND_BLIND.search(r['condition'] or '') for r in rows)
                if general:
                    values = {number(r['value']) for r in rows}
                    if len(values) != 1 or None in values:
                        why.append('%s: several different amounts' % status)
                        continue
                    amount = values.pop()
                else:
                    amount, bad = derive_box_step(rows) if side == 'deduction' else (None, 'depends on who the filer is')
                    if amount is None:
                        why.append('%s: depends on who the filer is (%s); %s' % (status, (rows[0]['condition'] or '')[:50], bad))
                        continue
                per_status[status] = amount
                year_of[status] = {r['tax_year'] for r in rows}
                years |= {r['tax_year'] for r in rows}
                ids |= {r['source_id'] for r in rows}
                tiers |= {int(r['tier']) for r in rows}
            # one count covers age and blindness, so a separate blindness amount that differs would be
            # applied wrongly to a blind filer (a blindness figure that belongs to a property tax is not one)
            for (jur, name, bstatus), blind_rows in index.items():
                if jur != code or 'blind' not in name or name in params or ('additional' not in name and 'exemption' not in name):
                    continue
                if any(m in name for m in COMBINED_NAME):
                    continue                               # a combined age-and-blind amount, not a separate blindness amount
                # only a blindness row of the SAME kind (credit or amount) and the SAME tax year as the age figure can contradict it; another year is another law
                if ('credit' in name) != (kind_wanted == 'credit'):
                    continue
                for status in list(per_status):
                    if bstatus not in (status, 'all'):
                        continue
                    newest = [r for r in blind_rows if (r['tax_year'] in year_of[status] or not r['tax_year'].isdigit())
                              and not any(m in (r['condition'] or '').lower() for m in NOT_INCOME_TAX)]
                    if any(int(r['tier']) in USABLE_TIERS and number(r['value']) != per_status[status] for r in newest):
                        why.append('%s: a separate blindness amount (%s) differs from the age amount' % (status, name))
                        per_status.pop(status)
            if not per_status and not why:
                continue
            if side == 'deduction':
                fits = ded.get('model') == 'fixed' and not ded.get('already_included_in_starting_point')
            else:
                fits = kind_wanted is not None
            action = 'fill' if per_status and fits else ('reject' if per_status or why else 'skip')
            reason = '; '.join(why + flags)
            if per_status and not fits:
                reason = ('the record has no %s side that can carry an addition (%s)'
                          % (side, (ded if side == 'deduction' else exe).get('model'))) + ('; ' + reason if reason else '')
            decisions.append({'state': code, 'block': 'age65_or_blind_' + side, 'status': ','.join(sorted(per_status)),
                              'action': action, 'amount': json.dumps({s: money(v) for s, v in per_status.items()}),
                              'box_step': '', 'years': '|'.join(sorted(years)), 'tiers': '|'.join(map(str, sorted(tiers))),
                              'source_ids': ';'.join(sorted(ids)), 'reason': reason})
    return decisions


def apply_additions(data, decisions):
    changes = []
    # 18 Nov 2026: the old two-year cutoff wrote "not applied:... more than two years older than 2026" notes. The cutoff is gone (the year is flagged instead), so those notes are obsolete and would contradict a figure now applied.
    for state in data['states'].values():
        if state.get('unverified'):
            state['unverified'] = [n for n in state['unverified']
                                   if not (n.startswith('age or blindness addition: not applied') and 'more than two years older' in n)]
    for item in decisions:
        if item['action'] != 'fill':
            continue
        state = data['states'][item['state']]
        amounts = json.loads(item['amount'])
        side = 'deduction' if item['block'].endswith('deduction') else 'exemption'
        holder, key = (state['standard_deduction'], 'age65_or_blind_by_status') if side == 'deduction' else (state['exemptions'], 'age65_or_blind')
        full = dict(as_status_map(holder.get(key)) or {s: None for s in STATUSES})
        for status in STATUSES:
            full.setdefault(status, None)
            if full[status] is None and status in amounts:         # only the statuses that had no figure
                full[status] = amounts[status]
        holder[key] = full
        note_once(state, 'age or blindness addition: filled from',
                  'age or blindness addition: filled from TAX_DATA_FINAL (tax year %s, tier %s, %s) on the %s side, '
                  'per age or blindness box checked: %s. A status with no figure states none, and a claim there is '
                  'refused.%s' % (item['years'], item['tiers'], item['source_ids'], side,
                                  ', '.join('%s %s' % kv for kv in sorted(amounts.items())),
                                  '' if '2026' in item['years'].split('|') else ' No 2026 figure was found, so an '
                                  'answer that uses it is not 2026 law; the year travels with the result.'))
        changes.append('%s.%s -> %s [%s]' % (item['state'], item['block'], item['amount'], item['years']))
    for item in decisions:
        if item['action'] == 'reject':
            note_once(data['states'][item['state']], 'age or blindness addition: not applied',
                      'age or blindness addition: not applied: %s (TAX_DATA_FINAL %s).' % (item['reason'], item['source_ids']))
    return changes


def write_csv(path, rows, fields):
    LOG.mkdir(exist_ok=True)
    with path.open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        for row in rows:
            row = dict(row)
            if isinstance(row.get('bands'), list):
                row['bands'] = json.dumps(row['bands'])
            writer.writerow(row)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args(argv)
    if not TABLE.is_file():
        raise SystemExit('the frozen tax package is not present at ' + str(TABLE))
    data = json.loads(TARGET.read_text(encoding='utf-8'))
    rows, index = load_rows()
    a_dec = allowances(data, rows, index)
    s_dec = schedules(data, rows)
    b_dec = additions(data, index)
    counts = defaultdict(int)
    for item in b_dec:
        counts['addition_' + item['action']] += 1
    for item in a_dec:
        counts['allowance_' + item['action']] += 1
    for item in s_dec:
        counts['schedule_' + item['action']] += 1
    print(' | '.join('%s %d' % kv for kv in sorted(counts.items())))
    write_csv(LOG / 'allowance_decisions.csv', a_dec,
              ['state', 'block', 'status', 'action', 'amount', 'box_step', 'years', 'tiers', 'source_ids', 'reason'])
    write_csv(LOG / 'schedule_decisions.csv', s_dec,
              ['state', 'status', 'action', 'year', 'tier', 'source', 'bands', 'reason', 'derived_from'])
    write_csv(LOG / 'addition_decisions.csv', b_dec,
              ['state', 'block', 'status', 'action', 'amount', 'years', 'tiers', 'source_ids', 'reason'])
    if args.check:
        pending = [d for d in a_dec if d['action'] in ('fill', 'fill_boxes')] + \
                  [d for d in s_dec if d['action'] in ('apply', 'apply_joint', 'replace')] + \
                  [d for d in b_dec if d['action'] == 'fill']
        return 1 if pending else 0
    if args.apply:
        before = json.dumps(data, sort_keys=False)
        changes = (apply_allowances(data, a_dec, index) + apply_schedules(data, s_dec)
                   + apply_additions(data, b_dec))
        if changes or json.dumps(data, sort_keys=False) != before:      # also when only notes changed (obsolete notes removed)
            with open(TARGET, 'w', encoding='utf-8', newline='\n') as stream:
                stream.write(json.dumps(data, indent=1, sort_keys=False) + '\n')
        print('Applied %d change%s.' % (len(changes), '' if len(changes) == 1 else 's'))
        for line in changes:
            print('  ' + line)
    return 0


if __name__ == '__main__':
    sys.exit(main())
