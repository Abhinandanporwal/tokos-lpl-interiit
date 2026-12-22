"""Print one line whenever the state of one of OUR jobs changes (through the Param gateway; reads only our LPL_ jobs).
    python pipeline/param_jobwatch.py 809342
Prints: STATE <id> <name> <state> <elapsed> <reason>, then 'LEFT QUEUE <id>' when the job is no longer in the queue (finished, failed or cancelled; `history <id>` tells which), and 'GATEWAY GONE' if the gateway is unreachable.
"""
import sys
import time

sys.path.insert(0, __file__.rsplit("pipeline", 1)[0] + "pipeline")
import param_cli  # noqa: E402


def main():
    jid = sys.argv[1]
    last = None
    seen = False
    misses = 0
    while True:
        try:
            q = param_cli.call("queue")
            misses = 0
        except Exception:  # noqa: BLE001
            misses += 1
            if misses >= 3:
                print("GATEWAY GONE: cannot reach the gateway socket", flush=True)
                return
            time.sleep(20)
            continue
        mine = [j for j in q.get("ours", []) if j["id"] == jid]
        if mine:
            seen = True
            j = mine[0]
            cur = (j["state"], j["reason"])
            if cur != last:
                print(f"STATE {jid} {j['name']} {j['state']} elapsed {j['elapsed']} {j['reason']}", flush=True)
                last = cur
        elif seen or last is None and not q.get("ok"):
            print(f"LEFT QUEUE {jid}", flush=True)
            return
        elif not seen:
            print(f"NOT IN QUEUE {jid} (never seen as ours)", flush=True)
            return
        time.sleep(30)


if __name__ == "__main__":
    main()
