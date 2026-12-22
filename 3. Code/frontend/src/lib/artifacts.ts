/* ---------------------------------------------------------------------------
   Reading a run's artifacts, and saying honestly what came back.

   The analysis page used to fetch eight files with `getArtifact(...).catch(
   () => null)`. That one `catch` flattened five different outcomes into the
   same `null`:

     - the engines are still working            (409 run_not_complete)
     - this run never produced that file         (404 artifact missing)
     - there is no such run                      (404 no such run)
     - the request never arrived                 (network, 5xx)
     - the file arrived and is not what we expect (200, wrong shape)

   Only the first is worth waiting for, only the third is fatal, and the last
   one is the dangerous one: a 200 carrying an HTML error page or a truncated
   object used to be handed straight to `adapt()` as if it were a comparison.

   So every read is classified, and the classification travels with the data.
   A panel can then say WHY it is empty rather than just being empty.
--------------------------------------------------------------------------- */

import { ApiError, getArtifact } from "./api";
import type {
  RawArtifacts, RawCandidate, RawComparison, RawDecision, RawManifest,
  RawPlan, RawProjection,
} from "./adapt";
import type { Persona } from "./proposal-contract";

export type ArtifactState =
  /** Read, and it is the shape we expect. */
  | "ok"
  /** The run has not finished; the file is coming. */
  | "pending"
  /** The run finished and never wrote this file. */
  | "missing"
  /** The server has no run with this id. */
  | "unknown-run"
  /** The request failed: no network, a 5xx, a timeout. */
  | "failed"
  /** 200, but the body is not the shape this file is supposed to have. */
  | "invalid";

export type ArtifactRead<T> = {
  name: string;
  state: ArtifactState;
  data: T | null;
  /** The server's own sentence, or ours for a shape failure. Never shown raw
   *  to a client, but it is what an adviser needs when a run looks wrong. */
  detail?: string;
};

export type ArtifactSet = {
  comparison: ArtifactRead<RawComparison>;
  decision: ArtifactRead<RawDecision>;
  candidates: ArtifactRead<RawCandidate[]>;
  projection: ArtifactRead<RawProjection>;
  plan: ArtifactRead<RawPlan>;
  manifest: ArtifactRead<RawManifest>;
  persona: ArtifactRead<Persona>;
};

export const ARTIFACT_ORDER: (keyof ArtifactSet)[] = [
  "comparison", "decision", "candidates", "projection", "plan", "manifest", "persona",
];

/* ---------------------------------------------------------------------------
   Shape guards.

   Deliberately shallow. The point is not to validate the engine's contract --
   `adapt()` already tolerates every field being absent -- it is to catch a
   body that is not the artifact at all: an HTML error page, a JSON `null`, an
   object where an array belongs. Anything deeper would duplicate the
   adapter's own tolerance and break runs that predate a field.
--------------------------------------------------------------------------- */

const isObj = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);

type Guard = (v: unknown) => string | null;

const ok: Guard = () => null;

const GUARD: Record<keyof ArtifactSet, Guard> = {
  comparison: (v) =>
    !isObj(v) ? "not an object"
      : !Array.isArray(v.scorecard) ? "no scorecard array"
        : null,
  decision: (v) => (isObj(v) ? null : "not an object"),
  candidates: (v) => (Array.isArray(v) ? null : "not an array"),
  projection: (v) => (isObj(v) ? null : "not an object"),
  plan: (v) => (isObj(v) ? null : "not an object"),
  manifest: (v) => (isObj(v) ? null : "not an object"),
  persona: ok,
};

const FILE: Record<keyof ArtifactSet, string> = {
  comparison: "comparison.json",
  decision: "decision.json",
  candidates: "candidates.json",
  projection: "projection.json",
  plan: "plan.json",
  manifest: "manifest.json",
  persona: "persona.json",
};

/** Turn whatever `getArtifact` threw into one of the six states. */
function classify(e: unknown): { state: ArtifactState; detail: string } {
  if (e instanceof ApiError) {
    // 409 is the server saying "not yet", and it is the only answer worth
    // waiting on.
    if (e.status === 409 || e.code === "run_not_complete") {
      return { state: "pending", detail: e.message };
    }
    if (e.status === 404) {
      // Two different 404s share a code; the server tells them apart by which
      // params it sends back.
      const unknownRun = "run_id" in (e.params ?? {});
      return { state: unknownRun ? "unknown-run" : "missing", detail: e.message };
    }
    return { state: "failed", detail: `${e.code}: ${e.message}` };
  }
  if (e instanceof DOMException && e.name === "AbortError") {
    return { state: "failed", detail: "cancelled" };
  }
  return { state: "failed", detail: e instanceof Error ? e.message : String(e) };
}

async function read<K extends keyof ArtifactSet>(
  runId: string,
  key: K,
  signal?: AbortSignal,
): Promise<ArtifactRead<unknown>> {
  const name = FILE[key];
  try {
    const data = await getArtifact<unknown>(runId, name, signal);
    const bad = GUARD[key](data);
    if (bad) return { name, state: "invalid", data: null, detail: bad };
    return { name, state: "ok", data };
  } catch (e) {
    const { state, detail } = classify(e);
    return { name, state, data: null, detail };
  }
}

/**
 * Every artifact this page reads, in one round trip's worth of parallel
 * requests. Nothing throws: a caller inspects `comparison.state` to decide
 * whether to render, to wait, or to explain.
 *
 * `portfolios.json` is deliberately absent. It is ~97 KB of per-candidate
 * holdings that only a row expansion needs, so it is fetched on demand by
 * `getPortfolios` below.
 */
export async function loadArtifacts(runId: string, signal?: AbortSignal): Promise<ArtifactSet> {
  const reads = await Promise.all(
    ARTIFACT_ORDER.map((k) => read(runId, k, signal)),
  );
  const out = {} as ArtifactSet;
  ARTIFACT_ORDER.forEach((k, i) => {
    // Each read was produced by this file's own `read()` against the same key,
    // so the payload type is the one `ArtifactSet` declares for it.
    (out as Record<string, ArtifactRead<unknown>>)[k] = reads[i];
  });
  return out;
}

/** The adapter's input, built from the reads that succeeded. */
export function toRaw(set: ArtifactSet): RawArtifacts | null {
  if (set.comparison.state !== "ok" || !set.comparison.data) return null;
  return {
    comparison: set.comparison.data,
    decision: set.decision.data,
    candidates: set.candidates.data,
    projection: set.projection.data,
    plan: set.plan.data,
    manifest: set.manifest.data,
    persona: set.persona.data,
  };
}

/** The files this run could not supply, as a sentence fragment per file. */
export function shortfalls(set: ArtifactSet): string[] {
  return ARTIFACT_ORDER.filter((k) => set[k].state !== "ok").map((k) => {
    const r = set[k];
    const why =
      r.state === "missing" ? "this run did not produce it"
        : r.state === "pending" ? "still being written"
          : r.state === "invalid" ? `not the expected shape (${r.detail})`
            : r.state === "unknown-run" ? "no such run"
              : `could not be read (${r.detail ?? "unknown"})`;
    return `${r.name}: ${why}`;
  });
}

/* ---------------------------------------------------------------------------
   portfolios.json, on demand.

   It holds the full holdings list for every candidate, keyed C00..C10 --
   `plan.json` carries them for the chosen one only. So this is the only
   source for the holdings of a row the client did not pick, and it is fetched
   when such a row is expanded rather than with the other seven.
--------------------------------------------------------------------------- */

export type RawHolding = {
  account?: string;
  label?: string;
  name?: string;
  sleeve?: string;
  ticker?: string;
  units?: number | string | null;
  value?: { value?: string | number | null; tier?: number | null } | number | string | null;
};

export type RawPortfolios = Record<string, { holdings?: RawHolding[] } | undefined>;

export async function getPortfolios(runId: string, signal?: AbortSignal): Promise<ArtifactRead<RawPortfolios>> {
  const name = "portfolios.json";
  try {
    const data = await getArtifact<unknown>(runId, name, signal);
    if (!isObj(data)) return { name, state: "invalid", data: null, detail: "not an object" };
    return { name, state: "ok", data: data as RawPortfolios };
  } catch (e) {
    const { state, detail } = classify(e);
    return { name, state, data: null, detail };
  }
}
