/**
 * List offers from KV for admin GET /api/offers.
 *
 * Optimized: reads offers:recent once, lists offer:* keys without per-key get
 * for homepage items; only fetches LP-only orphans in parallel batches.
 */

const LP_GET_BATCH_SIZE = 10;

/**
 * @param {import("@cloudflare/workers-types").KVNamespace} kv
 * @returns {Promise<Array<{
 *   slug: string;
 *   title: string;
 *   price: number | null;
 *   marketplace: string;
 *   created_at: string;
 *   on_homepage: boolean;
 *   has_lp: boolean;
 * }>>}
 */
export async function listSiteOffers(kv) {
  const bySlug = new Map();

  const rawRecent = await kv.get("offers:recent", { type: "json" });
  const recent = Array.isArray(rawRecent) ? rawRecent : [];
  for (const item of recent) {
    if (!item?.slug) {
      continue;
    }
    bySlug.set(item.slug, {
      slug: item.slug,
      title: item.title || item.slug,
      price: item.price ?? null,
      marketplace: item.marketplace || "",
      created_at: item.created_at || "",
      on_homepage: true,
      has_lp: false,
    });
  }

  const lpSlugs = new Set();
  let cursor = undefined;
  do {
    const listResult = await kv.list({ prefix: "offer:", cursor });
    for (const key of listResult.keys) {
      const slug = key.name.replace(/^offer:/, "");
      if (slug) {
        lpSlugs.add(slug);
      }
    }
    cursor = listResult.list_complete ? undefined : listResult.cursor;
  } while (cursor);

  for (const slug of lpSlugs) {
    const existing = bySlug.get(slug);
    if (existing) {
      existing.has_lp = true;
      continue;
    }
    bySlug.set(slug, {
      slug,
      title: slug,
      price: null,
      marketplace: "",
      created_at: "",
      on_homepage: false,
      has_lp: true,
    });
  }

  const orphanSlugs = [...lpSlugs].filter((slug) => !bySlug.get(slug)?.on_homepage);
  for (let i = 0; i < orphanSlugs.length; i += LP_GET_BATCH_SIZE) {
    const batch = orphanSlugs.slice(i, i + LP_GET_BATCH_SIZE);
    await Promise.all(
      batch.map(async (slug) => {
        const raw = await kv.get(`offer:${slug}`, { type: "json" });
        if (!raw || typeof raw !== "object") {
          return;
        }
        const entry = bySlug.get(slug);
        if (!entry) {
          return;
        }
        if (raw.title) {
          entry.title = raw.title;
        }
        if (raw.price != null) {
          entry.price = raw.price;
        }
        if (raw.marketplace) {
          entry.marketplace = raw.marketplace;
        }
        if (raw.created_at) {
          entry.created_at = raw.created_at;
        }
      }),
    );
  }

  const offers = Array.from(bySlug.values());
  offers.sort((a, b) => {
    const ta = a.created_at || "";
    const tb = b.created_at || "";
    return tb.localeCompare(ta);
  });
  return offers;
}
