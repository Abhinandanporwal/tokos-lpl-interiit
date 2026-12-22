"""END-TO-END, stage A -> stage B glue (loop round 1, 25 Nov 2026).

Reads the rows of an optimiser campaign made with LPL_STORE_ALL=1 (every ELIGIBLE PI document is in row["all_pi_docs"]) and writes the input folder of the comparison package
(`build_loop_package.py --inputs OUT`): per client persona, CI, the lead PI (+ its transition plan), and up to K-1 extra PIs, plus selection.json.

    python pipeline/e2e_select.py --rows ROWS.jsonl [ROWS2.jsonl...] --clients-dir CLIENTS_100_2026-11-16 --ids CL002,CL011 --out loop/loop_r1/dev --k 3 [--rule advantage|risk_matched]

Rules (what makes the K proposals; the loop may change them, see LOOP_PROTOCOL.md):
  advantage     the K eligible PIs with the highest exact-cost advantage at 10 years (the optimiser's own score), distinct parents; the lead PI is the best one = what the pipeline sent to the decider before the loop.
  menu          ( default) the K of `advantage` plus ONE risk anchor: the eligible PI (another parent) with tail risk at or below the CI's and the highest
                net expected return. Reason: the optimiser's 10-year advantage and the decider's lifetime projection can disagree (HC144: a 60/40 with a
                negative 10-year advantage was the lifetime winner and was never forwarded); the anchor gives the decider one candidate picked on risk.
  risk_matched  eligible PIs whose 1-year CVaR is at or below the CI's and whose net return is above the CI's, ranked by advantage; falls back to `advantage` when there is none.
Nothing here is tuned on a result: the rule is stated before the run, the counts are printed.
"""
import argparse
import collections
import json
import re
from pathlib import Path

from input_policy import set_aside, set_aside_pi


def parent(label: str) -> str:
    b = re.sub(r"^(Shrink \d+% of |Blend \d+% of )+", "", label)
    return re.sub(r"\(.*?\)|S\d+ to \d+%", "", b).strip()


TRUST_WARNINGS = ("pi_partly_carried_out", "pi_placement_differs", "verification_failed")          # the transition engine's warnings that take the trust away


def why_not_eligible(p: dict) -> str:
    if p.get("status") != "ok" or p.get("cost") is None:
        return "not priced: %s%s" % (p.get("status"), (" (%s)" % p["error"]) if p.get("error") else "")
    if not p.get("trusted"):
        return "not trusted: %s" % (", ".join(w for w in p.get("warnings") or [] if w in TRUST_WARNINGS) or "other")
    if not p.get("feasible"):
        return "fails the client's own risk rule"
    return "no stored document or no advantage figure"


def no_proposal_record(cid: str, row: dict | None, failed: dict | None) -> dict:
    """: a client with nothing to send to the comparison is RECORDED with the reason, not only printed. It is NOT a recommendation."""
    rec = {"client": cid, "status": "no_usable_proposal", "recommendation": None,
           "note": "no proposal of this client went to the comparison; this record does not say that keeping the current investments is best"}
    if row is None:
        if not (failed or {}).get("pis"):
            rec.update(why="no finished optimiser row for this client", errors=(failed or {}).get("errors") or [])
            return rec
        row = failed                                 # a row marked not ok can still hold priced proposals (stage A marks a client not ok when none gets a trusted price): say why each failed
        rec["optimiser_row_marked_not_ok"] = True
    pis = row.get("pis") or []
    out_ = [p for p in pis if not (p.get("eligible") and p.get("label") in (row.get("all_pi_docs") or {}) and p.get("advantage"))]
    reasons = collections.Counter(why_not_eligible(p) for p in out_)
    examples = {}
    for p in out_:
        if p.get("error_message"):
            examples.setdefault(why_not_eligible(p), "%s: %s" % (p.get("label"), p["error_message"]))
    made = [p["completion_share"] for p in pis if p.get("completion_share") is not None and not p.get("trusted")]
    rec.update(why="no eligible proposal", optimiser_says=(row.get("choice") or {}).get("reason") or (row.get("choice") or {}).get("fallback"), proposals=len(pis),
               reasons=dict(sorted(reasons.items(), key=lambda kv: -kv[1])), engine_message_examples=examples, highest_completion_share_not_trusted=max(made) if made else None, errors=row.get("errors") or [])
    return rec


def failed_rows(files):
    """client rows that did not finish, for the reason of a client with no usable row"""
    out = {}
    for f in files:
        for line in open(f, encoding="utf-8"):
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if o.get("kind") == "client" and not o.get("ok"):
                out[str(o["client"]).split("__")[0]] = o
    return out


def load_rows(files):
    rows = {}
    for f in files:
        for line in open(f, encoding="utf-8"):
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if o.get("kind") == "client" and o.get("ok"):
                base = str(o["client"]).split("__")[0]
                rows[base] = o                      # last wins (arm C files are given last)
    return rows


def pick(row, k, rule, anchors=1):
    docs = row.get("all_pi_docs") or {}
    pis = [p for p in row.get("pis", []) if p.get("eligible") and p.get("label") in docs and p.get("advantage")]
    adv = lambda p: (p["advantage"].get("10") or p["advantage"].get("10.0") or max(p["advantage"].values()))      # noqa: E731
    pis.sort(key=adv, reverse=True)
    if rule == "risk_matched":
        rm = [p for p in pis if p["cvar"] <= row["cvar_ci"] + 1e-9 and p["r_net"] > row["r_ci"] + 1e-6]
        if rm:
            pis = rm
    out, seen = [], set()
    for p in pis:
        par = parent(p["label"])
        if par in seen:
            continue
        seen.add(par)
        out.append(p)
        if len(out) == k:
            break
    if rule == "menu" and anchors > 0 and row.get("cvar_ci") is not None:      # no CI tail risk in the row: no anchor (the K by advantage stand)                 #  (30 Nov 2026, fixes the HC144 selection miss): add a RISK ANCHOR chosen by a measure that does not
        cands = [p for p in pis if parent(p["label"]) not in seen and p.get("cvar") is not None and p.get("r_net") is not None
                 and float(p["cvar"]) <= float(row["cvar_ci"]) + 1e-9]                     # depend on the 10-year cost horizon: no more tail risk than the client has today,
        cands.sort(key=lambda p: p["r_net"], reverse=True)                  # the best net expected return among them; the decider then judges it like any other
        out += cands[:anchors]
    return out, docs


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", nargs="+", required=True)
    ap.add_argument("--clients-dir", default="")
    ap.add_argument("--list", default="", help="JSON list [{id, persona_path, ci_path}] (as for build_param_package --clients @FILE); replaces --clients-dir")
    ap.add_argument("--ids", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--k", type=int, default=3)
    ap.add_argument("--rule", default="menu", choices=["menu", "advantage", "risk_matched"], help="menu (V2 default) = the K best by advantage plus a risk anchor")
    ap.add_argument("--anchors", type=int, default=1)
    ap.add_argument("--advisor-dir", default="", help="folder with the advisors' proposals: <client>.advisor_pi*.json, each a CI-schema record; none or many per client (sorted by file name = Advisor PI 1, 2, ...). A client with advisor PIs goes to the comparison even when the optimiser has no proposal for it")
    a = ap.parse_args(argv)
    cl = Path(a.clients_dir) if a.clients_dir else None
    paths = {c["id"]: (c["persona_path"], c["ci_path"]) for c in json.load(open(a.list, encoding="utf-8"))} if a.list else {}
    out = Path(a.out)
    (out / "inputs").mkdir(parents=True, exist_ok=True)
    rows = load_rows(a.rows)
    failed, none_usable = failed_rows(a.rows), []
    sel, stats = [], {"clients": 0, "with_pi": 0, "with_extra": 0, "no_row": [], "no_eligible": []}
    for cid in a.ids.split(","):
        pp, cp = paths.get(cid) or (cl / "personas" / f"{cid}.json", cl / "ci" / f"{cid}_ci.json")
        persona = json.load(open(pp, encoding="utf-8"))
        ci0 = json.load(open(cp, encoding="utf-8"))
        persona, ci, sa = set_aside(persona, ci0)                         # 4 Dec 2026 input policy (same call as stage A): spot gold / crypto is set aside, not modelled
        stats["clients"] += 1
        row = rows.get(cid)
        advisors = []
        for j, af in enumerate(sorted(Path(a.advisor_dir).glob(f"{cid}.advisor_pi*.json")) if a.advisor_dir else [], start=1):
            rec, arep = set_aside_pi(json.loads(af.read_text(encoding="utf-8")), ci0, ci)
            if arep["note"]:
                sa.setdefault("advisor_pis", {})[f"{cid}.advisor_pi{j}.json"] = arep
            (out / "inputs" / f"{cid}.advisor_pi{j}.json").write_text(json.dumps(rec), encoding="utf-8")
            advisors.append(f"{cid}.advisor_pi{j}.json")
        (out / "inputs" / f"{cid}.persona.json").write_text(json.dumps(persona), encoding="utf-8")
        (out / "inputs" / f"{cid}.ci.json").write_text(json.dumps(ci), encoding="utf-8")
        if not row:
            stats["no_row"].append(cid)
            none_usable.append(no_proposal_record(cid, None, failed.get(cid)))
            if advisors:                                       # the advisor PIs are compared with the CI even without an optimiser proposal
                sel.append({"client": cid, "category": "e2e_advisor_only", "state": persona["household"].get("state"), "filing": persona["household"].get("filing_status"), "pi_from": None,
                            "has_pi": False, "has_plan": False, "extra_pis": [], "advisor_pis": advisors, "labels": [], "set_aside": sa})
            continue
        chosen, docs = pick(row, a.k, a.rule, a.anchors)
        if not chosen:
            stats["no_eligible"].append(cid)
            none_usable.append(no_proposal_record(cid, row, None))
            if advisors:
                sel.append({"client": cid, "category": "e2e_advisor_only", "state": persona["household"].get("state"), "filing": persona["household"].get("filing_status"), "pi_from": None,
                            "has_pi": False, "has_plan": False, "extra_pis": [], "advisor_pis": advisors, "labels": [], "set_aside": sa})
            continue
        hh = persona["household"]
        (out / "inputs" / f"{cid}.pi.json").write_text(json.dumps(docs[chosen[0]["label"]]), encoding="utf-8")
        has_plan = bool(row.get("best_plan")) and row.get("choice", {}).get("best") == chosen[0]["label"]
        if has_plan:
            (out / "inputs" / f"{cid}.plan.json").write_text(json.dumps(row["best_plan"]), encoding="utf-8")
        extras = []
        for j, p in enumerate(chosen[1:], start=2):
            fn = f"{cid}.pi{j}.json"
            (out / "inputs" / fn).write_text(json.dumps(docs[p["label"]]), encoding="utf-8")
            extras.append(fn)
        stats["with_pi"] += 1
        stats["with_extra"] += bool(extras)
        sel.append({"client": cid, "category": "e2e_" + a.rule, "state": hh.get("state"), "filing": hh.get("filing_status"), "pi_from": chosen[0]["label"],
                    "has_pi": True, "has_plan": has_plan, "extra_pis": extras, "advisor_pis": advisors, "labels": [p["label"] for p in chosen], "set_aside": sa})
    (out / "selection.json").write_text(json.dumps(sel, indent=1), encoding="utf-8")
    (out / "no_usable_proposal.json").write_text(json.dumps(none_usable, indent=1), encoding="utf-8")          # always written; an empty list = every client has a proposal
    print(json.dumps(stats))


if __name__ == "__main__":
    main()
