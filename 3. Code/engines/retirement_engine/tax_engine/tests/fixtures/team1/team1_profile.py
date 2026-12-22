"""Person 1, Delivery C: event-path profiling (P1-07). Not a unit test (no test_ prefix), run it by hand:

    python -B tests/fixtures/team1/team1_profile.py            # small, medium, large
    python -B tests/fixtures/team1/team1_profile.py 50000      # one custom size (number of events)

SYNTHETIC streams: many assets, many partial lots, frequent losses so wash-sale matching has repeated replacement
candidates. Records event/lot counts, machine, Python version, elapsed time and peak memory (tracemalloc).
"""
import platform
import random
import sys
import time
import tracemalloc
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from annual_tax.transactions import process_events          # noqa: E402


class Rules:
    def find(self, **kw):
        return [{'fact_id': kw['fact_id'], 'tax_year': 'undated'}]


def stream(n_events: int, n_assets: int, seed: int = 7):
    rng = random.Random(seed)
    held = {a: 0 for a in range(n_assets)}
    events, n_lot = [], 0
    for i in range(n_events):
        a = rng.randrange(n_assets)
        day = date(2026, 1, 1) + timedelta(days=i * 330 // n_events)
        base = {'owner_id': 'O1', 'account_id': 'A1', 'asset_id': f'X{a}', 'effective_date': day.isoformat(), 'sequence': i}
        if held[a] > 20 and rng.random() < 0.5:
            u = rng.randint(1, held[a] // 2)
            held[a] -= u
            events.append({**base, 'event_id': f'E{i}', 'event_type': 'sale', 'units': str(u), 'gross_proceeds': str(u * rng.randint(5, 60))})
        else:
            u = rng.randint(5, 40)
            held[a] += u
            n_lot += 1
            events.append({**base, 'event_id': f'E{i}', 'event_type': 'purchase', 'lot_id': f'L{n_lot}', 'units': str(u),
                           'gross_amount': str(u * rng.randint(5, 60))})
    return events


def run(n_events: int, n_assets: int):
    events = stream(n_events, n_assets)
    tracemalloc.start()
    t0 = time.perf_counter()
    res = process_events({'lots': []}, events, {'law_year': 2026}, Rules())
    elapsed = time.perf_counter() - t0
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert res.status == 'processed', res.issues[:1]
    return {'events': n_events, 'assets': n_assets, 'lots_created': sum(e['event_type'] == 'purchase' for e in events),
            'sales': len(res.realized_sales), 'lots_left': len(res.remaining_lots),
            'wash_adjusted_sales': sum(s['wash_sale_status'] == 'final_adjusted' for s in res.realized_sales),
            'seconds': round(elapsed, 3), 'peak_mb': round(peak / 1e6, 1)}


if __name__ == '__main__':
    print(f'machine: {platform.platform()} | {platform.processor()[:40]} | python {platform.python_version()}')
    sizes = [(int(sys.argv[1]), 20)] if len(sys.argv) > 1 else [(200, 5), (2000, 20), (20000, 50)]
    for n, a in sizes:
        print(run(n, a))
