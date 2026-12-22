"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { cancelRun, pollRun, type LogLine, type RunState } from "@/lib/api";

/* ---------------------------------------------------------------------------
   Run overlay -- Tokos's loading sequence, driven by the server.

   The design follows the reference loader shipped with the
   wireframes (that name is kept here because it says where the design came
   from, not what the product is called): a full-bleed dark-green sequence
   with the running engine at the top, the stage title, the three engines as
   cards, a monospace log and a visual on the right.

   The reference drives all of that from a timer -- seven stages at 1,500 ms
   each, with the log lines, the timings and the numbers written into the
   file. Nothing here does. Every element below reads the run:

     the clock          state.elapsed_s
     stage N of 3       the first non-terminal entry of state.pipeline
     the title          the live stage's own name, in words
     the bar            that stage's done/total, flagged when the server says
                        it inferred the stage from elapsed time rather than
                        being told
     the three cards    state.pipeline[].status
     the log            the run's actual events, with their real timestamps

   Which means it runs for exactly as long as the engines do -- about twenty
   minutes on three seeds, not ten and a half seconds -- and a stage appears
   when the engine reaches it.

   The right-hand visual is the one thing with no data behind it, so it is
   deliberately abstract: a motif per stage, carrying no numbers. The
   reference's visuals show fabricated tax lots and day-one costs, and a
   plausible-looking number that no engine produced has no place on a screen
   the client's adviser is watching.
--------------------------------------------------------------------------- */

const LIME = "#8fe468";
const INK = "#e9f8dc";
const MONO = "ui-monospace, SFMono-Regular, Menlo, monospace";

// Sentences for the machine-readable stage names. The engine emits codes; the
// wording belongs here, where it can change without a backend deploy.
const SAID: Record<string, string> = {
  queued: "Waiting for the engine",
  /* The pipeline's two heavy phases. Without these the heading read "Stage a"
     for minutes on end -- the engine's filing system, not an answer to what
     the screen is doing. */
  stage_a: "Running the optimisation engine",
  stage_b: "Comparing the portfolios and writing the verdict",
  intake: "Validating the persona and the portfolio",
  s1_client_intake: "Validating the persona and the portfolio",
  market_data: "Loading ten years of market data",
  s2_market_data: "Loading ten years of market data",
  s3_tax_cost_models: "Building the tax and cost models",
  s4_universe_screening: "Screening the asset universe",
  s5_market_model: "Building the market model",
  risk_grid: "Solving the risk grid",
  strategies: "Searching for a better mix",
  strategy: "Searching for a better mix",
  finisher: "Rounding holdings to tradable amounts",
  build_portfolios: "Writing each portfolio, lot by lot",
  pricing: "Pricing tax lots, charges and trades",
  scoring: "Ranking the candidates",
  s7_output_validation: "Checking every portfolio reads back",
  validate: "Checking every portfolio reads back",
  write_pis: "Writing the proposed portfolios",
  complete: "Done",
};
/* The engine qualifies some stages with the thing they are working on --
   "strategy:a5_glide_path", "strategy:b2_core_sat". None of those are keys
   here, so every one of them fell through to the generic de-underscore and the
   heading read "Strategy:a5 glide path". The family before the colon is what
   the sentence is about; the qualifier belongs in the log line below, where it
   already appears. */
const say = (s: string) =>
  SAID[s] ?? SAID[s.split(":")[0]] ?? s.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

/* The pipeline names its two heavy phases by position -- `stage_a`, `stage_b`
   -- and the server reports the engine behind each as `e2e-stage-a` and
   `e2e-decider`. Position is how the pipeline's authors talk to each other;
   it tells an adviser watching the screen nothing at all, and "stage a" is
   the one line on the overlay that appears for minutes at a time.
   Both spellings map to the same words, because the log prints the engine id
   on `started` and the stage token on every `stage` event after it. */
const ENGINE_WORDS: Record<string, string> = {
  stage_a: "Optimisation engine",
  "e2e-stage-a": "Optimisation engine",
  stage_b: "Comparison engine",
  "e2e-stage-b": "Comparison engine",
  "e2e-decider": "Comparison engine",
};

/** The engine's name for a phase, in the reader's words, keeping whatever the
 *  engine qualified it with: "stage_a:strategy" -> "Optimisation engine ·
 *  strategy". An unknown token is de-underscored rather than dropped -- a
 *  phase nobody has named yet is still better read than hidden. */
function phaseWords(raw: string): string {
  const s = String(raw ?? "").trim();
  if (!s) return "";
  const [head, ...rest] = s.split(":");
  const key = head.trim();
  const name = ENGINE_WORDS[key] ?? key.replace(/_/g, " ");
  const qualifier = rest.join(":").trim().replace(/_/g, " ");
  return qualifier ? `${name} · ${qualifier}` : name;
}

/** Text that replays its entrance whenever the words change.
 *
 *  A CSS animation only runs on mount, and React patches a text node in place
 *  rather than remounting its element -- so a counter going from "step 3 of 7"
 *  to "step 4 of 7" changed silently. The key is the text itself, which is the
 *  whole mechanism: new words, new node, animation runs. */
function Swap({ children }: { children: React.ReactNode }) {
  const text = String(children ?? "");
  return (
    <span key={text} style={{ display: "inline-block", animation: "wp-line .4s cubic-bezier(.2,.7,.2,1) both" }}>
      {text}
    </span>
  );
}

/** "1 proposal", "2 proposals", "? accounts". The log read "1 proposal(s)":
 *  a parenthetical plural is a template that was never finished, and this one
 *  is on a screen an adviser watches for twenty minutes. */
const plural = (n: unknown, word: string) => {
  const v = Number(n);
  if (!Number.isFinite(v)) return `? ${word}s`;
  return `${v} ${word}${v === 1 ? "" : "s"}`;
};

/** One event as a log line: an elapsed stamp and a sentence. The engine's own
 *  words are preferred wherever it wrote any. */
function logLine(e: LogLine): { at: string; text: string } | null {
  const ev = String(e.event ?? "");
  const at = e.elapsed_s != null ? `${Number(e.elapsed_s).toFixed(2)}s` : "";
  const detail = typeof e.detail === "string" ? e.detail : "";
  const pick = (): string | null => {
    switch (ev) {
      case "queued": return `queued · ${plural(e.accounts, "account")} · ${plural(e.proposals ?? 0, "proposal")}`;
      case "started": return `${phaseWords(String(e.engine ?? "")) || "engine"} ${e.engine_version ?? ""}`.trim();
      /* The stage token arrives machine-readable ("stage_a", "s4_universe_
         screening"). The underscores are the engine's, not something a reader
         should have to decode, and a one-step stage printed "step 1 of 1",
         which is a counter that can never move. */
      case "stage": {
        const total = Number(e.total) || 0;
        const step = total > 1 ? ` · step ${(Number(e.done) || 0) + 1} of ${total}` : "";
        return `${phaseWords(String(e.stage ?? "")) || "stage"}${step}`;
      }
      case "candidates": return `optimiser · ${e.count} candidates`;
      case "complete": return `optimiser · ${e.verdict ?? "done"}${e.chosen ? ` · ${e.chosen}` : ""}`;
      case "projection_started": return "projection · started";
      case "projection_progress": return `projection · ${detail || `${e.done}/${e.total}`}`;
      case "projection_complete": return `projection · ${e.status ?? "done"}`;
      case "decision_progress": return `decision · ${detail}`;
      case "decision_seed_done": return `seed ${e.seed} · ${e.verdict}${e.winner ? ` · ${e.winner}` : ""}`;
      case "decision_complete": return `verdict · ${e.verdict} · confidence ${e.confidence ?? "?"}`;
      case "failed": return `failed · ${e.code ?? ""}`;
      default: return detail || (e.stage ? phaseWords(String(e.stage)) : null);
    }
  };
  const text = pick();
  return text ? { at, text } : null;
}

export function RunOverlay({
  open, runId, proposals, onDone, onCancel,
}: {
  open: boolean;
  runId: string | null;
  proposals: number;
  onDone: (runId: string) => void;
  onCancel: () => void;
}) {
  const [state, setState] = useState<RunState | null>(null);
  const [log, setLog] = useState<LogLine[]>([]);
  const feed = useRef<HTMLOListElement>(null);

  useEffect(() => {
    if (!open || !runId) return;
    setLog([]);
    setState(null);

    const stop = pollRun(
      runId,
      (s, fresh) => {
        setState(s);
        if (fresh.length) setLog((all) => [...all, ...fresh]);
      },
      (s) => {
        setState(s);
        // The optimiser finishing is a third of the way, not the end.
        if (s.status === "complete") onDone(runId);
      },
      1200,
      true,
    );

    const key = (e: KeyboardEvent) => {
      // A run that cannot be stopped is a trap.
      if (e.key === "Escape") { void cancelRun(runId); onCancel(); }
    };
    window.addEventListener("keydown", key);
    return () => { stop(); window.removeEventListener("keydown", key); };
  }, [open, runId, onDone, onCancel]);

  /* Each line carries its position in the run's own log, not its position in
     the six-row window. The window shifts on every event, so a key built from
     the row index changed for all six rows at once: React unmounted and
     remounted the whole list and `wp-line` replayed on every row, which on a
     twenty-minute run reads as the log flashing rather than a line arriving.
     Keyed by origin, the five survivors are left alone and only the new row
     mounts and animates. */
  const lines = useMemo(() => {
    const out: { id: number; at: string; text: string }[] = [];
    log.forEach((e, i) => {
      const l = logLine(e);
      if (l) out.push({ id: i, ...l });
    });
    return out.slice(-6);
  }, [log]);

  useEffect(() => {
    feed.current?.scrollTo({ top: feed.current.scrollHeight, behavior: "smooth" });
  }, [lines.length]);

  if (!open) return null;

  const failed = state?.status === "failed";
  const stages = state?.pipeline ?? [];
  const BROKEN = ["failed", "cancelled", "unavailable"];
  const stopped = stages.some((x) => BROKEN.includes(x.status));
  const live = stopped ? undefined : stages.find((x) => !x.terminal);
  const idx = Math.max(0, stages.findIndex((x) => !x.terminal));
  const liveIndex = live ? idx : stages.length - 1;

  const done = (live?.name === "optimiser" ? state?.done : live?.done) ?? 0;
  const total = (live?.name === "optimiser" ? state?.total : live?.total) ?? 0;
  const pct = total > 0 ? Math.min(100, (done / total) * 100) : 0;

  const title = failed
    ? "The run stopped"
    : state?.pipeline_done
      ? "Analysis complete"
      : live?.name === "optimiser"
        ? say(state?.stage || "queued")
        : live?.name === "projection"
          ? "Projecting wealth over the client's life"
          : live?.name === "decision"
            ? "Comparing the portfolios and writing the verdict"
            : "Working";

  return (
    <div style={{
      position: "fixed", inset: 0, zIndex: 200, display: "flex", flexDirection: "column",
      padding: "clamp(18px,3vh,30px) clamp(22px,7vw,120px)",
      background: "radial-gradient(90% 70% at 20% 0%, #1d3a0d 0%, transparent 60%), #14290a",
      color: INK, overflow: "hidden",
    }} role="status" aria-live="polite" aria-label="Running analysis">
      <Keyframes />

      {/* ---- top bar ---- */}
      <div style={{ display: "flex", alignItems: "center", gap: 12, fontSize: 11, letterSpacing: ".12em", textTransform: "uppercase", color: "rgba(233,248,220,.7)" }}>
        <span style={{
          width: 7, height: 7, borderRadius: "50%",
          background: failed ? "#e4725f" : LIME,
          animation: failed ? "none" : "wp-ping 1.4s infinite",
        }} />
        <span>
          {failed ? "Stopped" : state?.pipeline_done ? "Finished" : "Running"} ·{" "}
          {/* On a failure the stage that matters is the one that BROKE, not
              the last in the list: this read "Stopped · Comparison + verdict"
              on a run the optimiser killed before the comparison ever
              started. */}
          <b style={{ fontWeight: 500, color: INK }}>
            {(stopped ? stages.find((x) => BROKEN.includes(x.status)) : live)?.label
              ?? stages[stages.length - 1]?.label ?? "engine"}
          </b>
        </span>
        <span style={{ flex: 1, height: 1, background: "rgba(233,248,220,.16)" }} />
        <Clock
          seconds={state?.elapsed_s ?? null}
          eta={state?.eta_s ?? null}
          live={!failed && !state?.pipeline_done}
        />
      </div>

      {/* ---- main ---- */}
      <div style={{
        flex: 1, display: "grid", gridTemplateColumns: "minmax(0,1.05fr) minmax(0,1fr)",
        gap: "clamp(30px,6vw,110px)", alignItems: "center", minHeight: 0,
      }}>
        <div>
          <p style={{ margin: 0, fontSize: 12, fontWeight: 600, color: failed ? "#e4725f" : LIME }}>
            {failed ? "Stopped" : `Stage ${Math.min(liveIndex + 1, 3)} of ${stages.length || 3}`}
          </p>

          <h2 key={title} style={{
            marginTop: 12, marginBottom: 0, fontSize: "clamp(32px,4vw,56px)",
            color: "#dbf5c8", letterSpacing: "-.02em", lineHeight: .98,
            minHeight: "2.6em", maxWidth: "11em", fontWeight: 800,
            animation: "wp-swap .55s cubic-bezier(.2,.7,.2,1) both",
          }}>{title}</h2>

          <div style={{ marginTop: 22, height: 3, borderRadius: 3, background: "rgba(233,248,220,.14)", maxWidth: 560 }}>
            <div style={{
              height: "100%", width: `${failed ? 100 : pct}%`, borderRadius: 3,
              background: failed ? "#e4725f" : LIME, transition: "width .35s linear",
            }} />
          </div>

          {/* The honesty line the reference has no need for: the optimiser
              reports no internal progress, so the server infers the stage
              from the clock and says so. */}
          <p style={{ margin: "8px 0 0", fontSize: 10.5, color: "rgba(233,248,220,.5)", minHeight: 14 }}>
            {/* The heading holds one sentence for minutes at a time. This line
                is the part that actually moves, so it is the part that has to
                be seen moving. */}
            <Swap>{failed
              ? String(state?.error?.reason?.code ?? state?.error?.code ?? "unknown reason")
              : total > 0
                ? (live?.name === "projection"
                    ? `${done} of ${total} portfolios`
                    : `step ${Math.min(done + 1, total)} of ${total}`)
                  + (state?.estimated ? " · stage estimated from elapsed time" : "")
                : live?.detail || ""}</Swap>
          </p>

          {/* ---- the three engines ---- */}
          <div style={{ marginTop: 20, display: "grid", gridTemplateColumns: "repeat(3,1fr)", gap: 10, maxWidth: 560 }}>
            {(stages.length ? stages : PLACEHOLDER).map((x, i) => {
              const st = BROKEN.includes(x.status) ? "failed"
                : x.terminal ? "done"
                  : i === liveIndex && !stopped ? "running" : "pending";
              const on = st === "done" || st === "running";
              return (
                <div key={x.name} style={{
                  position: "relative", padding: "12px 12px 10px 24px", borderRadius: 14,
                  background: st === "running" ? "rgba(143,228,104,.14)" : "rgba(255,255,255,.05)",
                  fontSize: 11, lineHeight: 1.25, transition: "background .4s",
                }}>
                  <span style={{
                    position: "absolute", left: 11, top: 16, width: 7, height: 7, borderRadius: "50%",
                    border: `1.3px solid ${on ? LIME : "rgba(233,248,220,.5)"}`,
                    background: st === "failed" ? "#e4725f" : on ? LIME : "transparent",
                    transition: "all .3s",
                  }} />
                  <b style={{ display: "block", fontWeight: 600, color: "rgba(233,248,220,.92)", minHeight: 28 }}>
                    {x.label}
                  </b>
                  <em style={{
                    display: "block", marginTop: 8, fontStyle: "normal", fontSize: 10,
                    color: on ? "rgba(233,248,220,.8)" : "rgba(233,248,220,.55)",
                  }}>
                    {/* pending -> running -> "41s" was a silent text patch, so
                        a stage handing over to the next one went unnoticed. */}
                    <Swap>{st === "done" && x.seconds != null ? `${Number(x.seconds).toFixed(0)}s` : st}</Swap>
                  </em>
                </div>
              );
            })}
          </div>

          {/* ---- the log: the run's own events ---- */}
          <ol ref={feed} style={{
            listStyle: "none", margin: "24px 0 0", padding: 0, fontFamily: MONO,
            fontSize: 10.5, lineHeight: 1.9, color: "rgba(233,248,220,.55)",
            minHeight: 100, maxHeight: 130, overflow: "hidden",
          }}>
            {lines.length === 0 && <li style={{ opacity: .5 }}>waiting for the first line…</li>}
            {lines.map((l, i) => (
              <li key={l.id} style={{
                display: "flex", gap: 22,
                color: i === lines.length - 1 ? "rgba(233,248,220,.9)" : undefined,
                animation: "wp-line .4s cubic-bezier(.2,.7,.2,1) both",
              }}>
                <span style={{ color: "rgba(233,248,220,.35)", width: 48, flex: "none" }}>{l.at}</span>
                <span style={{ minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {l.text}
                </span>
              </li>
            ))}
          </ol>
        </div>

        <div style={{ display: "grid", placeItems: "center", minHeight: 300 }} aria-hidden="true">
          <Visual stage={live?.name ?? "done"} failed={failed} />
        </div>
      </div>

      {/* ---- foot ---- */}
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", fontSize: 10.5, color: "rgba(233,248,220,.5)" }}>
        <span>
          {/* `engine` is sometimes a string and sometimes {name, version};
              handed to React as-is the second form throws and takes the
              whole overlay down mid-run. */}
          {engineName(state?.engine)} · {proposals} proposal{proposals === 1 ? "" : "s"}
          {runId ? ` · ${runId}` : ""}
        </span>
        <button
          type="button"
          onClick={() => { if (runId) void cancelRun(runId); onCancel(); }}
          style={{
            display: "inline-flex", alignItems: "center", gap: 8, height: 30, padding: "0 14px",
            borderRadius: 999, background: "rgba(255,255,255,.07)", border: "none",
            fontSize: 11.5, fontWeight: 600, color: "rgba(233,248,220,.9)", cursor: "pointer",
          }}
        >
          Cancel
          <kbd style={{
            fontFamily: MONO, fontSize: 9.5, padding: "1px 6px", borderRadius: 5,
            background: "rgba(255,255,255,.1)", color: "rgba(233,248,220,.65)",
          }}>esc</kbd>
        </button>
      </div>
    </div>
  );
}

/** A clock that runs between polls.
 *
 *  `state.elapsed_s` only changes when a poll lands, about once every 1.2
 *  seconds, so reading it straight gave a counter that sat still and then
 *  jumped -- on a twenty-minute run it looked like the screen had frozen.
 *
 *  This anchors to the server's last value and adds the wall time since it
 *  arrived, so what is shown is still the server's elapsed time, carried
 *  forward rather than invented. Each poll re-anchors it, so it can never
 *  drift away from the truth. It owns its own frame loop, so sixty updates a
 *  second repaint the digits and nothing else on the screen.
 *
 *  It stops the moment the run does: a clock still counting on a finished
 *  run is a lie about work that is no longer happening.
 */
function Clock({ seconds, eta, live }: { seconds: number | null; eta: number | null; live: boolean }) {
  const anchor = useRef<{ at: number; base: number }>({ at: 0, base: 0 });
  const [shown, setShown] = useState(seconds ?? 0);

  useEffect(() => {
    if (seconds == null) return;
    anchor.current = { at: performance.now(), base: Number(seconds) };
    setShown(Number(seconds));
  }, [seconds]);

  useEffect(() => {
    if (!live) return;
    let raf = 0;
    const loop = () => {
      const a = anchor.current;
      if (a.at) setShown(a.base + (performance.now() - a.at) / 1000);
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [live]);

  const total = eta != null && live ? shown + eta : null;
  return (
    <span style={{ fontFamily: MONO, letterSpacing: ".04em", fontVariantNumeric: "tabular-nums" }}>
      {shown.toFixed(2)}
      {total != null ? ` / ~${total.toFixed(0)}` : ""}
    </span>
  );
}

function engineName(e: unknown): string {
  if (!e) return "engine";
  if (typeof e === "string") return e;
  if (typeof e === "object") {
    const o = e as { name?: unknown; version?: unknown };
    return [o.name, o.version].filter((x) => typeof x === "string").join(" ") || "engine";
  }
  return "engine";
}

const PLACEHOLDER = [
  { name: "optimiser", label: "Optimiser + transition", status: "", terminal: false, seconds: null },
  { name: "projection", label: "Retirement projection", status: "", terminal: false, seconds: null },
  { name: "decision", label: "Comparison + verdict", status: "", terminal: false, seconds: null },
] as unknown as RunState["pipeline"];

/* ---------------------------------------------------------------------------
   The motifs.

   Deliberately carrying no figures: the reference's visuals print tax lots and
   day-one costs that no engine computed, and a number on this screen would be
   read as the run's.

   Each stage has THREE motifs rather than one, and they take turns every few
   seconds. A single picture looping for the six minutes a stage can take stops
   being looked at after the first minute, which defeats the one job this panel
   has -- saying that work is still happening. Three that hand over keeps the
   right-hand side alive for as long as the engine is, and each one says
   something different about what that stage is doing.
--------------------------------------------------------------------------- */

const PANEL: React.CSSProperties = {
  background: "rgba(255,255,255,.05)", borderRadius: 22, padding: 26,
};
const CAP: React.CSSProperties = {
  fontSize: 10, letterSpacing: ".14em", textTransform: "uppercase", color: "rgba(233,248,220,.55)",
};
/** The median path, shared by the line that draws it and the dots that ride it. */
const MEDIAN = "M0 150 C 120 144, 260 112, 400 95";

type Motif = { panel?: boolean; render: () => React.ReactNode };

const MOTIFS: Record<string, Motif[]> = {
  /* ---- 1. optimiser: searching, screening, re-weighting ---- */
  optimiser: [
    // A frontier filling in: candidates appearing, a few kept.
    { render: () => {
      let seed = 7; const r = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
      const dots = Array.from({ length: 90 }, () => {
        const x = r() * 380 + 10, base = 150 - Math.pow(x / 390, .6) * 120;
        const y = base + r() * 70 * (1 - x / 520);
        return { x, y: Math.min(168, y), keep: r() < .12 && y - base < 14 };
      });
      return (
        <svg viewBox="0 0 400 180" style={{ width: "100%", overflow: "visible" }}>
          {dots.map((d, i) => (
            <circle key={i} cx={d.x.toFixed(0)} cy={d.y.toFixed(0)} r={d.keep ? 4.2 : 2.6}
                    fill={d.keep ? LIME : "rgba(233,248,220,.35)"}
                    style={{
                      opacity: 0, transformOrigin: `${d.x.toFixed(0)}px ${d.y.toFixed(0)}px`,
                      animation: `wp-dot-loop 5.5s ${(i * .035 % 5.5).toFixed(2)}s linear infinite`,
                    }} />
          ))}
        </svg>
      );
    } },

    // The universe being screened: a sweep across the grid, a few cells kept.
    { render: () => {
      const cells: { x: number; y: number; keep: boolean }[] = [];
      for (let y = 0; y < 6; y++) for (let x = 0; x < 14; x++) cells.push({ x, y, keep: (x * 7 + y * 5) % 11 === 0 });
      return (
        <svg viewBox="0 0 400 180" style={{ width: "100%" }}>
          {cells.map((c, i) => (
            <rect key={i} x={c.x * 28 + 4} y={c.y * 29 + 4} width={22} height={22} rx={6}
                  fill={c.keep ? LIME : "rgba(233,248,220,.3)"}
                  style={{
                    opacity: 0, transformBox: "fill-box", transformOrigin: "center",
                    animation: `wp-cell-loop 5s ${((c.x * .13 + c.y * .22) % 5).toFixed(2)}s ease-in-out infinite`,
                  }} />
          ))}
        </svg>
      );
    } },

    // The mix being re-weighted: the same holdings, different sizes.
    { render: () => (
      <svg viewBox="0 0 400 180" style={{ width: "100%" }}>
        {Array.from({ length: 16 }, (_, i) => {
          const h = 36 + ((i * 53) % 104);
          return (
            <rect key={i} x={i * 25 + 4} y={180 - h} width={17} height={h} rx={5}
                  fill={i % 4 === 1 ? LIME : "rgba(143,228,104,.32)"}
                  style={{
                    transformBox: "fill-box", transformOrigin: "bottom",
                    animation: `wp-bar-loop 4.2s ${(i * .11).toFixed(2)}s ease-in-out infinite`,
                  }} />
          );
        })}
      </svg>
    ) },
  ],

  /* ---- 2. projection: paths, the spread, wealth by age ---- */
  projection: [
    // Simulated lives, drawn one after another.
    { render: () => {
      let seed = 3; const r = () => (seed = (seed * 16807) % 2147483647) / 2147483647 - .5;
      const paths = Array.from({ length: 26 }, (_, i) => {
        let y = 150; const pts: string[] = [`M 0 ${y}`];
        for (let x = 1; x <= 40; x++) {
          y += -1.4 + r() * 9 * (1 + x / 30);
          pts.push(`L ${x * 10} ${Math.max(8, Math.min(195, y)).toFixed(1)}`);
        }
        return { d: pts.join(""), lead: i < 3, delay: i * .03 };
      });
      return (
        <svg viewBox="0 0 400 200" style={{ width: "100%", overflow: "visible", animation: "wp-drift 9s ease-in-out infinite" }}>
          {paths.map((p, i) => (
            <path key={i} d={p.d} fill="none"
                  stroke={p.lead ? LIME : "rgba(143,228,104,.28)"} strokeWidth={p.lead ? 2.2 : 1}
                  style={{
                    strokeDasharray: 480, strokeDashoffset: 480,
                    animation: `wp-draw-loop 6s ${(p.delay * 2).toFixed(2)}s ease-in-out infinite`,
                  }} />
          ))}
        </svg>
      );
    } },

    // The spread those lives make, with the median drawn through it and
    // outcomes travelling down the line.
    { render: () => (
      <svg viewBox="0 0 400 200" style={{ width: "100%", overflow: "visible" }}>
        <path d="M0 150 C 120 146, 260 108, 400 28 L 400 168 C 260 172, 120 156, 0 150 Z"
              fill="rgba(143,228,104,.14)"
              style={{ animation: "wp-fade-loop 5s ease-in-out infinite" }} />
        <path d={MEDIAN} fill="none" stroke={LIME} strokeWidth={2.4}
              style={{ strokeDasharray: 460, strokeDashoffset: 460, animation: "wp-draw-loop 5s ease-in-out infinite" }} />
        {Array.from({ length: 6 }, (_, i) => (
          <circle key={i} cx={0} cy={0} r={4} fill={LIME}
                  style={{
                    offsetPath: `path('${MEDIAN}')`, offsetDistance: "0%", opacity: 0,
                    animation: `wp-travel 4.8s ${(i * .72).toFixed(2)}s linear infinite`,
                  }} />
        ))}
      </svg>
    ) },

    // Wealth age by age, filling from the client's age to their last.
    { render: () => (
      <svg viewBox="0 0 400 180" style={{ width: "100%" }}>
        {Array.from({ length: 44 }, (_, i) => {
          const h = 12 + Math.pow(i / 43, 1.7) * 152;
          return (
            <rect key={i} x={i * 9 + 2} y={180 - h} width={6} height={h} rx={3}
                  fill={i > 35 ? LIME : "rgba(143,228,104,.36)"}
                  style={{
                    transformBox: "fill-box", transformOrigin: "bottom",
                    animation: `wp-rise-loop 5.5s ${(i * .06).toFixed(2)}s ease-out infinite`,
                  }} />
          );
        })}
      </svg>
    ) },
  ],

  /* ---- 3. decision: the criteria, the head-to-head, the seeds ---- */
  decision: [
    { panel: true, render: () => (
      <>
        <small style={CAP}>Weighing the candidates</small>
        <div style={{ marginTop: 14, display: "grid", gap: 9 }}>
          {["Plan funded", "Money lasts at every age", "Unfunded spending", "Wealth at the last age", "Lifetime tax and costs"].map((c, i) => (
            <div key={c} style={{ display: "grid", gridTemplateColumns: "1fr 90px", alignItems: "center", gap: 12, fontSize: 11.5 }}>
              <span style={{ color: "rgba(233,248,220,.8)" }}>{c}</span>
              <span style={{ height: 6, borderRadius: 4, background: "rgba(233,248,220,.12)", overflow: "hidden" }}>
                <span style={{
                  display: "block", height: "100%", borderRadius: 4, background: LIME, width: "100%",
                  transformOrigin: "left", transform: "scaleX(0)",
                  animation: `wp-grow-loop 4.5s ${(i * .22).toFixed(2)}s ease-in-out infinite`,
                }} />
              </span>
            </div>
          ))}
        </div>
      </>
    ) },

    // Head to head: what the client holds now against what is proposed, each
    // criterion growing out from the middle in its own direction.
    { panel: true, render: () => (
      <>
        <small style={CAP}>Current against the proposals</small>
        <div style={{ marginTop: 14, display: "grid", gap: 10 }}>
          {[.62, .38, .74, .45, .58].map((w, i) => (
            <div key={i} style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 6, alignItems: "center" }}>
              <span style={{ height: 12, borderRadius: 6, background: "rgba(233,248,220,.1)", overflow: "hidden", display: "flex", justifyContent: "flex-end" }}>
                <span style={{
                  display: "block", height: "100%", width: `${((1 - w) * 100).toFixed(0)}%`, borderRadius: 6,
                  background: "rgba(233,248,220,.42)", transformOrigin: "right", transform: "scaleX(0)",
                  animation: `wp-grow-loop 4.6s ${(i * .18).toFixed(2)}s ease-in-out infinite`,
                }} />
              </span>
              <span style={{ height: 12, borderRadius: 6, background: "rgba(233,248,220,.1)", overflow: "hidden" }}>
                <span style={{
                  display: "block", height: "100%", width: `${(w * 100).toFixed(0)}%`, borderRadius: 6,
                  background: LIME, transformOrigin: "left", transform: "scaleX(0)",
                  animation: `wp-grow-loop 4.6s ${(i * .18 + .14).toFixed(2)}s ease-in-out infinite`,
                }} />
              </span>
            </div>
          ))}
        </div>
      </>
    ) },

    // The verdict is only trusted when separate seeds agree, so three of them
    // run: three tracks resolving, one after another.
    { panel: true, render: () => (
      <>
        <small style={CAP}>Three seeds, independently</small>
        <div style={{ marginTop: 16, display: "grid", gap: 16 }}>
          {[0, 1, 2].map((s) => (
            <div key={s} style={{ display: "flex", gap: 5 }}>
              {Array.from({ length: 16 }, (_, i) => (
                <span key={i} style={{
                  flex: 1, height: 9, borderRadius: 5, background: LIME, opacity: 0,
                  animation: `wp-tick-loop 5s ${(s * .55 + i * .08).toFixed(2)}s ease-out infinite`,
                }} />
              ))}
            </div>
          ))}
        </div>
      </>
    ) },
  ],

  done: [
    { panel: true, render: () => (
      <>
        <small style={CAP}>Analysis</small>
        <strong style={{ display: "block", margin: "10px 0 6px", fontSize: 34, lineHeight: .95, fontWeight: 850, textTransform: "uppercase", letterSpacing: "-.02em", color: LIME }}>
          Complete
        </strong>
        <p style={{ fontSize: 12, color: "rgba(233,248,220,.75)", margin: 0 }}>
          Opening the analysis.
        </p>
      </>
    ) },
  ],
};

/** Which motif of the current stage is showing. Resets when the stage does, so
 *  every stage opens on its own first picture rather than wherever the last
 *  one happened to have got to. */
function useCycle(count: number, ms: number, resetKey: string) {
  const [i, setI] = useState(0);
  useEffect(() => {
    setI(0);
    if (count <= 1) return;
    const t = setInterval(() => setI((n) => (n + 1) % count), ms);
    return () => clearInterval(t);
  }, [count, ms, resetKey]);
  return i;
}

function Visual({ stage, failed }: { stage: string; failed: boolean }) {
  const motifs = MOTIFS[stage] ?? MOTIFS.done;
  const i = useCycle(failed ? 1 : motifs.length, 6500, `${stage}:${failed}`);

  if (failed) {
    return <div style={{ fontSize: 13, color: "rgba(233,248,220,.6)", maxWidth: 320, textAlign: "center" }}>
      Nothing was written. The inputs are untouched and the run can be started again.
    </div>;
  }

  const m = motifs[Math.min(i, motifs.length - 1)];
  return (
    // The key is the stage AND the motif: a CSS entrance only runs on mount, so
    // the hand-over from one picture to the next has to remount the box.
    <div key={`${stage}-${i}`} style={{
      width: "100%", maxWidth: 440,
      animation: "wp-swap .6s cubic-bezier(.2,.7,.2,1) both",
      ...(m.panel ? PANEL : null),
    }}>
      {m.render()}
    </div>
  );
}

function Keyframes() {
  return (
    <style>{`
      @keyframes wp-ping { to { box-shadow: 0 0 0 9px rgba(143,228,104,0); } }
      @keyframes wp-swap { from { opacity: 0; transform: translateY(12px); } to { opacity: 1; transform: none; } }
      @keyframes wp-line { from { opacity: 0; transform: translateX(-6px); } to { opacity: 1; transform: none; } }

      /* The motifs loop for as long as the stage does.
         These ran once, with a forwards fill, and then held their last
         frame -- so a stage lasting six minutes showed a still picture for
         five and a half of them, which reads as a hung screen: the opposite
         of what a progress display is for. */
      @keyframes wp-draw-loop {
        0%   { stroke-dashoffset: 480; opacity: .25; }
        45%  { stroke-dashoffset: 0;   opacity: 1; }
        80%  { stroke-dashoffset: 0;   opacity: 1; }
        100% { stroke-dashoffset: 0;   opacity: .25; }
      }
      @keyframes wp-dot-loop {
        0%, 12%  { opacity: 0; transform: scale(.4); }
        28%      { opacity: 1; transform: scale(1); }
        78%      { opacity: 1; transform: scale(1); }
        100%     { opacity: 0; transform: scale(.4); }
      }
      @keyframes wp-grow-loop {
        0%   { transform: scaleX(0); }
        55%  { transform: scaleX(1); }
        85%  { transform: scaleX(1); }
        100% { transform: scaleX(0); }
      }
      @keyframes wp-cell-loop {
        0%, 8%   { opacity: .06; transform: scale(.55); }
        30%      { opacity: 1;   transform: scale(1); }
        72%      { opacity: 1;   transform: scale(1); }
        100%     { opacity: .06; transform: scale(.55); }
      }
      @keyframes wp-bar-loop {
        0%   { transform: scaleY(.22); }
        40%  { transform: scaleY(1); }
        70%  { transform: scaleY(.78); }
        100% { transform: scaleY(.22); }
      }
      @keyframes wp-rise-loop {
        0%, 4% { transform: scaleY(0); opacity: 0; }
        26%    { transform: scaleY(1); opacity: 1; }
        82%    { transform: scaleY(1); opacity: 1; }
        100%   { transform: scaleY(1); opacity: 0; }
      }
      @keyframes wp-fade-loop {
        0%   { opacity: .3; }
        50%  { opacity: 1; }
        100% { opacity: .3; }
      }
      /* An outcome riding the median line, rather than the line alone. */
      @keyframes wp-travel {
        0%   { offset-distance: 0%;   opacity: 0; }
        12%  { opacity: 1; }
        88%  { opacity: 1; }
        100% { offset-distance: 100%; opacity: 0; }
      }
      @keyframes wp-tick-loop {
        0%, 3% { opacity: .07; transform: translateY(3px); }
        22%    { opacity: 1;   transform: none; }
        86%    { opacity: 1;   transform: none; }
        100%   { opacity: .07; transform: translateY(3px); }
      }
      /* A slow drift, so even the settled parts of a motif keep moving. */
      @keyframes wp-drift {
        0%   { transform: translateY(0); }
        50%  { transform: translateY(-6px); }
        100% { transform: translateY(0); }
      }
      /* Swap and the motifs fire continuously for the whole run. Asked for no
         motion, the screen still updates -- it just stops moving to do it. */
      @media (prefers-reduced-motion: reduce) {
        [role="status"] * {
          animation-duration: .01ms !important;
          animation-iteration-count: 1 !important;
          transition-duration: .01ms !important;
        }
      }
      @media (max-width: 860px) {
        [role="status"] > div:nth-child(3) { grid-template-columns: 1fr !important; }
      }
    `}</style>
  );
}
