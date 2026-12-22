"""Local-only runtime data of the cost and holdings tests (round M-071, 22 Nov 2026).  The asset data is not shipped (its distribution permissions are unresolved), so a test that needs it SKIPS with the
reason when it is absent; a test must never fail because of data that is not meant to travel.  With the release staged (ASSET_DATA_V2/ inside the engine folder, and the same release at <root>/../../data/unzipped/ASSET_DATA_FINAL/ASSET_DATA_V2)
every one of them runs."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
ASSET_CATALOGUE = ROOT / 'ASSET_DATA_V2' / 'PRODUCT_CATALOGUE.csv'
REASON = 'ASSET_DATA_V2 is local-only runtime data (its distribution permissions are unresolved: ASSET_DATA_V2/LIMITATIONS_AND_CONSTRAINTS.md) and is not provisioned here; with the release staged the test passes'
needs_asset_data = unittest.skipUnless(ASSET_CATALOGUE.is_file(), REASON)
