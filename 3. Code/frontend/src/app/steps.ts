import type { Step, StepState } from "@/components/Shell";

/** The four steps, in order. `current` marks which one is active. */
export function steps(current: 1 | 2 | 3 | 4, subs: string[] = []): Step[] {
  const defs = [
    { n: "01", label: "Client Persona", href: "/client/" },
    { n: "02", label: "Current investment", href: "/portfolio/" },
    { n: "03", label: "Proposed", href: "/proposals/" },
    { n: "04", label: "Analysis", href: "/analysis/" },
  ];

  return defs.map((d, i): Step => {
    const idx = i + 1;
    const state: StepState =
      idx < current ? "done" : idx === current ? "now" : "todo";
    return { ...d, state, sub: subs[i] ?? "—" };
  });
}
