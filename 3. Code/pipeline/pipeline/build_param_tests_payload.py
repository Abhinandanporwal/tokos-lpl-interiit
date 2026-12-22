"""BUILD the payload of a TEST job for Param (18 Nov 2026): the two engines with their tests, laid out with the SAME project-relative paths the tests expect, so the full suites can run on a compute node
instead of this laptop.   python pipeline/build_param_tests_payload.py [--out loop/param_pkg/tests_payload.tgz]

Layout inside the archive (P/ = the project root):
  P/INTEGRATION_2026-11-17/tax_engine/annual_tax_engine_v2/...            everything except stress/, outputs/, _update_log/, cluster_tools/, caches, PDFs
  P/INTEGRATION_2026-11-17/transition_engine/transition_engine_v2/...     everything except results/, _update_log/, caches
  P/INTEGRATION_2026-11-17/data/unzipped/ASSET_DATA_FINAL/ASSET_DATA_V2/other_tables/fund_tax_character/fund_payment_character.csv   (holdings income tests)
  P/CLIENTS_100_2026-11-16/all_ci.json, all_personas.json                  (the tests that run on real synthetic clients)
Nothing is submitted; nothing touches Param. Byte-identical copies (locked data is only read)."""
import argparse
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PROJECT = ROOT.parent
INTEG = PROJECT / "INTEGRATION_2026-11-17"
SKIP_DIRS = {"__pycache__", ".git", "stress", "outputs", "_update_log", "cluster_tools", "results", "_venv", "runs_persona"}


def add_tree(tf, src: Path, arc_root: str, skip=SKIP_DIRS):
    n = 0
    for p in sorted(src.rglob("*")):
        rel = p.relative_to(src)
        if any(part in skip for part in rel.parts) or not p.is_file() or p.suffix in (".pyc", ".pdf"):
            continue
        tf.add(p, arcname=arc_root + "/" + rel.as_posix())
        n += 1
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "loop" / "param_pkg" / "tests_payload.tgz"))
    a = ap.parse_args()
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(out, "w:gz", compresslevel=3) as tf:
        n1 = add_tree(tf, INTEG / "tax_engine" / "annual_tax_engine_v2", "P/INTEGRATION_2026-11-17/tax_engine/annual_tax_engine_v2")
        n2 = add_tree(tf, INTEG / "transition_engine" / "transition_engine_v2", "P/INTEGRATION_2026-11-17/transition_engine/transition_engine_v2")
        pay = INTEG / "data" / "unzipped" / "ASSET_DATA_FINAL" / "ASSET_DATA_V2" / "other_tables" / "fund_tax_character" / "fund_payment_character.csv"
        tf.add(pay, arcname="P/INTEGRATION_2026-11-17/data/unzipped/ASSET_DATA_FINAL/ASSET_DATA_V2/other_tables/fund_tax_character/fund_payment_character.csv")
        base = INTEG / "data" / "unzipped" / "ASSET_DATA_FINAL" / "ASSET_DATA_V2"
        tf.add(base / "01_Equities_and_indices" / "distributions.csv", arcname="P/INTEGRATION_2026-11-17/data/unzipped/ASSET_DATA_FINAL/ASSET_DATA_V2/01_Equities_and_indices/distributions.csv")
        for pr in sorted(base.glob("*/prices.csv")):                                    # the price files: units = value / price (19 Nov)
            tf.add(pr, arcname="P/INTEGRATION_2026-11-17/data/unzipped/ASSET_DATA_FINAL/ASSET_DATA_V2/" + pr.parent.name + "/prices.csv")
        for name in ("all_ci.json", "all_personas.json"):
            tf.add(PROJECT / "CLIENTS_100_2026-11-16" / name, arcname="P/CLIENTS_100_2026-11-16/" + name)
    print("payload %s  %.0f MB  tax files %d, transition files %d" % (out, out.stat().st_size / 1e6, n1, n2))


if __name__ == "__main__":
    main()
