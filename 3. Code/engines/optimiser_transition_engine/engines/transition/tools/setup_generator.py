"""Build the folder the optimisation team's generator expects (`Strategy/`), from the project zips, extracting ONLY the files it reads (17 small files plus the two cache files
that ship inside the generator zip). Idempotent. Nothing is downloaded; the zips are the team's own and stay outside any shared archive (licence rule: ZIP_STAY_OUT_RULE).

    python tools/setup_generator.py [--lpl-dir..]        -> external/Strategy/{generator,ASSET_DATA_V2,COSTS_V2,CI and Personas,TAX_DATA_STANDARD}

The generator is the optimiser team's (generator_v2_share_*.zip). It is used here ONLY to make test inputs (persona, CI, PIs) from the team's data, so the engine is exercised on
cases nobody hand-wrote. Not part of the engine.
"""
import argparse
import glob
import os
import shutil
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.abspath(os.path.join(HERE, ".."))

WANT = {
    "ASSET_DATA_V2_2026-11-13.zip": [
        "ASSET_DATA_V2/PRODUCT_CATALOGUE.csv",
        "ASSET_DATA_V2/10_Annuities/facts.csv",
        "ASSET_DATA_V2/05_Cash_and_T-bills/series.csv",
        "ASSET_DATA_V2/other_tables/02_ETFs_and_mutual_funds/facts_and_metadata/fund_metadata_SEC_all_funds__includes_fee_columns/fund_metadata.csv",
        "ASSET_DATA_V2/other_tables/10_Annuities/annuity_terms/fidelity_deferred_fixed_rates_by_state/rates_all_states.csv",
        "ASSET_DATA_V2/other_tables/fund_tax_character/fund_payment_character.csv",
        "ASSET_DATA_V2/other_tables/fund_tax_character/fund_qualified_dividend_share.csv"],
    "COSTS_V2_2026-11-13.zip": ["COSTS_V2/COST_TABLE_BY_PRODUCT.csv", "COSTS_V2/COST_TIERS_RULES.csv"],
    "TAX_DATA_STANDARD.zip": ["TAX_DATA_STANDARD/tables/state_facts.csv", "TAX_DATA_STANDARD/tables/local_facts.csv"],
}


def extract(zpath, member, dest):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if os.path.exists(dest):
        return
    with zipfile.ZipFile(zpath) as z, z.open(member) as src, open(dest, "wb") as out:
        shutil.copyfileobj(src, out)


def main(lpl):
    root = os.path.join(ENGINE, "external", "Strategy")
    for zname, members in WANT.items():
        zp = os.path.join(lpl, zname)
        for m in members:
            extract(zp, m, os.path.join(root, *m.split("/")))
    # personas and CI: from their zips (schema 0.6.0 and 0.1.0)
    zp = os.path.join(lpl, "personas.zip")
    with zipfile.ZipFile(zp) as z:
        for n in z.namelist():
            if n.startswith("personas/records/P") and n.endswith(".json") or n == "personas/schema/persona.schema.json":
                extract(zp, n, os.path.join(root, "CI and Personas", "personas_V2", n[len("personas/"):]))
    zp = os.path.join(lpl, "ci.zip")
    for n in ("ci/schema/ci.schema.json", "ci/validators/rules.py"):
        extract(zp, n, os.path.join(root, "CI and Personas", "ci_V2", n[len("ci/"):]))
    # the generator and its cache (from the optimiser team's zip)
    gz = glob.glob(os.path.join(lpl, "generator_v2_share_*.zip"))
    if not gz:
        raise SystemExit("generator_v2_share_*.zip not found in %s" % lpl)
    with zipfile.ZipFile(sorted(gz)[-1]) as z:
        for n in ("generator/generator.py", "generator/cache/v2_weekly.csv.gz", "generator/cache/v2_distributions.csv.gz", "generator/CONTEXT_GENERATOR.md"):
            extract(sorted(gz)[-1], n, os.path.join(root, *n.split("/")))
    g21 = glob.glob(os.path.join(lpl, "generator_V2.1_share_*.zip"))                       #  (14 Nov): CI defects and PI styles; same data, same cache
    if g21:
        for n in ("generator/generator_V2_1.py", "generator/CHANGES_V2_1.md"):
            extract(sorted(g21)[-1], n, os.path.join(root, *n.split("/")))
    print("ready:", root)
    return root


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--lpl-dir", default=os.path.abspath(os.path.join(ENGINE, "..")))
    main(ap.parse_args().lpl_dir)
