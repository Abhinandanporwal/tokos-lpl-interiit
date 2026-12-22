"""Writes tests/fixtures/small.npz from the UNCHANGED  generator: 20 paths x 24 months, seed 5, default settings, all classes.
The  tests compare against it: only gold and crypto may differ (RE-36g, RE-36h).
    python -I tests/fixtures/make_small.py <path to path_generator_V3>"""
import pathlib
import sys

import numpy as np

v3 = pathlib.Path(sys.argv[1]).resolve()
sys.path.insert(0, str(v3))
from retirement import path_generator as G  # noqa: E402

o = G.generate_monthly(24, 20, 5, as_arrays=True)
np.savez(pathlib.Path(__file__).resolve().parent / "small.npz", class_return=o["class_return"], classes=np.array(o["classes"]))
print("written", o["class_return"].shape)
