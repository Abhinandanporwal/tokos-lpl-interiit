"""Person 3: the manual test kit (tools/manual_check.py, manual_test/cases) is itself tested.

Variants below edit a pristine case and lock a hand-worked answer. Every expected number was worked by hand (arithmetic in
manual_test/VARIANTS.md) before the engine was run; none was produced by the engine. The pristine cases are never edited here
(work happens in a temporary copy); users edit manual_test/my_cases.
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('manual_check', ROOT / 'tools' / 'manual_check.py')
kit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kit)
PRISTINE = ROOT / 'manual_test' / 'cases'


def run_kit(*args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = kit.main(list(args))
    return code, out.getvalue()


def statuses(text):
    """stage number -> status word, from the report lines like '[OK]   3. SALES...'."""
    return {int(m.group(2)): m.group(1) for m in re.finditer(r'^\[(OK|DIFF|UNLOCKED|BLOCKED|SKIP)\]\s+(\d+)\.', text, re.M)}


class Variant:
    """A temporary copy of a pristine case with edits applied and the locks replaced by hand-worked values."""

    def __init__(self, name, test):
        self.dir = Path(tempfile.mkdtemp())
        test.addCleanup(shutil.rmtree, self.dir, True)
        for f in (PRISTINE / name).iterdir():
            if f.suffix == '.json':
                shutil.copy(f, self.dir / f.name)

    def edit(self, filename, fn):
        path = self.dir / filename
        doc = json.loads(path.read_text(encoding='utf-8'))
        fn(doc)
        path.write_text(json.dumps(doc, indent=1), encoding='utf-8')
        return self

    def lock(self, stages):
        (self.dir / 'locks.json').write_text(json.dumps({'tolerance': '0', 'stages': stages}), encoding='utf-8')
        return self

    def run(self, *extra):
        return run_kit(str(self.dir), *extra)


def event(case, event_id):
    return next(e for e in case['events'] if e['event_id'] == event_id)


class PristineCases(unittest.TestCase):
    def test_case_b_passes_every_hand_worked_lock(self):
        code, text = run_kit(str(PRISTINE / 'B_persona_ci'))
        self.assertEqual(code, 0, text[-900:])
        st = statuses(text)
        for stage, status in st.items():
            self.assertEqual(status, {5: 'UNLOCKED'}.get(stage, 'OK'), f'stage {stage}')       # stage 5: Case B has no IRA or annuity event

    def test_case_a_matches_every_hand_worked_lock_except_one_known_engine_gap(self):
        """The unedited Case A shows exactly ONE difference: S3's wash-sale label. S3's loss exists only because of an earlier
        wash-sale basis adjustment, and the engine does not check such a loss for its own wash sale (manual_test/FINDINGS.md).
        If the engine is ever fixed this test fails: then update FINDINGS.md and the expectation here."""
        code, text = run_kit(str(PRISTINE / 'A_events'))
        self.assertEqual(code, 1)
        st = statuses(text)
        for stage, status in st.items():
            self.assertEqual(status, {1: 'SKIP', 3: 'DIFF'}.get(stage, 'OK'), f'stage {stage}')
        self.assertEqual(text.count('<-- DIFF'), 1)
        self.assertIn('you expected final_no_wash', text)
        self.assertIn('Locked values checked: 91   matched: 90   different: 1', text)           # every number, including the tax, matches


class HandWorkedVariantsA(unittest.TestCase):
    def test_v1_no_wash_sale(self):
        v = Variant('A_events', self).edit('case.json', lambda c: c.update(events=[e for e in c['events'] if e['event_id'] not in ('P1', 'S3')]))
        v.lock({
            'sales': {'S2:BBB-1': {'gain': '-1800', 'disallowed_loss': '0', 'adjusted_gain': '-1800', 'wash_status': 'final_no_wash'}},
            'remaining_lots': {'AAA-2': {'units': '50', 'basis': '4000'}},
            'netting': {'all': {'short_net': '1990', 'long_net': '5180', 'net_capital': '7170', 'preferential_gain': '5180', 'ordinary_gain': '1990', 'loss_deduction': '0'}},
            'tax': {'all': {'adjusted_gross_income': '113720', 'taxable_income': '97620', 'ordinary_taxable_income': '92040',
                            'preferential_taxable_income': '5580', 'regular_tax': '15797.80', 'bounded_federal_tax': '15797.80'}}})
        code, text = v.run()
        self.assertEqual(code, 0, text[-900:])

    def test_v2_low_income_uses_the_zero_percent_zone(self):
        v = Variant('A_events', self).edit('case.json', lambda c: c['household']['income'].update(noncapital_income='30000'))
        v.lock({'tax_facts': {'income': {'noncapital_income': '36550'}},
                'tax': {'all': {'adjusted_gross_income': '44320', 'taxable_income': '28220', 'ordinary_taxable_income': '22040',
                                'preferential_taxable_income': '6180', 'regular_tax': '2396.80', 'bounded_federal_tax': '2396.80'}}})
        code, text = v.run()
        self.assertEqual(code, 0, text[-900:])

    def test_v3_prior_short_term_carryover_offsets_gains(self):
        v = Variant('A_events', self).edit('case.json', lambda c: c['household']['prior_carryovers'].update(short='5000'))
        v.lock({'netting': {'all': {'short_net': '-3010', 'long_net': '5780', 'net_capital': '2770', 'preferential_gain': '2770',
                                    'ordinary_gain': '0', 'loss_deduction': '0', 'carryover_short': '0', 'carryover_long': '0'}},
                'tax': {'all': {'adjusted_gross_income': '109320', 'taxable_income': '93220', 'ordinary_taxable_income': '90050',
                                'preferential_taxable_income': '3170', 'regular_tax': '14998.50', 'bounded_federal_tax': '14998.50'}}})
        code, text = v.run()
        self.assertEqual(code, 0, text[-900:])

    def test_v4_net_loss_over_the_limit_gives_a_carryover(self):
        v = Variant('A_events', self).edit('case.json', lambda c: event(c, 'S1').update(gross_proceeds='3000'))
        v.lock({'sales': {'S1:AAA-1': {'gain': '-3020', 'term': 'long_term', 'adjusted_gain': '-3020', 'wash_status': 'final_no_wash'},
                          'S1:AAA-2': {'gain': '-3010', 'term': 'short_term', 'adjusted_gain': '-3010', 'wash_status': 'final_no_wash'}},
                'netting': {'all': {'short_net': '-3010', 'long_net': '-4220', 'net_capital': '-7230', 'preferential_gain': '0', 'ordinary_gain': '0',
                                    'loss_deduction': '3000', 'carryover_short': '10', 'carryover_long': '4220'}},
                'tax': {'all': {'adjusted_gross_income': '103550', 'taxable_income': '87450', 'ordinary_taxable_income': '87050',
                                'preferential_taxable_income': '400', 'regular_tax': '13923', 'bounded_federal_tax': '13923'}}})
        code, text = v.run()
        self.assertEqual(code, 0, text[-900:])

    def test_v5_net_investment_income_tax_follows_the_attestation(self):
        def change(c):
            c['household']['income']['noncapital_income'] = '200000'
            c['household']['niit'] = {'applicability': 'applies', 'magi': '214320', 'investment_income': '8000', 'source_id': 'my-niit'}
        v = Variant('A_events', self).edit('case.json', change)
        v.lock({'tax': {'all': {'adjusted_gross_income': '214320', 'taxable_income': '198220', 'ordinary_taxable_income': '192040',
                                'preferential_taxable_income': '6180', 'regular_tax': '39614.60', 'niit': '304', 'bounded_federal_tax': '39918.60'}}})
        code, text = v.run()
        self.assertEqual(code, 0, text[-900:])

    def test_v6_selling_more_than_held_is_refused_and_later_stages_are_blocked(self):
        v = Variant('A_events', self).edit('case.json', lambda c: event(c, 'S1').update(units='250'))      # only 200 AAA units exist
        v.lock({'outcome': {'all': {'status': 'needs_input', 'ledger_status': 'invalid', 'blocking_issue_codes': ['ledger_not_processed'],
                                    'ledger_issue_codes': ['insufficient_units']}}})
        code, text = v.run()
        self.assertEqual(code, 0, text[-900:])                       # a correct refusal counts as a working part
        st = statuses(text)
        self.assertEqual([st[n] for n in (3, 4, 5, 6, 7, 8, 9)], ['BLOCKED'] * 7)
        self.assertEqual(st[10], 'OK')

    def test_v7_chained_wash_sale_known_gap_hand_answer_differs_from_the_engine(self):
        """A re-buy 9 days after S3 should disallow half of S3's 300 loss (hand answer). The engine currently disallows nothing
        (known limitation, manual_test/FINDINGS.md), so the kit must report the difference. If this starts passing the engine was fixed."""
        def add(c):
            c['events'].append({'event_id': 'P2', 'event_type': 'purchase', 'owner_id': 'me', 'account_id': 'brk', 'asset_id': 'BBB',
                                'effective_date': '2026-12-10', 'lot_id': 'BBB-3', 'units': '10', 'gross_amount': '600'})
        v = Variant('A_events', self).edit('case.json', add)
        # hand answer: disallowed 300 x 10/20 = 150; adjusted -150; BBB-3 basis 600 + 150 = 750; long net 6980 - 900 - 150 = 5930
        v.lock({'sales': {'S3:BBB-2': {'gain': '-300', 'disallowed_loss': '150', 'adjusted_gain': '-150'}},
                'remaining_lots': {'BBB-3': {'units': '10', 'basis': '750'}},
                'netting': {'all': {'long_net': '5930'}}})
        code, text = v.run()
        self.assertEqual(code, 1)
        st = statuses(text)
        self.assertEqual((st[3], st[6], st[8]), ('DIFF', 'DIFF', 'DIFF'))
        self.assertIn('you expected 150', text)

    def test_v8_return_of_capital_makes_the_record_unsupported_and_income_unknown(self):
        def add(c):
            c['events'].append({'event_id': 'D2', 'event_type': 'distribution', 'owner_id': 'me', 'account_id': 'brk', 'asset_id': 'AAA',
                                'effective_date': '2026-11-10', 'tax_bucket': 'taxable',
                                'components': [{'character': 'return_of_capital', 'amount': '100'}]})
        v = Variant('A_events', self).edit('case.json', add)
        v.lock({'income': {'D2:no_character': {'inclusion_status': 'unsupported', 'reason': 'character_not_modelled'}},
                'tax_facts': {'income': {'noncapital_income': 'NULL'}},               # income cannot be stated, so it is null, never zero
                'outcome': {'all': {'status': 'needs_input'}}})
        code, text = v.run()
        self.assertEqual(code, 0, text[-900:])
        self.assertEqual(statuses(text)[9], 'BLOCKED')                                 # no tax figure is produced

    def test_v9_a_replacement_lot_only_partly_matched_blocks_the_tax_figure(self):
        def bigger_rebuy(c):
            for e in c['events']:
                if e['event_id'] == 'P1':
                    e.update(units='80', gross_amount='4000')
        v = Variant('A_events', self).edit('case.json', bigger_rebuy)
        # hand: 80 units re-bought >= 60 sold, so the whole 1800 loss is disallowed (adjusted 0); but only 60 of the 80 units replace the
        # sold shares, so the engine cannot state a holding period for the lot and refuses a tax figure.
        v.lock({'sales': {'S2:BBB-1': {'disallowed_loss': '1800', 'adjusted_gain': '0', 'wash_status': 'final_adjusted'}},
                'outcome': {'all': {'status': 'needs_input', 'blocking_issue_codes': ['term_not_established']}}})
        code, text = v.run()
        self.assertEqual(code, 0, text[-900:])
        st = statuses(text)
        self.assertEqual([st[n] for n in (7, 8, 9)], ['BLOCKED'] * 3)


class HandWorkedVariantsB(unittest.TestCase):
    def test_v1_second_sale_loses_money_tax_unchanged_but_carryover_grows(self):
        v = Variant('B_persona_ci', self).edit('case.json', lambda c: event(c, 'B2').update(gross_proceeds='20000'))
        v.lock({'sales': {'B2:A_NEW_H1_L2': {'gain': '-4000', 'adjusted_gain': '-4000', 'term': 'long_term'}},
                'netting': {'all': {'long_net': '-14000', 'loss_deduction': '3000', 'carryover_short': '0', 'carryover_long': '11000'}},
                'tax': {'all': {'adjusted_gross_income': '131250', 'taxable_income': '115150', 'bounded_federal_tax': '20144'}}})
        code, text = v.run()
        self.assertEqual(code, 0, text[-900:])

    def test_v2_lower_earned_income_in_the_persona(self):
        def lower(p):
            p['household']['primary']['earned_income']['annual_gross'] = 40000
        v = Variant('B_persona_ci', self).edit('persona.json', lower)
        v.lock({'tax_facts': {'income': {'noncapital_income': '41250'}},
                'tax': {'all': {'adjusted_gross_income': '38250', 'taxable_income': '22150', 'ordinary_taxable_income': '21150',
                                'preferential_taxable_income': '1000', 'regular_tax': '2290', 'bounded_federal_tax': '2290'}}})
        code, text = v.run()
        self.assertEqual(code, 0, text[-900:])

    def test_v3_event_before_the_snapshot_is_blocked(self):
        v = Variant('B_persona_ci', self).edit('case.json', lambda c: event(c, 'B1').update(effective_date='2026-11-05'))
        v.lock({'inputs': {'all': {'structurally_valid': True, 'blocking_issue_codes': ['event_not_after_snapshot']}},
                'outcome': {'all': {'status': 'needs_input', 'blocking_issue_codes': ['event_not_after_snapshot']}}})
        code, text = v.run()
        self.assertEqual(code, 0, text[-900:])
        st = statuses(text)
        self.assertEqual([st[n] for n in (7, 8, 9)], ['BLOCKED'] * 3)

    def test_v4_replacement_lot_bought_outside_the_window_means_no_wash_sale(self):
        def move(ci):
            ci['accounts'][0]['holdings'][0]['lots'][1]['acquisition_date'] = '2026-09-15'
        v = Variant('B_persona_ci', self).edit('ci.json', move)
        v.lock({'sales': {'B1:A_NEW_H1_L1': {'gain': '-20000', 'disallowed_loss': '0', 'adjusted_gain': '-20000', 'wash_status': 'final_no_wash'},
                          'B2:A_NEW_H1_L2': {'allocated_basis': '20000', 'gain': '10000', 'term': 'short_term'}},
                'remaining_lots': {'A_NEW_H1_L2': {'units': '30', 'basis': '30000'}},
                'netting': {'all': {'short_net': '10000', 'long_net': '-20000', 'net_capital': '-10000', 'preferential_gain': '0',
                                    'loss_deduction': '3000', 'carryover_short': '0', 'carryover_long': '7000'}},
                'tax': {'all': {'adjusted_gross_income': '131250', 'bounded_federal_tax': '20144'}}})
        code, text = v.run()
        self.assertEqual(code, 0, text[-900:])


class KitBehaviour(unittest.TestCase):
    def test_a_wrong_lock_is_a_difference_with_exit_code_1(self):
        v = Variant('A_events', self).lock({'tax': {'all': {'bounded_federal_tax': '15000'}}})
        code, text = v.run()
        self.assertEqual(code, 1)
        self.assertIn('you expected 15000', text)
        self.assertIn('FIRST DIFFERENCE: stage "tax"', text)

    def test_a_locked_row_missing_from_the_output_is_a_difference(self):
        v = Variant('A_events', self).lock({'sales': {'S9:NOPE': {'gain': '1'}}})
        code, text = v.run()
        self.assertEqual(code, 1)
        self.assertIn('ROW IS MISSING', text)

    def test_no_locks_means_nothing_verified(self):
        v = Variant('A_events', self).lock({})
        code, text = v.run()
        self.assertEqual(code, 3)
        self.assertIn('NOTHING VERIFIED', text)

    def test_unknown_stage_or_field_in_the_locks_is_a_configuration_error(self):
        code, text = Variant('A_events', self).lock({'taxes': {'all': {'x': '1'}}}).run()
        self.assertEqual(code, 2)
        self.assertIn('unknown stage', text)
        code, text = Variant('A_events', self).lock({'tax': {'all': {'tax_total': '1'}}}).run()
        self.assertEqual(code, 2)
        self.assertIn('unknown field', text)

    def test_null_means_not_locked_and_the_string_NULL_means_must_be_empty(self):
        code, _ = Variant('A_events', self).lock({'tax': {'all': {'bounded_federal_tax': None, 'regular_tax': '15887.80'}}}).run()
        self.assertEqual(code, 0)
        code, text = Variant('A_events', self).lock({'tax': {'all': {'bounded_federal_tax': 'NULL'}}}).run()
        self.assertEqual(code, 1)

    def test_stage_switches(self):
        v = Variant('A_events', self)
        code, text = v.run('--only', 'tax,netting')
        self.assertEqual(code, 0)
        st = statuses(text)
        self.assertEqual((st[8], st[9], st[3], st[1]), ('OK', 'OK', 'SKIP', 'SKIP'))
        code, text = v.run('--skip', 'sales')
        self.assertEqual(statuses(text)[3], 'SKIP')
        code, text = v.run('--only', 'nonsense')
        self.assertEqual(code, 2)

    def test_numbers_compare_by_value_not_text(self):
        v = Variant('A_events', self).lock({'tax': {'all': {'bounded_federal_tax': '15887.8', 'regular_tax': '15887.800000'}}})
        self.assertEqual(v.run()[0], 0)

    def test_reset_works_in_a_temporary_working_folder(self):
        """Uses a temporary 'my_cases' so the suite never depends on, or touches, the user's own working copies."""
        from unittest import mock
        work = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, work, True)
        with mock.patch.object(kit, 'WORKING', work):
            self.assertEqual(run_kit('--reset', 'A_events')[0], 0)                       # first time: creates it
            mine = work / 'A_events'
            self.assertEqual(sorted(f.name for f in mine.iterdir()), sorted(f.name for f in (PRISTINE / 'A_events').iterdir()))
            (mine / 'case.json').write_text('{"edited": true}', encoding='utf-8')
            code, text = run_kit('--reset', 'A_events')
            self.assertEqual(code, 2)                                                    # refuses to overwrite edits
            self.assertIn('--yes', text)
            self.assertEqual((mine / 'case.json').read_text(encoding='utf-8'), '{"edited": true}')
            self.assertEqual(run_kit('--reset', 'A_events', '--yes')[0], 0)
            self.assertEqual((mine / 'case.json').read_bytes(), (PRISTINE / 'A_events' / 'case.json').read_bytes())
            self.assertEqual(run_kit('B_persona_ci')[0], 2)                              # a bare name that was never created: a clear error
            self.assertEqual(run_kit('--reset', 'no_such_case')[0], 2)

    def test_locks_in_a_blocked_stage_are_counted_as_differences(self):
        v = Variant('A_events', self).edit('case.json', lambda c: event(c, 'S1').update(units='250'))
        v.lock({'outcome': {'all': {'status': 'needs_input'}}, 'sales': {'S1:AAA-1': {'gain': '6980'}}})       # sales is BLOCKED: this lock cannot be checked
        code, text = v.run()
        self.assertEqual(code, 1)
        self.assertIn('could NOT be checked', text)
        self.assertIn('counted as differences', text)

    def test_locking_the_inputs_stage_in_events_mode_is_a_configuration_error(self):
        code, text = Variant('A_events', self).lock({'inputs': {'all': {'structurally_valid': True}}}).run()
        self.assertEqual(code, 2)
        self.assertIn('persona_ci mode', text)

    def test_the_kit_offers_no_way_to_copy_engine_output_into_the_locks(self):
        source = (ROOT / 'tools' / 'manual_check.py').read_text(encoding='utf-8')
        self.assertNotIn("'--lock'", source)
        self.assertNotIn("'--freeze'", source)
        self.assertNotIn("'--autolock'", source)
        self.assertNotIn("write_text(json.dumps(locks", source)


if __name__ == '__main__':
    unittest.main()
