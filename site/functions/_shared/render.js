/**
 * Shared rendering helpers for Cloudflare Pages Functions.
 * Imported by index.js and oferta/[slug].js via relative path.
 *
 * IMPORTANT: These functions are used to build the response body as a string
 * and returned as a Response with text/html content type.  Pages Functions
 * do not have a bundler — this is plain ES module JavaScript running on the
 * Cloudflare Workers runtime.
 */

// ---------------------------------------------------------------------------
// HTML safety
// ---------------------------------------------------------------------------

/** Escape a string for safe interpolation inside HTML text / attributes. */
export function escapeHTML(str) {
  if (str == null) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

// ---------------------------------------------------------------------------
// Formatting
// ---------------------------------------------------------------------------

/** Format a number as Brazilian Real: R$ 1.234,56 */
export function formatPrice(value) {
  const num = Number(value);
  if (!Number.isFinite(num)) return "R$ --";
  return num.toLocaleString("pt-BR", {
    style: "currency",
    currency: "BRL",
  });
}

/** Integer discount label for badges (e.g. 59.7 → 60). */
export function formatDiscountBadge(value) {
  const num = Number(value);
  if (!Number.isFinite(num) || num <= 0) return "";
  return `${Math.round(num)}% OFF`;
}

/**
 * Price block with optional strikethrough + discount badge (grid card or LP).
 * @param {object} offer — needs price; optional original_price, discount_percent
 * @param {{ variant?: 'card' | 'hero', showBadge?: boolean }} [opts] — showBadge=false omits the discount pill (the grid shows it over the photo)
 */
export function priceDisplayHtml(offer, opts = {}) {
  const showBadge = opts.showBadge !== false;
  const variant = opts.variant === "hero" ? "hero" : "card";
  const current = formatPrice(offer.price);
  const originalNum = Number(offer.original_price);
  const hasOriginal =
    Number.isFinite(originalNum) && originalNum > Number(offer.price);
  const badge = showBadge ? formatDiscountBadge(offer.discount_percent) : "";

  if (!hasOriginal) {
    const cls = variant === "hero" ? "price-big" : "price";
    return `<div class="price-block"><span class="${cls}">${escapeHTML(current)}</span></div>`;
  }

  const original = formatPrice(originalNum);
  const blockClass =
    variant === "hero" ? "price-block price-block--hero" : "price-block";
  const currentClass = variant === "hero" ? "price-big" : "price";

  const badgeHtml = badge
    ? `<span class="discount-badge">${escapeHTML(badge)}</span>`
    : "";

  return `<div class="${blockClass}">
  <div class="price-original"><s>${escapeHTML(original)}</s></div>
  <div class="price-row">
    <span class="${currentClass}">${escapeHTML(current)}</span>
    ${badgeHtml}
  </div>
</div>`;
}

/**
 * Build escaped <meta> tags from { name?, property?, content } objects.
 */
export function metaTagsHtml(tags) {
  if (!Array.isArray(tags) || !tags.length) return "";
  return tags
    .filter((t) => t && (t.name || t.property) && t.content != null && t.content !== "")
    .map((t) => {
      const content = escapeHTML(String(t.content));
      if (t.property) {
        return `  <meta property="${escapeHTML(t.property)}" content="${content}">`;
      }
      return `  <meta name="${escapeHTML(t.name)}" content="${content}">`;
    })
    .join("\n");
}

/** Open Graph + Twitter Card tags for an offer landing page. */
export function offerOgMetaTags(offer, pageUrl) {
  const title = offer.title || "Oferta";
  const priceStr = formatPrice(offer.price);
  const badge = formatDiscountBadge(offer.discount_percent);
  const description = badge ? `${priceStr} — ${badge}` : priceStr;
  const image = offer.image_url ? String(offer.image_url) : "";
  const url = pageUrl || "";

  const tags = [
    { property: "og:type", content: "product" },
    { property: "og:title", content: title },
    { property: "og:description", content: description },
    { name: "twitter:card", content: image ? "summary_large_image" : "summary" },
    { name: "twitter:title", content: title },
    { name: "twitter:description", content: description },
  ];
  if (image) {
    tags.push({ property: "og:image", content: image });
    tags.push({ name: "twitter:image", content: image });
  }
  if (url) {
    tags.push({ property: "og:url", content: url });
  }
  return metaTagsHtml(tags);
}

/** Generic Open Graph tags for the home page. */
export function homeOgMetaTags(pageUrl) {
  const description =
    "As melhores ofertas Shopee e Mercado Livre, atualizadas automaticamente.";
  const tags = [
    { property: "og:type", content: "website" },
    { property: "og:title", content: SITE_BRAND },
    { property: "og:description", content: description },
    { name: "twitter:card", content: "summary" },
    { name: "twitter:title", content: SITE_BRAND },
    { name: "twitter:description", content: description },
  ];
  if (pageUrl) {
    tags.push({ property: "og:url", content: pageUrl });
  }
  return metaTagsHtml(tags);
}

/** Absolute page URL from the incoming request (for og:url). */
export function requestPageUrl(request) {
  try {
    return new URL(request.url).href;
  } catch {
    return "";
  }
}

/**
 * Return a human-friendly relative marketplace label.
 * Accepts the raw marketplace string stored in KV (e.g. "shopee",
 * "mercadolivre") and returns a display-friendly name.
 */
export function marketplaceLabel(slug) {
  const map = { shopee: "Shopee", mercadolivre: "Mercado Livre" };
  return map[slug] || slug;
}

/** Format an ISO-8601 timestamp as DD/MM/YYYY. */
export function formatDate(iso) {
  if (!iso) return "";
  try {
    const d = new Date(iso);
    return d.toLocaleDateString("pt-BR");
  } catch {
    return iso;
  }
}

/** Format an ISO-8601 timestamp as "DD/MM/YYYY às HH:MM" in Brasília time. */
export function formatDateTime(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const parts = new Intl.DateTimeFormat("pt-BR", {
    timeZone: "America/Sao_Paulo",
    day: "2-digit", month: "2-digit", year: "numeric",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  }).formatToParts(d);
  const p = Object.fromEntries(parts.map((x) => [x.type, x.value]));
  return `${p.day}/${p.month}/${p.year} às ${p.hour}:${p.minute}`;
}

// ---------------------------------------------------------------------------
// Site branding (public Cloudflare Pages only)
// ---------------------------------------------------------------------------

export const SITE_BRAND = "Ofertas Mateus & Evelyn";

/** Cache-busting do /site.css: subir este número a cada mudança no CSS. */
const SITE_CSS_VERSION = 5;

/**
 * Shared page header. Optional `subLink`: { href, label } for right-side nav.
 */
export function siteHeaderHtml(subLink) {
  const sub = subLink
    ? `<a class="sub" href="${escapeHTML(subLink.href)}">${escapeHTML(subLink.label)}</a>`
    : "";
  const brandAlt = escapeHTML(SITE_BRAND);
  return `
<header class="header">
  <a class="brand" href="/">
    <img class="header-logo" src="/favicon.png" alt="" width="32" height="32">
    <span class="brand-text">${brandAlt}</span>
  </a>
  ${sub}
</header>`;
}

export function siteFooterHtml() {
  return `
<footer class="footer">
  ${escapeHTML(SITE_BRAND)}. Participamos de programas de afiliados da Shopee e do Mercado Livre e podemos ganhar comissão pelas compras feitas pelos links.
</footer>`;
}

// ---------------------------------------------------------------------------
// Template parts — header / footer (shared across every page)
// ---------------------------------------------------------------------------

/**
 * Full HTML document wrapper.  `children` is the inner HTML string that will
 * be placed between header and footer.
 * @param {string} [headExtra] — extra <meta> / <link> lines (already safe or from metaTagsHtml)
 */
export function htmlPage(title, children, headExtra = "") {
  const extra = headExtra ? `\n${headExtra}` : "";
  return `<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>${escapeHTML(title)} — ${escapeHTML(SITE_BRAND)}</title>
  <link rel="icon" href="/favicon.png" type="image/png">
  <link rel="apple-touch-icon" href="/apple-touch-icon.png">
  <link rel="stylesheet" href="/site.css?v=${SITE_CSS_VERSION}">${extra}
</head>
<body>
<a class="skip" href="#main">Pular para o conteúdo</a>
${children}
</body>
</html>`;
}
