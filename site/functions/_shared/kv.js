/**
 * KV helper — tries Cloudflare KV first, falls back to static JSON files
 * in /_data/ (place seed files in public/_data/ for local dev).
 *
 * In Pages Functions, fetch() with a path-based URL resolves to the same
 * origin's static assets, so /_data/foo.json hits public/_data/foo.json.
 */

/**
 * Get an array of recent offers.
 */
export async function getRecentOffers(context) {
  const { env, request } = context;

  // 1. Try KV
  if (env.OFFERS_KV) {
    try {
      const raw = await env.OFFERS_KV.get("offers:recent", { type: "json" });
      if (Array.isArray(raw) && raw.length > 0) return raw;
    } catch { /* KV failed — try fallback */ }
  }

  // 2. Fallback: static JSON from public/_data/
  try {
    const url = new URL("/_data/offers-recent.json", request.url);
    const resp = await fetch(url);
    if (resp.ok) {
      const data = await resp.json();
      if (Array.isArray(data) && data.length > 0) return data;
    }
  } catch { /* fallback failed too */ }

  return [];
}

/**
 * Get a single offer by slug.
 */
export async function getOfferBySlug(context, slug) {
  const { env, request } = context;

  // 1. Try KV
  if (env.OFFERS_KV) {
    try {
      const offer = await env.OFFERS_KV.get(`offer:${slug}`, { type: "json" });
      if (offer) return offer;
    } catch { /* KV failed */ }
  }

  // 2. Fallback: static JSON from public/_data/offer/<slug>.json
  try {
    const url = new URL(`/_data/offer/${slug}.json`, request.url);
    const resp = await fetch(url);
    if (resp.ok) return await resp.json();
  } catch { /* fallback failed */ }

  return null;
}
