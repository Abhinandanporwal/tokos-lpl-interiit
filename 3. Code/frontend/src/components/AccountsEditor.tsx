"use client";

import { Fragment, useState } from "react";
import { lab } from "@/lib/labels";
import {
  type CiAccount, type CiHolding, type CiLot,
  bucketFor, newAccount, newHolding, newLot, recompute, basisOptions,
  isSetAside, setAsideSummary, SET_ASIDE_RULE,
} from "@/lib/ci-store";
import { ACCOUNT_TYPE, PRODUCT_TYPE, HOW_ACQUIRED, EXPOSURE_CLASS, SCOPE } from "@/lib/ci-schema";
import { EARLIEST_LOT, boundedDate } from "@/lib/dates";
import { Tag } from "./intake";

/* ---------------------------------------------------------------------------
   Accounts → holdings → lots editor.

   Shared by the current investment and the proposed investment, because a PI
   *is* a CI-shaped record: `m0_intake._pi_schema()` is a deep copy of the CI
   schema with two differences (`pi_portfolio_id` instead of `ci_portfolio_id`,
   and `stress_test` added to the generation tier). One editor, one set of
   rules, both sides validated identically.
--------------------------------------------------------------------------- */

const OWNERS = ["primary", "spouse", "joint", "trust"];
const BUCKET: Record<string, string> = {
  taxable: "var(--c1)",
  tax_deferred: "var(--c2)",
  tax_free: "var(--c3)",
  after_tax_deferred_growth: "var(--c4)",
};
const usd = (s: string | null) => (s === null || s === "" ? null : Number(s).toLocaleString("en-US"));
const usdFull = (n: number) => `$${Math.round(n).toLocaleString("en-US")}`;

function term(date: string | null): "long" | "short" | null {
  if (!date) return null;
  return (Date.now() - new Date(date).getTime()) / 86_400_000 > 365 ? "long" : "short";
}

export function AccountsEditor({
  accounts,
  onChange,
  valuationDate,
  detail,
  emptyNote,
  emptyActions,
}: {
  accounts: CiAccount[];
  onChange: (next: CiAccount[]) => void;
  valuationDate: string;
  /** Optional per-ticker catalogue panel, shown when a holding is expanded. */
  detail?: (ticker: string) => React.ReactNode;
  /* With no accounts the editor used to be a bare "+ add an account" under a
     paragraph, while step 2 answered the same state with a card that says
     what an account needs and offers a way to start from something. Both
     steps now give the same answer; the caller supplies the sentence and any
     extra ways in, because only it knows what this record can be seeded from. */
  emptyNote?: React.ReactNode;
  emptyActions?: React.ReactNode;
}) {
  const [open, setOpen] = useState<Set<string>>(new Set());
  const [adding, setAdding] = useState(false);
  /** The holding added last, so its name field can take the caret. */
  const [fresh, setFresh] = useState<string | null>(null);

  const apply = (next: CiAccount[]) => onChange(recompute(next));

  /* A new holding is empty, and its money lives one level down in its lot.
     Added collapsed it reads as a $0 row with nowhere to type, so open it
     and put the caret in the name. Same for a new account's first holding. */
  const addHolding = (ai: number) => {
    const h = newHolding(accounts[ai].tax_bucket);
    setOpen((s) => new Set(s).add(h.holding_id));
    setFresh(h.holding_id);
    apply(accounts.map((a, i) => (i === ai ? { ...a, holdings: [...a.holdings, h] } : a)));
  };

  const addAccount = (type: string) => {
    const a = newAccount(type);
    setOpen((s) => new Set(s).add(a.holdings[0].holding_id));
    setFresh(a.holdings[0].holding_id);
    apply([...accounts, a]);
    setAdding(false);
  };

  const editAccount = (ai: number, patch: Partial<CiAccount>) =>
    apply(accounts.map((a, i) => {
      if (i !== ai) return a;
      const merged = { ...a, ...patch };
      if (patch.account_type) merged.tax_bucket = bucketFor(patch.account_type);
      return merged;
    }));

  const editHolding = (ai: number, hi: number, patch: Partial<CiHolding>) =>
    apply(accounts.map((a, i) =>
      i === ai ? { ...a, holdings: a.holdings.map((h, j) => (j === hi ? { ...h, ...patch } : h)) } : a));

  const editLot = (ai: number, hi: number, li: number, patch: Partial<CiLot>) =>
    apply(accounts.map((a, i) =>
      i === ai
        ? { ...a, holdings: a.holdings.map((h, j) =>
            j === hi ? { ...h, lots: h.lots.map((l, k) => (k === li ? { ...l, ...patch } : l)) } : h) }
        : a));

  // What the engine's input policy takes out of this record before it is
  // scored. Empty unless a spot crypto or physical-gold line has been typed.
  const aside = setAsideSummary(accounts);

  return (
    <>
      {aside.any && (
        /* Above the accounts, not below them: this changes what the whole
           record means, and a note under a long table is a note nobody reads
           until the numbers have already surprised them. */
        <div className="mb-5 px-[18px] py-[14px] text-[12.5px] leading-[1.65]"
             style={{ background: "var(--wp-surface-2)", borderRadius: 16,
                      borderLeft: "3px solid var(--warn)" }}>
          <b className="text-[11px] uppercase tracking-[0.1em] text-[var(--warn)]">
            {usdFull(aside.setAside)} will not be modelled
          </b>
          <div className="mt-[6px] max-w-[72ch]">{SET_ASIDE_RULE}</div>
          <div className="mt-[8px] max-w-[72ch]">
            {aside.items.map((i) => i.name + (i.ticker ? ` (${i.ticker})` : "")).join(", ")}
            {" — "}the rest of this portfolio is scaled back to the client&rsquo;s own
            account values, so it is compared as a fully invested portfolio of the
            same size. {aside.emptied.length > 0 && (
              <>{aside.emptied.join(", ")} hold{aside.emptied.length > 1 ? "" : "s"} nothing
              else and {aside.emptied.length > 1 ? "leave" : "leaves"} the record.</>
            )}
          </div>
        </div>
      )}
      {accounts.map((a, ai) => (
        /* One card per account, as step 2 draws it: the wrapper decides how a
           sale of anything inside it is taxed, so it gets a boundary. The two
           steps edit the same record shape and now look like it. */
        <section className="wp-card" key={`${a.account_id || "acct"}-${ai}`}>
          <div className="wp-acct">
            <span className="h-[10px] w-[10px] flex-none rounded-[3px]"
                  style={{ background: BUCKET[a.tax_bucket] ?? "var(--c5)" }} />
            <MiniSel value={a.account_type} options={[...ACCOUNT_TYPE]} group="account_type" bold
                     onChange={(v) => editAccount(ai, { account_type: v })} />
            <MiniText value={a.account_id} placeholder="account id"
                      onChange={(v) => editAccount(ai, { account_id: v })} />
            {/* WEB-09. scope was stored but had no control, so held-away and
                restricted accounts could not be marked -- and the engine
                treats them very differently from in-scope money. */}
            <MiniSel value={a.scope} options={[...SCOPE]} group="scope"
                     onChange={(v) => editAccount(ai, { scope: v })} />
            <MiniSel value={a.owner} options={OWNERS} group="owner"
                     onChange={(v) => editAccount(ai, { owner: v })} />
            <Tag>{lab("tax_bucket", a.tax_bucket)} · derived</Tag>
            <span className="num ml-auto text-[20px] font-[850] tracking-[-0.025em]">
              <span className="text-[var(--wp-muted)]">$</span>{usd(a.value)}
            </span>
            <button onClick={() => apply(accounts.filter((_, i) => i !== ai))} title="remove account"
                    aria-label="remove account" className="icon-x">&times;</button>
          </div>

          {/* The two annuity-only fields used to sit inside the header row.
              `.wp-acct` wraps, and the account value carries `ml-auto`, so on
              an annuity the extra controls pushed the figure onto a second
              line on its own, hard right -- the one card on the page whose
              total did not sit beside its name. They are contract terms, not
              identity, so they get their own line and the header keeps the
              same shape it has on step 2. */}
          {["annuity_qualified", "annuity_nonqualified"].includes(a.account_type) && (
            <div className="wp-acct wp-acct-sub">
              <span className="text-[11px] text-[var(--wp-muted)]">Contract terms</span>
              <MiniText value={a.crediting_rate ?? ""} placeholder="crediting rate e.g. 0.035"
                        onChange={(v) => editAccount(ai, { crediting_rate: v || null })} />
              <MiniText value={a.investment_in_contract ?? ""} placeholder="cost basis in contract"
                        onChange={(v) => editAccount(ai, { investment_in_contract: v || null })} />
            </div>
          )}

          {a.facts.length > 0 && (
            <div className="wp-facts">
              {a.facts.map(([k, v]) => (
                <span key={k}>
                  {k} <b className="font-bold text-[var(--wp-text)]">{v}</b>
                </span>
              ))}
            </div>
          )}

          {/* This editor carries more controls than step 2 does (scope,
              exposure class) and sits in the narrower left column of the
              proposal grid, so its min-content width can exceed the card.
              Scrolling the table keeps the row pills intact instead of
              letting them bleed past the rounded edge. */}
          <div className="wp-tscroll">
          <table className="wp-htable w-full">
            <thead>
              <tr className="text-[10px] uppercase tracking-[0.1em] text-[var(--wp-muted)]">
                {["Holding", "Product", "Market value", "Basis", "Basis status", "Lots"].map((h, i) => (
                  <th key={h} className={`px-[6px] pb-[2px] font-semibold ${i < 2 ? "text-left" : "text-right"}`}>
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {a.holdings.map((h, hi) => {
                const key = h.holding_id;
                const isOpen = open.has(key);
                const st = h.lots[0].basis_status;
                const basisSum = h.lots.reduce((s, l) => s + Number(l.basis_total ?? 0), 0);
                return (
                  <Fragment key={key}>
                    <tr onClick={() => setOpen((s) => {
                          const n = new Set(s);
                          if (n.has(key)) n.delete(key); else n.add(key);
                          return n;
                        })}
                        className="wp-hline cursor-pointer">
                      <td className="py-[6px] text-[14px]">
                        <span className="num mr-2 inline-block w-[12px] text-[11px] font-bold text-[var(--accent)]">
                          {isOpen ? "–" : "+"}
                        </span>
                        {/* Two borderless inputs side by side: with nothing
                            between them, a holding name that fills its 230px
                            runs straight into the ticker and the pair reads as
                            one field. The gap is the only thing separating
                            them, so it has to be bigger than the space between
                            two words. */}
                        <span className="inline-flex items-center gap-5 align-middle"
                              onClick={(e) => e.stopPropagation()}>
                          <MiniText value={h.holding_name} placeholder="holding name" wide
                                    autoFocus={h.holding_id === fresh}
                                    onChange={(v) => editHolding(ai, hi, { holding_name: v })} />
                          <MiniText value={h.ticker ?? ""} placeholder="ticker"
                                    onChange={(v) => editHolding(ai, hi, { ticker: v || null })} />
                        </span>
                      </td>
                      <td className="py-[6px] text-[12.5px] text-[var(--wp-muted)]"
                          onClick={(e) => e.stopPropagation()}>
                        <MiniSel value={h.product_type} options={[...PRODUCT_TYPE]} group="product_type"
                                 onChange={(v) => editHolding(ai, hi, { product_type: v })} />
                        {/* Only funds need it; every other product type maps
                            to one exposure on its own. */}
                        {["etf", "mutual_fund"].includes(h.product_type) && (
                          <MiniSel value={h.exposure_class ?? ""} options={["", ...EXPOSURE_CLASS]}
                                   group="exposure_class"
                                   onChange={(v) => editHolding(ai, hi, { exposure_class: v || null })} />
                        )}
                        {/* The input policy strips this from a proposal too,
                            and then scales the rest of the account back up to
                            the client's figure -- so a proposal that parks 20%
                            in bitcoin is compared as if that 20% had been
                            invested alongside everything else. Worth knowing
                            while it is being typed. */}
                        {isSetAside(h) && (
                          <span className="ml-2 align-middle"><Tag tone="warn">not modelled</Tag></span>
                        )}
                      </td>
                      <td className="num py-[6px] text-right text-[14px]">
                        <span className={isSetAside(h) ? "line-through opacity-55" : undefined}>
                          <span className="text-[var(--wp-muted)]">$</span>{usd(h.market_value)}
                        </span>
                      </td>
                      <td className="num py-[6px] text-right text-[14px]">
                        {st === "known"
                          ? <><span className="text-[var(--wp-muted)]">$</span>{basisSum.toLocaleString("en-US")}</>
                          : <span className="text-[var(--wp-muted)]">—</span>}
                      </td>
                      <td className="py-[6px] text-right">
                        <Status s={st} />
                      </td>
                      <td className="num py-[6px] text-right text-[13px] text-[var(--wp-muted)]"
                          onClick={(e) => e.stopPropagation()}>
                        {h.lots.length}
                        <button onClick={() => apply(accounts.map((x, i) =>
                                  i === ai ? { ...x, holdings: x.holdings.filter((_, j) => j !== hi) } : x))}
                                title="remove holding" aria-label="remove holding"
                                className="icon-x ml-3 align-middle">&times;</button>
                      </td>
                    </tr>

                    {isOpen && h.ticker && detail?.(h.ticker)}

                    {isOpen && h.lots.map((l, li) => {
                      const tm = term(l.acquisition_date);
                      return (
                        <tr key={l.lot_id} className="wp-hlot text-[12.5px]">
                          <td className="py-[5px] pl-[25px]">
                            <input
                              {...boundedDate(
                                l.acquisition_date,
                                (v) => editLot(ai, hi, li, { acquisition_date: v || null }),
                                EARLIEST_LOT, valuationDate,
                              )}
                              className="num border-0 bg-transparent p-0 text-[12px] outline-none" />
                            {tm && (
                              <span className="ml-3 align-middle">
                                <Tag tone={tm === "short" ? "warn" : "plain"}>{tm}</Tag>
                              </span>
                            )}
                          </td>
                          <td className="py-[5px] text-[11.5px]">
                            <MiniSel value={l.how_acquired ?? "purchase"} options={[...HOW_ACQUIRED]} group="how_acquired"
                                     onChange={(v) => editLot(ai, hi, li, { how_acquired: v })} />
                          </td>
                          <td className="py-[5px] text-right">
                            <MiniNum value={l.market_value} onChange={(v) => editLot(ai, hi, li, { market_value: v })} />
                          </td>
                          <td className="py-[5px] text-right">
                            {l.basis_status === "known"
                              ? <MiniNum value={l.basis_total ?? ""} onChange={(v) => editLot(ai, hi, li, { basis_total: v || null })} />
                              : <span className="text-[var(--wp-muted)]">—</span>}
                          </td>
                          <td className="py-[5px] text-right">
                            <MiniSel value={l.basis_status} options={basisOptions(a.tax_bucket)} group="basis_status" right
                                     onChange={(v) => editLot(ai, hi, li, {
                                       basis_status: v as CiLot["basis_status"],
                                       basis_total: v === "known" ? (l.basis_total ?? "") : null,
                                     })} />
                          </td>
                          <td className="num py-[5px] text-right">
                            {h.lots.length > 1 && (
                              <button onClick={() => apply(accounts.map((x, i) =>
                                        i === ai
                                          ? { ...x, holdings: x.holdings.map((y, j) =>
                                              j === hi ? { ...y, lots: y.lots.filter((_, k) => k !== li) } : y) }
                                          : x))}
                                      title="remove lot" aria-label="remove lot"
                                      className="icon-x">&times;</button>
                            )}
                          </td>
                        </tr>
                      );
                    })}

                    {isOpen && (
                      <tr>
                        <td colSpan={6} className="py-[6px] pl-[25px]">
                          {a.tax_bucket === "taxable" ? (
                            <button onClick={() => apply(accounts.map((x, i) =>
                                      i === ai
                                        ? { ...x, holdings: x.holdings.map((y, j) =>
                                            j === hi ? { ...y, lots: [...y.lots, newLot(a.tax_bucket)] } : y) }
                                        : x))}
                                    className="wp-pill wp-pill-sm wp-pill-quiet">
                              + add lot
                            </button>
                          ) : (
                            <span className="text-[11px] text-[var(--wp-muted)]">
                              one lot only, no capital gain exists outside a taxable account
                            </span>
                          )}
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
              <tr>
                <td colSpan={6} className="py-[10px]">
                  <button onClick={() => addHolding(ai)} className="wp-add num">
                    + add holding
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
          </div>
        </section>
      ))}

      {accounts.length === 0 && emptyNote ? (
        /* Step 2's empty state, to the pixel: same surface, same radius, same
           measure, the add button first and the other ways in beside it. */
        <div className="mt-8 px-[22px] py-[26px]"
             style={{ background: "var(--wp-surface-2)", borderRadius: 24 }}>
          <div className="max-w-[52ch] text-[15px] leading-[1.6]">{emptyNote}</div>
          {/* `.wp-add` is width:100%, so dropped straight into a flex row it
              takes the whole line and pushes the other ways in onto a second
              one, left-aligned under a centred button. Giving it a flex item
              to fill keeps the dashed button its full shape and still leaves
              the quiet actions beside it. */}
          <div className="mt-6 flex flex-wrap items-center gap-5">
            <div className="min-w-[220px] flex-1">
              <AddAccount adding={adding} setAdding={setAdding} onAdd={addAccount} />
            </div>
            {emptyActions}
          </div>
        </div>
      ) : (
        <div className="mt-6">
          <AddAccount adding={adding} setAdding={setAdding} onAdd={addAccount} />
        </div>
      )}
    </>
  );
}

/* ── inline editors ─────────────────────────────────────────────── */

function MiniSel({ value, options, group, onChange, bold, right }: {
  value: string; options: string[]; group?: string;
  onChange: (v: string) => void; bold?: boolean; right?: boolean;
}) {
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)}
      className={`cursor-pointer border-0 bg-transparent p-0 outline-none ${
        bold ? "text-[14.5px] font-bold tracking-[-0.012em]" : "text-[12px]"
      } ${right ? "text-right" : ""}`}>
      {options.map((o) => (
        <option key={o} value={o}>{group ? lab(group, o) : o}</option>
      ))}
    </select>
  );
}

function MiniText({ value, onChange, placeholder, wide, autoFocus }: {
  value: string; onChange: (v: string) => void; placeholder?: string; wide?: boolean;
  autoFocus?: boolean;
}) {
  return (
    <input value={value} placeholder={placeholder} autoFocus={autoFocus}
      onChange={(e) => onChange(e.target.value)}
      className={`${wide ? "w-[230px] text-[14px] font-medium" : "num w-[86px] text-[11.5px] text-[var(--muted)]"} border-0 bg-transparent p-0 outline-none placeholder:text-[var(--faint)]`} />
  );
}

function MiniNum({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <span className="num">
      <span className="text-[var(--faint)]">$</span>
      <input inputMode="numeric"
        value={value === "" ? "" : Number(value).toLocaleString("en-US")}
        placeholder="0"
        onChange={(e) => onChange(e.target.value.replace(/[^0-9]/g, ""))}
        className="num w-[92px] border-0 bg-transparent p-0 text-right text-[12.5px] outline-none placeholder:text-[var(--faint)]" />
    </span>
  );
}

/* Rule 5 of the README: a state is always a word, and the colour only repeats
   it. The reference's unit for that pairing is the tag. */
function Status({ s }: { s: CiLot["basis_status"] }) {
  return (
    <Tag tone={s === "known" ? "ok" : s === "unknown" ? "warn" : "plain"}>
      {lab("basis_status", s)}
    </Tag>
  );
}

function AddAccount({ adding, setAdding, onAdd }: {
  adding: boolean; setAdding: (v: boolean) => void; onAdd: (t: string) => void;
}) {
  const [type, setType] = useState("taxable_brokerage");
  if (!adding) {
    return (
      <button onClick={() => setAdding(true)} className="wp-add">
        + add an account
      </button>
    );
  }
  return (
    <span className="wp-acct !mt-0">
      <select value={type} onChange={(e) => setType(e.target.value)} className="text-[13px]">
        {ACCOUNT_TYPE.map((t) => <option key={t} value={t}>{lab("account_type", t)}</option>)}
      </select>
      <Tag>{lab("tax_bucket", bucketFor(type))} &middot; derived</Tag>
      <button onClick={() => onAdd(type)} className="wp-pill wp-pill-sm ml-auto">add</button>
      <button onClick={() => setAdding(false)} className="wp-pill wp-pill-sm wp-pill-quiet">cancel</button>
    </span>
  );
}
