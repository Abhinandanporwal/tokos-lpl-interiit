""": cross-engine check of a held one-year INDEXED annuity: the optimiser's expected yearly credit against the decider's (retirement engine, path generator + annuity_model's credit) for the SAME contract terms.
The two engines use different return models (the optimiser bootstraps the market data of its proxy fund; the decider uses its path generator), so the tolerance is on the size of the gap, not on equality;
the credit FUNCTION is the same (the package's IndexCrediting), which the unit tests pin.

Needs the synthetic annuity package (LPL_ANNUITY_SYNTH_PKG, LPL_ANNUITY_SYNTH_DATA_ROOT), the optimiser's data root (OPTENGINE_DATA_ROOT), and a retirement engine folder ( or later) given with --retirement.
usage: python tools/cross_engine_index_check.py --retirement <retirement_engine folder> [--household FIX_4309_qof_indexed] [--tolerance 0.01]
Prints the means and the gap; exit code 1 if the gap exceeds the tolerance (default 1 percentage point of yearly credit)."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "tests"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--retirement", required=True)
    ap.add_argument("--household", default="FIX_4309_qof_indexed")
    ap.add_argument("--tolerance", type=float, default=0.01)
    ap.add_argument("--inflation", type=float, default=0.024)
    a = ap.parse_args()
    from _paths import DATA_ROOT, inputs_of  # noqa: E402
    from optengine import Engine  # noqa: E402
    from optengine.lib import synth_link as SL  # noqa: E402
    c = Engine(DATA_ROOT).prepare(*inputs_of(a.household))
    ann = c.profile.intake.annuities
    t = next(k for k, v in ann.items() if v.get("annuity_type") in ("fixed_indexed", "index_linked") and v.get("index_term_years") == 1)
    terms = ann[t]["index_terms"]
    q = float(terms.get("dividend_yield") or 0.0)
    mi = c.market.mi
    k = list(mi.instruments).index(t)
    opt_mean = float(mi.scen[:, k].mean())
    leg = None
    for j, nm in enumerate(mi.instruments):                                   # the instrument the contract is credited against (the credit of its price return reproduces the contract's own column)
        if nm != t and np.allclose(SL.index_credits((1.0 + mi.scen[:, j]) * (1.0 - q) - 1.0, terms), mi.scen[:, k]):
            leg = (nm, j)
            break
    if leg is None:
        print("could not identify the instrument the contract is credited against")
        return 1
    sys.path.insert(0, str(Path(a.retirement).resolve()))
    from retirement import path_generator as PG  # noqa: E402
    s = PG.generate_monthly(240, 1000, 20261120, as_arrays=True)
    cl = list(s["classes"])
    r = np.asarray(s["class_return"])[:, :, cl.index("us_large_cap")]            # real monthly returns of the decider's index class
    yearly = np.prod(1.0 + r.reshape(r.shape[0], 20, 12), axis=2) - 1.0
    nominal_price = (1.0 + yearly) * (1.0 + a.inflation) * (1.0 - q) - 1.0       # as annuity_model.growth builds it
    dec = SL.index_credits(nominal_price.ravel(), terms)
    opt_price = (1.0 + mi.scen[:, leg[1]]) * (1.0 - q) - 1.0
    print("contract %s, terms cap %s participation %s buffer %s floor %s dividend yield %.4f" % (t, terms.get("cap"), terms.get("participation"), terms.get("buffer"), terms.get("floor"), q))
    print("optimiser: credited against %s; nominal price return mean %.4f std %.4f; credit mean %.4f std %.4f" % (leg[0], opt_price.mean(), opt_price.std(), opt_mean, mi.scen[:, k].std()))
    print("decider  : nominal price return mean %.4f std %.4f; credit mean %.4f std %.4f" % (nominal_price.mean(), nominal_price.std(), dec.mean(), dec.std()))
    gap = opt_mean - float(dec.mean())
    print("gap in mean yearly credit: %+.2f percentage points (tolerance %.2f)" % (100 * gap, 100 * a.tolerance))
    return 0 if abs(gap) <= a.tolerance else 1


if __name__ == "__main__":
    sys.exit(main())
