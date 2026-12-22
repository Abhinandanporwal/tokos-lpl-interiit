"""Writes nested results as plain files (DataFrame/Series -> CSV, large arrays -> NPY + hash, the rest -> JSON); the same
serialiser that froze the v4.3 reference ( tools/make_v43_reference.py), so optengine's results can be compared with it
file by file. No v4.3 import."""
from __future__ import annotations

import dataclasses
import hashlib

import numpy as np
import pandas as pd


def _h(a) -> str:
    return hashlib.sha256(np.ascontiguousarray(np.asarray(a, dtype=float)).tobytes()).hexdigest()[:16]


class Dumper:
    """Writes any nested result as plain files: DataFrame/Series -> CSV, ndarray -> NPY (+ hash), the rest -> JSON."""

    def __init__(self, root: Path):
        self.root = root
        self.index = {}

    def plain(self, x, key: str):
        if isinstance(x, pd.DataFrame):
            p = self.root / f"{key}.csv"
            p.parent.mkdir(parents=True, exist_ok=True)
            x.to_csv(p, index=True)
            self.index[key] = {"type": "DataFrame", "shape": list(x.shape), "file": p.relative_to(self.root).as_posix()}
            return {"$frame": p.relative_to(self.root).as_posix()}
        if isinstance(x, pd.Series):
            return self.plain(x.to_frame("value"), key)
        if isinstance(x, np.ndarray) and x.dtype.kind in "fiub" and x.size > 50:
            p = self.root / f"{key}.npy"
            p.parent.mkdir(parents=True, exist_ok=True)
            np.save(p, x)
            self.index[key] = {"type": "ndarray", "shape": list(x.shape), "sha": _h(x), "file": p.relative_to(self.root).as_posix()}
            return {"$array": p.relative_to(self.root).as_posix(), "sha": _h(x)}
        if isinstance(x, np.ndarray):
            return x.tolist()
        if dataclasses.is_dataclass(x) and not isinstance(x, type):
            return {f.name: self.plain(getattr(x, f.name), f"{key}/{f.name}") for f in dataclasses.fields(x)}
        if isinstance(x, dict):
            return {str(k): self.plain(v, f"{key}/{_safe(k)}") for k, v in x.items()}
        if isinstance(x, (set, frozenset)):
            return sorted(map(str, x))
        if isinstance(x, (list, tuple)):
            return [self.plain(v, f"{key}/{i}") for i, v in enumerate(x)]
        if isinstance(x, (np.floating, np.integer, np.bool_)):
            return x.item()
        if isinstance(x, (str, int, float, bool)) or x is None:
            return x
        return {"$unserialised": type(x).__name__}


def _safe(k) -> str:
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in str(k))[:60]
