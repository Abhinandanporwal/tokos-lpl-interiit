"""Which holdings are collectibles for tax (added 18 Nov 2026, D155). The classification of a holding, nothing else: the tax arithmetic is in taxmodel.py.

The rule it feeds (26 USC 1(h)): a LONG-TERM gain on a collectible is taxed at the filer's ordinary rate, but never above 28%. A short-term gain on one is ordinary income.

Order of evidence for one holding (the client's own record wins over our list):
  1. the CI says so:   holding.tax_flags.collectible = true   -> a collectible (stated by the record)
                       holding.tax_flags.collectible = false  -> NOT a collectible (stated by the record)
  2. the CI is silent (null): the short explicit list in reference/collectibles_tags.json, at the evidence levels the caller allows
                       (default: 'documented' and 'product_type_only'). The list is a TEAM ASSUMPTION, not a row in the supplied tables: every use of it adds the assumption flag below.
  3. anything else: not a collectible. An unknown ticker is NOT a collectible.

The list is a copy of annual_tax/collectibles_tags.py of the annual tax engine copy (one source of truth; the two Python environments differ, so it is a file, not an import).
tests/test_collectibles.py fails if the copies differ.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
TAGS_FILE = os.path.join(HERE, "..", "..", "reference", "collectibles_tags.json")
DEFAULT_LEVELS = ("documented", "product_type_only")
_CACHE = {}


def _load():
    if "tags" not in _CACHE:
        with open(TAGS_FILE, encoding="utf-8") as f:
            d = json.load(f)
        _CACHE["tags"] = d["tags"]
        _CACHE["assumption"] = d["_assumption_code"]
        _CACHE["message"] = d["_assumption_message"]
    return _CACHE["tags"]


def tags():
    return dict(_load())


def assumption_code():
    _load()
    return _CACHE["assumption"]


def tag_for(ticker, levels=DEFAULT_LEVELS):
    """-> the list entry when `ticker` is tagged a collectible at one of `levels`, else None"""
    e = _load().get(str(ticker or "").upper())
    if e is None or e.get("tag") != "collectible" or e.get("evidence") not in levels:
        return None
    return e


def classify(holding, ticker=None, levels=DEFAULT_LEVELS):
    """-> (is_collectible, flag|None). `holding` = the CI holding dict (may be None); `ticker` = the product symbol the engine uses.
    The flag text is set only when the list (a team assumption) decided, so a record that states it carries no assumption."""
    stated = ((holding or {}).get("tax_flags") or {}).get("collectible")
    if stated is True:
        return True, None
    if stated is False:
        return False, None
    t = ticker if ticker is not None else (((holding or {}).get("product_ref") or {}).get("ticker"))
    e = tag_for(t, levels)
    if e is None:
        return False, None
    return True, "assumed:%s: %s treated as a collectible (%s evidence; long-term gain at the ordinary rate, capped at 28%%); the CI does not say (tax_flags.collectible is null)" % (assumption_code(), str(t).upper(), e["evidence"])
