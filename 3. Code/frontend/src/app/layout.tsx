import type { Metadata } from "next";
import { Source_Serif_4 } from "next/font/google";
import "./globals.css";
import { Favicon } from "@/components/Favicon";

/* The display face. Headings are the one place this product speaks rather
   than reports, and a transitional serif against the monospace figures is
   what makes a page of numbers read as a document instead of a dashboard.
   Loaded as a variable so `--font-display` in tokens.css can fall back to
   Cambria/Georgia without a component knowing which one it got. */
const serif = Source_Serif_4({
  subsets: ["latin"],
  weight: ["400", "600", "700"],
  style: ["normal", "italic"],
  display: "swap",
  variable: "--font-serif",
});

export const metadata: Metadata = {
  title: "Tokos (τόκος)",
  description: "Tax-aware portfolio transition analysis",
  icons: { icon: "/tokos-mark.png" },
};

/* The theme script in the intake shell sets `data-theme` on <html>
 * before React hydrates, so the server HTML and the client tree differ
 * on exactly that attribute. Suppressing here is the sanctioned fix for
 * a pre-paint theme; it covers this element only, not its children. */
export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className={serif.variable} suppressHydrationWarning>
      <body>
        <Favicon />
        {children}
      </body>
    </html>
  );
}
