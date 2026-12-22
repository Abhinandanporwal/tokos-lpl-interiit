"""Generate src/lib/state-tax.ts from the tax team's engine table.

Run from a folder containing TAX_DATA_FINAL/ extracted from
the data pack's TAX_DATA_FINAL.zip.

Source: TAX_DATA_FINAL/tax/ENGINE/current_values.csv (19,498 rows).
Only `recommended = 1` rows are used — that column already encodes the team's
precedence rule (best row per key, newest year, never superseded or
evidence-only). Tier travels with each fact so the UI can show provenance
rather than asserting a rate on its own authority.
"""

import csv, collections, json, pathlib, sys

SRC = pathlib.Path("TAX_DATA_FINAL/tax/ENGINE/current_values.csv")
OUT = pathlib.Path(__file__).resolve().parents[1] / "src" / "lib" / "state-tax.ts"

STATES = [
    "AL","AK","AZ","AR","CA","CO","CT","DE","DC","FL","GA","HI","ID","IL","IN","IA",
    "KS","KY","LA","ME","MD","MA","MI","MN","MS","MO","MT","NE","NV","NH","NJ","NM",
    "NY","NC","ND","OH","OK","OR","PA","RI","SC","SD","TN","TX","UT","VT","VA","WA",
    "WV","WI","WY",
]

rows = [r for r in csv.DictReader(SRC.open(encoding="utf-8")) if r["recommended"] == "1"]
by_state = collections.defaultdict(list)
for r in rows:
    if r["jurisdiction"] in STATES:
        by_state[r["jurisdiction"]].append(r)

out = {}
for st in STATES:
    rs = by_state.get(st, [])

    # ST-01 is the state individual income tax. ST-07 is estate / inheritance:
    # Washington's 24 "bracket_rate" rows live there, and reading them as income
    # tax would have claimed 19 income brackets for a state that has none.
    income = [r for r in rs if r["topic_id"] == "ST-01"]

    none_row = next(
        (r for r in rs
         if r["param"] == "treatment" and "no_state_individual_income_tax" in r["value"]),
        None,
    )
    flat_row = next((r for r in income if r["param"] == "flat_rate"), None)
    rates = sorted({
        round(float(r["value"]), 6)
        for r in income
        if r["param"] == "bracket_rate" and r["value"] not in ("", None)
    })

    if none_row:
        kind, rate, tier, label = "none", None, int(none_row["tier"]), none_row["tier_label"]
    elif flat_row:
        kind, rate = "flat", round(float(flat_row["value"]), 6)
        tier, label = int(flat_row["tier"]), flat_row["tier_label"]
    elif len(rates) == 1:
        src = next(r for r in income if r["param"] == "bracket_rate")
        kind, rate, tier, label = "flat", rates[0], int(src["tier"]), src["tier_label"]
    elif len(rates) > 1:
        src = min((r for r in income if r["param"] == "bracket_rate"), key=lambda r: int(r["tier"]))
        kind, rate, tier, label = "progressive", None, int(src["tier"]), src["tier_label"]
    else:
        kind, rate, tier, label = "unknown", None, 9, "not in the dataset"

    out[st] = {
        "kind": kind,
        "rate": rate,
        "brackets": len(rates),
        "tier": tier,
        "tierLabel": label.strip(),
    }

ts = f'''/* GENERATED — do not edit by hand.
 *
 * Source: TAX_DATA_FINAL/tax/ENGINE/current_values.csv, `recommended = 1` rows only.
 * Regenerate with _pkg_scan/gen_state_tax.py when the tax package is rebuilt.
 *
 * `tier` is the tax team's evidence tier: 1 = official 2026 final … 9 = unverified.
 * Show it. A rate without its tier is a claim this UI has no standing to make.
 */

export type StateTax = {{
  kind: "none" | "flat" | "progressive" | "unknown";
  /** Fraction, e.g. 0.0495. Only set when `kind` is "flat". */
  rate: number | null;
  /** Distinct recommended bracket rates found. */
  brackets: number;
  tier: number;
  tierLabel: string;
}};

export const STATE_TAX: Record<string, StateTax> = {json.dumps(out, indent=2)};

/** One line for the UI, with the evidence tier attached. */
export function stateTaxNote(code: string): string {{
  const s = STATE_TAX[code];
  if (!s) return "";
  if (s.kind === "none") return `no state income tax · tier ${{s.tier}}`;
  if (s.kind === "flat") return `flat ${{(s.rate! * 100).toFixed(2)}}% · tier ${{s.tier}}`;
  if (s.kind === "progressive") return `${{s.brackets}} brackets · tier ${{s.tier}}`;
  return "not in the tax dataset";
}}
'''

OUT.write_text(ts, encoding="utf-8")

kinds = collections.Counter(v["kind"] for v in out.values())
print("kinds:", dict(kinds))
for st in ["TX", "FL", "IL", "PA", "CA", "NY", "WA", "NH"]:
    print(f"  {st}  {out[st]['kind']:12} rate={out[st]['rate']} brackets={out[st]['brackets']} tier={out[st]['tier']}")
print("->", OUT)
