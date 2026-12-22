"""Inventory of every usable fact in the frozen TAX_DATA_FINAL table against what the engine uses.

Answers "is any data left out?" with a list instead of a claim. For every (topic, parameter) of the
usable rows (`recommended`, not evidence-only, not superseded) it records how many rows there are,
which years and tiers they carry, and whether the engine code or its rule data names the parameter at
all. "Named" is a lower bound on use: a parameter the engine never names is certainly not computed;
a parameter it names may still be used only in part (a state allowance for some filing statuses).
The cell-level state decisions are in `allowance_decisions.csv` and `schedule_decisions.csv`.

    python -I tools/inventory_final_data.py            # writes _update_log/data_inventory.csv and prints topic totals
"""
from __future__ import annotations

import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TABLE = ROOT / 'TAX_DATA_FINAL' / 'tax' / 'ENGINE' / 'current_values.csv'
LOG = ROOT / '_update_log'
CODE_GLOBS = ('annual_tax/**/*.py', 'annual_tax/**/*.json', 'docs/team2/*.json')
TOPIC_AREAS = {
    'ST-01': 'state income tax: rates and brackets', 'ST-02': 'state income tax: deductions, exemptions, credits',
    'ST-03': 'state: capital gains treatment', 'ST-04': 'state: treatment of federal-obligation interest',
    'ST-05': 'state: retirement income treatment', 'ST-06': 'state: Social Security treatment',
    'ST-07': 'state: other', 'ST-08': 'state: other', 'ST-09': 'state: other', 'ST-10': 'state: other',
    'ST-11': 'state: other', 'ST-12': 'state: other', 'ST-13': 'state: base rules (starting point, additions)',
    'LOC-01': 'local income tax', 'RET-01': 'retirement rules', 'RET-02': 'required minimum distribution tables',
    'ANN-01': 'annuities', 'HLT-01': 'health', 'HLT-02': 'health', 'EST-01a': 'estate and gift',
}


def main():
    LOG.mkdir(exist_ok=True)
    text = ''
    for pattern in CODE_GLOBS:
        for path in ROOT.glob(pattern):
            if '__pycache__' in path.parts:
                continue
            text += path.read_text(encoding='utf-8', errors='ignore') + '\n'
    tokens = set(re.findall(r'[A-Za-z0-9_]+', text))
    cells = defaultdict(lambda: {'rows': 0, 'years': set(), 'tiers': set(), 'jur': set()})
    total = 0
    with TABLE.open(encoding='utf-8-sig', newline='') as stream:
        for row in csv.DictReader(stream):
            if row['recommended'] != '1' or row['evidence_only'] == '1' or row['superseded_by']:
                continue
            total += 1
            cell = cells[(row['topic_id'], row['param'])]
            cell['rows'] += 1
            cell['years'].add(row['tax_year'])
            cell['tiers'].add(row['tier'])
            cell['jur'].add(row['jurisdiction'])
    out = []
    by_topic = defaultdict(lambda: [0, 0, 0, 0])
    for (topic, param), cell in sorted(cells.items()):
        named = param in tokens
        out.append({'topic': topic, 'area': TOPIC_AREAS.get(topic, topic.split('-')[0]), 'param': param,
                    'usable_rows': cell['rows'], 'jurisdictions': len(cell['jur']),
                    'years': '|'.join(sorted(cell['years'])), 'tiers': '|'.join(sorted(cell['tiers'], key=int)),
                    'named_in_engine': 'yes' if named else 'no'})
        t = by_topic[topic]
        t[0] += cell['rows']
        t[1] += 1
        t[2] += cell['rows'] if named else 0
        t[3] += 0 if named else cell['rows']
    with (LOG / 'data_inventory.csv').open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(out[0]))
        writer.writeheader()
        writer.writerows(out)
    print('usable rows: %d, distinct (topic, parameter) cells: %d' % (total, len(cells)))
    print('%-10s %8s %8s %12s %14s  %s' % ('topic', 'rows', 'params', 'rows named', 'rows not named', 'area'))
    for topic, (rows, params, named, unnamed) in sorted(by_topic.items()):
        print('%-10s %8d %8d %12d %14d  %s' % (topic, rows, params, named, unnamed, TOPIC_AREAS.get(topic, '')))
    return 0


if __name__ == '__main__':
    sys.exit(main())
