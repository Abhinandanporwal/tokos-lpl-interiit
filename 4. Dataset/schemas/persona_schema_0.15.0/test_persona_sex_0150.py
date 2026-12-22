"""Persona schema 0.15.0: the optional household.<person>.sex. Run from this folder:  python -m unittest test_persona_sex_0150  (needs jsonschema; the records folder path is the first argument of PERSONA_RECORDS or ../records)"""
import copy
import glob
import json
import os
import unittest

from jsonschema import Draft202012Validator

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, "schema", "persona.schema.json"), encoding="utf-8") as _fh:
    SCHEMA = json.load(_fh)
REC = os.environ.get("PERSONA_RECORDS") or os.path.join(HERE, "..", "records")
V = Draft202012Validator(SCHEMA)
FILES = sorted(f for f in glob.glob(os.path.join(REC, "P*.json")) if os.path.basename(f)[1:-5].isdigit())


def load(f):
    with open(f, encoding="utf-8") as fh:
        return json.load(fh)


@unittest.skipUnless(FILES, "no persona records found (set PERSONA_RECORDS)")
class Sex(unittest.TestCase):
    def test_every_record_still_validates(self):
        bad = [os.path.basename(f) for f in FILES if list(V.iter_errors(load(f)))]
        self.assertEqual(bad, [])

    def test_sex_values(self):
        p = copy.deepcopy(load(FILES[0]))
        p["schema_version"] = "0.15.0"
        for v in ("female", "male", None):
            q = copy.deepcopy(p)
            q["household"]["primary"]["sex"] = v
            self.assertEqual(list(V.iter_errors(q)), [], v)
        for v in ("x", 1, "Female"):
            q = copy.deepcopy(p)
            q["household"]["primary"]["sex"] = v
            self.assertTrue(list(V.iter_errors(q)), v)
        self.assertEqual(list(V.iter_errors(p)), [])


if __name__ == "__main__":
    unittest.main()
