import type { NextConfig } from "next";

// docs/specs/frontend.md section 7/16: browser calls hit same-origin /api/..., proxied here to
// the real backend. BACKEND_URL is read at the Next.js server (never exposed to the browser --
// never a NEXT_PUBLIC_* variable), so no CORS middleware is needed on the FastAPI side and the
// backend's real URL/port is never visible client-side.
const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${BACKEND_URL}/:path*`,
      },
    ];
  },
};

export default nextConfig;
