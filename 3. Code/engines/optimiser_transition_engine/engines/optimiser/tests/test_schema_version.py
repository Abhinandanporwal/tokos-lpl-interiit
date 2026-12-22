""" (1 Dec 2026): a CI whose schema_version the data root's CI_FINAL schema does not know is refused with one clear sentence naming the package to use; a known version passes as before.
Stand-in schemas only (no data root needed). Run: python tests/test_schema_version.py"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _harness import run_tests  # noqa: E402
from optengine.lib import m0_intake as M  # noqa: E402

OLD = {"type": "object", "properties": {"schema_version": {"enum": ["0.1.0", "0.1.1"]}}}
NEW = {"type": "object", "properties": {"schema_version": {"enum": ["0.1.0", "0.1.1", "0.1.2"]}}}
PERSONA_SCHEMA = {"type": "object"}


def refused(ci, schema):
    try:
        M.validate_inputs({}, ci, None, PERSONA_SCHEMA, schema, ".")
    except M.IntakeError as e:
        return str(e)
    return None


def test_an_old_data_root_refuses_a_0_1_2_ci_in_one_sentence():
    msg = refused({"schema_version": "0.1.2"}, OLD)
    assert msg is not None
    assert "'0.1.2'" in msg and "only knows ['0.1.0', '0.1.1']" in msg and "CI_FINAL_0.1.2.zip" in msg, msg
    assert msg.count("/") < 12, msg                                                         # one sentence, not a list of schema paths


def test_a_known_version_is_not_refused_by_the_version_check():
    # rules.py is read from "." and does not exist here: reaching that step means the schema step passed
    try:
        M.validate_inputs({}, {"schema_version": "0.1.2"}, None, PERSONA_SCHEMA, NEW, ".")
    except M.IntakeError as e:
        raise AssertionError("refused: %s" % e)
    except (FileNotFoundError, OSError, ImportError, AttributeError):
        pass


def test_the_persona_is_not_subject_to_the_ci_version_check():
    try:
        M.validate_inputs({"schema_version": "9.9.9"}, {"schema_version": "0.1.0"}, None, PERSONA_SCHEMA, OLD, ".")
    except M.IntakeError as e:
        raise AssertionError("refused: %s" % e)
    except (FileNotFoundError, OSError, ImportError, AttributeError):
        pass


def test_the_advisor_pi_is_checked_too():
    try:
        M.validate_inputs({}, {"schema_version": "0.1.0"}, {"schema_version": "0.1.2"}, PERSONA_SCHEMA, OLD, ".")
    except M.IntakeError as e:
        assert "advisor PI: declares CI schema '0.1.2'" in str(e), str(e)
        return
    raise AssertionError("not refused")


if __name__ == "__main__":
    sys.exit(run_tests(globals()))
