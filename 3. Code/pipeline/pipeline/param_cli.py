"""Client for the Param gateway (talks to 127.0.0.1 only).   python pipeline/param_cli.py ping | queue | upload PATH | bootstrap stage|submit | sbatch param/NAME.sbatch | cancel ID | collect ID | clean ID | history ID"""
import json
import socket
import sys
from pathlib import Path

STATE = Path(__file__).resolve().parent.parent / "loop" / "param_gateway.json"


def call(op, **args):
    st = json.loads(STATE.read_text(encoding="utf-8"))
    with socket.create_connection(("127.0.0.1", st["port"]), timeout=3600) as s:
        s.sendall((json.dumps({"token": st["token"], "op": op, "args": args}) + "\n").encode("utf-8"))
        data = b""
        while not data.endswith(b"\n"):
            chunk = s.recv(1 << 16)
            if not chunk:
                break
            data += chunk
    return json.loads(data.decode("utf-8"))


if __name__ == "__main__":
    op = sys.argv[1]
    if op == "sbatch" or (op == "bootstrap" and sys.argv[2:3] == ["submit"]):
        if (STATE.parent / "PARAM_PAUSED").exists():
            raise SystemExit("REFUSED: loop/PARAM_PAUSED exists (the user paused all Param tests, 20 Nov 2026)")
    rest = sys.argv[2:]
    kw = {"upload": lambda: {"path": rest[0]}, "bootstrap": lambda: {"mode": rest[0]}, "sbatch": lambda: {"script": rest[0]},
          "cancel": lambda: {"job_id": rest[0]}, "collect": lambda: {"job_id": rest[0]}, "clean": lambda: {"job_id": rest[0]}, "history": lambda: {"job_id": rest[0]}}.get(op, lambda: {})()
    print(json.dumps(call(op, **kw), indent=1))
