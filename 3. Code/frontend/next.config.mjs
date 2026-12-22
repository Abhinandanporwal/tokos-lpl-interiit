/** @type {import('next').NextConfig} */
const nextConfig = {
  // Static export: `next build` writes a plain folder to ./out
  // FastAPI serves that folder, so there is no Node process in production.
  output: "export",

  // Required with `output: export` — there is no server to optimise images.
  images: { unoptimized: true },

  // Saner URLs on static hosts (/analysis/ instead of /analysis).
  trailingSlash: true,

  // A build can be pointed at its own folders so it does not fight a running
  // `npm run dev` over ./.next and ./out. Unset in normal use.
  ...(process.env.NEXT_DIST_DIR ? { distDir: process.env.NEXT_DIST_DIR } : {}),
};

export default nextConfig;
