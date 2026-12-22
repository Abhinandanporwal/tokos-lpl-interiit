"""R layer: the fixed JSON output. Internal objects (simulation paths) are removed; numpy values become plain JSON;
NaN / inf become null. Every public field stays present."""
from __future__ import annotations

import math

import numpy as np


def clean(x):
    if isinstance(x, dict):
        return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v) for v in x]
    if isinstance(x, np.ndarray):
        return [clean(v) for v in x.tolist()]
    if isinstance(x, (np.bool_,)):
        return bool(x)
    if isinstance(x, np.integer):
        return int(x)
    if isinstance(x, (float, np.floating)):
        x = float(x)
        return None if (math.isnan(x) or math.isinf(x)) else x
    return x


def strip_internal(res: dict) -> dict:
    return clean({k: v for k, v in res.items() if not k.startswith("_")})
