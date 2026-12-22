""" (3 Dec 2026; was): the tax engine embedded in this folder is the standalone tax engine  byte for byte (every file both have). `tax_engine/EMBEDDED_FROM_TAX_ENGINE.csv` lists the size and SHA-256 of each of those files as they are in
tax_engine; the test checks that every one of them is still exactly that (a changed line ending counts). Run from the project folder:  python -B -m unittest tests.test_embedded_tax_engine"""
import csv
import hashlib
import json
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TAX = ROOT / "tax_engine"


class EmbeddedTaxEngine(unittest.TestCase):
    def test_every_shared_file_is_byte_for_byte_the_one_of_tax_engine_v15(self):
        with open(TAX / "EMBEDDED_FROM_TAX_ENGINE.csv", encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertGreater(len(rows), 500)
        bad = []
        for r in rows:
            p = TAX / r["path"]
            b = p.read_bytes() if p.is_file() else b""
            b = b if b"\x00" in b else b.replace(b"\r\n", b"\n")
            if len(b) != int(r["bytes"]) or hashlib.sha256(b).hexdigest() != r["sha256"]:
                bad.append(r["path"])
        self.assertEqual(bad, [], "files that are not tax_engine's bytes")

    def test_the_list_covers_the_code_of_the_tax_engine(self):
        with open(TAX / "EMBEDDED_FROM_TAX_ENGINE.csv", encoding="utf-8", newline="") as f:
            listed = {r["path"] for r in csv.DictReader(f)}
        code = {p.relative_to(TAX).as_posix() for p in (TAX / "annual_tax").rglob("*.py")}
        self.assertEqual(sorted(code - listed), [])

    def test_the_ci_schema_copy_knows_0_1_2(self):
        sch = json.loads((TAX / "CI_PI" / "ci" / "schema" / "ci.schema.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(sch["properties"]["schema_version"]["enum"], ["0.1.0", "0.1.1", "0.1.2"])


if __name__ == "__main__":
    unittest.main()
