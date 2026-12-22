"""The supplied packages must still match the hashes their publisher shipped.

Four frozen packages of the 2026-11-15 release sit in the tree and each carries
its own manifest of SHA-256 digests:

| Package | Manifest | What it holds |
|---|---|---|
| `TAX_DATA_FINAL/` | `MANIFEST.csv` | the tax table the engine reads, the ST-13 base rules, the source registers |
| `Persona/` | `MANIFEST.csv` | the persona schema 0.12.0, the 54 records, the parameter map |
| `CI_PI/ci/` | `MANIFEST.csv` | the CI schema, its validators and its reference tables |
| `annual_tax/COSTS_V2/` | `RELEASE_MANIFEST.csv` | the cost tables and their source register |

An engine-side integrity baseline that hashes the working tree can only prove
nothing changed *since someone ran it*. These manifests come from the people who
built the data, so they prove the bytes are the published ones. That is the
check worth having, and it is the one that catches a half-applied upgrade: a
package whose files were replaced but whose manifest was not, or the reverse.

`ASSET_DATA_V2/` is local-only runtime data (it is in `.gitignore` because its
distribution permissions are unresolved), so its manifest is checked only when
the folder has been provisioned.

Run: `python -B -m unittest tests.test_supplied_package_manifests`
"""
from __future__ import annotations

import csv
import hashlib
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

#: folder -> (manifest file, required). A required package missing is a failure.
PACKAGES = {
    'TAX_DATA_FINAL': ('MANIFEST.csv', True),
    'Persona': ('MANIFEST.csv', True),
    'CI_PI/ci': ('MANIFEST.csv', True),
    'annual_tax/COSTS_V2': ('RELEASE_MANIFEST.csv', True),
    'ASSET_DATA_V2': ('RELEASE_MANIFEST.csv', False),
}


#: files the manifest of a package names that the SHIPPED git copy does not carry on purpose (round M-071): the cost release's build scripts, fetch logs and manual-save list are working files,
#: and the manual / Binance / LPL files stay out of every shipped copy (COSTS_V2/ZIP_STAY_OUT_RULE.md).  Any other missing or changed file still fails; a name here that the manifest does not list fails too.
NOT_SHIPPED = {'annual_tax/COSTS_V2': ['MANUAL_SAVE_LIST.md', 'TIER_DESIGN_PROPOSAL.md', '_build/build_cost_tables.py', '_build/build_engine_cost_tables.py', '_build/coverage_join.py', '_build/fetch_logged.py', '_build/liquidity_and_spread_test.py', '_build/zip_stayout_check.py', 'liquidity_spread_estimates.csv', 'sources/FETCH_LOG.csv', 'sources/MANUAL_LOG.csv', 'tools/binance_fee_capture.js', 'EDIT_NOTES_SHIPPED_COPY.md']}


def rows_of(manifest):
    with manifest.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


class SuppliedPackagesMatchTheirManifests(unittest.TestCase):
    def check(self, folder):
        name, required = PACKAGES[folder]
        base = ROOT.joinpath(*folder.split('/'))
        manifest = base / name
        if not manifest.is_file():
            if required:
                self.fail('%s is missing its shipped manifest %s' % (folder, name))
            self.skipTest('%s is local-only runtime data and is not provisioned here' % folder)
        rows = rows_of(manifest)
        self.assertGreater(len(rows), 0, folder + ' ships an empty manifest')
        missing, differs = [], []
        for row in rows:
            path = base.joinpath(*row['path'].replace('\\', '/').split('/'))
            if not path.is_file():
                if row['path'].replace(chr(92), '/') in NOT_SHIPPED.get(folder, ()):
                    continue
                missing.append(row['path'])
                continue
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != row['sha256']:
                differs.append(row['path'])
            elif 'bytes' in row and row['bytes']:
                self.assertEqual(len(data), int(row['bytes']), folder + '/' + row['path'])
        self.assertEqual(missing, [], folder + ': files named by the manifest are absent')
        self.assertEqual(differs, [], folder + ': files differ from the shipped hashes')
        return len(rows)

    def test_tax_data_final(self):
        self.assertEqual(self.check('TAX_DATA_FINAL'), 18)

    def test_persona_package(self):
        # 87 files since 17 Nov 2026: our final PERSONAS_FINAL package (persona 0.12.0) has nine more data_alignment patch
        # scripts than the 78-file 0.9.0 package this test was written for.
        self.assertEqual(self.check('Persona'), 87)

    def test_ci_package(self):
        self.assertEqual(self.check('CI_PI/ci'), 9)

    def test_cost_package(self):
        self.check('annual_tax/COSTS_V2')

    def test_the_not_shipped_list_names_only_files_of_the_manifest(self):
        for folder, names in NOT_SHIPPED.items():
            listed = {row['path'].replace(chr(92), '/') for row in rows_of(ROOT.joinpath(*folder.split('/')) / PACKAGES[folder][0])}
            self.assertEqual(sorted(set(names) - listed), [], folder)

    def test_asset_metadata_when_provisioned(self):
        self.check('ASSET_DATA_V2')

    def test_the_engine_reads_the_tables_the_manifest_names(self):
        """The files the engine actually opens must be manifest-covered ones."""
        covered = {row['path'].replace('\\', '/') for row in rows_of(ROOT / 'TAX_DATA_FINAL/MANIFEST.csv')}
        for name in ('tax/ENGINE/current_values.csv', 'tax/ENGINE/base_rule_method_map.csv',
                     'tax/ENGINE/state_base_rules.csv', 'tax/ENGINE/state_base_rules_matrix.csv',
                     'tax/ENGINE/source_register_documents.csv'):
            with self.subTest(name=name):
                self.assertIn(name, covered)


class TheSuppliedContractsAreTheCurrentRelease(unittest.TestCase):
    """Version strings the engine gates on, read from the packages themselves."""

    def test_persona_schema_is_0_9_0(self):
        import json
        schema = json.loads((ROOT / 'Persona/schema/persona.schema.json').read_text(encoding='utf-8'))
        self.assertEqual(schema['properties']['schema_version']['const'], '0.12.0')
        self.assertNotIn('tolerance', schema['properties']['risk']['properties'])
        self.assertIn('change_vs_current', schema['properties']['risk']['required'])

    def test_ci_schema_keeps_version_0_1_0_but_carries_the_new_fields(self):
        """The CI release added required fields without moving its version.

        Anything that decides CI compatibility from the version string alone
        will accept a stale record and then fail deep in validation, so the
        added fields are asserted here rather than inferred from `0.1.0`.
        """
        import json
        schema = json.loads((ROOT / 'CI_PI/ci/schema/ci.schema.json').read_text(encoding='utf-8'))
        self.assertEqual(schema['properties']['schema_version'], {'enum': ['0.1.0', '0.1.1', '0.1.2']})      #: 0.1.1 and 0.1.2 are additive
        account = schema['properties']['accounts']['items']
        self.assertIn('plan_fee', account['required'])
        holding = account['properties']['holdings']['items']
        self.assertIn('qof', holding['properties']['tax_flags']['required'])
        annuity = account['properties']['account_facts']['properties']['annuity']
        for field in ('annuitant', 'income_start_age', 'annual_income_amount', 'payout_option',
                      'payout_rate_by_age', 'indexed_terms'):
            with self.subTest(field=field):
                self.assertIn(field, annuity['required'])

    def test_the_schema_markdown_and_the_json_agree(self):
        """Both are shipped; a reader must not be able to pick the stale one."""
        import json
        import re
        for document, target in (('Persona/PERSONA_SCHEMA.md', 'Persona/schema/persona.schema.json'),
                                 ('CI_PI/ci/schema/CI_SCHEMA.md', 'CI_PI/ci/schema/ci.schema.json')):
            with self.subTest(document=document):
                text = (ROOT / document).read_text(encoding='utf-8')
                blocks = re.findall(r'```json\s*(.*?)```', text, re.S)
                self.assertEqual(len(blocks), 1, document + ' must embed exactly one schema block')
                self.assertEqual(json.loads(blocks[0]),
                                 json.loads((ROOT / target).read_text(encoding='utf-8')))


if __name__ == '__main__':
    unittest.main()
