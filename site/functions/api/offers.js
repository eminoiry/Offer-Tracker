/**
 * Pages Function — POST /api/offers
 *
 * Authenticated write endpoint: backend homelab pushes new offers into KV.
 * Binding: OFFERS_KV. Secret: SYNC_API_TOKEN (Bearer token, never exposed to frontend).
 */

const REQUIRED_FIELDS = [
  "slug",
  "marketplace",
  "title",
  "price",
  "image_url",
  "affiliate_url",
  "source",
  "created_at",
];

export async function onRequest(context) {
  const { request } = context;

  if (request.method !== "POST") {
    return jsonResponse({ error: "Method not allowed" }, 405);
  }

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

  const validationError = validateOfferPayload(body);
  if (validationError) {
    return jsonResponse({ error: validationError }, 400);
  }

  const offer = normalizeOffer(body);
  const recentEntry = toRecentEntry(offer);

  try {
    const kv = context.env.OFFERS_KV;
    if (!kv) {
      console.error("POST /api/offers: OFFERS_KV binding missing");
      return jsonResponse({ error: "Internal server error" }, 500);
    }

    await kv.put(`offer:${offer.slug}`, JSON.stringify(offer));

    const rawRecent = await kv.get("offers:recent", { type: "json" });
    const recent = Array.isArray(rawRecent) ? rawRecent : [];
    const withoutSlug = recent.filter((item) => item?.slug !== offer.slug);
    withoutSlug.unshift(recentEntry);
    const truncated = withoutSlug.slice(0, 100);

    await kv.put("offers:recent", JSON.stringify(truncated));
  } catch (err) {
    console.error("POST /api/offers: KV write failed", err);
    return jsonResponse({ error: "Internal server error" }, 500);
  }

  return jsonResponse({ ok: true, slug: offer.slug }, 200);
}

function isAuthorized(request, env) {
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

function validateOfferPayload(body) {
  for (const field of REQUIRED_FIELDS) {
    if (!(field in body)) {
      return `Missing required field: ${field}`;
    }
  }

  if (!isNonEmptyString(body.slug)) {
    return "Invalid field: slug must be a non-empty string";
  }
  if (!isNonEmptyString(body.marketplace)) {
    return "Invalid field: marketplace must be a non-empty string";
  }
  if (!isNonEmptyString(body.title)) {
    return "Invalid field: title must be a non-empty string";
  }
  if (!isFiniteNumber(body.price)) {
    return "Invalid field: price must be a number";
  }
  if (typeof body.image_url !== "string") {
    return "Invalid field: image_url must be a string";
  }
  if (!isNonEmptyString(body.affiliate_url)) {
    return "Invalid field: affiliate_url must be a non-empty string";
  }
  if (!isNonEmptyString(body.source)) {
    return "Invalid field: source must be a non-empty string";
  }
  if (!isNonEmptyString(body.created_at)) {
    return "Invalid field: created_at must be a non-empty string";
  }

  if ("original_price" in body && body.original_price != null) {
    if (!isFiniteNumber(body.original_price)) {
      return "Invalid field: original_price must be a number";
    }
  }

  if ("discount_percent" in body && body.discount_percent != null) {
    if (!isFiniteNumber(body.discount_percent)) {
      return "Invalid field: discount_percent must be a number";
    }
  }

  if ("source_url" in body && body.source_url != null) {
    if (typeof body.source_url !== "string") {
      return "Invalid field: source_url must be a string";
    }
  }

  return null;
}

function normalizeOffer(body) {
  const offer = {
    slug: body.slug.trim(),
    marketplace: body.marketplace.trim(),
    title: body.title.trim(),
    price: body.price,
    image_url: body.image_url,
    affiliate_url: body.affiliate_url.trim(),
    source: body.source.trim(),
    created_at: body.created_at.trim(),
  };

  if ("original_price" in body && body.original_price != null) {
    offer.original_price = body.original_price;
  }
  if ("discount_percent" in body && body.discount_percent != null) {
    offer.discount_percent = body.discount_percent;
  }
  if ("source_url" in body && body.source_url != null) {
    offer.source_url = body.source_url;
  }

  return offer;
}

function toRecentEntry(offer) {
  const { affiliate_url, ...rest } = offer;
  return rest;
}

function isNonEmptyString(value) {
  return typeof value === "string" && value.trim().length > 0;
}

function isFiniteNumber(value) {
  return typeof value === "number" && Number.isFinite(value);
}

function jsonResponse(body, status) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}
