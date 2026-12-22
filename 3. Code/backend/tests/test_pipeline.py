"""Trigger the pipeline over HTTP, exactly as the browser would.

Needs the server running:
    MOCK_DURATION_S=8 .venv-api/Scripts/python.exe -m uvicorn app.main:app --port 8000
Run:
    .venv-api/Scripts/python.exe tests/test_pipeline.py
"""

from __future__ import annotations

import json
import pathlib
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from test_ci import ACCOUNTS           # noqa: E402
from test_persona import DRAFT         # noqa: E402

BASE = "http://127.0.0.1:8000"


def call(method: str, path: str, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read().decode()
            # ndjson also starts with "{", so trust the content type, not the
            # first character.
            ctype = r.headers.get("content-type", "")
            return r.status, (json.loads(raw) if "application/json" in ctype else raw)
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        return e.code, (json.loads(raw) if raw.startswith("{") else raw)


# Runs are content-addressed, so a previous run of this test would be served
# from cache and the "cached is False" assertion below would (correctly) fail.
#
# This used to be handled by deleting every r_* directory under jobs/ before
# the test. That is a test reaching outside its own data: run once against a
# working server it destroyed about twenty real runs, including ones the web
# app was still reading. The id depends on the whole request body, so a stamp
# in the label is enough to miss the cache, and nothing outside this test is
# touched. The two runs it does create are deleted at the end.
STAMP = time.strftime("%Y%m%dT%H%M%S")

PAYLOAD = {"persona": DRAFT, "accounts": ACCOUNTS,
           "proposals": [{"pi_portfolio_id": "PI_1",
                          "label": f"Advisor proposal (test {STAMP})",
                          "accounts": ACCOUNTS}]}


def main() -> int:
    status, body = call("POST", "/v1/runs", PAYLOAD)
    assert status == 200, (status, body)
    run_id = body["run_id"]
    assert body["status"] == "queued" and body["cached"] is False, body
    print(f"PASS  POST /v1/runs -> {run_id} queued, cached=False")

    # The stream exists immediately, empty: a poll before any result is a
    # legitimate 200, not a 404.
    status, text = call("GET", f"/v1/runs/{run_id}/artifact/stream.jsonl")
    assert status == 200 and text == "", (status, text)
    print("PASS  stream.jsonl is an empty 200 while queued")

    # Artifacts are refused until there are results.
    status, body = call("GET", f"/v1/runs/{run_id}/artifact/decision.json")
    assert status == 409, (status, body)
    print(f"PASS  artifacts 409 until complete ({body['error']['code']})")

    seen_stages, estimated, last_done = [], None, -1
    deadline = time.time() + 90
    while time.time() < deadline:
        status, s = call("GET", f"/v1/runs/{run_id}")
        assert status == 200, s
        if s["stage"] and s["stage"] not in seen_stages:
            seen_stages.append(s["stage"])
        estimated = s["estimated"]
        assert s["done"] >= last_done, "progress must not go backwards"
        last_done = s["done"]
        if s["status"] in ("complete", "failed"):
            break
        time.sleep(0.6)

    assert s["status"] == "complete", s
    print(f"PASS  ran to completion in {s['elapsed_s']}s via stages: {' -> '.join(seen_stages)}")
    assert estimated is True, "a silent engine's progress must be flagged as an estimate"
    assert s["done"] == s["total"], (s["done"], s["total"])
    print(f"PASS  progress reached {s['done']}/{s['total']} only on real completion")

    status, text = call("GET", f"/v1/runs/{run_id}/artifact/stream.jsonl")
    ticks = [json.loads(line) for line in text.splitlines() if line.strip()]
    assert len(ticks) >= 12, len(ticks)
    assert [t["seq"] for t in ticks] == list(range(len(ticks)))
    print(f"PASS  stream.jsonl has {len(ticks)} ordered candidate ticks")

    status, dec = call("GET", f"/v1/runs/{run_id}/artifact/decision.json")
    assert status == 200 and dec["verdict"] in ("retain", "partial", "full"), dec
    assert dec["standard_errors"] is None, "no engine computes this; it must stay null"
    print(f"PASS  decision.json verdict={dec['verdict']} target={dec['target_label']!r}")

    status, cands = call("GET", f"/v1/runs/{run_id}/artifact/candidates.json")
    chosen = [c for c in cands if c["is_chosen"]]
    proposal = [c for c in cands if c["is_proposal"]]
    assert len(chosen) == 1 and len(proposal) == 1, (len(chosen), len(proposal))
    assert all(c["cost_to_switch"]["value"] is None or isinstance(c["cost_to_switch"]["value"], str)
               for c in cands), "money must cross as a string or null"
    print(f"PASS  {len(cands)} candidates, exactly 1 chosen, advisor proposal included")

    status, man = call("GET", f"/v1/runs/{run_id}/artifact/manifest.json")
    print(f"PASS  manifest engine={man['engine']} candidates={man['candidate_count']}")

    # The same inputs must not spend the minutes again.
    status, again = call("POST", "/v1/runs", PAYLOAD)
    assert again["run_id"] == run_id and again["cached"] is True, again
    print(f"PASS  identical request returns cached=True on the same id")

    # A different portfolio must be a different run.
    other = json.loads(json.dumps(PAYLOAD))
    other["accounts"][0]["holdings"][0]["lots"][0]["market_value"] = "112201.00"
    status, diff = call("POST", "/v1/runs", other)
    assert diff["run_id"] != run_id, "a changed lot must produce a new run"
    print(f"PASS  one changed cent -> new run {diff['run_id']}")

    # And cancelling must actually stop it.
    status, body = call("DELETE", f"/v1/runs/{diff['run_id']}")
    assert status == 200, body
    for _ in range(40):
        status, s = call("GET", f"/v1/runs/{diff['run_id']}")
        if s["status"] == "failed":
            break
        time.sleep(0.5)
    assert s["status"] == "failed" and s["error"]["code"] == "cancelled", s
    print(f"PASS  DELETE cancels: status=failed code={s['error']['code']}")

    status, body = call("GET", "/v1/runs/r_doesnotexist")
    assert status == 404 and body["error"]["code"] == "not_found", body
    print("PASS  unknown run is a 404 in the error envelope")

    # Clean up exactly what this test made, by id -- never by glob.
    import shutil
    jobs = pathlib.Path(__file__).resolve().parent.parent / "jobs"
    for made in (run_id, diff["run_id"]):
        shutil.rmtree(jobs / made, ignore_errors=True)
    print(f"CLEAN removed the {2} runs this test created")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
