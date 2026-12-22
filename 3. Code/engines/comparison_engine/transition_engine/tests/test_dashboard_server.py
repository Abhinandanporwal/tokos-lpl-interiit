"""The dashboard's server and live runs: the API answers, the static page is served, a catalogue case runs live with its expectations and its proof, the server refuses to listen beyond this machine by default."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.abspath(os.path.join(HERE, ".."))
for p in (os.path.join(ENGINE, "src"), ENGINE, HERE):
    sys.path.insert(0, p)

from dashboard import server as srv  # noqa: E402


class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cat = {"built_at": "t", "engine_fingerprint": "x", "git_head": "g", "max_accuracy": False, "n_cases": 1, "n_ok": 1, "families": {"basics": {"cases": 1, "ok": 1, "refused_as_expected": 0}}, "seconds": 1, "not_covered": ["a"],
               "cases": [{"id": "BAS-001", "family": "basics", "title": "t", "ok": True, "status": "ok", "grand_total_cost": 1.0, "seconds": 0.1, "failures": [], "branches": [{"verification": {"ok": True, "n_total": 3}, "audit": {"tried": 5, "beaten": 0}}]}]}
        json.dump(cat, open(os.path.join(cls.tmp, "catalogue.json"), "w"))
        srv.load(cls.tmp)
        cls.httpd = srv.SingleBindServer(("127.0.0.1", 0), srv.Handler)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def get(self, path):
        return urllib.request.urlopen("http://127.0.0.1:%d%s" % (self.port, path), timeout=20)

    def test_health_and_the_page(self):
        self.assertTrue(json.load(self.get("/api/health"))["ok"])
        html = self.get("/").read().decode("utf-8")
        self.assertIn("Transition cost engine", html)
        for f in ("/app.js", "/content.js", "/style.css"):
            self.assertGreater(len(self.get(f).read()), 500, f)

    def test_the_catalogue_endpoints(self):
        c = json.load(self.get("/api/catalogue"))
        self.assertTrue(c["built"])
        self.assertEqual(c["cases"][0]["n_checks"], 3)
        self.assertGreater(len(c["registered"]), 200)                                                     # every case the catalogue defines can be listed (and run live) before any saved run
        one = json.load(self.get("/api/catalogue/case?id=BAS-001"))
        self.assertEqual(one["id"], "BAS-001")
        with self.assertRaises(Exception):
            self.get("/api/catalogue/case?id=NOPE")

    def test_nothing_outside_static_is_served(self):
        with self.assertRaises(Exception):
            self.get("/../server.py")

    def test_it_refuses_to_listen_beyond_this_machine_unless_told_to(self):
        p = subprocess.run([sys.executable, os.path.join(ENGINE, "dashboard", "server.py"), "--host", "0.0.0.0", "--port", "0"], capture_output=True, text=True, timeout=60)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("allow-remote", (p.stderr + p.stdout))


class LiveRun(unittest.TestCase):
    def run_case(self, cid, **kw):
        from dashboard import live
        r = live.Run("t", {})
        live.execute(r, dict({"case_id": cid}, **kw))
        return r.events

    def test_a_catalogue_case_runs_live_with_its_expectations_story_and_proof(self):
        ev = self.run_case("ANN-015")
        kinds = [(e["kind"], e["stage"]) for e in ev]
        self.assertIn(("client", "client"), kinds)
        res = next(e for e in ev if e["kind"] == "result")["data"]
        self.assertEqual(res["status"], "ok")
        self.assertTrue(any(l["id"] == "total" for l in res["story"]["lines"]))
        self.assertTrue(next(e for e in ev if e["stage"] == "expectations")["data"]["ok"])
        v = next(e for e in ev if e["stage"] == "verify")["data"]
        self.assertTrue(v["ok"], [c["id"] for c in v["checks"] if not c["ok"]])
        orc = next(e for e in ev if e["stage"] == "oracle")["data"]
        self.assertEqual(orc["beaten"], 0)                                                                 # the alternatives are priced in the SAME annuity branch as the answer
        self.assertEqual(next(e for e in ev if e["kind"] == "summary")["data"]["ok"], 1)

    def test_a_refusal_is_shown_as_a_refusal_with_its_reason(self):
        ev = self.run_case("REF-003")                                                                     # a negative weight
        res = next(e for e in ev if e["kind"] == "result")["data"]
        self.assertNotEqual(res["status"], "ok")
        self.assertIn("negative", res["reason"])


class OptimiserEndpoints(unittest.TestCase):
    """POST /api/price and /api/describe: the optimiser's call over HTTP, answered by the supervised worker process"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        srv.load(cls.tmp)
        cls.httpd = srv.SingleBindServer(("127.0.0.1", 0), srv.Handler)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.req = json.load(open(os.path.join(ENGINE, "examples", "request_minimal.json"), encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        if srv.STATE.get("worker"):
            srv.STATE["worker"].close()
            srv.STATE["worker"] = None

    def post(self, path, body, raw=False):
        data = body if raw else json.dumps(body).encode("utf-8")
        r = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path), data=data, headers={"Content-Type": "application/json"})
        try:
            resp = urllib.request.urlopen(r, timeout=300)
            return resp.status, json.load(resp)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    def test_price_answers_with_the_contract(self):
        code, out = self.post("/api/price", self.req)
        self.assertEqual(code, 200)
        self.assertEqual(out["status"], "ok")
        self.assertTrue(out["results"][0]["trusted"])
        self.assertEqual(out["request_id"], "example-minimal")

    def test_describe(self):
        code, out = self.post("/api/describe", {"ci": self.req["ci"]})
        self.assertEqual(code, 200)
        self.assertGreater(out["weight_base"]["value"], 0)

    def test_a_bad_body_is_a_refusal_not_a_server_error(self):
        code, out = self.post("/api/price", b"{not json", raw=True)
        self.assertEqual(code, 400)
        self.assertEqual(out["error"]["code"], "bad_request")
        code, out = self.post("/api/price", [1, 2])
        self.assertEqual(code, 400)
        code, out = self.post("/api/price", {"ci": {}})
        self.assertEqual(code, 200)
        self.assertEqual(out["status"], "error")

    def test_contract_and_cases_and_examples(self):
        c = json.load(urllib.request.urlopen("http://127.0.0.1:%d/api/price/contract" % self.port, timeout=20))
        self.assertIn("ci_legacy_schema", c["error_codes"])
        self.assertIn("ci", c["example_request"])
        g = json.load(urllib.request.urlopen("http://127.0.0.1:%d/api/gateway/cases" % self.port, timeout=20))
        self.assertGreaterEqual(g["n_cases"], 90)
        e = json.load(urllib.request.urlopen("http://127.0.0.1:%d/examples/request_full.json" % self.port, timeout=20))
        self.assertIn("pis", e)
        with self.assertRaises(urllib.error.HTTPError):
            urllib.request.urlopen("http://127.0.0.1:%d/examples/../README.md" % self.port, timeout=20)


if __name__ == "__main__":
    unittest.main()
