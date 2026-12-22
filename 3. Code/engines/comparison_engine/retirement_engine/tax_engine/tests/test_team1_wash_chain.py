"""Person 1: KNOWN LIMITATION, a loss created only by an earlier wash-sale basis adjustment is not checked for its own wash sale.

Found by hand-checking the manual test kit (manual_test/cases/A_events). Sale S2 loses 1800 and 30 of its 60 units are re-bought (P1),
so 900 moves into the basis of lot BBB-2. Selling 20 units of BBB-2 later (S3) then shows a loss of 300 that did not exist on the first
pass. The ledger analyses wash sales once, on the first pass (raw basis), so a re-buy near S3 is ignored and the loss is fully allowed
(tax understated; the label is also "not_applicable_no_loss").

An attempted fix (repeat run + analysis until the matches stop changing) was REJECTED and reverted: in a throwaway fuzz of 3,000 dense
random batches about 10% never settled, because a lot that is a replacement for one sale may also have been sold earlier, so adjusting
its basis changes that earlier sale's loss (a feedback loop that only converges asymptotically). A correct fix needs a chronological,
incremental design and its own review. Until then the hand-worked expectations below are marked expectedFailure: they document what the
answer SHOULD be and will start failing (as "unexpected success") the day someone fixes it, which is the signal to update the docs.

Expected values below are worked by hand:
  S2: loss 1800, 30 of 60 units replaced -> disallowed 1800 x 30/60 = 900, adjusted -900; BBB-2 basis 1500 + 900 = 2400 (80 per unit).
  S3: sell 20 of BBB-2 for 1300: basis 2400 x 20/30 = 1600, loss 300.
  With P2 (10 units bought 9 days after S3): 10 of 20 units replaced -> disallowed 300 x 10/20 = 150, adjusted -150;
      BBB-3 basis 600 + 150 = 750, and its start date is that of the shares sold (2025-01-10) because all 10 units replace them.
  Basis conservation: opening 5000 + 8000 + 6000 = 19000; purchases 1500 + 600 = 2100; basis sold 9000 + 6000 + 1600 = 16600;
      loss moved into lots 900 + 150 = 1050; 19000 + 2100 - 16600 + 1050 = 5550 = remaining 4000 (AAA-2) + 800 (BBB-2) + 750 (BBB-3).
"""
import unittest
from decimal import Decimal

from annual_tax.distributions import CAP_GAIN_DIVIDEND_RULES
from annual_tax.lot_ledger import HOLDING_RULES
from annual_tax.transactions import process_events
from annual_tax.wash_sales import WASH_RULES

D = Decimal
CTX = {'event_year': 2026, 'law_year': 2026}


class Rules:
    ids = set(HOLDING_RULES + WASH_RULES + CAP_GAIN_DIVIDEND_RULES)

    def find(self, **kw):
        return [{'fact_id': kw['fact_id'], 'tax_year': 'undated'}] if kw.get('fact_id') in self.ids else []


def lot(lot_id, asset, units, basis, date):
    return {'lot_id': lot_id, 'owner_id': 'me', 'account_id': 'brk', 'asset_id': asset, 'units': units, 'basis': basis,
            'acquisition_date': date, 'how_acquired': 'purchase'}


def sale(event_id, asset, date, units, proceeds):
    return {'event_id': event_id, 'event_type': 'sale', 'owner_id': 'me', 'account_id': 'brk', 'asset_id': asset,
            'effective_date': date, 'units': units, 'gross_proceeds': proceeds}


def buy(event_id, asset, date, lot_id, units, amount):
    return {'event_id': event_id, 'event_type': 'purchase', 'owner_id': 'me', 'account_id': 'brk', 'asset_id': asset,
            'effective_date': date, 'lot_id': lot_id, 'units': units, 'gross_amount': amount}


OPENING = {'lots': [lot('AAA-1', 'AAA', '100', '5000', '2023-03-15'), lot('AAA-2', 'AAA', '100', '8000', '2026-02-10'),
                    lot('BBB-1', 'BBB', '60', '6000', '2025-01-10')]}
BASE = [sale('S1', 'AAA', '2026-06-01', '150', '18000'), sale('S2', 'BBB', '2026-09-10', '60', '4200'),
        buy('P1', 'BBB', '2026-09-25', 'BBB-2', '30', '1500'), sale('S3', 'BBB', '2026-12-01', '20', '1300')]


def run(extra=()):
    result = process_events(OPENING, BASE + list(extra), CTX, Rules())
    assert result.status == 'processed', result.issues
    return {s['event_id']: s for s in result.realized_sales}, {l.lot_id: l for l in result.remaining_lots}, result


class WashChainTests(unittest.TestCase):
    """Tests marked expectedFailure state the correct hand answer; the others describe behaviour that is already right and must not change."""

    @unittest.expectedFailure      # known limitation, see the module docstring
    def test_a_rebuy_after_the_second_generation_loss_disallows_half_of_it(self):
        sales, lots, result = run([buy('P2', 'BBB', '2026-12-10', 'BBB-3', '10', '600')])
        self.assertEqual((sales['S2']['disallowed_loss'], sales['S2']['adjusted_gain']), (D(900), D(-900)))
        self.assertEqual((sales['S3']['gain'], sales['S3']['disallowed_loss'], sales['S3']['adjusted_gain']), (D(-300), D(150), D(-150)))
        self.assertEqual(sales['S3']['wash_sale_status'], 'final_adjusted')
        self.assertEqual((lots['BBB-3'].units, lots['BBB-3'].basis), (D(10), D(750)))
        self.assertEqual(str(lots['BBB-3'].holding_start), '2025-01-10')
        self.assertEqual((lots['BBB-2'].units, lots['BBB-2'].basis), (D(10), D(800)))

    @unittest.expectedFailure      # known limitation, see the module docstring
    def test_basis_is_conserved_through_the_chain(self):
        _, lots, _ = run([buy('P2', 'BBB', '2026-12-10', 'BBB-3', '10', '600')])
        self.assertEqual(sum(l.basis for l in lots.values()), D(5550))
        self.assertEqual({k: v.basis for k, v in lots.items()}, {'AAA-2': D(4000), 'BBB-2': D(800), 'BBB-3': D(750)})

    @unittest.expectedFailure      # known limitation, see the module docstring
    def test_without_a_rebuy_the_loss_is_allowed_and_labelled_as_a_checked_loss(self):
        sales, _, _ = run()
        self.assertEqual((sales['S3']['gain'], sales['S3']['disallowed_loss'], sales['S3']['adjusted_gain']), (D(-300), D(0), D(-300)))
        self.assertEqual(sales['S3']['wash_sale_status'], 'final_no_wash')            # it is a loss that was checked, not "no loss"

    def test_a_rebuy_outside_the_thirty_day_window_changes_nothing(self):
        sales, lots, _ = run([buy('P2', 'BBB', '2027-01-05', 'BBB-3', '10', '600')])       # 35 days after S3
        self.assertEqual(sales['S3']['disallowed_loss'], D(0))
        self.assertEqual(lots['BBB-3'].basis, D(600))

    def test_the_chain_is_stable_when_run_twice(self):
        extra = [buy('P2', 'BBB', '2026-12-10', 'BBB-3', '10', '600')]
        self.assertEqual(run(extra)[2].to_dict(), run(extra)[2].to_dict())

    def test_a_single_generation_wash_sale_is_unchanged(self):
        sales, lots, _ = run()
        self.assertEqual((sales['S2']['disallowed_loss'], lots['BBB-2'].basis), (D(900), D(800)))     # 2400 less the 1600 sold with S3


if __name__ == '__main__':
    unittest.main()
