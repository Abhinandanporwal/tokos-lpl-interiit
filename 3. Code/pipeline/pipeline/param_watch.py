"""WATCH the Param gateway socket and print ONE line whenever its state changes (the session's Monitor tool turns each line into a notification):
    GATEWAY UP...      the user logged in and the gateway is answering on 127.0.0.1
    GATEWAY DOWN...    the state file is gone or the socket does not answer (window closed, connection dropped by Param, laptop slept)
Polls every 10 s; asks the gateway for its LOCAL status only (no remote command), so it adds nothing to Param's logs.
"""
import json
import socket
import sys
import time
from pathlib import Path

STATE = Path(__file__).resolve().parent.parent / "loop" / "param_gateway.json"


def status():
    if not STATE.exists():
        return "down", "no gateway running (state file absent)"
    try:
        st = json.loads(STATE.read_text(encoding="utf-8"))
        with socket.create_connection(("127.0.0.1", st["port"]), timeout=10) as s:
            s.sendall((json.dumps({"token": st["token"], "op": "status", "args": {}}) + "\n").encode("utf-8"))
            data = s.makefile().readline()
        r = json.loads(data)
        if r.get("ok"):
            lim = r.get("limits", {})
            return "up", f"submit {'ALLOWED' if r.get('allow_submit') else 'NOT allowed'}; limits {lim.get('max_nodes')} nodes / {lim.get('max_cores')} cores / {lim.get('max_wall')}"
        return "down", "the SSH connection to Param is closed (the gateway window is still open but the session ended)"
    except Exception as e:  # noqa: BLE001
        return "down", f"gateway does not answer ({type(e).__name__})"


def main():
    last = None
    print("watching the Param gateway socket (state file loop/param_gateway.json)", flush=True)
    while True:
        state, why = status()
        if state != last:
            print(f"GATEWAY {state.upper()}: {why}", flush=True)
            last = state
        time.sleep(10)


if __name__ == "__main__":
    sys.exit(main())
