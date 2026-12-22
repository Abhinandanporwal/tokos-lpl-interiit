"""Prints the id of OUR queued/running Param job with the given name (nothing if it is not in the queue).  python pipeline/queue_id.py LPL_<tag>_cpu
Exit code 0 = the queue was read (the job id, or nothing when the job is not in it); exit code 2 = the queue could NOT be read (the gateway is down or answered with an error): that is not "job gone".
: before, an unreadable queue printed nothing and exited 0, so the wait loops of run_end_to_end.sh and run_stage_b.sh took a dead gateway for a finished job and skipped the collection and the delivered decision (seen on 1 Dec 2026)."""
import json
import subprocess
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
r = subprocess.run([sys.executable, str(here / "param_cli.py"), "queue"], capture_output=True, text=True, encoding="utf-8")
try:
    q = json.loads(r.stdout)
except Exception:
    sys.exit(2)
if not isinstance(q, dict) or not q.get("ok"):
    sys.exit(2)
for j in q.get("ours", []):
    if j.get("name") == sys.argv[1]:
        print(j["id"])
        break
