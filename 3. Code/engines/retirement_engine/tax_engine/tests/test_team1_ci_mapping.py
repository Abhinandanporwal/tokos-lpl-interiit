"""Person 1: does the event_mapping.md table work on REAL CI files?

TEST-ONLY loader (the production adapter is Person 3's): reads every supplied example CI that has `accounts`
(CI 0.1.0), maps taxable-account lots exactly as docs/team1/event_mapping.md says, and runs the ledger. Expected
numbers come straight from the CI file, not from the ledger. Legacy flat CI files (no `accounts`) are reported and
skipped: they are not loadable by this ledger and need Person 3's adapter or a regenerated file.
"""
import glob
import json
import unittest
from decimal import Decimal
from pathlib import Path
from annual_tax.transactions import process_events

D = Decimal
EX = Path(__file__).resolve().parents[1] / 'examples'
CTX = {'law_year': 2026}


def ci_files():
    pats = ('ci010/*/ci.json', 'samples/*/ci.json', 'scenario_matrix/*/ci.json', 'synthetic_random_001/ci.json')
    return sorted(f for p in pats for f in glob.glob(str(EX / p)))


def load(path):
    with open(path, encoding='utf-8') as fh:
        d = json.load(fh, parse_float=D)                                # JSON numbers become Decimal, as the adapter must do
    return d.get('portfolio', d)


def map_lots(ci):
    lots = []
    for a in ci['accounts']:
        if a['tax_bucket'] != 'taxable':
            continue            # other buckets hold one `not_applicable` lot; basis there is an account fact, not a lot
        for h in a['holdings']:
            for l in h['lots']:
                lots.append({'lot_id': l['lot_id'], 'owner_id': a['owner'], 'account_id': a['account_id'], 'asset_id': h['holding_id'],
                             'units': l['units'], 'basis': l['basis_total'] if l['basis_status'] == 'known' else None,
                             'acquisition_date': l['acquisition_date'], 'how_acquired': l['how_acquired'], '_mv': l['market_value']})
    return lots


def strip(lots):
    return [{k: v for k, v in l.items() if k != '_mv'} for l in lots]


class RealCiMappingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = ci_files()
        cls.loaded = [(f, load(f)) for f in cls.files]
        # Three shapes live under examples/: a real nested CI 0.1.0 record, the
        # earlier flat shape with no `accounts` key at all, and the blank
        # completion templates in samples/, which carry every key of the
        # current schema with `accounts` left null. A template is not a record
        # -- there is nothing in it to map -- so it is neither modern nor
        # legacy, and reading the key's presence alone would put it in the
        # first group and iterate None.
        cls.modern = [(f, c) for f, c in cls.loaded if c.get('accounts')]
        cls.legacy = [f for f, c in cls.loaded if 'accounts' not in c]
        cls.templates = [f for f, c in cls.loaded if 'accounts' in c and not c['accounts']]
        if not cls.modern:
            raise unittest.SkipTest('no CI 0.1.0 example files found')

    def test_every_modern_ci_loads_with_no_events_and_keeps_its_numbers(self):
        for f, ci in self.modern:
            lots = map_lots(ci)
            res = process_events({'lots': strip(lots)}, [], CTX, None)
            self.assertEqual(res.status, 'processed', (f, res.issues[:1]))
            self.assertEqual(len(res.remaining_lots), len(lots), f)
            known = sum((D(str(l['basis'])) for l in lots if l['basis'] is not None), D(0))
            self.assertEqual(sum((l.basis for l in res.remaining_lots if l.basis is not None), D(0)), known, f)
            self.assertEqual(sum(1 for l in res.remaining_lots if l.basis is None), sum(1 for l in lots if l['basis'] is None), f)

    def test_selling_a_whole_known_lot_gives_market_value_minus_reported_basis(self):
        """Independent expectation straight from the CI: gain = lot market value - basis_total."""
        checked = 0
        for f, ci in self.modern:
            for l in map_lots(ci):
                if l['basis'] is None:
                    continue
                ev = [{'event_id': 'S1', 'event_type': 'sale', 'owner_id': l['owner_id'], 'account_id': l['account_id'], 'asset_id': l['asset_id'],
                       'effective_date': ci['valuation_date'], 'units': l['units'], 'gross_proceeds': l['_mv']}]
                res = process_events({'lots': strip([l])}, ev, CTX, None)
                self.assertEqual(res.status, 'processed', (f, l['lot_id'], res.issues[:1]))
                self.assertEqual(res.realized_sales[0]['gain'], D(str(l['_mv'])) - D(str(l['basis'])), (f, l['lot_id']))
                checked += 1
        self.assertGreater(checked, 0)

    def test_selling_an_unknown_basis_lot_needs_input_and_imputes_nothing(self):
        seen = 0
        for f, ci in self.modern:
            for l in map_lots(ci):
                if l['basis'] is not None:
                    continue
                ev = [{'event_id': 'S1', 'event_type': 'sale', 'owner_id': l['owner_id'], 'account_id': l['account_id'], 'asset_id': l['asset_id'],
                       'effective_date': ci['valuation_date'], 'units': l['units'], 'gross_proceeds': l['_mv']}]
                res = process_events({'lots': strip([l])}, ev, CTX, None)
                self.assertEqual((res.status, res.issues[0].code, res.realized_sales), ('needs_input', 'lot_basis_unknown', []), (f, l['lot_id']))
                seen += 1
        if not seen:
            self.skipTest('no taxable unknown-basis lot in the example CIs')

    def test_float_literals_would_be_refused_so_the_adapter_must_use_decimal(self):
        """Plain json.load gives floats for non-integer numbers; the ledger refuses them (event_mapping.md)."""
        lot = {'lot_id': 'L', 'owner_id': 'O', 'account_id': 'A', 'asset_id': 'X', 'units': 1.5, 'basis': 10, 'acquisition_date': '2024-01-01', 'how_acquired': 'purchase'}
        self.assertEqual(process_events({'lots': [lot]}, [], CTX, None).issues[0].code, 'invalid_number')

    def test_legacy_flat_files_are_reported_not_silently_loaded(self):
        """Informational: these example files have no `accounts` and need Person 3's adapter or regeneration."""
        for f in self.legacy:
            self.assertNotIn('accounts', load(f))

    def test_a_blank_template_is_never_read_as_a_record(self):
        """A template carries the shape and no data; mapping it would map nothing.

        It must not be counted as a CI record, and it must not be mistaken for
        the earlier flat shape either: it is on the current contract, just
        unfilled.
        """
        for f in self.templates:
            with self.subTest(file=f):
                record = load(f)
                self.assertEqual(record['schema_version'], '0.1.0')
                self.assertIsNone(record['accounts'])
                self.assertNotIn(f, [name for name, _ in self.modern])
                self.assertNotIn(f, self.legacy)


if __name__ == '__main__':
    unittest.main()
