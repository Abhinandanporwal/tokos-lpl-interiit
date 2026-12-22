"""The optimiser's entry point (src/transition/gateway.py): every case of tests/gateway_cases.py, the published examples, the loop mode of tools/price.py and the supervised worker."""
import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.abspath(os.path.join(HERE, ".."))
for p in (os.path.join(ENGINE, "src"), ENGINE, HERE):
    sys.path.insert(0, p)

import gateway_cases as GC  # noqa: E402
from transition import gateway as G  # noqa: E402


class Cases(unittest.TestCase):
    def test_every_interface_case_passes(self):
        bad = []
        for c in GC.REGISTRY:
            r = GC.run_case(c)
            if not r["ok"]:
                bad.append("%s %s: %s" % (r["id"], r["title"], [x["text"] for x in r["checks"] if not x["ok"]][:3]))
        self.assertEqual(bad, [])
        self.assertGreaterEqual(len(GC.REGISTRY), 90)

    def test_ids_are_unique_and_every_group_is_used(self):
        ids = [c.id for c in GC.REGISTRY]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual({c.group for c in GC.REGISTRY}, {"client", "proposal", "options", "moves", "output", "loop"})


class Examples(unittest.TestCase):
    def test_the_published_examples_price(self):
        for name in ("request_minimal", "request_full", "request_follow_record"):
            req = json.load(open(os.path.join(ENGINE, "examples", name + ".json"), encoding="utf-8"))
            out = G.price(req)
            self.assertEqual(out["status"], "ok", (name, out.get("error")))
            self.assertTrue(all(r["trusted"] for r in out["results"]), name)
            json.dumps(out, allow_nan=False)

    def test_the_minimal_example_finds_its_persona(self):
        req = json.load(open(os.path.join(ENGINE, "examples", "request_minimal.json"), encoding="utf-8"))
        self.assertNotIn("persona", req)
        out = G.price(req)
        self.assertEqual(out["client"]["persona_source"], "reference")


class Contract(unittest.TestCase):
    def test_the_gateway_never_raises(self):
        for junk in (None, 5, "x", [], [1], {}, {"ci": 1}, {"ci": {}, "pi": 1}, {"ci": None}, {"pi": {"weights": {"VTI": 1}}}, {"ci": {"persona_id": "P17"}, "pi": {}}, {"ci": {"accounts": 5}, "persona": {}, "pi": {"weights": {"VTI": 1}}}):
            for fn in (G.price, G.describe):
                out = fn(junk)
                self.assertIn(out["status"], ("error", "ok", "partial"), (junk, fn.__name__))
                self.assertNotEqual((out.get("error") or {}).get("code"), "internal_error", (junk, fn.__name__, out.get("error")))             # junk is a refusal that names the field, never an internal error
                json.dumps(out, allow_nan=False)

    def test_error_codes_are_documented(self):
        out = G.price({})
        self.assertIn(out["error"]["code"], G.CODES)

    def test_a_repeat_hits_the_cache_and_agrees(self):
        req = json.load(open(os.path.join(ENGINE, "examples", "request_minimal.json"), encoding="utf-8"))
        G.clear_cache()
        a = G.price(req)
        b = G.price(req)
        self.assertFalse(a["prepared_from_cache"])
        self.assertTrue(b["prepared_from_cache"])
        self.assertEqual(a["results"][0]["summary"]["grand_total_cost"], b["results"][0]["summary"]["grand_total_cost"])

    def test_the_cache_does_not_mix_clients(self):
        req = json.load(open(os.path.join(ENGINE, "examples", "request_minimal.json"), encoding="utf-8"))
        a = G.price(req)
        req2 = json.loads(json.dumps(req))
        req2["ci"]["accounts"][0]["holdings"][0]["lots"][0]["basis_total"] = 1.0                   # a different basis is a different client
        b = G.price(req2)
        self.assertNotEqual(a["results"][0]["summary"]["grand_total_cost"], b["results"][0]["summary"]["grand_total_cost"])

    def test_editing_the_callers_dict_after_a_call_cannot_change_a_cached_client(self):
        req = json.load(open(os.path.join(ENGINE, "examples", "request_minimal.json"), encoding="utf-8"))
        G.clear_cache()
        first = G.price(dict(req, options={"record": True}))
        c1 = first["results"][0]["summary"]["grand_total_cost"]
        req["ci"]["accounts"][0]["holdings"][0]["lots"][0]["basis_total"] = 1.0                       # the optimiser edits its CI in place...
        second = G.price(req)
        self.assertNotEqual(second["results"][0]["summary"]["grand_total_cost"], c1)
        req["ci"]["accounts"][0]["holdings"][0]["lots"][0]["basis_total"] = json.load(open(os.path.join(ENGINE, "examples", "request_minimal.json"), encoding="utf-8"))["ci"]["accounts"][0]["holdings"][0]["lots"][0]["basis_total"]
        third = G.price(req)                                                                           #...and puts the original content back: the first client is hit again, unchanged
        self.assertTrue(third["prepared_from_cache"])
        self.assertEqual(third["results"][0]["summary"]["grand_total_cost"], c1)

    def test_the_request_is_not_modified(self):
        req = json.load(open(os.path.join(ENGINE, "examples", "request_full.json"), encoding="utf-8"))
        before = json.dumps(req, sort_keys=True)
        G.price(req)
        G.describe(req)
        self.assertEqual(json.dumps(req, sort_keys=True), before)

    def test_summary_detail_is_smaller_and_equal(self):
        req = json.load(open(os.path.join(ENGINE, "examples", "request_minimal.json"), encoding="utf-8"))
        full = G.price(req)
        small = G.price(dict(req, options={"detail": "summary"}))
        self.assertLess(len(json.dumps(small)), len(json.dumps(full)) / 3)
        self.assertEqual(full["results"][0]["summary"]["grand_total_cost"], small["results"][0]["summary"]["grand_total_cost"])


class Loop(unittest.TestCase):
    def test_loop_mode_answers_one_line_per_line_and_survives_bad_input(self):
        req = json.load(open(os.path.join(ENGINE, "examples", "request_minimal.json"), encoding="utf-8"))
        lines = [json.dumps(req), "this is not json", json.dumps({"op": "describe", "request": {"ci": req["ci"]}}), json.dumps({"ci": 5}), json.dumps(req)]
        p = subprocess.run([sys.executable, os.path.join(ENGINE, "tools", "price.py"), "--serve"], input="\n".join(lines) + "\n", capture_output=True, text=True, timeout=300)
        out = [json.loads(l) for l in p.stdout.splitlines()]
        self.assertEqual(len(out), 5, p.stderr[-300:])
        self.assertEqual([o["status"] for o in out], ["ok", "error", "ok", "error", "ok"])
        self.assertEqual(out[1]["error"]["code"], "bad_request")
        self.assertIn("weight_base", out[2])
        self.assertTrue(out[4]["prepared_from_cache"])

    def test_loop_mode_reads_utf8_whatever_the_locale(self):
        req = json.load(open(os.path.join(ENGINE, "examples", "request_minimal.json"), encoding="utf-8"))
        req["request_id"] = "caf\u00e9-\u2014-\u4e2d"
        line = json.dumps(req, ensure_ascii=False)
        env = dict(os.environ, PYTHONUTF8="0", PYTHONIOENCODING="cp1252")
        p = subprocess.run([sys.executable, os.path.join(ENGINE, "tools", "price.py"), "--serve"], input=(line + "\n").encode("utf-8"), capture_output=True, timeout=300, env=env)
        out = json.loads(p.stdout.decode("utf-8").splitlines()[0])
        self.assertEqual(out["status"], "ok", p.stderr[-300:])
        self.assertEqual(out["request_id"], req["request_id"])

    def test_file_mode_exit_codes(self):
        ok = subprocess.run([sys.executable, os.path.join(ENGINE, "tools", "price.py"), os.path.join(ENGINE, "examples", "request_minimal.json"), "--summary"], capture_output=True, text=True, timeout=300)
        self.assertEqual(ok.returncode, 0, ok.stderr[-300:])
        self.assertIn("status: ok", ok.stdout)

    def test_the_supervised_worker_survives_a_dead_child(self):
        from dashboard.worker import PriceWorker
        w = PriceWorker(timeout=120)
        try:
            req = json.load(open(os.path.join(ENGINE, "examples", "request_minimal.json"), encoding="utf-8"))
            a, why = w.call("price", req)
            self.assertIsNone(why)
            self.assertEqual(a["status"], "ok")
            w.proc.kill()                                                                              # the native solver dies (out of memory): the next call starts a new child
            w.proc.wait()
            b, why = w.call("price", req)
            self.assertIsNone(why)
            self.assertEqual(b["status"], "ok")
            self.assertGreaterEqual(w.restarts, 1)
        finally:
            w.close()

    def test_the_worker_times_out_without_taking_the_caller_down(self):
        from dashboard.worker import PriceWorker
        w = PriceWorker(timeout=0.01)
        try:
            req = json.load(open(os.path.join(ENGINE, "examples", "request_minimal.json"), encoding="utf-8"))
            a, why = w.call("price", req)
            self.assertIsNone(a)
            self.assertIn("did not answer", why)
        finally:
            w.close()


class Reader(unittest.TestCase):
    def test_one_reader_of_a_portfolio_record(self):
        import dashboard.cases as cases
        from transition import pireader
        self.assertIs(cases.weights_from_pi, pireader.weights_from_record)


if __name__ == "__main__":
    unittest.main()
