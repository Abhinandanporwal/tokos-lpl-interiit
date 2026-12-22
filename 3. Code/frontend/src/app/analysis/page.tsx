import type { Metadata } from "next";
import AnalysisPage from "@/components/dash/AnalysisPage";

export const metadata: Metadata = {
  title: "Tokos: Analysis",
  description:
    "Current against every proposal, after tax, exit charges and fees: wealth by age, whether the money lasts, what the switch costs and when it pays back.",
};

export default function Page() {
  return <AnalysisPage />;
}
