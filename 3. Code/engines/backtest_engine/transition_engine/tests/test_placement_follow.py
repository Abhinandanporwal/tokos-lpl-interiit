""" (TRIAL): options.config.placement = "follow_record" makes the plan follow the ACCOUNT choices of a portfolio record. The default ("household") is 's behaviour.

The proposals are hand-made SYNTHETIC records on the CLIENTS_100 record CL050 (a traditional IRA and two Roth IRAs); skipped when the client set is not there (OPTENGINE_CLIENTS_100)."""
import collections
import copy
import json
import os
import sys
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ENGINE / "src"), str(ENGINE)]
from transition.gateway import price  # noqa: E402

CLIENTS = Path(os.environ.get("OPTENGINE_CLIENTS_100") or "-")
FOLLOW = {"placement": "follow_record"}


def load():
    return (json.loads((CLIENTS / "ci" / "CL050_ci.json").read_text(encoding="utf-8")), json.loads((CLIENTS / "personas" / "CL050.json").read_text(encoding="utf-8")))


def account(rec, aid):
    return next(a for a in rec["accounts"] if a["account_id"] == aid)


def move(rec, a_from, t_from, a_to, t_to, usd):
    next(h for h in account(rec, a_from)["holdings"] if h["product_ref"]["ticker"] == t_from)["market_value"] -= usd
    for h in account(rec, a_to)["holdings"]:
        if h["product_ref"]["ticker"] == t_to:
            h["market_value"] += usd
            return
    new = copy.deepcopy(next(h for a in rec["accounts"] for h in a["holdings"] if h["product_ref"]["ticker"] == t_to))
    new["holding_id"], new["market_value"] = "H9%02d" % len(account(rec, a_to)["holdings"]), usd
    account(rec, a_to)["holdings"].append(new)


def proposal(*moves):
    ci, _ = load()
    pi = copy.deepcopy(ci)
    for m in moves:
        move(pi, *m)
    return pi


# the same dollars of two products change places between a traditional and a Roth IRA: the household mix does not change at all
SWAP = (("ACC02", "SWPPX", "ACC03", "SWPPX", 20000), ("ACC03", "VV", "ACC02", "VV", 20000))
ACROSS = (("ACC02", "SWPPX", "ACC03", "SWPPX", 20000),)          # money would have to move from one IRA into another: no plan can do that


def run(pi, config=None):
    ci, persona = load()
    options = {"mode": "exact", "detail": "full", "record": False}
    if config is not None:
        options["config"] = config
    answer = price({"request_id": "CL050", "ci": ci, "persona": persona, "pi": pi, "options": options})
    return answer, (answer.get("results") or [None])[0]


def worst_account_miss(pi, result):
    post = collections.Counter({tuple(k.split("/", 1)): v for k, v in result["post_positions"].items()})
    wanted = collections.Counter()
    for a in pi["accounts"]:
        for h in a["holdings"]:
            wanted[(a["account_id"], h["product_ref"]["ticker"])] += h["market_value"]
    worst = 0.0
    for aid in {k[0] for k in post}:
        keys = [k for k in set(post) | set(wanted) if k[0] == aid]
        held, prop = sum(post[k] for k in keys), sum(wanted[k] for k in keys)
        worst = max([worst] + [abs(post[k] - wanted[k] / prop * held) for k in keys])
    return worst


def codes(r):
    return [w["code"] for w in r["warnings"]]


@unittest.skipUnless((CLIENTS / "ci" / "CL050_ci.json").exists(), "CLIENTS_100 not available (set OPTENGINE_CLIENTS_100)")
class FollowTheRecordsAccounts(unittest.TestCase):
    def test_default_is_unchanged_the_swap_is_not_traded_and_is_untrusted(self):
        _, r = run(proposal(*SWAP))
        assert r["status"] == "ok" and not r["result"]["plan"]["sells"] and not r["result"]["plan"]["buys"]
        assert r["trusted"] is False and "pi_placement_differs" in codes(r)

    def test_household_said_explicitly_equals_the_default(self):
        a, b = run(proposal(*SWAP))[1], run(proposal(*SWAP), {"placement": "household"})[1]
        assert (a["trusted"], a["result"]["plan"]["sells"], a["result"]["plan"]["buys"], a["result"]["ledger"]) == (b["trusted"], b["result"]["plan"]["sells"], b["result"]["plan"]["buys"], b["result"]["ledger"])

    def test_follow_record_trades_each_account_to_its_own_mix(self):
        pi = proposal(*SWAP)
        _, r = run(pi, FOLLOW)
        assert r["status"] == "ok", r.get("error")
        res = r["result"]
        assert res["plan"]["sells"] and {k.split("/")[0] for k in res["plan"]["buys"]} == {"ACC02", "ACC03"}
        assert r["trusted"] is True and r["verification"]["ok"] is True and "pi_placement_differs" not in codes(r)
        assert res["checks"]["pi_reached"] is True and res["checks"]["conservation_ok"] is True
        assert worst_account_miss(pi, res) <= max(2e-4 * res["weights_base_value"], 100.0) + 0.05          # the SAME allowance as, now per account

    def test_follow_record_says_so_when_money_would_have_to_move_between_accounts(self):
        _, r = run(proposal(*ACROSS), FOLLOW)
        assert r["status"] == "infeasible" and r["trusted"] is False
        text = r["error"]["message"]
        assert "account choices cannot be followed" in text and "ACC02" in text and "money cannot move between accounts" in text

    def test_follow_record_changes_nothing_for_a_weight_vector_which_names_no_accounts(self):
        ci, _ = load()
        held = collections.Counter()
        for a in ci["accounts"]:
            if a["account_id"] in ("ACC02", "ACC03", "ACC05"):
                for h in a["holdings"]:
                    held[h["product_ref"]["ticker"]] += h["market_value"]
        pi = {"weights": {k: v / sum(held.values()) for k, v in held.items()}}
        a, b = run(pi)[1], run(pi, FOLLOW)[1]
        assert (a["status"], a["result"]["plan"]["sells"], a["result"]["plan"]["buys"]) == (b["status"], b["result"]["plan"]["sells"], b["result"]["plan"]["buys"])

    def test_a_wrong_setting_is_refused(self):
        answer, _ = run(proposal(*SWAP), {"placement": "accounts"})
        assert answer["status"] != "ok" and "placement must be household or follow_record" in json.dumps(answer)


if __name__ == "__main__":
    unittest.main()
