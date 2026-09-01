/**
 * Shared helpers for authenticated sync API routes (Bearer SYNC_API_TOKEN).
 */

export function isAuthorized(request, env) {
  const expected = env.SYNC_API_TOKEN;
  if (!expected) {
    return false;
  }

  const header = request.headers.get("Authorization") || "";
  if (!header.startsWith("Bearer ")) {
    return false;
  }

  const provided = header.slice("Bearer ".length).trim();
  return provided.length > 0 && provided === expected;
}

export function jsonResponse(body, status) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}
