"""Read the supplied cost DATA and asset metadata, never their build programs."""
from __future__ import annotations

import csv
from datetime import date
from decimal import Decimal
import hashlib
import io
import json
from pathlib import Path
import re


class CostDataError(ValueError):
    pass


class CostCatalog:
    def __init__(self, root):
        self.root = Path(root)
        self.hashes = {}
        cost = 'annual_tax/COSTS_V2/'
        asset = 'ASSET_DATA_V2/'
        self.rules = self._index(self._read(cost + 'COST_TIERS_RULES.csv'), 'rule_id')
        self.products = self._index(self._read(cost + 'COST_TABLE_BY_PRODUCT.csv'), 'product_id')
        self.observations = self._index(self._read(cost + 'cost_observations.csv'), 'obs_id')
        self.sources = self._index(self._read(cost + 'source_register.csv'), 'source_id')
        self.assets = self._index(self._read(asset + 'PRODUCT_CATALOGUE.csv'), 'product_id')
        if set(self.assets) != set(self.products):
            raise CostDataError('Cost and asset product catalogues disagree')
        metadata = asset + ('other_tables/02_ETFs_and_mutual_funds/facts_and_metadata/'
                            'fund_metadata_SEC_all_funds__includes_fee_columns/fund_metadata.csv')
        self.fund_rows = self._read(metadata)
        self.annuity_terms = self._read(asset + '10_Annuities/facts.csv')
        parameters = 'docs/costs/parameters_2026.json'
        payload = self._bytes(parameters)
        self.parameters = json.loads(payload)
        if self.parameters['law_year'] != 2026:
            raise CostDataError('Cost parameter adapter must target 2026')
        self.data_date = date.fromisoformat(self.parameters['data_date'])
        if self.data_date.year != 2026:
            raise CostDataError('Only a 2026 cost release is supported')
        self._verify_manifest(cost + 'RELEASE_MANIFEST.csv', cost)
        self._verify_manifest(asset + 'RELEASE_MANIFEST.csv', asset)

    def _bytes(self, relative):
        payload = (self.root / relative).read_bytes()
        self.hashes[relative] = hashlib.sha256(payload).hexdigest()
        return payload

    def _read(self, relative):
        return list(csv.DictReader(io.StringIO(self._bytes(relative).decode('utf-8-sig'))))

    @staticmethod
    def _index(rows, key):
        result = {}
        for row in rows:
            if not row.get(key) or row[key] in result:
                raise CostDataError('Duplicate or missing data key: ' + key)
            result[row[key]] = row
        return result

    def _verify_manifest(self, relative, prefix):
        rows = self._read(relative)
        expected = {r['path'].replace('\\', '/'): r['sha256'] for r in rows}
        for name, digest in list(self.hashes.items()):
            if name.startswith(prefix) and name != relative:
                local = name[len(prefix):]
                if expected.get(local) != digest:
                    raise CostDataError('Source manifest mismatch: ' + name)

    @staticmethod
    def number(value):
        if value == '' or value is None:
            return None
        result = Decimal(value)
        if not result.is_finite() or result < 0:
            raise CostDataError('Invalid cost data amount')
        return result

    def rule(self, rule_id, case='base'):
        if case not in ('favours', 'base', 'against'):
            raise ValueError('Invalid cost sensitivity case')
        row = self.rules[rule_id]
        column = case + '_transition_value' if case != 'base' else 'base_value'
        return self.number(row[column])

    def reference(self, basis):
        result = []
        for key in sorted(set(re.findall(r'\b[A-Z]\d{2}\b', basis))):
            if key in self.rules:
                rule = self.rules[key]
                basis += ' ' + ' '.join(rule[k] for k in ('favours_basis', 'base_basis', 'against_basis'))
        for key in sorted(set(re.findall(r'\bO\d{3}\b', basis))):
            obs = self.observations[key]
            if obs['quote_verified_in_saved_file'] != 'yes':
                raise CostDataError('Unverified cost observation: ' + key)
            year = int(obs['document_date'][:4]) if obs['document_date'][:4].isdigit() else None
            if year is not None and year > 2026:
                raise CostDataError('Post-2026 cost observation: ' + key)
            source = self.sources[obs['source_id']]
            result.append({'observation_id': key, 'source_id': obs['source_id'],
                           'source_year': year, 'latest_earlier_source': year is not None and year < 2026,
                           'value_kind': obs['value_kind'], 'url': source['url'],
                           'locator': obs['locator'], 'quote': obs['quote']})
        return result

    def product(self, product_id):
        if product_id not in self.products:
            raise CostDataError('Unknown asset/cost product identifier')
        row = self.products[product_id]
        if self.assets[product_id]['excluded_product'] == 'yes' or row['instrument_kind'] in (
                'price_series_not_tradable', 'duplicate_listing_of_IVV'):
            raise CostDataError('Excluded, duplicate or non-tradable product')
        return row

    def fund_metadata(self, product_id):
        candidates = []
        for row in self.fund_rows:
            if row['ticker'] != product_id or not row['effective_date']:
                continue
            day = date.fromisoformat(row['effective_date'])
            if day <= self.data_date:
                candidates.append((day, row))
        if not candidates:
            return None
        latest = max(day for day, _ in candidates)
        rows = [r for day, r in candidates if day == latest]
        if len(rows) != 1:
            raise CostDataError('Ambiguous latest fund metadata')
        return dict(rows[0])

    def class_product(self, product_id, asset_class):
        """Explicit caller classification for an asset outside the price catalogue."""
        mapping = {'stock': ('us_stock', 'T01', 'P03'),
                   'individual_bond': ('individual_bond', 'T05', 'P05'),
                   'etf': ('etf', 'T03', 'P02'),
                   'mutual_fund': ('mutual_fund', 'T04', 'P04'),
                   'crypto_spot': ('crypto_spot', None, 'P06')}
        if asset_class not in mapping:
            raise CostDataError('No cost rule for the supplied asset class')
        kind, ticket, spread = mapping[asset_class]
        row = {'product_id': product_id, 'instrument_kind': kind, 'on_proposed_list': 'no',
               'can_be_held_in_lpl_sam': 'no' if kind == 'crypto_spot' else 'yes',
               'sam_trade_charge_rule': ticket or '', 'sam_trade_charge_basis': ticket or '',
               'spread_rule': spread, 'spread_basis': spread,
               'spread_status': ('not_applicable' if spread == 'P04' else 'no_source_not_charged'
                                 if spread in ('P05', 'P06') else 'ASSUMPTION_class_rule'),
               'expense_ratio_status': 'unknown' if kind in ('etf', 'mutual_fund') else 'not applicable',
               'expense_ratio_percent_INFO_ONLY_do_not_charge': '',
               'front_load_reported_fraction': '', 'redemption_fee_reported_fraction': ''}
        for case in ('favours', 'base', 'against'):
            row['sam_trade_charge_usd_' + case] = '' if ticket is None else str(self.rule(ticket, case))
            value = self.rule(spread, case)
            row['spread_full_percent_' + case] = '' if value is None else str(value)
            row['exchange_fee_percent_per_leg_' + case] = str(self.rule('X06', case)) if kind == 'crypto_spot' else ''
        return row

    def snapshot(self):
        digest = hashlib.sha256(json.dumps(self.hashes, sort_keys=True).encode('utf-8')).hexdigest()
        return {'law_year': 2026, 'cost_data_date': self.data_date.isoformat(),
                'snapshot_id': 'cost-2026-' + digest,
                'files_sha256': dict(sorted(self.hashes.items())),
                'convention': '2026 release for all event years; prior-source dates and assumptions retained.'}
