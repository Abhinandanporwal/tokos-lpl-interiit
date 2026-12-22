"""Local dashboard for the transition-cost engine.   python dashboard/server.py [--port 8765] [--data results/dashboard]    then open http://127.0.0.1:8765

Serves dashboard/static/ and a small JSON API over the rows that dashboard/build.py priced. Binds to 127.0.0.1 only (the rows derive from licensed team data and must not leave this machine).
  GET  /api/meta            build provenance + coverage
  GET  /api/rows            every priced row (without the flag text)
  GET  /api/row?id=...      one row in full + the client's accounts and the PI's weights
  POST /api/live/start      {n_pi, mode, audit, bands, seed?, version?} -> {id}: generate a NEW random client and price its PIs live
  GET  /api/live/events?id=&since=   the events of a live run (stage by stage, results, audits)
  POST /api/reprice         {"id", "annuity": "keep"|"surrender_all", "mode": "exact"|"fast", "moves": true|false, "bands": false}  -> the engine run again on the stored case, with the plan
  POST /api/price           THE OPTIMISER'S CALL: a request (CI, proposals, optional persona / moves / options) -> the priced answer (docs/15_OPTIMISER_HANDOVER.md). Runs in a supervised worker process.
  POST /api/describe        what the engine will trade for a client (the weight base, what is outside it, tradable tickers, move candidates)
  GET  /api/price/contract  the request / answer contract: keys, options, error codes, a minimal example
  GET  /api/gateway/cases   the optimiser-interface test cases and their last run
Re-pricing only accepts ids that are in rows.jsonl, runs one solve at a time, and never writes anything."""
import argparse
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.abspath(os.path.join(HERE, ".."))
for p in (os.path.join(ENGINE, "src"), os.path.join(ENGINE, "tests"), ENGINE):
    sys.path.insert(0, p)

STATE = {"rows": [], "by_id": {}, "meta": {}, "coverage": {}, "data": None, "cases": {}, "worker": None}
MAX_BODY = 16 * 1024 * 1024                                                # a CI with a few hundred lots is well under 1 MB
LOCK = threading.Lock()                                                    # one engine solve at a time
MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".json": "application/json"}


def load(data):
    STATE["data"] = data
    rows = []
    rows_path = os.path.join(data, "rows.jsonl")
    for line in (open(rows_path, encoding="utf-8") if os.path.exists(rows_path) else []):       # no saved run yet: the dashboard still serves the guide, the live tab and the catalogue
        try:
            rows.append(json.loads(line))
        except ValueError:                                                 # a line cut short by an interrupted run is skipped
            continue
    seen = {}
    for r in rows:                                                         # one row per id (a resumed run can repeat a row): the last one wins
        seen[r["row_id"]] = r
    rows = list(seen.values())
    STATE["rows"] = rows
    STATE["by_id"] = {r["row_id"]: r for r in rows}
    for name in ("meta", "coverage"):
        p = os.path.join(data, name + ".json")
        STATE[name] = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
    if not STATE["coverage"]:
        from dashboard import coverage
        STATE["coverage"] = coverage.build(rows)


def catalogue_file():
    return os.path.join(STATE["data"] or os.path.join(ENGINE, "results", "dashboard"), "catalogue.json")


def catalogue():
    """the catalogue run (tools/run_catalogue.py), re-read when the file changes"""
    path = catalogue_file()
    if not os.path.exists(path):
        return None
    m = os.path.getmtime(path)
    if STATE.get("cat_mtime") != m:
        STATE["cat"] = json.load(open(path, encoding="utf-8"))
        STATE["cat_by_id"] = {c["id"]: c for c in STATE["cat"]["cases"]}
        STATE["cat_mtime"] = m
    return STATE["cat"]


def registered_cases():
    """every case the catalogue DEFINES (so a case can be run live before any saved run exists)"""
    try:
        import catalogue as C
    except Exception:
        return []
    return [{"id": c.id, "family": c.family, "title": c.title, "what": c.what} for c in C.REGISTRY]


def case_of(row):
    key = row["case_id"]
    if key not in STATE["cases"]:
        path = os.path.join(STATE["data"], "cases", key + ".json")
        STATE["cases"][key] = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else None
        if len(STATE["cases"]) > 40:                                       # keep memory small
            STATE["cases"].pop(next(iter(STATE["cases"])))
    return STATE["cases"][key]


def slim(r):
    return {k: v for k, v in r.items() if k not in ("flags",)}


def describe(row):
    case = case_of(row)
    out = {"row": row, "client": None, "pi": None}
    if not case:
        return out
    ci, persona = case["ci"], case["persona"]
    out["client"] = {"persona_id": persona.get("persona_id"), "valuation_date": ci.get("valuation_date"),
                     "accounts": [{"id": a["account_id"], "type": a["account_type"], "bucket": a["tax_bucket"], "scope": a["scope"], "value": a["value"],
                                   "in_kind": a.get("transferable_in_kind"), "holdings": [{"name": (h.get("holding_name") or "")[:46], "ticker": h["product_ref"].get("ticker") or h["product_ref"].get("catalog_id"),
                                                                                          "type": h["product_type"], "value": h["market_value"], "lots": len(h["lots"])} for h in a["holdings"][:14]]} for a in ci["accounts"]]}
    pi = next((p for p in case["pis"] if p["row_id"] == row["row_id"]), None)
    if pi:
        w = pi["weights"]["weights"] if isinstance(pi["weights"], dict) and "weights" in pi["weights"] else pi["weights"]
        tot = sum(w.values()) or 1.0                                        # a generator PI is stored in dollars: show shares
        out["pi"] = {"weights": sorted(({"product": k, "weight": v / tot} for k, v in w.items()), key=lambda x: -x["weight"])[:25], "moves": pi["moves"], "style": pi.get("style"), "params": pi.get("params")}
    return out


def reprice(body):
    """allowlisted id -> one engine run in a CHILD process with a timeout (a hang or crash of the native solver must not take the dashboard down)"""
    import subprocess
    if body.get("id") not in STATE["by_id"]:
        return 404, {"error": "unknown id"}
    clean = {"id": body["id"], "annuity": body.get("annuity", "keep"), "mode": body.get("mode", "exact"), "moves": bool(body.get("moves", True)), "bands": bool(body.get("bands", False))}
    with LOCK:                                                             # one solve at a time (memory)
        try:
            p = subprocess.run([sys.executable, os.path.join(HERE, "reprice.py"), STATE["data"], json.dumps(clean)], capture_output=True, text=True, timeout=120)
        except subprocess.TimeoutExpired:
            return 200, {"status": "timeout", "reason": "the engine did not answer within 120 s; the process was stopped (the dashboard is unaffected)"}
    lines = [l for l in p.stdout.splitlines() if l.startswith("{")]
    if p.returncode != 0 or not lines:
        return 200, {"status": "engine_process_died", "reason": "the engine process ended unexpectedly (code %s): %s" % (p.returncode, p.stderr.strip()[-200:])}
    r = json.loads(lines[-1])
    return r["code"], r["out"]


def worker():
    if STATE["worker"] is None:
        from dashboard.worker import PriceWorker
        STATE["worker"] = PriceWorker(timeout=float(os.environ.get("TRANSITION_PRICE_TIMEOUT", "600")))
    return STATE["worker"]


def optimiser_call(op, request):
    """-> (http code, body). The request is passed to the gateway in the worker process; a dead or stuck engine becomes a refusal envelope, never a server error."""
    from transition import gateway
    if not isinstance(request, dict):
        return 400, gateway._fail(None, "bad_request", "the body must be a JSON object")
    ans, why = worker().call(op, request)
    if ans is None:
        return 503, gateway._fail(request.get("request_id"), "internal_error", why)
    return 200, ans


def _read_json(path):
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def contract():
    from transition import gateway
    ex = os.path.join(ENGINE, "examples", "request_minimal.json")
    return {"api_version": gateway.API_VERSION, "request_keys": sorted(gateway.REQUEST_KEYS), "options": gateway.OPTION_KEYS, "error_codes": gateway.CODES, "config_allowed": sorted(gateway.CONFIG_ALLOWED),
            "example_request": _read_json(ex), "document": "docs/15_OPTIMISER_HANDOVER.md"}


def gateway_cases():
    path = os.path.join(STATE["data"] or os.path.join(ENGINE, "results", "dashboard"), "gateway_cases.json")
    if os.path.exists(path):
        return _read_json(path)
    try:
        import gateway_cases as GC
        return {"built_at": None, "n_cases": len(GC.REGISTRY), "n_ok": None, "cases": [{"id": c.id, "group": c.group, "title": c.title, "what": c.what, "ok": None} for c in GC.REGISTRY], "groups": sorted({c.group for c in GC.REGISTRY})}
    except Exception:
        return {"built_at": None, "n_cases": 0, "cases": []}


class SingleBindServer(ThreadingHTTPServer):
    allow_reuse_address = False                                            # on Windows a second server could silently share the port and answer some requests with stale data
    daemon_threads = True


class Handler(BaseHTTPRequestHandler):
    server_version = "TransitionDashboard/1"

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, payload, ctype="application/json"):
        data = payload if isinstance(payload, (bytes, bytearray)) else json.dumps(payload, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/api/meta":
            from dashboard.build import fingerprint
            return self._send(200, {"meta": STATE["meta"], "coverage": STATE["coverage"], "current_fingerprint": fingerprint()})
        if u.path == "/api/health":
            return self._send(200, {"ok": True, "time": time.strftime("%Y-%m-%d %H:%M:%S")})
        if u.path == "/api/price/contract":
            return self._send(200, contract())
        if u.path == "/api/gateway/cases":
            return self._send(200, gateway_cases())
        if u.path == "/api/catalogue":
            cat = catalogue()
            reg = registered_cases()
            if cat is None:
                return self._send(200, {"built": False, "registered": reg})
            light = []
            for c in cat["cases"]:
                b0 = (c.get("branches") or [{}])[0]
                light.append({"id": c["id"], "family": c["family"], "title": c["title"], "ok": c.get("ok"), "status": c.get("status"), "cost": c.get("grand_total_cost"), "seconds": c.get("seconds"), "failures": c.get("failures"),
                              "refusal": c.get("answer_was_refusal"), "n_branches": len(c.get("branches") or []), "verified": (b0.get("verification") or {}).get("ok"), "n_checks": (b0.get("verification") or {}).get("n_total"),
                              "audit": b0.get("audit"), "deep": b0.get("deep"), "default_gap": c.get("default_gap"), "strength": c.get("strength"), "tags": c.get("tags")})
            return self._send(200, {"built": True, "meta": {k: cat[k] for k in ("built_at", "engine_fingerprint", "git_head", "max_accuracy", "n_cases", "n_ok", "families", "seconds", "not_covered")}, "cases": light, "registered": reg})
        if u.path == "/api/catalogue/case":
            catalogue()
            c = (STATE.get("cat_by_id") or {}).get((parse_qs(u.query).get("id") or [""])[0])
            return self._send(200, c) if c else self._send(404, {"error": "unknown case"})
        if u.path == "/api/rows":
            return self._send(200, [slim(r) for r in STATE["rows"]])
        if u.path == "/api/live/last":
            from dashboard import live
            done = [r for r in live.RUNS.values() if r.done]
            return self._send(200, {"id": max(done, key=lambda r: r.id).id if done else None})
        if u.path == "/api/live/events":
            from dashboard import live
            q = parse_qs(u.query)
            run = live.RUNS.get((q.get("id") or [""])[0])
            if run is None:
                return self._send(404, {"error": "unknown run"})
            ev, done = run.since(int((q.get("since") or ["0"])[0]))
            return self._send(200, {"events": ev, "done": done})
        if u.path == "/api/row":
            r = STATE["by_id"].get((parse_qs(u.query).get("id") or [""])[0])
            return self._send(200, describe(r)) if r else self._send(404, {"error": "unknown id"})
        if u.path in ("/examples/request_minimal.json", "/examples/request_full.json", "/examples/response_minimal.json"):          # the three published examples, nothing else under examples/
            p = os.path.join(ENGINE, "examples", os.path.basename(u.path))
            if not os.path.exists(p):
                return self._send(404, {"error": "not found"})
            with open(p, "rb") as f:
                return self._send(200, f.read(), "application/json")
        rel = "index.html" if u.path in ("/", "") else u.path.lstrip("/")
        path = os.path.normpath(os.path.join(HERE, "static", rel))
        if not path.startswith(os.path.join(HERE, "static")) or not os.path.isfile(path):
            return self._send(404, {"error": "not found"})
        return self._send(200, open(path, "rb").read(), MIME.get(os.path.splitext(path)[1], "application/octet-stream"))

    def do_POST(self):
        path = urlparse(self.path).path
        if path in ("/api/price", "/api/describe"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n > MAX_BODY:
                    return self._send(413, {"error": "the request body is larger than %d MB" % (MAX_BODY // 2 ** 20)})
                body = json.loads(self.rfile.read(n) or b"{}")
            except ValueError as e:
                from transition import gateway
                return self._send(400, gateway._fail(None, "bad_request", "the body is not valid JSON: %s" % str(e)[:120]))
            code, out = optimiser_call("describe" if path == "/api/describe" else "price", body)
            return self._send(code, out)
        if urlparse(self.path).path == "/api/live/start":
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(min(n, 2000)) or b"{}")
                clean = {"case_id": body.get("case_id") if isinstance(body.get("case_id"), str) and len(body.get("case_id")) < 16 else None, "max_accuracy": bool(body.get("max_accuracy")), "deep_compare": bool(body.get("deep_compare")), "n_pi": body.get("n_pi", 4), "mode": "fast" if body.get("mode") == "fast" else "exact", "audit": bool(body.get("audit", True)), "bands": bool(body.get("bands", False)), "grid": bool(body.get("grid", False)),
                         "seed": int(body["seed"]) if str(body.get("seed") or "").isdigit() else None, "version": body.get("version") if body.get("version") in ("2.0", "2.1") else None}
                from dashboard import live
                rid = live.start(clean)
                return self._send(200, {"id": rid}) if rid else self._send(409, {"error": "a live run is already in progress"})
            except Exception as e:
                return self._send(500, {"error": "%s: %s" % (type(e).__name__, str(e)[:200])})
        if urlparse(self.path).path != "/api/reprice":
            return self._send(404, {"error": "not found"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(min(n, 10000)) or b"{}")
            code, out = reprice(body)
        except Exception as e:
            code, out = 500, {"error": "%s: %s" % (type(e).__name__, str(e)[:200])}
        self._send(code, out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=os.environ.get("TRANSITION_HOST", "127.0.0.1"), help="default 127.0.0.1 (this machine only). The rows derive from licensed team data: expose it only with --allow-remote")
    ap.add_argument("--allow-remote", action="store_true", help="accept a host other than 127.0.0.1 / localhost")
    ap.add_argument("--port", type=int, default=int(os.environ.get("TRANSITION_PORT", "8765")))
    ap.add_argument("--data", default=os.path.join(ENGINE, "results", "dashboard"))
    a = ap.parse_args()
    if a.host not in ("127.0.0.1", "localhost", "::1") and not a.allow_remote:
        raise SystemExit("refusing to bind %s: the data behind this dashboard is licensed for the team's own work; pass --allow-remote to do it on purpose" % a.host)
    load(a.data)
    srv = SingleBindServer((a.host, a.port), Handler)
    print("transition dashboard: http://%s:%d  (%d saved rows from %s)  Ctrl+C to stop" % (a.host, a.port, len(STATE["rows"]), a.data), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
