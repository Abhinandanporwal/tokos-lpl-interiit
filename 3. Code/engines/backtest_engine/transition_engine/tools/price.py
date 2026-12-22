"""Price a request from the portfolio optimiser: a file, a pipe or a long-running loop.

    python tools/price.py request.json                    # one request file -> the answer on stdout (or -o answer.json)
    python tools/price.py request.json --describe         # what the engine will trade for this client (no pricing)
    python tools/price.py request.json --summary          # print a readable summary instead of the JSON
    type request.json | python tools/price.py -           # one request on standard input
    python tools/price.py --serve                         # LOOP MODE: one JSON request per input line, one JSON answer per output line, the process stays up
                                                          #   (the prepared client is cached between lines: a loop of proposals for one client pays the parsing once)
                                                          #   a line may also be {"op": "describe" | "price", "request": {...}}

Exit code (file mode): 0 every proposal priced, 1 some priced, 2 nothing priced / the request was refused, 3 the engine itself failed.
The request and answer formats are in docs/15_OPTIMISER_HANDOVER.md; `python tools/price.py --example` prints a minimal request."""
import argparse
import json
import os
import sys
import warnings

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ENGINE, "src"))
warnings.filterwarnings("ignore")


def _load(path):
    raw = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
    return json.loads(raw)


def _answer(obj, describe=False):
    from transition import gateway
    if isinstance(obj, dict) and obj.get("op") in ("describe", "price") and isinstance(obj.get("request"), dict):
        describe, obj = obj["op"] == "describe", obj["request"]
    return gateway.describe(obj) if describe else gateway.price(obj)


def serve():
    """one request per line; the answer is one line of strict JSON. Bad input is answered, never fatal."""
    from transition import gateway
    for stream in (sys.stdin, sys.stdout):                                       # UTF-8 whatever the Windows locale: a non-ASCII byte from a caller must not kill the loop
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except ValueError as e:
            ans = gateway._fail(None, "bad_request", "the line is not valid JSON: %s" % str(e)[:120])
        else:
            ans = _answer(obj)
        out.write(json.dumps(ans, allow_nan=False, separators=(",", ":")) + "\n")
        out.flush()


def human(ans):
    lines = ["status: %s%s" % (ans["status"], "" if not ans.get("error") else "  (%s: %s)" % (ans["error"]["code"], ans["error"]["message"][:200]))]
    c = ans.get("client") or {}
    if c:
        lines.append("client: %s, persona %s (%s), %s %s, value $%s, valued %s" % (c.get("ci_id"), c.get("persona_id"), c.get("persona_source"), c.get("state"), (c.get("filing_status") or "").replace("_", " "), format(round(c.get("total_value") or 0), ","), c.get("valuation_date")))
    for w in ans.get("warnings") or []:
        lines.append("  warning [%s] %s" % (w["code"], w["message"][:200]))
    for r in ans.get("results") or []:
        s = r.get("summary") or {}
        if r["status"] == "ok":
            lines.append("proposal %d%s: cost $%s (%.3f%% of $%s)  trusted=%s  verification %s/%s  sold $%s bought $%s" % (r["index"], " " + str(r["label"]) if r.get("label") else "", format(round(s["grand_total_cost"], 2), ","), 100 * (s["grand_cost_fraction_of_base"] or 0.0), format(round(s["base_value"]), ","),
                         r["trusted"], (r.get("verification") or {}).get("n_ok", "-"), (r.get("verification") or {}).get("n_total", "-"), format(round(s["sold_total"]), ","), format(round(s["bought_total"]), ",")))
            lines.append("    by category: %s" % s["cost_by_category"])
        else:
            e = r.get("error") or {}
            lines.append("proposal %d: %s  %s: %s" % (r["index"], r["status"], e.get("code"), (e.get("message") or "")[:200]))
        for w in r.get("warnings") or []:
            lines.append("    warning [%s] %s" % (w["code"], w["message"][:180]))
    if "weight_base" in ans:
        lines.append("weight base: $%s in %s" % (format(round(ans["weight_base"]["value"]), ","), [a["account_id"] + " " + a["type"] for a in ans["weight_base"]["accounts"]]))
        lines.append("outside the base: %s" % [(a["account_id"], a["reason"]) for a in ans["out_of_base"]])
        lines.append("surrenderable annuity contracts: %s | move candidates: %s" % (ans["surrenderable_annuities"] or "none", {k: v for k, v in ans["move_candidates"].items() if v}))
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("request", nargs="?", help="request JSON file, or - for standard input")
    ap.add_argument("-o", "--out", help="write the answer here instead of standard output")
    ap.add_argument("--describe", action="store_true")
    ap.add_argument("--summary", action="store_true", help="print a readable summary")
    ap.add_argument("--serve", action="store_true", help="loop mode: one JSON request per line")
    ap.add_argument("--example", action="store_true", help="print a minimal request and exit")
    a = ap.parse_args()
    if a.example:
        print(open(os.path.join(ENGINE, "examples", "request_minimal.json"), encoding="utf-8").read())
        return 0
    if a.serve:
        serve()
        return 0
    if not a.request:
        ap.error("give a request file (or - for standard input), or --serve")
    try:
        obj = _load(a.request)
    except (OSError, ValueError) as e:
        sys.stderr.write("cannot read the request: %s\n" % e)
        return 2
    ans = _answer(obj, a.describe)
    text = human(ans) if a.summary else json.dumps(ans, allow_nan=False, indent=1)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(text)
    else:
        print(text)
    if ans["status"] == "ok":
        return 0
    if ans["status"] == "partial":
        return 1
    return 3 if (ans.get("error") or {}).get("code") == "internal_error" else 2


if __name__ == "__main__":
    sys.exit(main())
