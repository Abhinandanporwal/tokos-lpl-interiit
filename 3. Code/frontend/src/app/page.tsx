import type { Metadata } from "next";
import Landing from "@/components/Landing";

/* The landing needs scroll listeners and an IntersectionObserver, so the page
   itself is a client component. A route can only export `metadata` from a
   server component, so this thin server wrapper holds the title and the
   client tree lives in components/Landing.tsx. */
export const metadata: Metadata = {
  title: "Tokos: Is the move worth it?",
  description:
    "Compare a client's current portfolio with any proposal after taxes, exit charges, fees and a thousand retirement paths. Then get a recommendation you can explain.",
};

export default function Page() {
  return <Landing />;
}
