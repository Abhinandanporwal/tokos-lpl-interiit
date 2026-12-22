"""The data bundle: every data file optengine reads goes through here, so run.json can hash exactly what was used (rule 9).

Paths are relative to the data root: the folder holding the team's FINAL data packages (15 Nov 2026): ASSET_DATA_FINAL,
COSTS_FINAL, TAX_DATA_FINAL, PERSONAS_FINAL, CI_FINAL (, owner decision: new data only).
Package data (data/reference, data/synthetic_data.json) is recorded as 'optengine:data/...'. Paths never leave this
module in absolute form (anonymity rule: no local paths in outputs).
"""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import pandas as pd

from .config import DATA_DIR

PATHS = {   #: the FINAL packages of 15 Nov 2026 (relative to the data root)
    "persona_schema_md": "PERSONAS_FINAL/PERSONAS_FINAL/PERSONA_SCHEMA.md",      # persona schema 0.9.0
    "ci_schema_dir": "CI_FINAL/CI_FINAL",                                      # schema/ci.schema.json + validators/rules.py
    "asset_root": "ASSET_DATA_FINAL/ASSET_DATA_V2",
    "tax_tables": "TAX_DATA_FINAL/TAX_DATA_FINAL/tax/ENGINE",                  # current_values.csv
    "cost_data": "COSTS_FINAL/COSTS_V2",
}
REQUIRED = tuple(PATHS.values())
PKG_PREFIX = "optengine:data/"


class DataRootError(FileNotFoundError):
    pass


class DataBundle:
    def __init__(self, root):
        self.root = Path(root).resolve()
        missing = [r for r in REQUIRED if not (self.root / r).exists()]
        if missing:
            raise DataRootError(f"data root is missing {', '.join(missing)} (see README: data layout)")
        self._files: dict[str, str] = {}

    # ---- paths
    def path(self, rel: str) -> Path:
        if rel.startswith(PKG_PREFIX):
            return DATA_DIR / rel[len(PKG_PREFIX):]
        p = (self.root / rel).resolve()
        if self.root not in p.parents and p != self.root:
            raise ValueError(f"path outside the data root: {rel}")
        return p

    def rel(self, p) -> str:
        """Relative name of an absolute path (data root or package data); never an absolute path."""
        p = Path(p).resolve()
        for base, prefix in ((DATA_DIR.resolve(), PKG_PREFIX), (self.root, "")):   # package data first: it may sit inside the root
            try:
                return prefix + p.relative_to(base).as_posix()
            except ValueError:
                continue
        return p.name

    # ---- reads (each one recorded with its content hash)
    def read_bytes(self, rel: str) -> bytes:
        b = self.path(rel).read_bytes()
        self._files[rel] = hashlib.sha256(b).hexdigest()
        return b

    def read_text(self, rel: str) -> str:
        return self.read_bytes(rel).decode("utf-8")

    def read_json(self, rel: str):
        return json.loads(self.read_text(rel))

    def read_csv(self, rel: str, **kw) -> pd.DataFrame:
        return pd.read_csv(io.BytesIO(self.read_bytes(rel)), **kw)

    # ---- path-based reads used by the ported modules (optengine/lib): same recording, absolute paths in, never out
    def _bytes(self, p) -> bytes:
        p = Path(p)
        b = p.read_bytes()
        self._files[self.rel(p)] = hashlib.sha256(b).hexdigest()
        return b

    def csv(self, p, **kw) -> pd.DataFrame:
        return pd.read_csv(io.BytesIO(self._bytes(p)), **kw)

    def text(self, p, encoding: str = "utf-8") -> str:
        return self._bytes(p).decode(encoding)

    def note(self, p) -> str:
        """Record a file read by code that opens it itself (e.g. an imported validator); returns its relative name."""
        rel = self.rel(p)
        self._files[rel] = hashlib.sha256(Path(p).read_bytes()).hexdigest()
        return rel

    def child(self) -> "DataBundle":
        """A bundle for one client: starts with this bundle's reads (step 2, shared) and records the client's own reads
        separately, so a run's data hash never depends on which clients the Engine served before."""
        c = DataBundle.__new__(DataBundle)
        c.root, c._files = self.root, dict(self._files)
        return c

    # ---- manifest
    def digest(self) -> dict:
        files = sorted(self._files.items())
        h = hashlib.sha256("\n".join(f"{k} {v}" for k, v in files).encode()).hexdigest()
        return {"sha256": h, "n_files": len(files), "files": [list(x) for x in files]}
