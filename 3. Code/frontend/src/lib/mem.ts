"use client";

/* ---------------------------------------------------------------------------
   Step memory for the intake flow.

   Steps 1-3 (client, current portfolio, proposals) are filled in on separate
   routes, and each step needs what the previous ones produced. Moving between
   them is client-side navigation, so an in-memory object would be enough for
   Continue and Back -- and for a long time that was the whole design, on the
   argument that a demo should start clean.

   It was wrong in practice. The work was held per tab: a reload, a typed URL,
   or opening step 3 in a second tab threw away a fully entered client and
   portfolio and sent the adviser back to step 1 with no way to recover it.
   That is minutes of retyping for no benefit anybody asked for.

   So the record is now kept in localStorage, as JSON, under a versioned key.
   It survives reloads, new tabs and closing the browser, and it is handed to
   the next step exactly as the previous step left it. `clearAll()` is the way
   to start clean, and it is deliberate rather than accidental.

   PRIVACY: this is client data sitting in the browser profile until it is
   cleared. On a shared machine, finish with "Start again".

   The in-memory `slots` object stays in front of storage so repeated reads in
   one render do not re-parse JSON.
--------------------------------------------------------------------------- */

const slots: Record<string, unknown> = {};

/* WEB-50. Memory-only was a deliberate choice for a clean demo, but a
   refresh lost a half-entered client with no warning. sessionStorage keeps it
   for the tab and still clears when the browser closes, so the demo starts
   clean without the advisor losing work to a stray reload. */
/* The shape of what we store changes as the form grows -- exposure_class and
   the annuity terms were added after this existed. Before sessionStorage,
   every reload started clean and a shape change could not bite. Now it can:
   a CI saved yesterday has no exposure_class, the new rule refuses it, and
   Continue sits disabled over a portfolio the advisor cannot see a fault in.
   Bumping this discards everything older, which is the right answer -- the
   old record cannot satisfy rules written after it. */
const SHAPE = "v2";

function store(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null;                 // private mode, or storage disabled
  }
}

/** The previous per-tab store. Read once, to carry a half-finished session
 *  across the change rather than discarding work on the deploy that fixes
 *  exactly that problem. */
function legacyStore(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.sessionStorage;
  } catch {
    return null;
  }
}

export function memGet<T>(key: string): T | null {
  if (key in slots) return slots[key] as T;
  const k = `${SHAPE}:${key}`;
  let raw = store()?.getItem(k);
  if (!raw) {
    /* Nothing in the durable store yet. A tab open across the switch still
       has its old per-tab copy, so adopt it and write it through. */
    const old = legacyStore()?.getItem(k);
    if (old) {
      raw = old;
      try { store()?.setItem(k, old); } catch { /* quota: in-memory still works */ }
    }
  }
  if (!raw) return null;
  try {
    const value = JSON.parse(raw) as T;
    slots[key] = value;                      // warm the in-memory copy
    return value;
  } catch {
    return null;                             // corrupt entry: start clean
  }
}

export function memSet<T>(key: string, value: T) {
  slots[key] = value;
  try {
    store()?.setItem(`${SHAPE}:${key}`, JSON.stringify(value));
  } catch {
    // Quota or private mode. The in-memory copy still works for this session.
  }
}

export function memClear(key: string) {
  delete slots[key];
  try {
    store()?.removeItem(`${SHAPE}:${key}`);
    legacyStore()?.removeItem(`${SHAPE}:${key}`);
  } catch {
    /* nothing to undo */
  }
}

/** Drop everything this module holds. The only intended way to start clean
 *  now that a reload no longer does it by accident. */
export function memClearAll() {
  for (const k of Object.keys(slots)) delete slots[k];
  for (const s of [store(), legacyStore()]) {
    if (!s) continue;
    try {
      const doomed: string[] = [];
      for (let i = 0; i < s.length; i++) {
        const k = s.key(i);
        if (k && k.startsWith(`${SHAPE}:`)) doomed.push(k);
      }
      doomed.forEach((k) => s.removeItem(k));
    } catch {
      /* storage unavailable: the in-memory slots are already cleared */
    }
  }
}

/* Earlier builds wrote these to localStorage. Nothing reads them now, so drop
   them once on load rather than leaving a stale client parked in the browser. */
if (typeof window !== "undefined") {
  for (const k of ["na.persona.draft", "na.ci.accounts", "na.pi.proposals"]) {
    localStorage.removeItem(k);
  }
}
