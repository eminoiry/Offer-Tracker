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
  return provided.length > 0 && timingSafeEqual(provided, expected);
}

/** Comparação em tempo constante (não vaza, pelo tempo de resposta, quantos caracteres batem). */
export function timingSafeEqual(a, b) {
  const enc = new TextEncoder();
  const x = enc.encode(a);
  const y = enc.encode(b);
  let diff = x.length ^ y.length;
  for (let i = 0; i < Math.max(x.length, y.length); i++) {
    diff |= (x[i] ?? 0) ^ (y[i] ?? 0);
  }
  return diff === 0;
}

export function jsonResponse(body, status) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}
