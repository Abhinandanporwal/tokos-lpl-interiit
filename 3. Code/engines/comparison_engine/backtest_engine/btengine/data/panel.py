"""D layer, step 2: the cached monthly panel, loaded once and shared by every call."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

INC_KEYS = ("q", "o", "lt", "roc", "ex", "unk")


class Panel:
    def __init__(self, cache_dir):
        d = Path(cache_dir)
        z = np.load(d / "panel.npz", allow_pickle=False)
        self.ids = [str(x) for x in z["ids"]]
        self.months = [str(x) for x in z["months"]]          # return months, e.g. 2016-12.. 2026-10
        self.idx = {p: i for i, p in enumerate(self.ids)}
        self.month_idx = {m: i for i, m in enumerate(self.months)}
        self.ret = z["ret"]
        self.price = z["price"]
        self.inc = {k: z[f"inc_{k}"] for k in INC_KEYS}
        self.unk_q_base = z["unk_q_base"]
        self.rf = z["rf"]
        self.cpi = z["cpi"]                                    # level, base month first (len months + 1)
        self.deposit = {k[4:]: z[k] for k in z.files if k.startswith("dep_")}
        m = json.loads((d / "panel_meta.json").read_text())
        self.info, self.meta = m["info"], m["products"]

    def has(self, pid):
        return pid in self.idx

    def row(self, pid):
        return self.idx[pid]

    def coverage(self, pid):
        """(first, last) index of months with a return, or None."""
        r = self.ret[self.idx[pid]]
        ok = ~np.isnan(r)
        if not ok.any():
            return None
        return int(np.argmax(ok)), len(ok) - 1 - int(np.argmax(ok[::-1]))
