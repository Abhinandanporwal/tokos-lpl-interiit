"""Measure the correction behind an ARITHMETIC anchor (RE-36h) and write config/arithmetic_anchor.json.

For every class listed in config/fixed_rates.json "arithmetic_anchor" the generator needs ln E[exp(S)], S = the sum of the class's 12 monthly log shocks in a year, under THIS model (its volatility,
caps, ceilings, copula and monthly adjustment). It is a property of the model, so it is measured here, from the generator itself, and bound to the calibration and the settings it was measured
under: the generator refuses the file for any other calibration or settings and measures a lower-precision pilot instead (and says so in the notes of the set).

    python -I tools/derive_arithmetic_anchor.py                      # defaults: 24,000 paths x 34 years in chunks of 4,000, seed 91 (about 4 minutes)
    python -I tools/derive_arithmetic_anchor.py --paths 8000 --years 20

The standard error is the spread of the chunk means (chunks are independent paths), so it needs no assumption about the shocks' distribution.
Nothing here is a forecast: it converts a stated expected return into the compound rate this model's volatility implies.
"""
import argparse
import datetime
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from retirement import path_generator as G  # noqa: E402
from retirement import price_models  # noqa: E402


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("--paths", type=int, default=24000)
    a.add_argument("--chunk", type=int, default=4000)
    a.add_argument("--years", type=int, default=34)
    a.add_argument("--seed", type=int, default=91)
    a.add_argument("--out", default=str(ROOT / "config" / G.ANCHOR_FILE))
    x = a.parse_args(argv)
    cfg = price_models._load("fixed_rates.json")
    classes = sorted(price_models.arithmetic_spec(cfg, "borrowed_long_run"))
    if not classes:
        sys.exit("config/fixed_rates.json lists no arithmetic_anchor class")
    cal = G.load_calibration()
    s = G._settings(None)
    corr = G.derive_corrections(cal, s, classes, x.paths, x.years, x.seed, x.chunk)
    doc = {"_note": "Measured by tools/derive_arithmetic_anchor.py on the generator itself: ln E[exp(yearly sum of 12 monthly log shocks)] per class, for the calibration and settings below. Not a forecast.",
           "built_for_calibration_sha256": cal["meta"]["sha256"], "classes_order": cal["classes_order"],
           "settings_fingerprint": G.settings_fingerprint(s), "settings": {k: s[k] for k in G.FINGERPRINT_KEYS},
           "paths": x.paths, "chunk_paths": x.chunk, "years": x.years, "seed": x.seed, "built_on": datetime.date.today().isoformat(), "corrections": corr}
    pathlib.Path(x.out).write_text(json.dumps(doc, indent=1), encoding="utf-8")
    for c, r in corr.items():
        print("%s: E[exp(S)] = %.4f (standard error %.4f), ln = %.4f" % (c, r["mean_exp"], r["se_mean_exp"] or 0.0, r["log_mean_exp"]))
    print("written", x.out)


if __name__ == "__main__":
    main()
