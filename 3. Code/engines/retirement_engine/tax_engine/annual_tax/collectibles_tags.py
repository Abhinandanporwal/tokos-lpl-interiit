"""Which products are collectibles for tax (added 18 Nov 2026). A SHORT, EXPLICIT list: the user's decision, with the evidence level of every entry written next to it.

WHY A LIST: the law says a long-term gain on "any metal" held as a collectible is taxed at ordinary rates capped at 28%; whether the SHARES of a metal fund count is a legal classification that our data does not contain as a row.
The only related fact our data holds is for GLD: its own FAQ says the trust "is treated as a grantor trust for U.S. federal income tax purposes". That a grantor trust holding bullion passes the metal's character to its shareholders (so a gain on
the shares is a collectibles gain) is legal knowledge, NOT a row in our tables: TEAM ASSUMPTION, stated in every result that uses a tag.

EVIDENCE LEVELS
  documented         our asset data has the fund's own statement that it is a grantor trust (GLD only)
  product_type_only  our data holds prices for a fund that holds physical metal, but no tax-status row for it: the classification rests on the fund type alone (needs the fund's own document)
  not_tagged         a different rule probably applies (foreign trust / futures pool); NOT treated as a collectible; needs a sourced statement
Nothing here is a number; no data figure is added or edited. The caller (the persona-to-facts converter, the projection adapter, the transition engine) decides which levels to apply: `collectible_tag(ticker, levels=...)`.
"""
from __future__ import annotations

GLD_EVIDENCE = ('ASSET_DATA 06_Gold_and_commodities/facts.csv, product GLD, field tax_status = "grantor trust"; quote: The Trust is treated as a "grantor trust" for U.S. federal income tax purposes. '
                '(GLD FAQ PDF, U.S. federal income tax section)')
NO_ROW = 'our asset data has prices for this fund but no tax-status fact row'

TAGS = {
    'GLD': {'metal': 'gold', 'holds': 'physical gold', 'tag': 'collectible', 'evidence': 'documented', 'source': GLD_EVIDENCE},
    'IAU': {'metal': 'gold', 'holds': 'physical gold (trust)', 'tag': 'collectible', 'evidence': 'product_type_only', 'source': NO_ROW},
    'BAR': {'metal': 'gold', 'holds': 'physical gold (trust)', 'tag': 'collectible', 'evidence': 'product_type_only', 'source': NO_ROW},
    'GLDM': {'metal': 'gold', 'holds': 'physical gold (trust)', 'tag': 'collectible', 'evidence': 'product_type_only', 'source': NO_ROW},
    'SGOL': {'metal': 'gold', 'holds': 'physical gold (trust)', 'tag': 'collectible', 'evidence': 'product_type_only', 'source': NO_ROW},
    'SLV': {'metal': 'silver', 'holds': 'physical silver (trust)', 'tag': 'collectible', 'evidence': 'product_type_only', 'source': NO_ROW},
    'SIVR': {'metal': 'silver', 'holds': 'physical silver (trust)', 'tag': 'collectible', 'evidence': 'product_type_only', 'source': NO_ROW},
    'PSLV': {'metal': 'silver', 'holds': 'physical silver (a foreign, Canadian-listed trust)', 'tag': 'not_tagged', 'evidence': 'not_tagged',
             'source': 'believed to fall under the passive-foreign-investment-company rules, not the collectibles rule: needs a sourced statement'},
    'DBC': {'metal': 'commodity basket', 'holds': 'futures contracts', 'tag': 'not_tagged', 'evidence': 'not_tagged',
            'source': 'futures-based commodity pool (Schedule K-1, section 1256 contracts): a different rule'},
    'PDBC': {'metal': 'commodity basket', 'holds': 'futures contracts', 'tag': 'not_tagged', 'evidence': 'not_tagged',
             'source': 'futures-based commodity pool (Schedule K-1, section 1256 contracts): a different rule'},
}

ASSUMPTION = {'code': 'collectibles_classification_is_a_team_assumption',
              'message': 'Shares of a physically backed metal trust are treated as a collectible (long-term gain at the ordinary rate, capped at 28%). The classification is legal knowledge, not a row in the supplied tables; '
                         'the evidence level of each fund is in annual_tax/collectibles_tags.py.'}


def collectible_tag(ticker, levels=('documented', 'product_type_only')):
    """-> the tag entry if `ticker` is a collectible at one of the given evidence levels, else None (an unknown ticker is NOT a collectible)."""
    entry = TAGS.get(str(ticker).upper())
    if entry is None or entry['tag'] != 'collectible' or entry['evidence'] not in levels:
        return None
    return dict(entry, ticker=str(ticker).upper(), assumption=ASSUMPTION['code'])


def is_collectible(ticker, levels=('documented', 'product_type_only')):
    return collectible_tag(ticker, levels) is not None
