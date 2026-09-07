/**
 * Server-side proxy for every browser call to same-origin /api/... (docs/specs/access-control.md
 * section 18). Replaces next.config.ts's header-less rewrites(): the Next.js SERVER attaches the
 * backend credential from a server-only environment variable, so the bearer token never reaches
 * browser JavaScript, localStorage, or sessionStorage, and the browser keeps calling exactly the
 * same same-origin paths it always did.
 *
 * This is a pilot/development mechanism, not a login system: one credential authenticates the
 * whole UI deployment as one actor (its credential's actor_id). Per-user identity is not built.
 *
 * Nothing here interprets, caches, or rewrites the response -- status, body bytes, content type,
 * Content-Disposition (export downloads) and Correlation-ID pass through unchanged.
 */

export const dynamic = "force-dynamic";

const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";
const TOKEN_ENV_VAR = "DISPATCH_API_BEARER_TOKEN";

/** Request headers forwarded to the backend. Everything else (cookies, browser identity
 * headers) is dropped: the backend authenticates the proxy, not the browser. */
const FORWARDED_REQUEST_HEADERS = ["content-type", "idempotency-key", "correlation-id", "accept"];
/** Response headers forwarded back to the browser. */
const FORWARDED_RESPONSE_HEADERS = [
  "content-type",
  "content-disposition",
  "correlation-id",
  "www-authenticate",
];

interface RouteContext {
  params: Promise<{ path: string[] }>;
}

function misconfigured(correlationId: string): Response {
  const body = {
    error: {
      code: "UI_API_CREDENTIAL_NOT_CONFIGURED",
      message:
        "The operator UI has no API credential configured (server environment DISPATCH_API_BEARER_TOKEN).",
      correlation_id: correlationId,
      details: null,
    },
  };
  return new Response(JSON.stringify(body), {
    status: 503,
    headers: { "content-type": "application/json", "correlation-id": correlationId },
  });
}

async function proxy(request: Request, context: RouteContext): Promise<Response> {
  const { path } = await context.params;
  const correlationId = request.headers.get("correlation-id") ?? crypto.randomUUID();
  const token = process.env[TOKEN_ENV_VAR];
  if (!token || !token.trim()) {
    return misconfigured(correlationId);
  }

  const incoming = new URL(request.url);
  const target = new URL(`${BACKEND_URL.replace(/\/$/, "")}/${path.map(encodeURIComponent).join("/")}`);
  target.search = incoming.search;

  const headers = new Headers();
  for (const name of FORWARDED_REQUEST_HEADERS) {
    const value = request.headers.get(name);
    if (value !== null) headers.set(name, value);
  }
  headers.set("authorization", `Bearer ${token.trim()}`);
  headers.set("correlation-id", correlationId);

  const hasBody = request.method !== "GET" && request.method !== "HEAD";
  const upstream = await fetch(target, {
    method: request.method,
    headers,
    body: hasBody ? request.body : undefined,
    // Required by the fetch spec when streaming a request body.
    ...(hasBody ? { duplex: "half" as const } : {}),
    redirect: "manual",
    cache: "no-store",
  });

  const responseHeaders = new Headers();
  for (const name of FORWARDED_RESPONSE_HEADERS) {
    const value = upstream.headers.get(name);
    if (value !== null) responseHeaders.set(name, value);
  }
  return new Response(upstream.body, { status: upstream.status, headers: responseHeaders });
}

export async function GET(request: Request, context: RouteContext): Promise<Response> {
  return proxy(request, context);
}

export async function POST(request: Request, context: RouteContext): Promise<Response> {
  return proxy(request, context);
}
