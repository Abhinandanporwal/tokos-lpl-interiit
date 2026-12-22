import json, sys, pathlib, time, urllib.request, urllib.error
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tests"))
from test_ci import ACCOUNTS
from test_persona import DRAFT
BASE="http://127.0.0.1:8000"
def call(m,p,b=None):
    d=json.dumps(b).encode() if b is not None else None
    r=urllib.request.Request(BASE+p,data=d,method=m,headers={"content-type":"application/json"})
    try:
        with urllib.request.urlopen(r,timeout=30) as x:
            raw=x.read().decode(); ct=x.headers.get("content-type","")
            return x.status,(json.loads(raw) if "application/json" in ct else raw)
    except urllib.error.HTTPError as e:
        raw=e.read().decode(); return e.code,(json.loads(raw) if raw.startswith("{") else raw)
def show(t,v,n=None):
    s=json.dumps(v,indent=1) if not isinstance(v,str) else v
    if n: s="\n".join(s.splitlines()[:n])+"\n ..."
    print(f"\n### {t}\n{s}")

payload={"persona":DRAFT,"accounts":ACCOUNTS,
         "proposals":[{"pi_portfolio_id":"PI_1","label":"Advisor proposal","accounts":ACCOUNTS}]}
print("="*70); print("POST /v1/runs"); print("="*70)
show("REQUEST (abridged: accounts/proposals are the full CiAccount[] trees)",
     {"persona":DRAFT,"accounts":"[ ...CiAccount[] ... ]","proposals":"[ {pi_portfolio_id,label,accounts} ]","mode":"full"})
st,run=call("POST","/v1/runs",payload); show(f"RESPONSE {st}",run)
rid=run["run_id"]
time.sleep(2); st,s=call("GET",f"/v1/runs/{rid}")
print("\n"+"="*70); print(f"GET /v1/runs/{{run_id}}   (while running)"); print("="*70)
show(f"RESPONSE {st}",s)
for _ in range(60):
    st,s=call("GET",f"/v1/runs/{rid}")
    if s["status"] in ("complete","failed"): break
    time.sleep(0.5)
show(f"RESPONSE {st}  (when finished)",s)
print("\n"+"="*70); print("GET /v1/runs/{run_id}/artifact/stream.jsonl"); print("="*70)
st,t=call("GET",f"/v1/runs/{rid}/artifact/stream.jsonl")
show(f"RESPONSE {st}  (application/x-ndjson, one line per candidate)","\n".join(t.splitlines()[:3])+"\n ...")
print("\n"+"="*70); print("GET /v1/runs/{run_id}/artifact/decision.json"); print("="*70)
st,d=call("GET",f"/v1/runs/{rid}/artifact/decision.json"); show(f"RESPONSE {st}",d)
print("\n"+"="*70); print("GET /v1/runs/{run_id}/artifact/candidates.json"); print("="*70)
st,c=call("GET",f"/v1/runs/{rid}/artifact/candidates.json")
show(f"RESPONSE {st}  (array; one element shown of {len(c)})",c[1])
print("\n"+"="*70); print("GET /v1/runs/{run_id}/artifact/manifest.json"); print("="*70)
st,m=call("GET",f"/v1/runs/{rid}/artifact/manifest.json"); show(f"RESPONSE {st}",m)
print("\n"+"="*70); print("DELETE /v1/runs/{run_id}"); print("="*70)
st,x=call("DELETE",f"/v1/runs/{rid}"); show(f"RESPONSE {st}  (already finished: no-op)",x)
print("\n"+"="*70); print("ERRORS"); print("="*70)
st,e=call("GET","/v1/runs/r_nope"); show(f"GET unknown run -> {st}",e)
st,e=call("POST","/v1/runs",{"persona":{**DRAFT,"state":""},"accounts":ACCOUNTS}); show(f"POST incomplete form -> {st}",e)
st,e=call("POST","/v1/runs",{"persona":DRAFT,"accounts":[]}); show(f"POST empty portfolio -> {st}",e)
