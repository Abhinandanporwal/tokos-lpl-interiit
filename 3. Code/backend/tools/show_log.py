"""Watch one run the way the frontend would: poll, print only what is new."""
import json, sys, pathlib, time, urllib.request
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tests"))
from test_ci import ACCOUNTS
from test_persona import DRAFT
BASE = "http://127.0.0.1:8000"
def call(m, p, b=None):
    d = json.dumps(b).encode() if b is not None else None
    r = urllib.request.Request(BASE+p, data=d, method=m, headers={"content-type":"application/json"})
    with urllib.request.urlopen(r, timeout=30) as x: return json.loads(x.read().decode())

payload = {"persona": {**DRAFT, "income_need": "72500"}, "accounts": ACCOUNTS,
           "proposals": [{"pi_portfolio_id":"PI_1","label":"Advisor proposal","accounts":ACCOUNTS}]}
run = call("POST", "/v1/runs", payload)
print(f"POST /v1/runs -> {run}\n")
rid, seen, t0 = run["run_id"], 0, time.time()
while True:
    s = call("GET", f"/v1/runs/{rid}?since={seen}")
    for e in s["log"]:
        rel = e["t"] - t0
        rest = {k: v for k, v in e.items() if k not in ("t", "event")}
        print(f"  +{rel:5.1f}s  {e['event']:<11} {json.dumps(rest)}")
    seen = s["log_total"]
    if s["status"] in ("complete", "failed"): break
    time.sleep(1.0)
print(f"\nfinal: status={s['status']} stage={s['stage']} {s['done']}/{s['total']}")
