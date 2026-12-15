/**
 * KV helper. Erros de leitura são registrados (console.error) e tratados como "sem dados":
 * a home mostra o estado vazio e a página da oferta cai no 404, mas o log do Cloudflare
 * mostra por quê.
 */

/**
 * Get an array of recent offers.
 */
export async function getRecentOffers(context) {
  const { env } = context;
  if (!env.OFFERS_KV) {
    console.error("getRecentOffers: OFFERS_KV binding missing");
    return [];
  }
  try {
    const raw = await env.OFFERS_KV.get("offers:recent", { type: "json" });
    return Array.isArray(raw) ? raw : [];
  } catch (err) {
    console.error("getRecentOffers: KV read failed", err);
    return [];
  }
}

/**
 * Get a single offer by slug.
 */
export async function getOfferBySlug(context, slug) {
  const { env } = context;
  if (!env.OFFERS_KV) {
    console.error("getOfferBySlug: OFFERS_KV binding missing");
    return null;
  }
  try {
    return (await env.OFFERS_KV.get(`offer:${slug}`, { type: "json" })) || null;
  } catch (err) {
    console.error(`getOfferBySlug: KV read failed for slug=${slug}`, err);
    return null;
  }
}
