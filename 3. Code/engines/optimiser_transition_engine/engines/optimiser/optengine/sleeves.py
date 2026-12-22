"""The one sleeve reference table (owner G2, 16 Nov 2026): for every screening sleeve, the CI exposure_class a PI writes, the
market class it stands for, and its equity (growth) share. Used by the PI writer, the strategies' target helpers and the
glide / goals strategies. `check(master)` lists the product master's sleeves the table does not cover; such a sleeve gets a
rule-based exposure from the master's domain (labelled SYNTHETIC, flagged), and a sleeve with no exposure even then is
screened out in step 4 (owner OQ6), never written with a made-up class.

equity_share None = not set by the owner yet (pending question): the strategies then keep v4.3's rule (every sleeve
outside the defensive set counts as growth).
"""
from __future__ import annotations

_BONDS = ("treasury_short", "treasury_intermediate", "treasury_long", "us_aggregate", "us_short_bond", "us_high_yield",
          "muni_bonds", "us_corporate_ig", "intl_bonds")
# sleeve: (exposure_class, market class, equity share)
SLEEVES = {
    "us_large_blend": ("us_large_cap", "us_equity", 1.0), "us_large_value": ("us_large_cap", "us_equity", 1.0),
    "us_factor_dividend": ("us_large_cap", "us_equity", 1.0), "us_large_growth": ("us_growth_nasdaq", "us_equity", 1.0),
    "us_total_market": ("us_total_mid_small", "us_equity", 1.0), "us_mid_cap": ("us_total_mid_small", "us_equity", 1.0),
    "us_small_cap": ("us_total_mid_small", "us_equity", 1.0),
    "intl_developed": ("international_equity", "intl_developed_equity", 1.0),
    "intl_emerging": ("international_equity", "intl_emerging_equity", 1.0),
    "intl_total": ("international_equity", "intl_developed_equity", 1.0),
    "us_real_estate": ("real_estate_listed", "us_real_estate", None), "intl_real_estate": ("real_estate_listed", "intl_real_estate", None),
    "multi_asset": ("balanced_target_date", None, None), "target_date": ("balanced_target_date", None, None),
    "cash": ("cash_and_t_bills", None, 0.0), "tips": ("tips", "us_taxable_bonds", 0.0),
    "gold": ("gold_and_commodities", "gold", None), "silver": ("gold_and_commodities", None, None),
    "commodities": ("gold_and_commodities", None, None), "bitcoin": ("crypto", "bitcoin", None), "crypto": ("crypto", "bitcoin", None),
    **{s: ("bonds_nominal", "intl_bonds" if s == "intl_bonds" else "us_municipal_bonds" if s == "muni_bonds"
           else "us_taxable_bonds", 0.0) for s in _BONDS},
}
# rule-based fallback for a sleeve the table does not cover: the master's data domain (SYNTHETIC, flagged)
DOMAIN_EXPOSURE = {"03": "bonds_nominal", "04": "tips", "05": "cash_and_t_bills", "06": "gold_and_commodities", "07": "crypto",
                   "08": "real_estate_listed"}


def exposure(sleeve: str, domain: str | None = None, kind: str | None = None) -> tuple[str | None, bool]:
    """(CI exposure_class, is_fallback). Sector sleeves are large-cap equity (generator rule); a stock is an individual
    stock; else the table; else the domain rule (fallback); else (None, True)."""
    s = str(sleeve or "")
    if kind == "stock":
        return "individual_stock", False
    if s.startswith("sector_"):
        return "us_large_cap", False
    if s in SLEEVES:
        return SLEEVES[s][0], False
    return DOMAIN_EXPOSURE.get(str(domain or "")), True


def equity_share(sleeve: str) -> float | None:
    s = str(sleeve or "")
    if s.startswith("sector_"):
        return 1.0
    return SLEEVES[s][2] if s in SLEEVES else None


def check(master) -> list[str]:
    """Sleeves of the product master (kind fund / etf) that the table does not cover, with what they fall back to."""
    out = []
    for s, g in master[master.kind != "stock"].groupby("sleeve"):
        if not s or str(s).startswith("sector_") or s in SLEEVES:
            continue
        e, _ = exposure(s, g.domain.mode().iloc[0] if len(g) else None)
        out.append(f"sleeve {s!r} ({len(g)} products) is not in the sleeve table: exposure "
                   + (f"{e!r} from its data domain (SYNTHETIC)" if e else "unknown: its funds are not bought (OQ6)"))
    return out
