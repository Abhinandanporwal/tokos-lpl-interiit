"""Configuration and data-root discovery. No number, path, ticker or field name lives in code: they are read here
from config/assumptions.json and config/catalogue.json."""
from __future__ import annotations

import json
import os
from pathlib import Path

PKG = Path(__file__).resolve().parent
HOME = PKG.parent
ENV_DATA_ROOT = "ANNUITY_SYNTH_DATA_ROOT"
ENV_CONFIG_DIR = "ANNUITY_SYNTH_CONFIG_DIR"


class Config:
    def __init__(self, config_dir: str | Path | None = None):
        d = Path(config_dir or os.environ.get(ENV_CONFIG_DIR) or HOME / "config")
        self.dir = d
        self.a = json.loads((d / "assumptions.json").read_text(encoding="utf-8"))
        self.c = json.loads((d / "catalogue.json").read_text(encoding="utf-8"))

    def band(self, entry, band: str):
        """Pick a band from {low, base, high} (or a plain value)."""
        v = entry["value"] if isinstance(entry, dict) and "value" in entry else entry
        if isinstance(v, dict) and band in v:
            return v[band]
        if isinstance(v, dict) and "base" in v:
            return v["base"]
        return v


def find_data_root(explicit: str | Path | None = None) -> Path:
    """The folder that holds ASSET_DATA_FINAL: the argument, else $ANNUITY_SYNTH_DATA_ROOT, else the nearest parent of
    this package that holds it (the package normally sits inside the data root)."""
    cands = [explicit, os.environ.get(ENV_DATA_ROOT)]
    for c in cands:
        if c:
            p = Path(c).resolve()
            if (p / "ASSET_DATA_FINAL").is_dir():
                return p
            raise FileNotFoundError(f"{p} does not hold ASSET_DATA_FINAL")
    for p in [HOME, *HOME.parents]:
        if (p / "ASSET_DATA_FINAL").is_dir():
            return p
    raise FileNotFoundError(f"no data root found: pass --data-root or set {ENV_DATA_ROOT}")


def get_path(obj, dotted: str):
    """Read a dotted path ('household.primary.date_of_birth') from nested dicts; None when absent."""
    cur = obj
    for k in dotted.split("."):
        if not isinstance(cur, dict) or k not in cur:
            return None
        cur = cur[k]
    return cur
