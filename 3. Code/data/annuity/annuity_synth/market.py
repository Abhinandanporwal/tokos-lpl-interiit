"""Market inputs read from the team's data root (through catalogue.json data_map): Treasury nominal and real curves,
the equity index, its dividend yield, fund availability and expense ratios, the fixed-annuity rate catalogue.
Every accessor takes a date; nothing assumes a particular date."""
from __future__ import annotations

import bisect
import csv
import datetime as dt
import math
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

import numpy as np

from .config import Config, find_data_root
from . import maths


def _iso(d) -> str:
    return d.isoformat() if isinstance(d, (dt.date, dt.datetime)) else str(d)[:10]


class Market:
    def __init__(self, cfg: Config | None = None, data_root=None):
        self.cfg = cfg or Config()
        self.root = find_data_root(data_root)
        dm = self.cfg.c["data_map"]
        self.asset = self.root / dm["asset_root"]
        self.nom = self._curve(dm["nominal_curve"])
        req = set(dm["curve_required_maturities_years"])
        self.nom_dates = sorted(d for d, c in self.nom.items() if req <= set(c))
        if not self.nom_dates:
            raise ValueError("no complete nominal curve in the data")
        self.real = self._curve(dm["real_curve"])
        self.real_dates = sorted(self.real)
        ix = dm["equity_index"]
        self.index = self._series(ix["file"], ix["series_id"])
        self.index_dates = sorted(self.index)
        self._div_px, self._div = self._dividend_proxy(dm["dividend_proxy"])
        self._div_px_dates = sorted(self._div_px)

    # ------------------------------------------------------------------ loaders
    def _curve(self, spec):
        rx = re.compile(spec["maturity_regex"])
        scale = 0.01 if spec.get("unit") == "percent" else 1.0
        out = defaultdict(dict)
        with open(self.asset / spec["file"], encoding="utf-8") as f:
            for row in csv.DictReader(f):
                sid = row["series_id"]
                if not sid.startswith(spec["series_prefix"]) or not row["value"]:
                    continue
                m = rx.fullmatch(sid[len(spec["series_prefix"]):])
                if not m:
                    continue
                num = float(m.group(1).replace("_", "."))
                unit = m.group(2) if m.lastindex and m.lastindex >= 2 else "yr"
                mat = num / 12.0 if unit == "mo" else num
                out[row["date"]][mat] = float(row["value"]) * scale
        return out

    def _series(self, file, sid):
        out = {}
        with open(self.asset / file, encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if row["series_id"] == sid and row["value"]:
                    out[row["date"]] = float(row["value"])
        return out

    def _dividend_proxy(self, spec):
        px = {}
        with open(self.asset / spec["prices_file"], encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if row["product_id"] == spec["ticker"] and row["close"] and row["price_field"] == spec["price_field"]:
                    px[row["date"]] = float(row["close"])
        rows = []
        with open(self.asset / spec["distributions_file"], encoding="utf-8") as f:
            rows = [r for r in csv.DictReader(f) if r["product_id"] == spec["ticker"] and r["total_per_share"]]
        pref = spec.get("preferred_source_contains", "")
        div = {}
        for r in sorted(rows, key=lambda r: pref not in r["source_file"]):
            div.setdefault(r["ex_date"], float(r["total_per_share"]))
        return px, div

    # ------------------------------------------------------------------ accessors
    @staticmethod
    def _on_or_before(dates, d):
        i = bisect.bisect_right(dates, _iso(d))
        return dates[i - 1] if i else None

    @property
    def first_date(self):
        return self.nom_dates[0]

    @property
    def latest_date(self):
        return self.nom_dates[-1]

    def curve(self, d):
        """(date used, {maturity_years: yield}) for the last complete curve on or before d (the first curve if d is earlier)."""
        k = self._on_or_before(self.nom_dates, d) or self.nom_dates[0]
        return k, dict(self.nom[k])

    def real_curve(self, d):
        k = self._on_or_before(self.real_dates, d) or self.real_dates[0]
        return k, dict(self.real[k])

    def par(self, d, T):
        _, c = self.curve(d)
        xs = sorted(c)
        return float(np.interp(T, xs, [c[x] for x in xs]))

    @lru_cache(maxsize=4096)
    def spot(self, d):
        _, c = self.curve(d)
        return maths.bootstrap_spot({k: v for k, v in c.items() if k >= 1})

    @lru_cache(maxsize=4096)
    def real_spot(self, d):
        _, c = self.real_curve(d)
        c = dict(c)
        shortest = min(c)
        for t in range(1, int(shortest)):
            c.setdefault(float(t), c[shortest])
        return maths.bootstrap_spot(c)

    def index_level(self, d):
        k = self._on_or_before(self.index_dates, d)
        return (k, self.index[k]) if k else (None, None)

    def realised_vol(self, d, window):
        k = self._on_or_before(self.index_dates, d)
        if k is None:
            return None
        i = self.index_dates.index(k)
        if i < window:
            return None
        lv = np.log([self.index[x] for x in self.index_dates[i - window:i + 1]])
        return float(np.std(np.diff(lv), ddof=1) * math.sqrt(252))

    def dividend_yield(self, d):
        dd = dt.date.fromisoformat(_iso(d))
        lo = (dd - dt.timedelta(days=365)).isoformat()
        tot = sum(v for k, v in self._div.items() if lo < k <= _iso(d))
        pk = self._on_or_before(self._div_px_dates, d)
        if pk is None or tot == 0:
            return None
        return tot / self._div_px[pk]

    def month_starts(self, start=None, end=None):
        s = dt.date.fromisoformat(_iso(start or self.first_date))
        e = dt.date.fromisoformat(_iso(end or self.latest_date))
        d = dt.date(s.year, s.month, 1)
        out = []
        while d <= e:
            out.append(d)
            d = dt.date(d.year + d.month // 12, d.month % 12 + 1, 1)
        return out

    # ------------------------------------------------------------------ funds and fixed-annuity catalogue
    @lru_cache(maxsize=1)
    def priced_products(self):
        out = set()
        for p in self.asset.glob(self.cfg.c["data_map"]["price_files_glob"]):
            with open(p, encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    out.add(row["product_id"])
        return frozenset(out)

    @lru_cache(maxsize=1)
    def expense_ratios(self):
        dm = self.cfg.c["data_map"]
        col = dm["cost_table_expense_ratio_column"]
        scale = 0.01 if dm.get("cost_table_expense_ratio_unit") == "percent" else 1.0
        out = {}
        with open(self.root / dm["cost_table"], encoding="utf-8") as f:
            for row in csv.DictReader(f):
                v = row.get(col)
                out[row["product_id"]] = float(v) * scale if v not in (None, "") else None
        return out

    @lru_cache(maxsize=1)
    def fixed_rate_catalogue(self):
        """{term_years: [base rates]} from the fixed-annuity rate table in the data."""
        spec = self.cfg.c["data_map"]["fixed_annuity_rates"]
        scale = 0.01 if spec.get("rate_unit") == "percent" else 1.0
        out = defaultdict(list)
        with open(self.asset / spec["file"], encoding="utf-8") as f:
            for row in csv.DictReader(f):
                try:
                    out[int(row[spec["term_column"]])].append(float(row[spec["rate_column"]]) * scale)
                except (ValueError, KeyError):
                    pass
        return dict(out), spec["as_of"]

    def low_and_high_rate_dates(self, T=10):
        vals = [(self.nom[d][T], d) for d in self.nom_dates if T in self.nom[d]]
        return min(vals)[1], max(vals)[1]
