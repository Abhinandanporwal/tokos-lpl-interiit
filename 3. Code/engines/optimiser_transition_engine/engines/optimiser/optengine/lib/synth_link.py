""" (30 Nov 2026), optimiser copy of the transition engine's  module: the OPTIONAL link to the synthetic annuity and longevity package `annuity_synth` (data/synthetic_annuity_longevity_2026-11-29, v2.0).

The lead decided on 29 Nov 2026 to adopt this synthetic data for annuity terms, which overrides hard rule 1 of an AI assistant.md ("the data is final, never invent") for those terms only. Everything it supplies is
SYNTHETIC and is labelled so on every flag. The client's own contract term always wins; the package fills only what the CI record lacks.

The package is loaded lazily and only when BOTH environment variables are set:
    LPL_ANNUITY_SYNTH_PKG        the folder that contains the `annuity_synth` package (the package's `SYNTHETIC_ANNUITY_LONGEVITY` folder)
    LPL_ANNUITY_SYNTH_DATA_ROOT  the data root that holds ASSET_DATA_FINAL (the package reads the rate curves from it)
If either is missing, or the package cannot be loaded, `available` is False and the optimiser behaves exactly as V11/V12 (nothing here is then used) (nothing here is then used).
"""
import os
import sys

LABEL = "synthetic (SYNTHETIC_ANNUITY_LONGEVITY v2.0)"
BAND = {"favours": "low", "base": "base", "against": "high"}       # the package's band names
_STATE = {}


def synth():
    """the one Synth of this process (about 5 s to build), or None"""
    if "s" in _STATE:
        return _STATE["s"]
    pkg, root = os.environ.get("LPL_ANNUITY_SYNTH_PKG"), os.environ.get("LPL_ANNUITY_SYNTH_DATA_ROOT")
    s = None
    if pkg and root:
        try:
            if pkg not in sys.path:
                sys.path.append(pkg)                              # append, not insert: the package folder has top-level config/ and reference_tables/ that must never shadow an engine's own
            from annuity_synth import Synth                  # noqa: E402
            s = Synth(data_root=root)
        except Exception as e:                                # a missing or broken package must never break the engine
            _STATE["error"] = "%s: %s" % (type(e).__name__, str(e)[:200])
            s = None
    _STATE["s"] = s
    return s


def available():
    return synth() is not None


def last_error():
    return _STATE.get("error")


def reset():
    """for tests: forget the loaded package"""
    _STATE.clear()


def complete(account, holding, valuation_date, persona=None, scenario="base"):
    """annuity_synth.contracts.complete_contract for one CI annuity account and holding, in the engine's scenario (favours | base | against)"""
    return synth().contracts.complete_contract(account, holding, valuation_date, persona, band=BAND[scenario])


def index_credits(returns, terms):
    """ O5: the credit an indexed contract with `terms` pays for each index PRICE return in `returns` (a numpy array of one-year returns): the package's own crediting rule applied value by value (one source for every engine)."""
    import numpy as np
    synth()                                                    # makes sure the package is on sys.path
    from annuity_synth.indexed import IndexCrediting
    return np.array([IndexCrediting.credit(float(r), terms) for r in np.asarray(returns, dtype=float)])
