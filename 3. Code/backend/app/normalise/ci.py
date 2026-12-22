"""Turn what the browser holds into a document ci.schema.json 0.1.0 accepts.

The frontend keeps only `accounts[]` -- a flattened tree of roughly fifteen
leaves per node, with money as strings. The schema wants eighteen root fields
and, with `additionalProperties: false`, every required key present all the
way down. Everything in between is synthesised here.

Two honesty rules, both the schema's own:

  * a value we were not told is `null`, never zero, and its JSON pointer goes
    into `unknown_fields`;
  * a value we *derived* rather than received is recorded in `provenance` with
    `confidence: "low"`, so a reader can tell an answer from an assumption.

The second rule matters more than it looks. `exposure_class` is not nullable
and drives the optimiser's risk model, so we must put *something* there -- and
then say plainly that we made it up.
"""

from __future__ import annotations

import copy
import hashlib
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from . import money
from .skeleton import skeleton

# The portfolio step reconciles the typed wealth against the lots to within a
# thousand dollars; the engine applies whatever this record declares, so the
# two must be the same number.
RECONCILE_TOLERANCE = 1000.0

SCHEMA_PATH = Path(__file__).resolve().parent.parent.parent / "reference" / "ci.schema.json"
_SCHEMA: dict | None = None


def schema() -> dict:
    global _SCHEMA
    if _SCHEMA is None:
        _SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return _SCHEMA


# Which account_facts block an account type has to carry. Every other block is
# null: the schema types them object|null and the validators expect exactly the
# one that matches.
FACTS_FOR = {
    "traditional_ira": "retirement", "rollover_ira": "retirement",
    "sep_ira": "retirement", "simple_ira": "retirement",
    "plan_401k_traditional": "retirement", "plan_403b": "retirement",
    "plan_457b_governmental": "retirement", "plan_457b_nongovernmental": "retirement",
    "roth_ira": "roth", "plan_401k_roth": "roth",
    "annuity_qualified": "annuity", "annuity_nonqualified": "annuity",
    "hsa": "hsa",
    "education_529": "education_or_custodial", "able": "education_or_custodial",
    "utma_ugma": "education_or_custodial",
    "inherited_ira": "inherited_ira", "inherited_roth_ira": "inherited_ira",
    "bank_deposit": "bank",
    "equity_compensation": "equity_compensation",
    # taxable_brokerage carries none of them
}

FACTS_BLOCKS = (
    "retirement", "roth", "annuity", "bank", "hsa",
    "education_or_custodial", "inherited_ira", "equity_compensation",
)

# product_type -> (exposure_class, data_domain, performance_source.kind).
# None of these three is nullable, and the form does not collect them, so each
# is an assumption and every holding records it as one. A ticker-level lookup
# against the asset catalogue would do better and is the obvious next step.
PRODUCT_DEFAULTS: dict[str, tuple[str, str, str]] = {
    "stock":               ("individual_stock",     "equities_and_indices",     "price_series"),
    "etf":                 ("us_large_cap",         "etfs_and_mutual_funds",    "price_series"),
    "mutual_fund":         ("us_large_cap",         "etfs_and_mutual_funds",    "price_series"),
    "money_market_fund":   ("cash_and_t_bills",     "cash_and_t_bills",         "deposit_rate"),
    "individual_treasury": ("bonds_nominal",        "bonds_nominal_treasuries", "price_series"),
    "bank_deposit":        ("bank_deposit_cd",      "cash_and_t_bills",         "deposit_rate"),
    "cd":                  ("bank_deposit_cd",      "cash_and_t_bills",         "deposit_rate"),
    "crypto_spot":         ("crypto",               "bitcoin_ethereum",         "price_series"),
    "gold_spot":           ("gold_and_commodities", "gold_and_commodities",     "price_series"),
    "fixed_annuity":       ("annuity",              "annuities",                "crediting_rate"),
    "variable_annuity":    ("annuity",              "annuities",                "price_series"),
    "income_annuity":      ("annuity",              "annuities",                "crediting_rate"),
    "indexed_annuity":     ("annuity",              "annuities",                "crediting_rate"),
}

# Which data package an exposure class is priced from, when the caller states
# the exposure directly rather than letting product_type imply it.
EXPOSURE_DOMAIN = {
    "individual_stock": "equities_and_indices",
    "us_large_cap": "etfs_and_mutual_funds",
    "us_growth_nasdaq": "etfs_and_mutual_funds",
    "us_total_mid_small": "etfs_and_mutual_funds",
    "international_equity": "etfs_and_mutual_funds",
    "balanced_target_date": "etfs_and_mutual_funds",
    "bonds_nominal": "bonds_nominal_treasuries",
    "tips": "tips",
    "cash_and_t_bills": "cash_and_t_bills",
    "bank_deposit_cd": "cash_and_t_bills",
    "gold_and_commodities": "gold_and_commodities",
    "crypto": "bitcoin_ethereum",
    "real_estate_listed": "real_estate_listed",
    "annuity": "annuities",
}

# owner -> registration. The form does not ask; this is the conventional
# reading and is recorded as derived, not stated.
REGISTRATION_FOR = {"primary": "individual", "spouse": "individual",
                    "joint": "joint", "trust": "trust"}

BUCKET_SCOPE = {"taxable": "taxable", "tax_deferred": "tax_deferred",
                "tax_free": "tax_free",
                "after_tax_deferred_growth": "after_tax_deferred_growth"}


class Notes:
    """Collects, as we build, what we did not know and what we inferred."""

    def __init__(self) -> None:
        self.unknown: list[str] = []
        self.provenance: list[dict] = []

    def unknown_at(self, pointer: str) -> None:
        self.unknown.append(pointer)

    def derived(self, pointer: str, note: str) -> None:
        self.provenance.append({
            "field": pointer,
            "source_type": "derived",
            "confidence": "low",
            "source": "transition-api",
            "note": note,
        })


def _lot(src: dict, path: str, notes: Notes) -> dict:
    mv = money.parse(src.get("market_value"))
    given = {"/lot_id": src.get("lot_id") or "L0",
             "/market_value": money.to_schema_number(mv) or 0.0}
    out = skeleton(schema()["properties"]["accounts"]["items"]["properties"]["holdings"]
                   ["items"]["properties"]["lots"]["items"], schema(), given)

    out["acquisition_date"] = src.get("acquisition_date") or None
    out["how_acquired"] = src.get("how_acquired") or None
    out["units"] = money.to_schema_number(money.parse(src.get("units")))
    out["basis_status"] = src.get("basis_status") or "unknown"
    out["basis_total"] = money.to_schema_number(money.parse(src.get("basis_total")))

    for key in ("acquisition_date", "how_acquired", "units", "basis_total"):
        if out[key] is None:
            notes.unknown_at(f"{path}/{key}")
    return out


def _holding(src: dict, path: str, notes: Notes) -> dict:
    product = src.get("product_type") or "etf"
    exposure, domain, perf = PRODUCT_DEFAULTS.get(product, PRODUCT_DEFAULTS["etf"])

    # `product_type` cannot tell a bond ETF from an equity ETF -- both are
    # "etf" -- so the default above calls every fund US large cap. That is a
    # guess, and it is wrong for any bond, gold or international fund: it skews
    # the sleeve mix and, for gold, the tax (collectibles are capped at 28%).
    # So an explicit exposure class from the caller always wins, and only the
    # defaulted one is recorded as derived.
    stated = src.get("exposure_class")
    if stated:
        exposure = stated
        domain = EXPOSURE_DOMAIN.get(stated, domain)
    else:
        notes.derived(f"{path}/exposure_class", f"assumed from product_type {product!r}")

    mv = money.parse(src.get("market_value"))

    given = {
        "/holding_id": src.get("holding_id") or "H0",
        "/holding_name": src.get("holding_name") or src.get("ticker") or "unnamed holding",
        "/product_type": product,
        "/exposure_class": exposure,
        "/data_domain": domain,
        "/market_value": money.to_schema_number(mv) or 0.0,
        "/performance_source/kind": perf,
        "/liquidity/sellable": True,
    }
    items = schema()["properties"]["accounts"]["items"]["properties"]["holdings"]["items"]
    out = skeleton(items, schema(), given)

    ticker = (src.get("ticker") or "").strip() or None
    out["product_ref"]["ticker"] = ticker
    out["performance_source"]["series_ref"] = ticker
    out["units"] = money.to_schema_number(money.parse(src.get("units")))

    # Only an exposure we had to guess is recorded as derived. This used to
    # fire unconditionally, so a class the advisor chose was still reported as
    # assumed -- which makes the honest cases look invented and buries the
    # ones that really are (WEB-03).
    if not stated:
        notes.derived(f"{path}/exposure_class", f"assumed from product_type {product!r}")
    notes.derived(f"{path}/data_domain", f"assumed from product_type {product!r}")
    if ticker is None:
        notes.unknown_at(f"{path}/product_ref/ticker")

    out["lots"] = [
        _lot(lot, f"{path}/lots/{i}", notes)
        for i, lot in enumerate(src.get("lots") or [])
    ]
    return out


def _account(src: dict, path: str, notes: Notes) -> dict:
    kind = src.get("account_type") or "taxable_brokerage"
    owner = src.get("owner") or "primary"
    value = money.parse(src.get("value"))

    given: dict[str, Any] = {
        "/account_id": src.get("account_id") or "A0",
        "/account_type": kind,
        "/tax_bucket": src.get("tax_bucket") or "taxable",
        "/owner": owner,
        "/registration": REGISTRATION_FOR.get(owner, "individual"),
        "/scope": src.get("scope") or "in_scope",
        "/value": money.to_schema_number(value) or 0.0,
    }
    # Only the block this account type owns is present; the rest are null.
    block = FACTS_FOR.get(kind)
    for name in FACTS_BLOCKS:
        if name != block:
            given[f"/account_facts/{name}"] = None
    if block == "annuity":
        # Two annuity leaves are not nullable and the form never asks. Fixed
        # and non-qualified are the common case, and both are flagged.
        given["/account_facts/annuity/annuity_type"] = (
            src.get("annuity_type") or "fixed")
        given["/account_facts/annuity/qualified"] = kind == "annuity_qualified"

        # WEB-06. Without a crediting rate the retirement engine refuses the
        # whole portfolio -- on the sample household that was 22 of 22
        # candidates skipped after 408 seconds of work, for one missing field
        # the editor had no way to supply. These are the leaves that decide
        # whether an annuity can be projected and what leaving it costs.
        for key, pointer in (
            ("crediting_rate", "/account_facts/annuity/crediting_rate"),
            ("guaranteed_minimum_crediting_rate",
             "/account_facts/annuity/guaranteed_minimum_crediting_rate"),
            ("investment_in_contract", "/account_facts/annuity/investment_in_contract"),
            ("surrender_end_date", None),
        ):
            value = src.get(key)
            if pointer and value not in (None, ""):
                given[pointer] = money.to_schema_number(money.parse(value))                     if key == "investment_in_contract" else float(value)
        # rules.py A-7741: indexed_terms exist exactly for `fixed_indexed` and
        # `index_linked`. The skeleton would build the block because the schema
        # describes it; on a plain fixed annuity its presence is itself the
        # error, so it has to be an explicit null.
        given["/account_facts/annuity/indexed_terms"] = None

    out = skeleton(schema()["properties"]["accounts"]["items"], schema(), given)

    notes.derived(f"{path}/registration", f"assumed from owner {owner!r}")
    if block == "annuity":
        notes.derived(f"{path}/account_facts/annuity/annuity_type", "assumed fixed")
    for key in ("custodian_other_firm", "transferable_in_kind", "advisory_fee", "plan_fee"):
        notes.unknown_at(f"{path}/{key}")

    out["holdings"] = [
        _holding(h, f"{path}/holdings/{i}", notes)
        for i, h in enumerate(src.get("holdings") or [])
    ]
    return out


def build_ci(
    accounts: list[dict],
    *,
    persona_id: str,
    valuation_date: str | None = None,
    investable_wealth: str | float | None = None,
    # Money the client holds outside this review; see the reconciliation
    # block below. Not derivable from the accounts.
    excluded_value: str | float | None = None,
) -> dict:
    """A complete CI document. Deterministic: the same accounts give the same
    `ci_id`, which is what makes a run cacheable."""
    notes = Notes()
    vdate = valuation_date or date.today().isoformat()

    built = [_account(a, f"/accounts/{i}", notes) for i, a in enumerate(accounts)]

    # Totals come from the lots up, not from the typed account values, so a
    # mistyped account total cannot silently become the portfolio's total.
    def acc_total(a: dict) -> Any:
        return money.total([
            money.parse(lot["market_value"])
            for h in a["holdings"] for lot in h["lots"]
        ])

    totals = {a["account_id"]: acc_total(a) for a in built}
    grand = money.total(totals.values())

    by_scope = {"in_scope": [], "held_away": [], "restricted": []}
    for a in built:
        by_scope.setdefault(a["scope"], []).append(totals[a["account_id"]])

    stated = money.parse(investable_wealth)
    # Money the client holds that this review does not cover. It is NOT
    # derivable from the accounts -- that is the whole point of it -- so it
    # has to be carried in from the record the advisor uploaded.
    #
    # This used to be hardcoded to 0.0, and the difference computed without
    # it. For any client with assets outside the review the rebuilt record
    # then could not reconcile and the engine refused the whole portfolio:
    # "total value plus excluded value does not match the persona's
    # investable wealth within the tolerance". Seen on CL042, whose file
    # states 127,354 excluded against 1,544,610 held -- the uploaded record
    # reconciles exactly, and ours was out by the entire excluded amount.
    excluded = money.parse(excluded_value) or Decimal(0)
    # rules.py: difference == total_value + excluded_value - persona_investable_wealth.
    # The other way round passes arithmetic and fails the rule, so the sign is
    # the engine's, not the one that reads more naturally here.
    difference = (None if (stated is None or grand is None)
                  else grand + excluded - stated)

    doc = {
        "schema_version": "0.1.0",
        "ci_id": "CI_" + hashlib.sha256(
            json.dumps(built, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()[:12].upper(),
        "persona_id": persona_id,
        "persona_schema_version": "0.9.0",
        "variant_id": "advisor_entry",
        "origin": "curated",
        "generation": {
            "tier": "hand_specified", "seed": None, "generator_version": None,
            "plausibility_score": None, "plausibility_percentile": None,
            "coverage_cell": None,
        },
        "valuation_date": vdate,
        "tax_year": int(vdate[:4]),
        "dollar_basis": f"{vdate[:4]}_usd",
        "total_value": money.to_schema_number(grand),
        "wealth_reconciliation": {
            "persona_investable_wealth": money.to_schema_number(stated),
            "excluded_value": money.to_schema_number(excluded) or 0.0,
            "difference": money.to_schema_number(difference),
            # The same $1,000 the portfolio step reconciles against, so the
            # band the advisor saw pass is the band the engine applies.
            "tolerance": RECONCILE_TOLERANCE,
            "pass": (difference is not None
                     and abs(difference) <= Decimal(RECONCILE_TOLERANCE)),
        },
        "value_by_scope": {
            scope: money.to_schema_number(money.total(vals)) or 0.0
            for scope, vals in by_scope.items()
        },
        "aggregates": {"prior_year_end_traditional_balance": {"primary": None, "spouse": None}},
        "accounts": built,
        "derived": skeleton(schema()["properties"]["derived"], schema(), {}),
        "provenance": notes.provenance or [{
            "field": "/accounts", "source_type": "client_input",
            "confidence": "medium", "source": "advisor entry", "note": None,
        }],
        "unknown_fields": sorted(set(notes.unknown)),
    }
    return doc


def fill_new_buy_lots(record: dict, valuation_date: str | None = None) -> tuple[dict, int]:
    """Give every lot-less holding of a PROPOSED portfolio one lot.

    An advisor's proposal is a TARGET portfolio: the holdings it adds are
    things the client does not own yet, so they have no tax lot and the file
    arrives with `lots` absent or empty. Every CI schema the engines ship --
    0.1.0, 0.1.1 and 0.1.2 alike -- requires `lots` with `minItems: 1`, so
    such a file is refused: by the browser on upload, and by the engine's own
    intake if it ever got past. Relaxing either rule only moves the refusal
    later, which is why the lot is supplied here instead.

    The lot is DERIVED, not invented. A holding bought at the valuation date
    is worth what it cost, so `basis_total` is its market value and the gain
    is zero -- which is the truth about a new buy, and the only reading that
    leaves the transition engine's tax arithmetic unchanged. Outside a taxable
    account there is no gain to track, so the lot is `not_applicable`: the
    same rule that refuses an annuity carrying a basis.

    Every leaf this writes is recorded in `provenance` so a reader can see the
    lot was supplied rather than stated. Only the CURRENT portfolio is left
    alone: a holding the client already owns and cannot date is a gap in the
    record, not a purchase, and saying "acquired today" about it would be a
    lie the engines would price.

    Returns the repaired copy and how many lots were added; the input is not
    mutated.
    """
    doc = copy.deepcopy(record)
    when = valuation_date or doc.get("valuation_date")
    prov: list[dict] = doc.get("provenance") or []
    added = 0

    for ai, account in enumerate(doc.get("accounts") or []):
        if not isinstance(account, dict):
            continue
        taxable = (account.get("tax_bucket") or "") == "taxable"
        for hi, holding in enumerate(account.get("holdings") or []):
            if not isinstance(holding, dict) or (holding.get("lots") or []):
                continue
            at = f"/accounts/{ai}/holdings/{hi}"
            mv = money.to_schema_number(money.parse(holding.get("market_value"))) or 0.0
            holding["lots"] = [{
                "lot_id": f"{holding.get('holding_id') or f'A{ai}H{hi}'}L1",
                "acquisition_date": when,
                "units": holding.get("units"),
                "market_value": mv,
                # Bought at the valuation date: cost is value, so no gain.
                "basis_total": mv if taxable else None,
                "basis_status": "known" if taxable else "not_applicable",
                "how_acquired": "purchase" if taxable else None,
                "donor_basis": None,
                "gift_date_value": None,
                "date_of_death_value": None,
            }]
            prov.append({
                "field": f"{at}/lots/0",
                "source_type": "derived",
                "confidence": "medium",
                "source": "transition-api",
                "note": ("new buy in a proposed portfolio: one lot acquired at the "
                         f"valuation date{' at cost, no gain' if taxable else ', basis not applicable'}"),
            })
            added += 1

    if added:
        doc["provenance"] = prov
    return doc, added
