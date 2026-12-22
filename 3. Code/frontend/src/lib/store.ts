"use client";

import { z } from "zod";
import { capDp, numInput } from "./format";
import { lab } from "./labels";
import { memClear, memGet, memSet } from "./mem";

/* ---------------------------------------------------------------------------
   Draft persona.

   What the form collects, flat and all-strings -- the shape a form naturally
   produces. `toPersonaJson` is the only place it becomes the nested schema
   object, so the form never has to know about JSON pointers.

   Held in session memory only (see ./mem) -- a reload starts the demo clean.
--------------------------------------------------------------------------- */

/**
 * How the client states what retirement costs them.
 *
 * `amount` -- "I need $120,000 a year."   (`income_need` is filled)
 * `rate`   -- "I'll draw 4% of the pot."  (`withdrawal_rate` is filled)
 *
 * Exactly one is ever collected. The other is arithmetic -- need ÷ wealth, or
 * rate × wealth -- and is computed in one place (`spendingPlan`) so the form,
 * the snapshot, the proposal and the engine payload can never disagree about
 * it. Asking for both invited a client to give a need and a rate that
 * contradict each other, and nothing in the pipeline would have caught it.
 */
export type SpendingMode = "amount" | "rate";

export type Draft = {
  date_of_birth: string;
  /** Only asked for, and only sent, when the filing status implies a spouse. */
  spouse_date_of_birth: string;
  filing_status: string;
  state: string;
  employment_status: string;
  retirement_age: string;
  withdrawal_start_age: string;
  /** Which of the two spending questions the client answered. */
  spending_mode: SpendingMode;
  /** Filled in `rate` mode; derived from the need in `amount` mode. */
  withdrawal_rate: string;
  /** WEB-02. Never collected, so every client reached the engines with a $0
   *  benefit and a claim age of 62 -- the lowest the schema allows. For a
   *  typical earner that is $30-40k a year missing from retirement income,
   *  and V13 fixes a state-tax bug on exactly this money. */
  social_security: string;
  ss_claim_age: string;
  risk_change: string;
  max_tolerable_loss: string;
  annual_gross: string;
  /** Filled in `amount` mode; derived from the rate in `rate` mode. */
  income_need: string;
  income_need_basis: string;
  investable_wealth: string;
  cash_for_taxes: string;
  flags: string[];
};

export const EMPTY: Draft = {
  date_of_birth: "",
  spouse_date_of_birth: "",
  filing_status: "married_joint",
  state: "IL",
  employment_status: "employee",
  retirement_age: "",
  withdrawal_start_age: "",
  spending_mode: "amount",
  withdrawal_rate: "",
  social_security: "",
  ss_claim_age: "",
  risk_change: "less",
  max_tolerable_loss: "",
  annual_gross: "",
  income_need: "",
  income_need_basis: "after_tax",
  investable_wealth: "",
  cash_for_taxes: "",
  flags: [],
};

/** A worked example, for the "pick a sample" path. */
export const SAMPLE: Draft = {
  date_of_birth: "1975-04-18",
  spouse_date_of_birth: "1977-09-02",
  filing_status: "married_joint",
  state: "IL",
  employment_status: "employee",
  retirement_age: "65",
  withdrawal_start_age: "65",
  spending_mode: "amount",
  withdrawal_rate: "",
  social_security: "",
  ss_claim_age: "",
  risk_change: "less",
  max_tolerable_loss: "22",
  annual_gross: "245000",
  income_need: "118000",
  income_need_basis: "after_tax",
  investable_wealth: "2200000",
  cash_for_taxes: "",
  flags: ["employer_stock"],
};

/* ── validation ───────────────────────────────────────────────────────── */

// persona.schema.json types these as `number`, not integer: real records carry
// fractional horizons such as 81.1 (a life-table expectancy, not a birthday).
const age = (min: number, max: number) => z.coerce.number().min(min).max(max);

const DraftFields = z.object({
  date_of_birth: z.string().regex(/^\d{4}-\d{2}-\d{2}$/, "a date is required"),
  spouse_date_of_birth: z.string(),
  filing_status: z.string().min(1),
  state: z.string().length(2),
  employment_status: z.string().min(1),
  retirement_age: age(18, 120),
  withdrawal_start_age: age(18, 120),
  spending_mode: z.enum(["amount", "rate"]),
  // Neither of the next two is required on its own. Which one is depends on
  // `spending_mode`, so the rule lives in the refinement below rather than
  // here -- requiring both would make the mode pointless, and requiring
  // neither would let an empty spending plan through, which is the WEB-01
  // failure: a client who spends nothing and so can never run out of money.
  withdrawal_rate: z.string(),
  social_security: z.string(),
  ss_claim_age: z.string(),
  risk_change: z.enum(["less", "same", "more"]),
  max_tolerable_loss: z.coerce.number().min(0).max(100),
  annual_gross: z.string().min(1, "required"),
  income_need: z.string(),
  income_need_basis: z.enum(["pre_tax", "after_tax"]),
  // Required in both modes: it is the bridge between them. Without it neither
  // figure can be turned into the other.
  investable_wealth: z.string().min(1, "required"),
  // Deliberately NOT required: blank means unknown, which the engine handles.
  cash_for_taxes: z.string(),
  flags: z.array(z.string()),
});

export const DraftSchema = DraftFields.superRefine((d, ctx) => {
  const filled = (v: string) => v.trim() !== "" && Number.isFinite(Number(v));
  if (d.spending_mode === "amount" && !filled(d.income_need)) {
    ctx.addIssue({ code: "custom", path: ["income_need"], message: "required" });
  }
  if (d.spending_mode === "rate" && !filled(d.withdrawal_rate)) {
    ctx.addIssue({ code: "custom", path: ["withdrawal_rate"], message: "required" });
  }
});

/**
 * Field labels, so the gate can name what's missing in plain words.
 *
 * These are the only names a client or an advisor ever reads. The keys stay
 * as the schema spells them -- `DRAFT_POINTER` maps key to JSON pointer, so
 * renaming a key would mean renaming a pointer -- and the wording changes
 * here alone.
 */
export const LABEL: Record<keyof Draft, string> = {
  date_of_birth: "Date of birth",
  spouse_date_of_birth: "Spouse's date of birth",
  filing_status: "Filing status",
  state: "State of residence",
  employment_status: "Employment",
  retirement_age: "Stops working at",
  withdrawal_start_age: "Starts drawing at",
  spending_mode: "How spending is stated",
  withdrawal_rate: "Share of the portfolio drawn each year",
  social_security: "Social Security",
  ss_claim_age: "Claim age",
  risk_change: "Risk appetite",
  max_tolerable_loss: "Most they can stand to lose",
  annual_gross: "Income a year, before tax",
  income_need: "Spending a year in retirement",
  income_need_basis: "Need basis",
  investable_wealth: "Portfolio under review",
  cash_for_taxes: "Cash available for taxes",
  flags: "Flags",
};

/* ── the spending plan: one of two figures, and the other derived ──────── */

export type SpendingPlan = {
  mode: SpendingMode;
  /** Dollars a year. Null when it could not be worked out -- never 0. */
  need: number | null;
  /** Share of the portfolio, 0–1. Null when it could not be worked out. */
  rate: number | null;
  /** Which of the two was computed rather than given. */
  derived: SpendingMode;
  /** The need exceeds the whole portfolio, so the derived rate is above 100%
   *  and `retirement.withdrawal_rate` (max 1) will be refused by the engine. */
  rateAboveAll: boolean;
};

/**
 * Turn whichever figure the client gave into both.
 *
 * The single place this arithmetic happens. Every screen reads it rather than
 * recomputing, because two screens that each divide need by wealth will one
 * day round differently, and a proposal that states a rate the form did not
 * show is worse than one that states nothing.
 */
export function spendingPlan(d: Draft): SpendingPlan {
  const num = (v: string) =>
    v.trim() !== "" && Number.isFinite(Number(v)) ? Number(v) : null;
  const wealth = num(d.investable_wealth);
  const w = wealth !== null && wealth > 0 ? wealth : null;

  if (d.spending_mode === "rate") {
    const pct = num(d.withdrawal_rate);
    const rate = pct === null ? null : pct / 100;
    return {
      mode: "rate",
      rate,
      need: rate !== null && w !== null ? rate * w : null,
      derived: "amount",
      rateAboveAll: rate !== null && rate > 1,
    };
  }

  const need = num(d.income_need);
  const rate = need !== null && w !== null ? need / w : null;
  return {
    mode: "amount",
    need,
    rate,
    derived: "rate",
    rateAboveAll: rate !== null && rate > 1,
  };
}

/**
 * The draft as the SERVER needs to receive it: both spending figures filled.
 *
 * The form collects one and derives the other, but the server's
 * `build_persona` still lists `income_need` in REQUIRED_FROM_FORM
 * (app/normalise/persona.py:48) and refuses a draft that leaves it blank:
 *
 *     the form left these unanswered: income_need      -> HTTP 400, no run
 *
 * So a rate-mode client entered by hand could not start a run at all. The
 * derived figure is written in here, at the boundary, rather than loosening
 * that rule in two backends -- `transition-api` and `transition-api-hub`
 * carry byte-identical copies of the normaliser, and one of them is live.
 *
 * Only the hand-entry path needs this. An uploaded record goes through
 * `personaToSend`, which already writes both and is passed to the engines
 * untouched because it carries `schema_version`.
 *
 * The RATE is deliberately left blank, in both modes.
 *
 * `_withdrawal_rate` (persona.py:90) reads a stated rate as a percentage only
 * when it is greater than 1, and as a fraction otherwise -- so a client
 * drawing 0.8% would be sent as "0.8" and read as 80%, a hundredfold error in
 * the one number the whole projection turns on. Blank skips that branch
 * entirely: the server then computes need / wealth itself, which is exactly
 * the rate the client typed, recovered without the ambiguity. The round trip
 * is the same arithmetic in both directions, so it is faithful to the cent.
 */
export function draftForEngine(d: Draft): Draft {
  const s = spendingPlan(d);
  if (s.need === null) return d;
  return { ...d, income_need: String(Math.round(s.need)), withdrawal_rate: "" };
}

/** Keys that are still missing or invalid. Empty array means ready. */
export function missing(d: Draft): (keyof Draft)[] {
  const r = DraftSchema.safeParse(d);
  if (r.success) return [];
  const keys = new Set<keyof Draft>();
  for (const i of r.error.issues) keys.add(i.path[0] as keyof Draft);
  return [...keys];
}

export const isReady = (d: Draft) => missing(d).length === 0;

/* ── persistence ──────────────────────────────────────────────────────── */

const KEY = "na.persona.draft";

export function saveDraft(d: Draft) {
  memSet(KEY, d);
}

export function loadDraft(): Draft | null {
  const d = memGet<Draft>(KEY);
  return d ? { ...EMPTY, ...d } : null;
}

export function clearDraft() {
  memClear(KEY);
}


/* ---------------------------------------------------------------------------
   The uploaded record, kept whole.

   WEB-04. An uploaded persona used to be reduced to the 16 flat fields this
   form collects and the original thrown away: a record carrying a 4%
   withdrawal rate, $52,000 of Social Security and $560,000 of wealth arrived
   at the engine with the rate and the benefit at 0 and 81 fields listed as
   unknown. The server already passes a record with `schema_version` straight
   through -- the browser simply never sent one.

   So the record is kept, and what the advisor edits is applied back onto it
   rather than replacing it. Only the fields the form actually owns are
   touched; everything else arrives exactly as uploaded.
--------------------------------------------------------------------------- */

const RECORD_KEY = "na.persona.record";

/** Where each form field lives in the persona record. */
const DRAFT_POINTER: Partial<Record<keyof Draft, string>> = {
  date_of_birth: "household.primary.date_of_birth",
  spouse_date_of_birth: "household.spouse.date_of_birth",
  filing_status: "household.filing_status",
  state: "household.state",
  employment_status: "household.primary.employment_status",
  retirement_age: "household.primary.retirement_age",
  withdrawal_start_age: "retirement.withdrawal_start_age",
  withdrawal_rate: "retirement.withdrawal_rate",
  social_security: "household.primary.social_security.annual_benefit_at_claim_age",
  ss_claim_age: "household.primary.social_security.claim_age",
  annual_gross: "household.primary.earned_income.annual_gross",
  income_need: "retirement.income_need.annual_amount",
  income_need_basis: "retirement.income_need.basis",
  investable_wealth: "wealth.investable_wealth",
  cash_for_taxes: "liquidity.cash_available_for_taxes",
  max_tolerable_loss: "risk.max_tolerable_loss",
  risk_change: "risk.change_vs_current",
};

const NUMERIC: (keyof Draft)[] = [
  "social_security", "ss_claim_age",
  "retirement_age", "withdrawal_start_age", "withdrawal_rate", "annual_gross",
  "income_need", "investable_wealth", "cash_for_taxes", "max_tolerable_loss",
];

export function saveRecord(raw: Record<string, unknown> | null) {
  if (raw) memSet(RECORD_KEY, raw);
  else memClear(RECORD_KEY);
}

export function loadRecord(): Record<string, unknown> | null {
  return memGet<Record<string, unknown>>(RECORD_KEY);
}

function setAt(obj: Record<string, unknown>, pointer: string, value: unknown) {
  const parts = pointer.split(".");
  let node = obj;
  for (const key of parts.slice(0, -1)) {
    if (typeof node[key] !== "object" || node[key] === null) return; // absent branch: leave it
    node = node[key] as Record<string, unknown>;
  }
  node[parts[parts.length - 1]] = value;
}

/**
 * The uploaded record with the advisor's edits applied, or null when nothing
 * was uploaded (in which case the flat draft is what the server expands).
 */
export function personaToSend(d: Draft): Record<string, unknown> | null {
  const raw = loadRecord();
  if (!raw) return null;
  const out = JSON.parse(JSON.stringify(raw)) as Record<string, unknown>;
  for (const [key, pointer] of Object.entries(DRAFT_POINTER)) {
    const k = key as keyof Draft;
    const v = d[k];
    if (typeof v !== "string" || v === "") continue;
    let value: unknown = v;
    if (NUMERIC.includes(k)) {
      const num = Number(v);
      if (Number.isNaN(num)) continue;
      // The form shows percentages; the schema stores fractions.
      value = k === "max_tolerable_loss" || k === "withdrawal_rate" ? num / 100 : num;
    }
    setAt(out, pointer, value);
  }

  /* The spending pair, written last and together, ALWAYS from one figure.
   *
   * `spending_mode` says which of the two the advisor is answering with; the
   * other is worked out from it. So exactly one number on the wire is the
   * advisor's, and the pair can never describe two different clients.
   *
   * The schema is why this is a derivation rather than an omission.
   * `retirement.required` lists both `withdrawal_rate` and `income_need`, and
   * the rate is `type: number` with no null allowed -- a document missing
   * either is refused at intake, the same way CP09's 147% rate was. "Send
   * only one" is therefore not available at the wire level; sending one
   * stated figure and one derived from it is.
   *
   * Which one is load-bearing, because only one of them is simulated: the
   * retirement engine spends `withdrawal_rate x balance` and never spends to
   * `income_need` (normalise/persona.py:150-153). Records state both and
   * routinely contradict themselves -- by more than 5 points for 24 of 36
   * pack clients, CP33 at 3% against a need implying 51.95%.
   *
   * This used to pass an untouched pair straight through, both figures as
   * stated. That kept the rate the pipeline prices, but it also meant the
   * form showed amount mode -- need is authoritative -- while the engine was
   * handed the stated rate, and the advisor was told about it in a warning
   * instead of being able to decide. `parsePersonaRecord` now opens such a
   * record in RATE mode, so the figure the form says it is using is the
   * figure that is used, and the default still sends the stated rate: CP33
   * stays at 3%, which is the result A21/A25 settled on. Switching to the
   * spending need is a deliberate act, and then the need is what wins. */
  const s = spendingPlan(d);
  if (s.need !== null && s.rate !== null) {
    setAt(out, "retirement.income_need.annual_amount", s.need);
    setAt(out, "retirement.withdrawal_rate", s.rate);
  }
  return out;
}

function numAt(raw: Record<string, unknown>, pointer: string): number | null {
  let node: unknown = raw;
  for (const key of pointer.split(".")) {
    if (typeof node !== "object" || node === null) return null;
    node = (node as Record<string, unknown>)[key];
  }
  return typeof node === "number" && node > 0 ? node : null;
}

/**
 * The rate the ENGINE will actually receive, as a fraction.
 *
 * Now simply the derivation, because the derivation is the only thing sent:
 * `spending_mode` picks which figure the advisor owns and the other follows
 * from it, so what the form shows and what goes on the wire are the same
 * number. It used to differ -- an untouched uploaded record sent its stated
 * rate while the form sat in amount mode -- and every caller that warns
 * about or refuses a rate had to know that.
 *
 * Kept as its own function anyway: callers asking "what will the engine
 * spend?" should not have to know that the answer happens to equal
 * `spendingPlan(d).rate` today.
 */
export function rateToSend(d: Draft): number | null {
  return spendingPlan(d).rate;
}

/* ── draft → schema object ────────────────────────────────────────────── */

/**
 * Build the persona record the engine expects.
 *
 * Anything the form did not collect is written as `null` and its JSON pointer
 * is listed in `unknown_fields` -- never defaulted to zero. That list is what
 * lets the result say "not computable" instead of quietly inventing a number.
 */
export function toPersonaJson(d: Draft) {
  const unknown_fields: string[] = [];
  const orNull = (v: string, pointer: string) => {
    if (v === "") {
      unknown_fields.push(pointer);
      return null;
    }
    return v;
  };

  const cash = orNull(d.cash_for_taxes, "/liquidity/cash_available_for_taxes");

  /* Both halves of the spending plan, one of them derived.
   *
   * `retirement.withdrawal_rate` was not emitted here at all, so on the
   * hand-entry path a rate the advisor typed never reached the engine -- it
   * only survived when a persona.json had been uploaded and `personaToSend`
   * ran instead. With a rate-mode client that silently threw away the one
   * figure they gave. A figure that cannot be worked out goes as null with
   * its pointer listed, the same rule as every other field here. */
  const s = spendingPlan(d);
  if (s.need === null) unknown_fields.push("/retirement/income_need/annual_amount");
  if (s.rate === null) unknown_fields.push("/retirement/withdrawal_rate");

  return {
    schema_version: "0.12.0",
    persona_id: `P_${Date.now().toString(36).toUpperCase()}`,
    label: "advisor entry",
    origin: "curated",
    valuation_date: new Date().toISOString().slice(0, 10),
    tax_year: new Date().getFullYear(),

    household: {
      filing_status: d.filing_status,
      state: d.state,
      retirement_state: null,
      primary: {
        date_of_birth: d.date_of_birth,
        retirement_age: Number(d.retirement_age),
        employment_status: d.employment_status,
        earned_income: { annual_gross: Number(d.annual_gross) },
      },
    },

    retirement: {
      withdrawal_start_age: Number(d.withdrawal_start_age),
      withdrawal_rate: s.rate,
      income_need: {
        annual_amount: s.need,
        basis: d.income_need_basis,
      },
    },

    wealth: { investable_wealth: Number(d.investable_wealth) },

    risk: {
      change_vs_current: d.risk_change,
      max_tolerable_loss: Number(d.max_tolerable_loss) / 100,
    },

    liquidity: { cash_available_for_taxes: cash },

    flags: Object.fromEntries(
      [
        "employer_stock", "concentrated_position", "equity_compensation",
        "expected_inheritance", "business_sale_expected", "planned_state_move",
        "dependent_care", "widowed_or_divorced", "phased_retirement",
        "health_driven_early_retirement", "short_life_expectancy",
        "foreign_income_or_assets",
      ].map((f) => [f, d.flags.includes(f)]),
    ),

    unknown_fields,
  };
}


/* ── derived from the draft ───────────────────────────────────────────── */

/** Whole years, or null if the date of birth is not set. */
export function ageFrom(dob: string, on = new Date()): number | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(dob)) return null;
  const b = new Date(dob);
  let a = on.getFullYear() - b.getFullYear();
  const before =
    on.getMonth() < b.getMonth() ||
    (on.getMonth() === b.getMonth() && on.getDate() < b.getDate());
  return before ? a - 1 : a;
}

const usd = (raw: string) =>
  raw === "" ? "—" : `$${Number(raw).toLocaleString("en-US")}`;

/** Dollars a year from a computed figure, rounded to whole dollars. */
export const usdNum = (n: number | null) =>
  n === null ? "—" : `$${Math.round(n).toLocaleString("en-US")}`;

/** A withdrawal rate as the form writes it. */
export const ratePct = (r: number | null, dp = 2) =>
  r === null ? "—" : `${(r * 100).toFixed(capDp(dp))}%`;

/**
 * The facts shown in the context strip on every later step.
 * One definition, so steps 2–4 can never drift from step 1.
 */
/**
 * How long the plan is tested for, from what the form actually knows.
 *
 * The horizon has a start the browser owns and an end it does not. It begins
 * when withdrawals begin -- a field on the client form -- and ends at the
 * last age the engine tests, which comes from the life table (`last_age=auto`
 * on every lane) and is not decided until a run exists. On the analysis page
 * that end turns out to be a real number, age 102 for the worked example.
 *
 * So this states the half it can compute and names the engine for the other
 * half, exactly as `personaDerived` does for the marginal bracket. It used to
 * be the literal string "—", which rendered as `horizon —` for every client
 * on every step: a label promising a fact the strip never carried.
 *
 * Inventing an end age instead would be the worse failure. A horizon is the
 * denominator of nearly every number downstream -- whether the money lasts,
 * what a switch is worth by the end -- and a guessed one would read exactly
 * like a measured one.
 */
function horizonOf(d: Draft): string {
  const start = d.withdrawal_start_age.trim() || d.retirement_age.trim();
  // The one input that moves the far end, and the only one the form has:
  // the flag's own note says it "overrides the default life table and
  // shortens the horizon the plan is tested against".
  const end = d.flags.includes("short_life_expectancy")
    ? "shortened expectancy"
    : "life expectancy";
  return start === "" ? `to ${end}` : `${start} → ${end}`;
}

export function personaFacts(d: Draft): [string, string][] {
  const a = ageFrom(d.date_of_birth);
  // The need, whether the client stated it or it was worked out from their
  // withdrawal rate. Reading `d.income_need` directly showed a blank on every
  // rate-mode client, on all three later steps.
  const s = spendingPlan(d);
  return [
    ["filing", lab("filing_status", d.filing_status)],
    ["state", lab("state", d.state)],
    ["age", a === null ? "—" : String(a)],
    ["horizon", horizonOf(d)],
    ["risk", lab("risk_direction", d.risk_change)],
    ["income", usd(d.annual_gross)],
    ["need", usdNum(s.need)],
  ];
}

/**
 * Consequences of those facts.
 *
 * Only the ones that are pure arithmetic are computed here. The bracket and
 * capital-gains rate come from the engine's `derive` call -- shown as pending
 * rather than guessed, because a wrong bracket would quietly change every
 * figure downstream.
 */
export function personaDerived(d: Draft): [string, string][] {
  const a = ageFrom(d.date_of_birth);
  const year = new Date().getFullYear();
  const out: [string, string][] = [];

  if (a !== null) {
    out.push(
      a < 59.5
        ? [`§72(t) applies until ${year + Math.ceil(59.5 - a)}`, `age ${a}`]
        : ["§72(t) no longer applies", `age ${a}`],
    );
    // WEB-15. SECURE 2.0 moves the age to 75 for anyone born in 1960 or
    // later; the transition engine applies that rule, and showing 73 for
    // everyone put the start year out by two for most working clients.
    const born = Number(d.date_of_birth.slice(0, 4));
    const rmdAge = born >= 1960 ? 75 : 73;
    out.push([`RMDs begin ${year + Math.max(0, rmdAge - a)}`, `age ${rmdAge}`]);
  }
  if (d.retirement_age && a !== null) {
    out.push([`retires in ${Math.max(0, Number(d.retirement_age) - a)} yrs`, `age ${d.retirement_age}`]);
  }
  out.push(["marginal bracket", "from engine"]);
  out.push([
    "cash for taxes",
    d.cash_for_taxes === "" ? "not set, funded by selling" : usd(d.cash_for_taxes),
  ]);
  return out;
}

/** One-line summary for the sidebar step subtitle. */
export function personaSummary(d: Draft): string {
  const a = ageFrom(d.date_of_birth);
  return [
    a === null ? null : String(a),
    lab("filing_status", d.filing_status),
    d.state,
  ]
    .filter(Boolean)
    .join(" · ");
}


/* ---------------------------------------------------------------------------
   Importing a persona record.

   Reads a persona.schema.json 0.12.0 document into the flat Draft the form
   holds. Numbers become strings (the form's medium); `max_tolerable_loss`
   is a fraction in the record and a percentage in the form, so it is scaled
   here rather than in a component where it would be easy to miss.
--------------------------------------------------------------------------- */

const PERSONA_ROOT_REQUIRED = [
  "schema_version", "persona_id", "label", "origin", "generation", "seed",
  "valuation_date", "tax_year", "household", "retirement", "wealth", "risk",
  "profile", "liquidity", "tax_inputs", "flags", "estate_and_giving",
  "life_events", "transition_preferences", "derived",
];

/* An uploaded record may state a figure to full float precision. The form
   field shows at most MAX_DP decimals; past that it shows the rounded
   approximation, which is also what the edited draft then carries. */
const numStr = (v: unknown): string => {
  if (v === null || v === undefined || v === "") return "";
  const n = Number(v);
  if (Number.isNaN(n)) return "";
  return numInput(n);
};

export function parsePersonaJson(
  text: string,
): { ok: true; draft: Draft; raw: Record<string, unknown>; id: string; warnings: string[] }
  | { ok: false; errors: string[] } {
  let raw: Record<string, unknown>;
  try {
    raw = JSON.parse(text) as Record<string, unknown>;
  } catch {
    return { ok: false, errors: ["not valid JSON"] };
  }

  const errors: string[] = [];
  const get = (path: string): unknown =>
    path.split(".").reduce<unknown>((o, k) => (o as Record<string, unknown>)?.[k], raw);

  const need = (path: string) => {
    const v = get(path);
    if (v === undefined) errors.push(`${path}: missing`);
    return v;
  };

  const dob = need("household.primary.date_of_birth");
  const filing = need("household.filing_status");
  const state = need("household.state");
  need("retirement.income_need.annual_amount");
  need("risk.change_vs_current");

  if (errors.length) return { ok: false, errors: errors.slice(0, 8) };

  const flagsObj = (get("flags") ?? {}) as Record<string, boolean>;

  // An uploaded record states BOTH figures -- the schema requires both -- but
  // the form holds one and derives the other, so one of them has to be picked
  // as the advisor's answer.
  //
  // THE STATED RATE WINS when the record has one. It is the only figure that
  // is simulated: the retirement engine spends `withdrawal_rate x balance`
  // and never spends to `income_need`. Opening in amount mode instead meant
  // the form claimed to be working from the need while the engine was given
  // the rate -- true, and sent as stated, but the advisor could only learn it
  // from a warning. Rate mode makes the screen and the wire the same number,
  // and keeps what the pipeline prices: CP33 stays at 3%.
  //
  // A record with a need and no rate comes in as an amount-mode client, where
  // the derived rate is the only one there is.
  //
  // The advisor can switch modes on the client page. That is the point: the
  // choice is theirs and it is visible, rather than implied by which fields
  // the record happened to fill.
  const upRate = get("retirement.withdrawal_rate");
  const upNeed = get("retirement.income_need.annual_amount");
  const upRateNum = typeof upRate === "number" && upRate > 0 ? upRate : null;
  const upNeedNum = typeof upNeed === "number" && upNeed > 0 ? upNeed : null;
  const mode: SpendingMode =
    upRateNum !== null ? "rate" : upNeedNum !== null ? "amount" : "amount";

  const ss = get("household.primary.social_security") as
    { annual_benefit_at_claim_age?: number; claim_age?: number } | undefined;

  const draft: Draft = {
    social_security: ss?.annual_benefit_at_claim_age ? String(ss.annual_benefit_at_claim_age) : "",
    ss_claim_age: ss?.claim_age ? String(ss.claim_age) : "",
    spending_mode: mode,
    // Only the field this mode owns is carried; the other is derived, and
    // holding a stale copy of it would put the two out of step the moment
    // anything it depends on is edited.
    withdrawal_rate:
      mode === "rate" && upRateNum !== null ? numInput(upRateNum * 100) : "",
    date_of_birth: String(dob),
    spouse_date_of_birth: String(get("household.spouse.date_of_birth") ?? ""),
    filing_status: String(filing),
    state: String(state),
    employment_status: String(get("household.primary.employment_status") ?? "employee"),
    retirement_age: numStr(get("household.primary.retirement_age")),
    withdrawal_start_age: numStr(get("retirement.withdrawal_start_age")),
    risk_change: String(get("risk.change_vs_current")),
    /* Fraction in the record, percentage in the form. A record that states no
       limit leaves the field empty -- `?? 0` used to turn "not stated" into
       "0", which the form then showed as a client who will not sit through
       any loss at all, and which every risk check downstream read as real. */
    max_tolerable_loss: (() => {
      const v = get("risk.max_tolerable_loss");
      return v === null || v === undefined || v === "" || !Number.isFinite(Number(v))
        ? ""
        : numStr(Number(v) * 100);
    })(),
    annual_gross: numStr(get("household.primary.earned_income.annual_gross")),
    income_need: mode === "amount" ? numStr(get("retirement.income_need.annual_amount")) : "",
    income_need_basis: String(get("retirement.income_need.basis") ?? "after_tax"),
    investable_wealth: numStr(get("wealth.investable_wealth")),
    cash_for_taxes: numStr(get("liquidity.cash_available_for_taxes")),
    flags: Object.entries(flagsObj).filter(([, v]) => v).map(([k]) => k),
  };

  const absent = PERSONA_ROOT_REQUIRED.filter((k) => !(k in raw));
  const warnings: string[] = [];

  /* There is deliberately NO note about the record's two spending figures
     disagreeing. The schema requires both and the engine reads exactly one
     (RE-172); which one is the spending question on this form, and that
     question is already on screen with both figures beside it. A panel
     restating what the form shows is noise, and this one fired for 24 of 36
     pack clients -- an alert that common is an alert nobody reads. */

  if (absent.length) {
    warnings.push(
      `${absent.length} root field${absent.length > 1 ? "s" : ""} the engine requires are absent: ${absent.join(", ")}`,
    );
  }
  const ver = raw["schema_version"];
  if (ver && ver !== "0.12.0" && ver !== "0.13.0") {
    warnings.push(`schema_version is ${String(ver)}; the engine's data package accepts 0.12.0`);
  }

  return { ok: true, draft, raw, id: String(raw["persona_id"] ?? "imported"), warnings };
}
