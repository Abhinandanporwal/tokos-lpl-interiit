"""Offline, text-first policy access; never executes supplied archived programs.

v3 (20 Nov 2026) adds two speed-ups, both switchable and neither meant to change any value the engine returns (NOT YET TESTED: see docs/CHANGES.md).  Switches: `cache=False` or `ANNUAL_TAX_POLICY_CACHE=0` restores the v2
CONSTRUCTOR; `ANNUAL_TAX_POLICY_INDEX=0` (read once, at import) restores the v2 linear scan in `find`; both together are the v2 policy.
  1. LOAD CACHE (`Policy(root, cache=True)`, the default).  Starting a policy used to parse about 72,000 CSV rows (about 1.2 s) every time an
     engine was created.  Now every file is read and hashed (the hashes are the snapshot ids and were always computed), and the PARSED tables are kept once per process under the tuple of those hashes: identical bytes give
     the cached parse, any changed byte gives a fresh parse.  Each policy gets its OWN copies of the row dictionaries (callers and test fixtures edit rows in place), so no mutable row state is shared between policies
     (the evidence table, from which `evidence` only hands out copies, is shared read-only).
     The 25 MB evidence table is parsed only when the first evidence is asked for (`evidence`, `reference`); the file is re-read then and refused if it changed since the policy was loaded.
  2. LOOKUP INDEX in `find`: one dictionary per set of filter keys instead of a scan of every row (a profile of one projection path showed 92% of its time in that scan).  Same rows, same order, a new list per call;
     every hit is re-checked against the filters.  Limit: an in-place edit that makes a row START matching a filter after the index was built (without changing the list's length) is not seen; the engine and its tests do not do this.
     The retirement engine's per-price-level policy sets are applied through `_swap` / `_swap_base` (see `find`)."""
from __future__ import annotations
import csv
import hashlib
import io
import os
import threading
from collections import OrderedDict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

MAIN_TABLES = ('federal_facts', 'state_facts', 'local_facts',
               'local_property_census_acs', 'rmd_tables', 'rules_text')
_EVIDENCE_FILES = ('evidence/evidence_loop.csv', 'evidence/evidence_taxteam_sources.csv')
_LAW_FILES = ('tables/law_index.csv', 'tables/law_text_verbatim.csv')
_GUIDE_FILES = ('00_TAX_DATA_GUIDE.md', 'docs/TAX_DATA_DECISIONS_AND_LIMITATIONS.md',
                'verification/VERIFICATION_REPORT.md')

_INDEX_ON = os.environ.get('ANNUAL_TAX_POLICY_INDEX', '1') != '0'          # read once, at import: 0 = the v2 linear scan in `find`
_CACHE_MAX = 6                                    # parsed policies kept per process (a test that builds many different data folders cannot fill the memory)
_PARSE_CACHE: 'OrderedDict[tuple, dict]' = OrderedDict()
_CACHE_LOCK = threading.RLock()


class PolicyError(ValueError):
    pass


def _decode_csv(raw: bytes) -> list[dict[str, str]]:
    """The rows of a CSV file read as bytes: the same as opening it with encoding='utf-8-sig', newline='' and csv.DictReader."""
    return list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig'), newline='')))


class Policy:
    target_year = 2026

    def __init__(self, root: str | Path, *, cache: bool | None = None):
        self.root = Path(root).resolve()
        if cache is None:
            cache = os.environ.get('ANNUAL_TAX_POLICY_CACHE', '1') != '0'
        if cache:
            self._init_cached()
        else:
            self._init_uncached()

    # ------------------------------------------------------------------ v2 behaviour, unchanged (cache=False)
    def _init_uncached(self) -> None:
        self.rows: list[dict[str, str]] = []
        self._hashes: dict[str, str] = {}
        self._by_id: dict[str, dict[str, str]] = {}
        for table in MAIN_TABLES:
            path = self.root / 'tables' / (table + '.csv')
            for row in self._csv(path):
                fid = row['fact_id']
                if fid in self._by_id:
                    raise PolicyError(f'Duplicate fact_id: {fid}')
                year = row['tax_year']
                if year != 'undated' and (not year.isdigit() or int(year) > 2026):
                    raise PolicyError(f'Invalid fixed-snapshot source year: {fid}')
                self.rows.append(row)
                self._by_id[fid] = row
        self._evidence = {}
        for row in self._csv(self.root/'evidence/evidence_loop.csv'):
            self._evidence[row['vid']] = row
            self._evidence.setdefault(row['record_id'], row)
        for row in self._csv(self.root/'evidence/evidence_taxteam_sources.csv'):
            self._evidence.setdefault(row['source_id'], row)
        self.law_index = self._csv(self.root/'tables/law_index.csv')
        self.law_text = self._csv(self.root/'tables/law_text_verbatim.csv')
        # Hash the guide, schema, evidence, limitations and coverage actually relied on.
        for folder in ('schemas', 'coverage', 'reference'):
            for path in sorted((self.root/folder).glob('*')):
                if path.is_file():
                    self._hash(path)
        for relative in _GUIDE_FILES:
            self._hash(self.root/relative)

    def _hash(self, path: Path) -> None:
        self._hashes[path.relative_to(self.root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()

    def _csv(self, path: Path) -> list[dict[str, str]]:
        self._hash(path)
        with path.open(encoding='utf-8-sig', newline='') as stream:
            return list(csv.DictReader(stream))

    # ------------------------------------------------------------------ v3 load cache (cache=True)
    def _source_files(self) -> list[Path]:
        """every file the v2 constructor read or hashed (the keys of `_hashes`)"""
        files = [self.root / 'tables' / (table + '.csv') for table in MAIN_TABLES]
        files += [self.root / rel for rel in _EVIDENCE_FILES]
        files += [self.root / rel for rel in _LAW_FILES]
        for folder in ('schemas', 'coverage', 'reference'):
            files += [path for path in sorted((self.root/folder).glob('*')) if path.is_file()]
        files += [self.root / rel for rel in _GUIDE_FILES]
        return files

    @staticmethod
    def _parse(raws: dict[str, bytes]) -> dict[str, Any]:
        """the parsed tables of one set of file contents (validation exactly as in v2); the evidence table is parsed later, on first use"""
        rows: list[dict[str, str]] = []
        by_id: dict[str, dict[str, str]] = {}
        for table in MAIN_TABLES:
            for row in _decode_csv(raws['tables/' + table + '.csv']):
                fid = row['fact_id']
                if fid in by_id:
                    raise PolicyError(f'Duplicate fact_id: {fid}')
                year = row['tax_year']
                if year != 'undated' and (not year.isdigit() or int(year) > 2026):
                    raise PolicyError(f'Invalid fixed-snapshot source year: {fid}')
                rows.append(row)
                by_id[fid] = row
        return {'rows': rows, 'law_index': _decode_csv(raws[_LAW_FILES[0]]), 'law_text': _decode_csv(raws[_LAW_FILES[1]]), 'evidence': None}

    def _init_cached(self) -> None:
        need = {'tables/' + table + '.csv' for table in MAIN_TABLES} | set(_LAW_FILES)
        digests: dict[str, str] = {}
        raws: dict[str, bytes] = {}
        for path in self._source_files():
            raw = path.read_bytes()
            rel = path.relative_to(self.root).as_posix()
            digests[rel] = hashlib.sha256(raw).hexdigest()
            if rel in need:
                raws[rel] = raw
        key = tuple(sorted(digests.items()))
        with _CACHE_LOCK:
            entry = _PARSE_CACHE.get(key)
            if entry is not None:
                _PARSE_CACHE.move_to_end(key)
        if entry is None:
            entry = self._parse(raws)                                # may raise PolicyError: nothing is cached then
            with _CACHE_LOCK:
                entry = _PARSE_CACHE.setdefault(key, entry)
                _PARSE_CACHE.move_to_end(key)
                while len(_PARSE_CACHE) > _CACHE_MAX:
                    _PARSE_CACHE.popitem(last=False)
        # this policy's OWN copies: callers and test fixtures edit rows in place
        self.rows = [dict(r) for r in entry['rows']]
        self._by_id = {r['fact_id']: r for r in self.rows}
        self.law_index = [dict(r) for r in entry['law_index']]
        self.law_text = [dict(r) for r in entry['law_text']]
        self._hashes = dict(digests)
        self._cache_key = key
        self._digests = digests

    def _build_evidence(self) -> dict[str, dict[str, str]]:
        """the evidence table (parsed once per process per content); the files are re-read and must be byte-identical to what the policy was loaded with"""
        if '_cache_key' not in self.__dict__:
            raise AttributeError('_evidence')
        key, digests = self.__dict__['_cache_key'], self.__dict__['_digests']
        with _CACHE_LOCK:
            entry = _PARSE_CACHE.get(key)
            if entry is not None and entry['evidence'] is not None:
                return entry['evidence']
        raws = []
        for rel in _EVIDENCE_FILES:
            raw = (self.root / rel).read_bytes()
            if hashlib.sha256(raw).hexdigest() != digests[rel]:
                raise PolicyError(f'{rel} changed after the policy was loaded')
            raws.append(raw)
        evidence: dict[str, dict[str, str]] = {}
        for row in _decode_csv(raws[0]):
            evidence[row['vid']] = row
            evidence.setdefault(row['record_id'], row)
        for row in _decode_csv(raws[1]):
            evidence.setdefault(row['source_id'], row)
        with _CACHE_LOCK:
            entry = _PARSE_CACHE.get(key)
            if entry is not None:
                if entry['evidence'] is None:
                    entry['evidence'] = evidence
                return entry['evidence']
        return evidence

    @property
    def _evidence(self) -> dict[str, dict[str, str]]:
        value = self.__dict__.get('_evidence_value')
        if value is None:
            value = self._build_evidence()
            self.__dict__['_evidence_value'] = value
        return value

    @_evidence.setter
    def _evidence(self, value: dict[str, dict[str, str]]) -> None:
        self.__dict__['_evidence_value'] = value

    # ------------------------------------------------------------------ lookups
    def find(self, **filters: str) -> list[dict[str, str]]:
        # Speed-up (20 Nov 2026; profile of a 22-year projection path: 92% of the time was the linear scan that used to be here, 85 million dict.get calls):
        # an index over the rows, built on first use per set of filter keys. The result is the same list of the same row dicts in the same order as the sequential scan,
        # as a new list. Index store: {id(rows): (rows, {keys: index}, len(rows))}. The entry keeps a strong reference to the rows list, so its address cannot be reused by another list while the entry
        # exists; an entry whose list object or length no longer matches is rebuilt; the store holds at most 4 lists (oldest dropped).
        # Per-price-level rows (the retirement engine's `indexed_by_law`) are NOT indexed again: it sets `_swap` (id of a base row -> its scaled copy) and `_swap_base` (the base list); lookups then use the
        # base index and hand out the scaled copy, so a level costs a dict of about a hundred rows, not a new index.
        # Each hit is re-checked against the filters (an in-place edit of an indexed value cannot return a row that no longer matches).
        # Limit: an in-place edit that makes a row START matching a filter after the index was built is not seen (nothing in the engine or its tests does this).
        rows = self.rows
        if not filters:
            return list(rows)
        if not _INDEX_ON:                                  # the v2 scan (ANNUAL_TAX_POLICY_INDEX=0)
            for key, value in filters.items():
                rows = [row for row in rows if row.get(key) == value]
            return rows
        swap = self.__dict__.get('_swap')
        if swap is not None:
            rows = self.__dict__['_swap_base']
        keys = tuple(sorted(filters))
        store = self.__dict__.setdefault('_ix_store', {})
        entry = store.get(id(rows))
        if entry is None or entry[0] is not rows or entry[2] != len(rows):
            entry = (rows, {}, len(rows))
            store[id(rows)] = entry
            while len(store) > 4:
                store.pop(next(iter(store)))
        ix = entry[1].get(keys)
        if ix is None:
            ix = {}
            for row in rows:
                ix.setdefault(tuple(row.get(k) for k in keys), []).append(row)
            entry[1][keys] = ix
        hits = ix.get(tuple(filters[k] for k in keys), ())
        if swap:
            hits = [swap.get(id(r), r) for r in hits]
        return [row for row in hits if all(row.get(k) == filters[k] for k in keys)]

    def evidence(self, fact_or_id: dict[str, str] | str) -> dict[str, str]:
        if isinstance(fact_or_id, dict):
            eid = fact_or_id.get('evidence_id', '')
        else:
            eid = self._by_id.get(fact_or_id, {}).get('evidence_id', fact_or_id)
        return dict(self._evidence.get(eid, {}))

    def reference(self, row: dict[str, str]) -> dict[str, Any]:
        evidence = self.evidence(row)
        return {'fact_id': row['fact_id'], 'fact': dict(row), 'evidence_id': row['evidence_id'],
                'evidence': evidence, 'source_year': row['tax_year'],
                'is_fallback': row['is_fallback'] == '1', 'verification': row['verification'],
                'self_reviewed': evidence.get('batch_id') in ('B0757','B0758','B0759','B0760')}

    def snapshot(self) -> dict[str, Any]:
        hashes = dict(sorted(self._hashes.items()))
        digest = hashlib.sha256(''.join(k+':'+v+'\n' for k,v in hashes.items()).encode()).hexdigest()
        return {'target_year': self.target_year, 'snapshot_id': str(self.target_year)+'-'+digest,
                'source_root': str(self.root), 'files_sha256': hashes,
                'selection_convention': ('2026 law is selected independently of the event year. '
                                         'Earlier-source facts retain their evidence and source years; '
                                         'explicit prior-year bundle fallbacks are provisional.'),
                'evidence_status': 'Supplied verification preserved; no source URL accessed; build verification does not certify executable coverage.'}

    @staticmethod
    def number(row: dict[str, str], unit: str) -> Decimal:
        if row.get('unit_flag') or row.get('unit_std') != unit or not row.get('value_std'):
            raise PolicyError(f"Unusable {unit} parameter: {row.get('fact_id')}")
        try:
            result = Decimal(row['value_std'])
        except InvalidOperation as exc:
            raise PolicyError(f"Invalid Decimal: {row.get('fact_id')}") from exc
        if not result.is_finite():
            raise PolicyError(f"Non-finite parameter: {row.get('fact_id')}")
        return result
