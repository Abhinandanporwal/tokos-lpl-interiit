import type { Metadata } from "next";
import AboutClient from "./AboutClient";

/* About us · Team TOKOS.

   The mock-up's `about.html` ported as it was drawn: the markup and the four
   interactions are in AboutClient, the design in styles/about-tokos.css.
   This file carries only the metadata, which a client component cannot
   export.

   It replaces an earlier About page written from what the application does.
   That one is gone on purpose -- this is the team's own page, and two About
   pages saying different things would be worse than either alone.

   Reached by clicking the logo from anywhere in the app. */

export const metadata: Metadata = {
  title: "About us · Team TOKOS",
  description:
    "Team TOKOS built Tokos for LPL Financial's Advisor Investment Transition problem at Inter IIT Tech Meet 15.0. What our name and mark mean, and why they fit the work.",
};

export default function Page() {
  return <AboutClient />;
}
