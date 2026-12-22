"use client";

import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import {
  getArtifact, pollRun, startBacktest, pollBacktest, getBacktest,
  type Backtest, type Candidate, type Comparison, type Decision,
  type CriterionRow, type Manifest, type Plan, type ProjectionSet, type Quantity,
} from "@/lib/api";

/** A percentage, or the engine's silence said out loud. Never 0 for "unknown":
 *  0% is a real return and a reader cannot tell the two apart. */
const pcOrGap = (v: number | null | undefined, dp: number) =>
  v === null || v === undefined ? "—" : `${(v * 100).toFixed(dp)}%`;
import { loadDraft, personaSummary, ageFrom, spendingPlan, ratePct } from "@/lib/store";
import { loadCi, ciTotals, embeddedGain } from "@/lib/ci-store";
import { today } from "@/lib/dates";

/* ---------------------------------------------------------------------------
   WEB-32. The client proposal.

   "Download the report" used to be window.print() on the analysis page: an
   advisor-facing screen carrying `standard_errors` and `conservation_gap_usd`,
   running to eight A4 pages against the problem statement's limit of five,
   with no retirement or back-test figures on it at all -- and printing
   `plan.json`, which belongs to the OPTIMISER's pick and need not be the
   portfolio the decision engine actually chose.

   This is a separate document for a different reader. It takes the winner
   from comparison.json, the retirement figures from projection.json, and says
   plainly where a number could not be computed rather than leaving a gap the
   reader fills in with optimism.

   It is print-first: five @page-sized blocks, and what is on screen is what
   comes out of the browser's own PDF. No second renderer to keep in step.
--------------------------------------------------------------------------- */

const q = (x: Quantity | null | undefined) =>
  x && x.value !== null && x.value !== undefined ? Number(x.value) : null;

/** Money, with its sign kept.
 *
 *  This used to be Math.abs(), which on the first page a client reads turned
 *  Benchmark 1/N's advantage of MINUS $71,848 into "$71,848 better off after
 *  10 years", printed in green. A loss cannot be allowed to render as a gain,
 *  so the sign survives here and the caller decides the wording. */
const usd = (v: number | null) => {
  if (v === null) return null;
  const n = Math.round(v);
  const abs = `$${Math.abs(n).toLocaleString("en-US")}`;
  // -0.4 rounds to -0: a rounding artefact, not a debt.
  return n < 0 ? `−${abs}` : abs;
};

/** The same number without its sign, for places where a word already carries
 *  the direction ("worse off by X"). */
const usdSize = (v: number | null) =>
  v === null ? null : `$${Math.abs(Math.round(v)).toLocaleString("en-US")}`;

const pct = (v: number | null, dp = 1) =>
  v === null ? null : `${(v * 100).toFixed(dp)}%`;

/** The decision criteria in the client's language.
 *
 *  The first five are the comparison engine's own wording, taken from the
 *  narrative it writes ("Plan funded to the last age", "Share of spending
 *  left unfunded"); the last three come from the back-test and are described
 *  plainly. An unmapped criterion falls back to its raw key rather than
 *  being hidden, so a criterion added in a later engine version still
 *  appears -- ugly, but present and countable. */
const CRIT_LABEL: Record<string, string> = {
  funded: "Plan funded to the last age",
  curve: "Chance the money lasts, at every age",
  unfunded: "Share of spending left unfunded",
  wealth: "Median wealth at the last age",
  tax_costs: "Lifetime tax plus costs",
  legacy: "Legacy goal met",
  maxdd: "Worst fall from a peak",
  cvar5: "Average of the worst 5% of months",
  growth: "Growth after fees and tax",
};
const critLabel = (c: string) => CRIT_LABEL[c] ?? c;

/** A criterion figure in its own unit: money in dollars, everything else in
 *  percentage points. The engine's rule (`dominance._fmt`) carried through
 *  the `basis` the adapter stamped on each Quantity, so this never has to
 *  guess which criterion is money. */
function critAmount(v: number | null, r: CriterionRow, unsigned = false) {
  if (v === null) return "—";
  const money = r.difference.basis !== "fraction";
  const size = money
    ? `$${Math.abs(Math.round(v)).toLocaleString("en-US")}`
    : `${Math.abs(v * 100).toFixed(1)} pts`;
  if (unsigned) return size;
  return `${v < 0 ? "−" : "+"}${size}`;
}

/** A figure the engines did not produce. Never a zero, never a guess. */
function NotComputed({ why }: { why: string }) {
  return (
    <span className="nc" title={why}>
      not computed
    </span>
  );
}

export default function ProposalPage() {
  return (
    <Suspense fallback={null}>
      <Proposal />
    </Suspense>
  );
}

function Proposal() {
  const runId = useSearchParams().get("run");
  const [decision, setDecision] = useState<Decision | null>(null);
  const [cmp, setCmp] = useState<Comparison | null>(null);
  const [proj, setProj] = useState<ProjectionSet | null>(null);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [cands, setCands] = useState<Candidate[]>([]);
  const [manifest, setManifest] = useState<Manifest | null>(null);
  const [waiting, setWaiting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // The back-test lane. Its own endpoint, content-addressed, so asking for it
  // here costs nothing once it has been asked for anywhere: a repeat is a
  // cache hit. This report used to say the per-period figures were "computed
  // by the engine but not carried into this report yet" -- they are carried
  // now, which is the whole reason the lane exists.
  const [bt, setBt] = useState<Backtest | null>(null);
  const [btProblem, setBtProblem] = useState<string | null>(null);

  const draft = typeof window === "undefined" ? null : loadDraft();
  const accounts = typeof window === "undefined" ? null : loadCi();

  useEffect(() => {
    if (!runId) return;
    let live = true;
    let stop: (() => void) | undefined;

    const grab = () => {
      getArtifact<Comparison>(runId, "comparison.json")
        .then((c) => { if (live) setCmp(c); }).catch(() => {});
      getArtifact<ProjectionSet>(runId, "projection.json")
        .then((p) => { if (live) setProj(p); }).catch(() => {});
      getArtifact<Plan>(runId, "plan.json")
        .then((p) => { if (live) setPlan(p); }).catch(() => {});
    };

    (async () => {
      try {
        const [d, c, m] = await Promise.all([
          getArtifact<Decision>(runId, "decision.json"),
          getArtifact<Candidate[]>(runId, "candidates.json"),
          getArtifact<Manifest>(runId, "manifest.json"),
        ]);
        if (!live) return;
        setDecision(d); setCands(c); setManifest(m);
        grab();
        // The persona is deliberately empty: when a run id is given the
        // server takes the persona from that run, and it must -- a persona
        // rebuilt from the form draft carries a different persona_id and the
        // engine refuses every portfolio for exactly that mismatch.
        startBacktest({ persona: {}, run_id: runId })
          .then(({ backtest_id }) => pollBacktest(backtest_id, async (ok, err) => {
            if (!live) return;
            if (!ok) { setBtProblem(err ?? "the back-test did not finish"); return; }
            try {
              setBt(await getBacktest(backtest_id));
            } catch {
              setBtProblem("the back-test finished but its result could not be read");
            }
          }))
          .catch((e) => {
            if (live) setBtProblem(e instanceof Error ? e.message : "the back-test did not start");
          });
        // A proposal written from half a pipeline would name the wrong
        // portfolio, so this one waits for the decision rather than
        // publishing the optimiser's pick as the recommendation.
        setWaiting(true);
        stop = pollRun(runId, () => {}, () => {
          if (!live) return;
          setWaiting(false); grab();
        }, 2000, true);
      } catch (e) {
        if (live) setError(e instanceof Error ? e.message : "could not read the run");
      }
    })();
    return () => { live = false; stop?.(); };
  }, [runId]);

  if (!runId) return <Gate>No run selected. Open this from a finished analysis.</Gate>;
  if (error) return <Gate>{error}</Gate>;
  if (!decision) return <Gate>Loading the analysis…</Gate>;

  const dec = cmp?.decision ?? null;
  // Whichever way the client stated their spending, plus the other half.
  const spend = draft ? spendingPlan(draft) : null;
  const ci = accounts ? ciTotals(accounts) : null;
  const gain = accounts ? embeddedGain(accounts, today()) : null;
  // Did the deciding mode produce scores at all? Dominance does not.
  const scoredCmp = (cmp?.scorecard ?? []).some((s) => q(s.score) !== null);
  const age = draft ? ageFrom(draft.date_of_birth) : null;

  // The recommended portfolio: the decision engine's winner when it has one.
  //
  // The two stages spell the current portfolio differently -- the decider
  // calls it "Current (CI)", the optimiser's candidate list "Keep the current
  // portfolio" -- so matching on label alone found nothing on every run that
  // ended in a keep, and all four figures on page 1 printed "not computed"
  // while the answers sat in candidates.json. On a keep the winner is the
  // retain row.
  const winnerLabel = dec?.winner_label ?? null;
  const keepIsWinner =
    !!dec && (dec.verdict === "keep" || dec.winner_id === "CI00"
              || dec.verdict === "no_suitable_candidate");
  const winner =
    (keepIsWinner
      ? cands.find((c) => c.family === "retain")
      : cands.find((c) => c.label === winnerLabel)) ?? null;

  const ciKey = proj ? Object.keys(proj.by_candidate).find((k) => k.startsWith("CI")) : null;
  const projCi = ciKey && proj ? proj.by_candidate[ciKey] : null;
  const projWin = winner && proj ? proj.by_candidate[winner.id] : null;

  // The plan is the optimiser's, and only means something when the decision
  // engine chose the same portfolio (the WEB-22 rule, applied to paper).
  const planIsWinners = !!winner && !!plan && winner.is_chosen && !keepIsWinner;

  const m = (c: Candidate | null, k: string): number | null =>
    c ? q((c.metrics ?? {})[k] as Quantity | undefined) : null;

  /* The recommended portfolio's OWN money, not the optimiser's pick's.
     `decision.json` is written by the optimiser stage, before the decider
     runs, so `cost_to_switch` there belongs to whichever portfolio the
     OPTIMISER chose. On this client that put "$143 one-off cost to move"
     under a recommendation to move to Benchmark 1/N, whose real cost is
     $29,293.23 -- 205 times larger, and sitting unused in candidates.json
     all along. Read the winner's own row; fall back to the optimiser's only
     when the two stages picked the same portfolio. */
  const costOfWinner =
    winner ? q(winner.cost_to_switch)
      : keepIsWinner ? 0
        : decision.recommendation_differs_from_optimiser ? null
          : q(decision.cost_to_switch);
  const advOfWinner = m(winner, "advantage_10y");
  // Negative is not "less better off" -- it is worse off, and must never be
  // painted as a gain.
  const winnerLosesMoney = advOfWinner !== null && advOfWinner < 0;
  const breakEven = m(winner, "break_even_years");
  // The engine distinguishes "could not compute" from "never pays back"; the
  // page used to report both as silence. `break_even.never` is a finding.
  const breakEvenNever =
    (winner?.metrics?.break_even_years as Quantity | undefined)?.caveat === "break_even.never";
  // Dominance does not score, so hurdle and clearance are structurally null.
  // Printing "beat keeping by -- points ... clears it by --" is not a missing
  // number, it is a sentence that does not apply to how this was decided.
  const decidedByScore = q(dec?.hurdle ?? null) !== null || q(dec?.clearance_points ?? null) !== null;

  // The winner's own criterion rows. Empty on a keep (there is nothing to
  // compare the current portfolio against) and on runs from engine versions
  // before V22, which wrote `rows: []` themselves.
  const winnerRows =
    cmp?.scorecard.find((s) => s.label === dec?.winner_label)?.rows ?? [];

  return (
    <div className="doc">
      <Style />

      {/* ══════════ 1 -- the recommendation ══════════ */}
      <section className="page">
        <Head sub="Investment transition proposal"
              who={draft ? personaSummary(draft) : "client"} />
        {waiting && (
          <p className="pending">
            The analysis is still running. Figures from the retirement and
            comparison engines will appear when it finishes.
          </p>
        )}

        <h1>{keepIsWinner ? "Should you move?" : "Should you move, and is it worth it?"}</h1>
        <p className="lede">
          You asked whether the portfolio you hold today will carry you through
          retirement{age !== null ? ` from age ${age}` : ""}, and whether a
          different mix would do it better. We priced the move exactly,
          every tax, charge and fee, and tested both portfolios through
          {proj ? ` ${proj.paths.toLocaleString("en-US")} ` : " "}simulated lifetimes.
        </p>

        <div className="verdict">
          <div className="tag">OUR RECOMMENDATION</div>
          <div className="big">
            {dec ? (keepIsWinner ? "Keep what you hold." : `Move to ${dec.winner_label}.`)
                 : "Not yet decided."}
          </div>
          <p>
            {dec?.reason
              ? dec.reason
              : "The comparison engine has not returned a verdict for this run, so no recommendation is made here."}
          </p>
        </div>

        <div className="heroes">
          {/* On a keep there is no move, so "better off by" and "pays for
              itself after" are not figures we failed to compute -- they are
              questions that do not arise. Printing "not computed" against
              them says we tried and could not, which is not what happened. */}
          <Hero v={keepIsWinner ? "nothing to pay" : usdSize(advOfWinner)}
                k={keepIsWinner ? "no move, no cost, no risk of mistiming"
                   : winnerLosesMoney ? "WORSE off after 10 years" : "better off after 10 years"}
                s={keepIsWinner
                    ? "your portfolio already meets the tests a proposal would have to beat"
                    : winnerLosesMoney
                      ? "the optimiser's ten-year estimate for this portfolio is negative; it is recommended on the other criteria, not on this one"
                      : "after every tax, charge and fee, against keeping what you hold"}
                why="the optimiser did not estimate a ten-year advantage for this portfolio"
                good={keepIsWinner || !winnerLosesMoney} warn={!keepIsWinner && winnerLosesMoney} />
          <Hero v={usd(costOfWinner)} k="one-off cost to move"
                s={keepIsWinner
                    ? "nothing is bought or sold, so there is no bill"
                    : "tax, exit charges, spreads and trade costs"}
                why="the recommended portfolio was not priced in this run" />
          <Hero v={keepIsWinner ? "not applicable"
                   : breakEvenNever ? "never"
                     : breakEven === null ? null : `${breakEven.toFixed(1)} yrs`}
                k="until the move has paid for itself"
                s={keepIsWinner
                    ? "there is no move to pay back"
                    : breakEvenNever
                      ? "on the optimiser's return estimates this move does not pay its cost back"
                      : "before this point you would have been better off leaving things alone"}
                why="the move was not priced, so no pay-back date could be worked out"
                warn={!keepIsWinner && breakEvenNever} />
          <Hero v={pct(q(projWin?.p_success ?? null))} k="chance the money lasts"
                s={projCi ? `against ${pct(q(projCi.p_success)) ?? "—"} if nothing changes` : "from the retirement projection"}
                why="the retirement engine refused this portfolio" good />
        </div>

        <div className="two">
          <div>
            <h3>Why we looked at this</h3>
            <p className="sm">
              {draft ? (
                <>
                  You want to stop working at <b>{draft.retirement_age}</b>, you need about{" "}
                  {/* Read through the spending plan, not off `income_need`.
                      A client who gave a withdrawal rate leaves that field
                      empty, and `Number("") || 0` printed "$0 a year" on the
                      first page a client reads -- a figure we never computed,
                      shown as one we did. */}
                  {spend?.need != null
                    ? <><b>{usd(spend.need)}</b> a year
                        {draft.income_need_basis === "after_tax" ? " after tax" : " before tax"}</>
                    : <>an amount that was <NotComputed why="neither a spending need nor a withdrawal rate reached this device" /></>}
                  {spend?.derived === "amount" && spend.need != null
                    ? <>, worked out from the {ratePct(spend.rate)} of the portfolio you
                        said you would draw each year</>
                    : null}
                  , and a fall of more than <b>{draft.max_tolerable_loss}%</b> in a year is more
                  than you want to sit through.
                </>
              ) : "The client's own answers are not on this device."}
            </p>
          </div>
          <div>
            <h3>How confident we are</h3>
            <p className="sm">
              {dec ? (
                <>
                  <b>{dec.confidence}.</b>{" "}
                  {decidedByScore ? (
                    <>
                      A proposal has to beat keeping by {q(dec.hurdle) ?? "a set margin"}{" "}
                      points to be worth the move
                      {/* The hurdle and the clearance are separate figures and
                          either can be absent. The sentence used to end "and
                          this one clears it by ." when only the clearance was
                          missing, which reads as a dropped number. */}
                      {q(dec.clearance_points) !== null
                        ? <>, and this one clears it by {q(dec.clearance_points)!.toFixed(1)}.</>
                        : <>; by how much was not reported for this run.</>}
                    </>
                  ) : (
                    /* Dominance mode. There is no score, no hurdle and no
                       clearance -- the old sentence printed "beat keeping by
                       -- points ... clears it by --", three em-dashes standing
                       in for numbers that were never going to exist. What
                       decided it is the criterion test, so say that. */
                    <>
                      Decided by comparing the two portfolios criterion by criterion on
                      the same simulated paths: a proposal is recommended only when it is
                      worse on none and better on at least one, counting a difference only
                      when it is larger than its own measured noise.
                    </>
                  )}{" "}
                  {/* `modes_agreeing` is sometimes a count ("3 of 3") and
                      sometimes a whole sentence the engine wrote; prefixing
                      the sentence with "Seeds:" produced "Seeds: n/a
                      (dominance decides; ...)". Only label it when it is a
                      count. */}
                  {!dec.modes_agreeing
                    ? "Run on a single simulation seed."
                    : /^\d+\s+of\s+\d+$/.test(dec.modes_agreeing.trim())
                      ? `Seeds agreeing: ${dec.modes_agreeing}.`
                      : `${dec.modes_agreeing}.`}
                </>
              ) : <NotComputed why="no decision in this run" />}
            </p>
          </div>
        </div>

        <Foot n={1} />
      </section>

      {/* ══════════ 2 -- where you are today ══════════ */}
      <section className="page">
        <Head sub="Investment transition proposal" who={draft ? personaSummary(draft) : "client"} small />
        <h2>Where you are today</h2>
        <p className="lede sm2">
          Before anything is proposed, this is what the portfolio already holds
          and already risks. Any change has to beat this, not beat zero.
        </p>

        <div className="two">
          <div>
            <h3>What you hold{ci ? ` · ${usd(ci.total)}` : ""}</h3>
            {ci ? (
              <table>
                <tbody>
                  <tr><td>Taxable</td><td className="r">{usd(ci.taxable)}</td></tr>
                  <tr><td>Tax-deferred</td><td className="r">{usd(ci.deferred)}</td></tr>
                  <tr><td>Roth</td><td className="r">{usd(ci.roth)}</td></tr>
                  <tr><td>Accounts / holdings</td><td className="r">{ci.accounts} / {ci.holdings}</td></tr>
                </tbody>
              </table>
            ) : <NotComputed why="the portfolio is not on this device" />}
          </div>
          <div>
            <h3>What a sale has to work around</h3>
            {gain ? (
              <table>
                <tbody>
                  <tr><td>Unrealised gain</td><td className="r">{usd(gain.totalGain)}</td></tr>
                  <tr><td>Losses available to offset it</td><td className="r">{usd(gain.totalLoss)}</td></tr>
                  <tr><td>Held in an annuity, not freely sellable</td><td className="r">{usd(gain.lockedValue)}</td></tr>
                  <tr><td>Basis we could not establish</td>
                      <td className="r warn">{gain.unknownBasisValue > 0 ? usd(gain.unknownBasisValue) : "none"}</td></tr>
                </tbody>
              </table>
            ) : <NotComputed why="the portfolio is not on this device" />}
            {gain && gain.unknownBasisValue > 0 && (
              <p className="sm">
                No cost basis for <b>{gain.unknownBasisHoldings.join(", ")}</b>, so the gain above
                is <b>understated by an unknown amount</b>. We have not guessed at it.
              </p>
            )}
          </div>
        </div>

        <h2>What staying costs you</h2>
        <div className="heroes">
          <Hero v={pct(m(cands.find((c) => c.family === "retain") ?? null, "cvar95_loss_1y"))}
                k="loss in a bad year if nothing changes"
                s="average of the worst 5% of one-year outcomes" why="not scored" warn />
          <Hero v={pct(q(projCi?.p_success ?? null))} k="chance the money lasts"
                s="on the current portfolio alone" why="the retirement engine refused this portfolio" warn />
          <Hero v={projCi && q(projCi.depletion_age_median) !== null
                   ? `age ${Math.round(q(projCi.depletion_age_median)!)}` : "never"}
                k="when the money runs short, middle case"
                s="half of the simulated lives do better than this" why="not projected" warn />
        </div>

        <Foot n={2} />
      </section>

      {/* ══════════ 3 -- what changes and what it costs ══════════ */}
      <section className="page">
        <Head sub="Investment transition proposal" who={draft ? personaSummary(draft) : "client"} small />
        <h2>What changes, and what it costs</h2>

        {keepIsWinner ? (
          <p className="lede sm2">
            Nothing changes. The recommendation is to keep the portfolio you
            already hold, so there are no trades and no cost to report.
          </p>
        ) : (
          <>
            <h3>The one-off cost of getting there</h3>
            {planIsWinners && plan && plan.ledger.length > 0 ? (
              <table className="lines">
                <thead>
                  <tr><th>Item</th><th>Why it arises</th><th className="r">Amount</th></tr>
                </thead>
                <tbody>
                  {plan.ledger.slice(0, 14).map((l, i) => (
                    <tr key={i}>
                      <td>{l.category}</td>
                      <td className="mut">{l.basis}</td>
                      <td className="r">{usd(q(l.amount))}</td>
                    </tr>
                  ))}
                  <tr className="tot">
                    <td>Total cost to move</td><td />
                    <td className="r">{usd(costOfWinner)}</td>
                  </tr>
                </tbody>
              </table>
            ) : (
              /* The paragraph was right about the principle and still printed
                 the wrong number: it promised not to present another
                 portfolio's figures as yours, then gave the OPTIMISER's
                 $143 as the total for a move to Benchmark 1/N, which costs
                 $29,293.23. The breakdown genuinely is missing -- only the
                 optimiser's own pick is priced line by line -- but the total
                 is known, from the winner's own row. */
              <p className="sm">
                A priced, line-by-line bill exists only for the portfolio the
                optimiser itself chose. The recommendation here is{" "}
                <b>{dec?.winner_label ?? "not yet decided"}</b>, so the total below
                is its own, shown without the itemised breakdown rather than
                another portfolio&rsquo;s figures being presented as yours.
                {" "}Total: <b>{usd(costOfWinner) ?? "not computed"}</b>
                {costOfWinner !== null && ci && ci.total > 0
                  ? ` (${((costOfWinner / ci.total) * 100).toFixed(1)}% of what you hold)`
                  : ""}.
              </p>
            )}

            <h3>Gross return is not what you keep</h3>
            <p className="sm">
              The comparison weighs what is left <b>after</b> tax, fees and the cost of
              getting there. Gross projected returns are not carried through this
              pipeline, so they are not shown: a figure we did not compute has no
              place in a document you may act on.
            </p>
          </>
        )}

        {/* Two readings, as on the analysis page. Under dominance there is no
            score, so a "Score" column of dashes under the heading "How the
            candidates scored" would be a column of missing numbers rather
            than what it is: a rule that does not produce numbers. */}
        <h3>{scoredCmp ? "How the candidates scored" : "How each proposal compares"}</h3>
        {cmp && cmp.scorecard.length > 0 ? (
          scoredCmp ? (
            <table className="lines">
              <thead><tr><th>Portfolio</th><th className="r">Score</th><th>Eligible</th><th>Why not</th></tr></thead>
              <tbody>
                {cmp.scorecard.slice(0, 8).map((r) => (
                  <tr key={r.id}>
                    <td>{r.label}</td>
                    <td className="r">{q(r.score)?.toFixed(1) ?? "—"}</td>
                    <td>{r.eligible ? "yes" : "no"}</td>
                    <td className="mut">
                      {r.gates_failed.length
                        ? r.gates_failed.map((g) => String(g.params?.gate ?? g.code)).join(", ")
                        : r.reason ? String(r.reason.params?.text ?? r.reason.code) : ""}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <>
              <p className="sm">
                Each proposal against the current portfolio, criterion by criterion, on the
                same simulated paths and the same months. A difference counts only when it is
                larger than one standard error of the paired difference. A proposal earns the
                move only by being worse on none.
              </p>
              <table className="lines">
                <thead><tr><th>Portfolio</th><th>Verdict</th><th>Better on</th><th>Worse on</th></tr></thead>
                <tbody>
                  {cmp.scorecard.filter((r) => r.outcome !== "current").slice(0, 8).map((r) => (
                    <tr key={r.id}>
                      <td>{r.label}</td>
                      <td>
                        {r.outcome === "dominates" ? "better on every count"
                          : r.outcome === "dominated" ? "worse on every count"
                            : r.outcome === "trade_off" ? "a trade-off"
                              /* "equivalent" is a real answer and was being
                                 shown as a dash. On this client A6 goals-DP
                                 came back identical on all eight criteria
                                 because it IS the current portfolio -- cost
                                 $0, the same expected return -- so a reader
                                 needs to be told that, not shown silence. */
                              : r.outcome === "equivalent" ? "no measurable difference"
                                : "—"}
                      </td>
                      <td className="mut">{r.better_on.map(critLabel).join(", ") || "—"}</td>
                      <td className="mut">{r.worse_on.map(critLabel).join(", ") || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>

              {/* The evidence under the verdict. The table above names the
                  criteria; this one gives the two numbers that decide whether
                  a name means anything -- the size of the difference and the
                  noise it had to clear. On this client "better on funded"
                  turns out to be +2.0 points against a standard error of 1.4:
                  real by the engine's rule, and only just. */}
              {winnerRows.length > 0 && (
                <>
                  <h3>Why {dec?.winner_label} was chosen, the measured differences</h3>
                  <table className="lines">
                    <thead>
                      <tr>
                        <th>Criterion</th>
                        <th className="r">Difference</th>
                        <th className="r">Noise (1 se)</th>
                        <th className="r">Size vs noise</th>
                        <th>Counts as</th>
                      </tr>
                    </thead>
                    <tbody>
                      {winnerRows.map((r) => {
                        const d = q(r.difference), se = q(r.standard_error);
                        const ratio = d !== null && se !== null && se > 0
                          ? Math.abs(d) / se : null;
                        return (
                          <tr key={r.crit}>
                            <td>{critLabel(r.crit)}</td>
                            <td className={`r ${d !== null && d < 0 ? "warn" : ""}`}>{critAmount(d, r)}</td>
                            <td className="r mut">{critAmount(se, r, true)}</td>
                            <td className="r mut">{ratio === null ? "—" : `${ratio.toFixed(1)}×`}</td>
                            <td className={r.status === "worse" ? "warn" : r.status === "better" ? "pos" : "mut"}>
                              {r.status === "same" ? "no real difference" : r.status}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                  <p className="sm">
                    A difference counts only when it is larger than its own noise,
                    the &ldquo;size vs noise&rdquo; column above 1.0. Figures measured over
                    the same simulated paths and the same months for both portfolios, so
                    the difference is the portfolios and not the luck.
                  </p>
                </>
              )}
            </>
          )
        ) : <p className="sm"><NotComputed why="the comparison engine produced no scorecard" /></p>}

        <Foot n={3} />
      </section>

      {/* ══════════ 4 -- how it holds up ══════════ */}
      <section className="page">
        <Head sub="Investment transition proposal" who={draft ? personaSummary(draft) : "client"} small />
        <h2>How it holds up</h2>

        {proj && projCi ? (
          <>
            <h3>Through retirement, {proj.paths.toLocaleString("en-US")} simulated lifetimes</h3>
            <table className="lines">
              <thead>
                <tr><th>Portfolio</th><th className="r">Money lasts</th><th className="r">Runs short at</th>
                    <th className="r">Left at the end, middle case</th></tr>
              </thead>
              <tbody>
                {([["Keep what you hold", projCi],
                   [winnerLabel ?? "Recommended", projWin]] as const).map(([label, r], i) =>
                  r ? (
                    <tr key={i}>
                      <td>{label}</td>
                      <td className="r">{pct(q(r.p_success)) ?? "—"}</td>
                      <td className="r">
                        {q(r.depletion_age_median) === null ? "never"
                          : `age ${Math.round(q(r.depletion_age_median)!)}`}
                      </td>
                      <td className="r">{usd(q(r.wealth_median)) ?? "—"}</td>
                    </tr>
                  ) : null)}
              </tbody>
            </table>
            <p className="sm">
              Both portfolios were run on the <b>same</b> simulated market paths, each with a
              full tax return every year, so the difference is the portfolios and not the luck.
              These are simulated outcomes, not a forecast.
            </p>
          </>
        ) : (
          <p className="sm">
            <NotComputed why="the retirement projection did not complete for this run" />{" "}
, the retirement projection did not produce figures for this analysis
            {proj?.reasons?.[0] ? `: ${String(proj.reasons[0].params?.text ?? proj.reasons[0].code)}` : "."}
          </p>
        )}

        <h3>Back-tested on the same market history</h3>
        {bt ? (
          <>
            <p className="sm">
              Each portfolio replayed through the <b>same</b> months
              {bt.window ? <>, <b>{bt.window[0]} &rarr; {bt.window[1]}</b></> : null}, using
              published total-return series or a labelled proxy for each holding, net of fees,
              trading costs and tax. The same window for every portfolio, so the differences
              below are the portfolios and not the calendar.
              {bt.flags.length > 0 ? <> <b>{bt.flags[0]}</b></> : null}
            </p>
            <table className="sm">
              <thead>
                <tr>
                  <th>Portfolio</th>
                  <th>Period</th>
                  <th className="num">Return a year, after tax</th>
                  <th className="num">Worst fall from a peak</th>
                  <th className="num">Volatility</th>
                  <th className="num">Worst 12 months</th>
                </tr>
              </thead>
              <tbody>
                {Object.keys(bt.by_period).flatMap((p) =>
                  Object.entries(bt.by_period[p].by_portfolio).map(([name, m]) => (
                    <tr key={`${name}-${p}`}>
                      <td>{name}</td>
                      <td className="num">{p}</td>
                      {/* A refused period is said, not blanked: a gap in a
                          client report reads as an oversight. */}
                      {m.status !== "ok" ? (
                        <td className="num" colSpan={4}>
                          <NotComputed why={String(m.error ?? m.status)} />
                        </td>
                      ) : (
                        <>
                          <td className="num">{pcOrGap(m.cagr_net_tax, 2)}</td>
                          <td className="num">{pcOrGap(m.max_drawdown, 1)}</td>
                          <td className="num">{pcOrGap(m.volatility, 1)}</td>
                          <td className="num">{pcOrGap(m.worst_12m, 1)}</td>
                        </>
                      )}
                    </tr>
                  )),
                )}
              </tbody>
            </table>
          </>
        ) : btProblem ? (
          <p className="sm"><NotComputed why={btProblem} /></p>
        ) : cmp?.provenance.backtest_window?.start ? (
          <p className="sm">
            Tested over <b>{cmp.provenance.backtest_window.start} &rarr;{" "}
            {cmp.provenance.backtest_window.end}</b>
            {cmp.provenance.backtest_window.months ? ` (${cmp.provenance.backtest_window.months} months)` : ""},
            using published total-return series or a labelled proxy for each holding, with costs,
            fees and taxes applied. The per-period figures are still being computed.
          </p>
        ) : (
          <p className="sm"><NotComputed why="no common back-test window across the candidates" /></p>
        )}

        <div className="note caution">
          <b>What this history is and is not.</b> Past results are evidence about how these
          portfolios behave, <b>not a guarantee of what they will return</b>. The test period,
          data coverage and method are stated above and on page 5.
        </div>

        <Foot n={4} />
      </section>

      {/* ══════════ 5 -- risks, assumptions, what would change this ══════════ */}
      <section className="page">
        <Head sub="Investment transition proposal" who={draft ? personaSummary(draft) : "client"} small />
        <h2>What would change this advice</h2>
        <table className="lines">
          <thead><tr><th>If this changes</th><th>Why it matters</th></tr></thead>
          <tbody>
            <tr><td>Your spending need rises</td>
                <td className="mut">the withdrawal rate drives every projection on page 4</td></tr>
            <tr><td>You retire earlier or later than {draft?.retirement_age ?? "planned"}</td>
                <td className="mut">fewer or more years of growth before drawing</td></tr>
            <tr><td>Capital-gains rates change</td>
                <td className="mut">the cost of moving is mostly tax</td></tr>
            <tr><td>A missing cost basis turns out to be large</td>
                <td className="mut">the tax above is understated by an unknown amount</td></tr>
          </tbody>
        </table>

        <h2>Assumptions, sources and what we could not compute</h2>
        <div className="two">
          <div>
            <h3>What we assumed</h3>
            <table>
              <tbody>
                <tr><td>Tax year</td><td className="r">{manifest?.data_version ?? "unknown"}</td></tr>
                <tr><td>State</td><td className="r">{draft?.state ?? "—"}</td></tr>
                <tr><td>Withdrawals begin</td><td className="r">age {draft?.withdrawal_start_age ?? "—"}</td></tr>
                {/* One of these two is the client's own figure and the other
                    was worked out from it. Which is which belongs on the
                    assumptions page, because the derived one is an assumption
                    the client never stated. */}
                <tr>
                  <td>Spending a year{spend?.derived === "amount" ? ", derived" : ""}</td>
                  <td className="r">{usd(spend?.need ?? null) ?? "—"}</td>
                </tr>
                <tr>
                  <td>Drawn from the portfolio{spend?.derived === "rate" ? ", derived" : ""}</td>
                  <td className="r">{ratePct(spend?.rate ?? null)}</td>
                </tr>
                <tr><td>Simulated lifetimes</td><td className="r">{proj?.paths?.toLocaleString("en-US") ?? "—"}</td></tr>
                <tr><td>Optimiser</td><td className="r">{manifest?.engine ?? "—"}</td></tr>
                <tr><td>Decision engine</td><td className="r">{cmp?.engine_version ?? "—"}</td></tr>
              </tbody>
            </table>
          </div>
          <div>
            <h3>What we could not compute</h3>
            <ul className="sm">
              {gain && gain.unknownBasisValue > 0 && (
                <li>Cost basis for {gain.unknownBasisHoldings.join(", ")}, not on record.</li>
              )}
              {!proj && <li>Retirement outcomes, the projection did not complete.</li>}
              {/* These are on page 4 now. The entry stays for the case where
                  the lane refused, because then they really are missing. */}
              {!bt && (
                <li>
                  Per-period back-test returns, volatility and worst-year figures
                  {btProblem ? `, ${btProblem}` : ", the back-test did not complete"}.
                </li>
              )}
              <li>Gross returns before costs.</li>
              {draft && !draft.social_security && (
                <li>Social Security, not supplied, so projected as $0 a year.</li>
              )}
            </ul>
            <p className="sm">
              None of these is assumed to be zero. Each is excluded and named,
              which is why some figures above are marked as understated.
            </p>
          </div>
        </div>

        <p className="sm discl">
          <b>Disclosures.</b> This proposal is produced by a tax-aware transition
          engine from the records supplied for this client. Simulated outcomes are
          not forecasts. Past performance is not a guide to future returns;
          investments can fall as well as rise. Where data was unavailable a
          clearly labelled assumption was used and is listed above. Portions of
          the underlying tooling were produced with AI assistance; this is
          recorded in the project README. Run {runId}.
        </p>

        <Foot n={5} />
      </section>

      <div className="no-print actions">
        <button className="btn" onClick={() => window.print()}>Save as PDF</button>
        <Link href={`/analysis/?run=${runId}`}>&larr; Back to the full analysis</Link>
      </div>
    </div>
  );
}

/* ── pieces ─────────────────────────────────────────────────────────────── */

function Head({ sub, who, small }: { sub: string; who: string; small?: boolean }) {
  return (
    <div className="rh">
      <span className="mark">Tokos · τόκος</span>
      {!small && <span className="sm">{sub}</span>}
      <span className="who">{who} &middot; {today()}</span>
    </div>
  );
}

function Foot({ n }: { n: number }) {
  return (
    <div className="rf">
      <span>Prepared for the client named above. Figures from the engines stated on page 5.</span>
      <span className="pg">{n} of 5</span>
    </div>
  );
}

function Hero({ v, k, s, why, good, warn }: {
  v: string | null; k: string; s: string; why: string; good?: boolean; warn?: boolean;
}) {
  return (
    <div className="hero">
      <div className={`v ${v === null ? "" : good ? "pos" : warn ? "warn" : ""}`}>
        {v ?? <NotComputed why={why} />}
      </div>
      <div className="k">{k}</div>
      <div className="s">{s}</div>
    </div>
  );
}

function Gate({ children }: { children: React.ReactNode }) {
  return (
    <div style={{ padding: "60px", fontFamily: "system-ui", maxWidth: "60ch" }}>
      <p>{children}</p>
      <Link href="/client/">&larr; Start an analysis</Link>
    </div>
  );
}

function Style() {
  return (
    <style>{`
      @page { size: A4; margin: 0; }
      .doc { background:#5b6472; font:10pt/1.5 "Segoe UI",Arial,sans-serif; color:#15202e; }
      .page { width:210mm; min-height:297mm; background:#fff; margin:0 auto 8mm;
              padding:16mm 17mm 14mm; position:relative; overflow:hidden;
              page-break-after:always; }
      .page:last-of-type { page-break-after:auto; }
      h1 { font-family:Cambria,Georgia,serif; font-size:28pt; line-height:1.08;
           font-weight:600; letter-spacing:-.02em; margin:0 0 5mm; }
      h2 { font-family:Cambria,Georgia,serif; font-size:16pt; font-weight:600;
           border-bottom:1.5px solid #1a9e86; padding-bottom:4px; margin:7mm 0 3mm; }
      h3 { font-size:9pt; text-transform:uppercase; letter-spacing:.13em;
           color:#5b6a7d; font-weight:700; margin:5mm 0 2mm; }
      p { margin:0 0 7px; max-width:88ch; }
      .lede { font-size:11pt; line-height:1.55; color:#2b3a4d; }
      .sm, .sm2 { font-size:8.6pt; line-height:1.55; color:#5b6a7d; }
      .sm2 { font-size:10pt; }
      .mut { color:#5b6a7d; }
      .r { text-align:right; font-variant-numeric:tabular-nums; }
      .warn { color:#b45309; } .pos { color:#0a7a62; }
      .nc { color:#b45309; font-style:italic; }
      .rh { display:flex; align-items:baseline; gap:10px; border-bottom:1px solid #0a1f33;
            padding-bottom:7px; margin-bottom:12px; }
      .rh .mark { font-family:Cambria,Georgia,serif; font-size:13pt; font-weight:600; color:#0d5c42; }
      .rh .who { font-size:8.5pt; color:#5b6a7d; margin-left:auto; }
      .rf { position:absolute; left:17mm; right:17mm; bottom:9mm; display:flex;
            border-top:1px solid #d7dfe9; padding-top:5px; font-size:7.5pt; color:#8794a6; }
      .rf .pg { margin-left:auto; }
      .verdict { background:#0a1f33; color:#e6edf5; padding:6mm 7mm; margin:5mm 0; }
      .verdict .tag { font-size:7.5pt; letter-spacing:.2em; color:#3fb8a0; font-weight:700; }
      .verdict .big { font-family:Cambria,Georgia,serif; font-size:23pt; font-weight:700;
                      margin:3mm 0 2mm; line-height:1.05; }
      .verdict p { color:#c3d2e2; font-size:9.5pt; max-width:74ch; }
      .heroes { display:flex; gap:6mm; margin:5mm 0; }
      .hero { flex:1; }
      .hero .v { font-family:Cambria,Georgia,serif; font-size:19pt; font-weight:700; line-height:1; }
      .hero .k { font-size:8.5pt; margin-top:5px; font-weight:600; }
      .hero .s { font-size:7.5pt; color:#5b6a7d; margin-top:2px; line-height:1.4; }
      .two { display:flex; gap:8mm; } .two>* { flex:1; min-width:0; }
      table { width:100%; border-collapse:collapse; font-size:8.6pt; }
      th { text-align:left; font-size:7.4pt; text-transform:uppercase; letter-spacing:.08em;
           color:#5b6a7d; border-bottom:1px solid #9aa8b8; padding:0 6px 4px 0; }
      td { padding:4px 6px 4px 0; border-bottom:1px solid #e4e9f0; vertical-align:top; }
      tr.tot td { border-top:1.5px solid #0a1f33; border-bottom:none; font-weight:700; padding-top:6px; }
      ul { margin:0 0 7px 15px; } li { margin-bottom:3px; }
      .note { border-left:2.5px solid #1a9e86; background:#f0f7f5; padding:6px 10px;
              font-size:8.5pt; line-height:1.5; margin:4mm 0; }
      .note.caution { border-left-color:#e0a94a; background:#fdf8ec; }
      .pending { background:#fdf8ec; border-left:2.5px solid #e0a94a; padding:6px 10px;
                 font-size:9pt; margin:0 0 4mm; }
      .discl { margin-top:5mm; }
      .actions { max-width:210mm; margin:0 auto 20mm; display:flex; gap:20px;
                 align-items:center; padding:0 17mm; }
      @media print { .doc { background:#fff; } .page { margin:0; } .no-print { display:none !important; } }
    `}</style>
  );
}
