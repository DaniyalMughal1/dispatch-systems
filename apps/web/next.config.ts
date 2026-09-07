import type { NextConfig } from "next";

// docs/specs/access-control.md section 18: browser calls hit same-origin /api/..., served by the
// route handler at src/app/api/[...path]/route.ts, which forwards them to BACKEND_URL with the
// server-only API credential attached. The previous header-less rewrites() proxy was removed
// deliberately: it would have forwarded unauthenticated requests. BACKEND_URL and
// DISPATCH_API_BEARER_TOKEN are read at the Next.js server only (never NEXT_PUBLIC_*), so the
// backend's real URL and the credential are never visible client-side.
const nextConfig: NextConfig = {};

export default nextConfig;
