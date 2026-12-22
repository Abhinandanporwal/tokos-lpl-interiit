"""Fixed data-folder layout used by the ported modules (copied from v4.3 config.ASSET_DOMAINS / REFERENCE_DIR)."""
from ..config import DATA_DIR

REFERENCE_DIR = DATA_DIR / "reference"          # team reference tables shipped with optengine (copied from v4.3)
STATE_RULES_DIR = REFERENCE_DIR / "state_rules" / "rules"

ASSET_DOMAINS = {   # which domain folders hold prices / distributions for the universe
    "prices": ["02_ETFs_and_mutual_funds", "03_Bonds_and_nominal_Treasuries", "04_TIPS",
               "05_Cash_and_T-bills", "06_Gold_and_commodities", "08_Real_estate_listed_REIT_or_fund"],
    "series": {"treasury": "03_Bonds_and_nominal_Treasuries", "tips": "04_TIPS",
               "cpi": "12_Cross_cutting_inflation_and_reference"},
}
