/**
 * Pages Function — POST /api/offers/remove
 *
 * Remove offers from homepage grid and/or individual LP keys in KV.
 */

import { isAuthorized, jsonResponse } from "../../_shared/sync_api.js";

export async function onRequestPost(context) {
  const { request } = context;

  if (!isAuthorized(request, context.env)) {
    return jsonResponse({ error: "Unauthorized" }, 401);
  }

  let body;
  try {
    body = await request.json();
  } catch {
    return jsonResponse({ error: "Invalid JSON body" }, 400);
  }

  if (!body || typeof body !== "object" || Array.isArray(body)) {
    return jsonResponse({ error: "Invalid JSON body" }, 400);
  }

  const slugs = body.slugs;
  const removeFromHomepage = body.remove_from_homepage === true;
  const removeLp = body.remove_lp === true;

  if (!Array.isArray(slugs) || slugs.length === 0) {
    return jsonResponse({ error: "Invalid field: slugs must be a non-empty array" }, 400);
  }

  if (!removeFromHomepage && !removeLp) {
    return jsonResponse(
      { error: "At least one of remove_from_homepage or remove_lp must be true" },
      400,
    );
  }

  const normalizedSlugs = slugs
    .filter((s) => typeof s === "string" && s.trim().length > 0)
    .map((s) => s.trim());

  if (normalizedSlugs.length === 0) {
    return jsonResponse({ error: "Invalid field: slugs must contain non-empty strings" }, 400);
  }

  const slugSet = new Set(normalizedSlugs);
  const removedHomepage = [];
  const removedLp = [];

  try {
    const kv = context.env.OFFERS_KV;
    if (!kv) {
      console.error("POST /api/offers/remove: OFFERS_KV binding missing");
      return jsonResponse({ error: "Internal server error" }, 500);
    }

    if (removeFromHomepage) {
      const rawRecent = await kv.get("offers:recent", { type: "json" });
      const recent = Array.isArray(rawRecent) ? rawRecent : [];
      const filtered = recent.filter((item) => {
        const slug = item?.slug;
        if (slug && slugSet.has(slug)) {
          removedHomepage.push(slug);
          return false;
        }
        return true;
      });
      if (removedHomepage.length > 0) {
        await kv.put("offers:recent", JSON.stringify(filtered));
      }
    }

    if (removeLp) {
      for (const slug of normalizedSlugs) {
        const key = `offer:${slug}`;
        const exists = await kv.get(key);
        if (exists !== null) {
          await kv.delete(key);
          removedLp.push(slug);
        }
      }
    }
  } catch (err) {
    console.error("POST /api/offers/remove: KV operation failed", err);
    return jsonResponse({ error: "Internal server error" }, 500);
  }

  return jsonResponse(
    {
      ok: true,
      removed: {
        homepage: removedHomepage,
        lp: removedLp,
      },
    },
    200,
  );
}
