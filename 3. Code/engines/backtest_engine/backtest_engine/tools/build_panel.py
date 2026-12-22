"""Build the cached monthly panel: python tools/build_panel.py [ASSET_DATA_V2 folder] [cache folder]"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from btengine.data.build import build  # noqa: E402

DEFAULT_ASSETS = ROOT.parent / "_final_data" / "ASSET_DATA_FINAL" / "ASSET_DATA_V2"

if __name__ == "__main__":
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_ASSETS
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "cache"
    build(src, out)
