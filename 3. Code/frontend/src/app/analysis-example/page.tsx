import type { Metadata } from "next";
import AnalysisPage from "@/components/dash/AnalysisPage";

/* The sample dashboard.

   /analysis renders whichever run `?run=` names, so a visitor who has not run
   anything gets "No run selected" -- which is what the landing page's "See a
   sample" used to lead to. This route is the same dashboard pinned to one
   finished run whose artifacts are committed under `public/sample/`, so it
   renders with no API, no engines and no prior session: a static page a
   reviewer can open first and a demo that cannot break.

   It is the real component reading real artifacts through the real adapter,
   not a mock-up -- including the places the engine could not compute a figure
   and the page says so. */

export const metadata: Metadata = {
  title: "Tokos: Sample analysis",
  description:
    "A finished analysis for a synthetic client: current against every proposal, after tax, exit charges and fees.",
};

export default function Page() {
  return <AnalysisPage run="sample" />;
}
