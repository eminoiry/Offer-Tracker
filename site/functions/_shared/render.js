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
 * @param {{ variant?: 'card' | 'hero' }} [opts]
 */
export function priceDisplayHtml(offer, opts = {}) {
  const variant = opts.variant === "hero" ? "hero" : "card";
  const current = formatPrice(offer.price);
  const originalNum = Number(offer.original_price);
  const hasOriginal =
    Number.isFinite(originalNum) && originalNum > Number(offer.price);
  const badge = formatDiscountBadge(offer.discount_percent);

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

// ---------------------------------------------------------------------------
// Site branding (public Cloudflare Pages only)
// ---------------------------------------------------------------------------

export const SITE_BRAND = "Ofertas Mateus & Evelyn";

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
    <img class="header-logo" src="/favicon.svg" alt="${brandAlt}" width="32" height="32">
    <span class="brand-text">${brandAlt}</span>
  </a>
  ${sub}
</header>`;
}

export function siteFooterHtml() {
  return `
<footer class="footer">
  ${escapeHTML(SITE_BRAND)} &mdash; Shopee &amp; Mercado Livre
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
  <link rel="icon" href="/favicon.svg" type="image/svg+xml">${extra}
  <style>${BASE_CSS}</style>
</head>
<body>
${children}
</body>
</html>`;
}

// ---------------------------------------------------------------------------
// CSS (inlined — no build step)
// ---------------------------------------------------------------------------

const BASE_CSS = `*,*::before,*::after{box-sizing:border-box;margin:0;padding:0}
:root{
  --bg:#0f172a;--surface:#1e293b;--border:#334155;
  --text:#f8fafc;--muted:#94a3b8;--accent:#22d3ee;--accent-hover:#06b6d4;
  --cta:#10b981;--cta-hover:#059669;--radius:12px;
}
body{
  font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;
  background:var(--bg);color:var(--text);
  min-height:100vh;display:flex;flex-direction:column;
}
a{color:var(--accent);text-decoration:none}
a:hover{text-decoration:underline}
.header{
  background:var(--surface);border-bottom:1px solid var(--border);
  padding:1rem 1.5rem;display:flex;align-items:center;justify-content:space-between;
}
.header .brand{
  display:flex;align-items:center;gap:.65rem;color:inherit;text-decoration:none;
}
.header .brand:hover{text-decoration:none}
.header-logo{
  width:32px;height:32px;flex-shrink:0;border-radius:6px;
}
.header .brand-text{font-size:1.25rem;font-weight:700;line-height:1.2}
.header a.sub{font-size:.85rem;color:var(--muted)}
.header a.sub:hover{color:var(--text)}
.main{flex:1;width:100%;max-width:1100px;margin:0 auto;padding:1.5rem}
.footer{text-align:center;padding:1.5rem;color:var(--muted);font-size:.8rem}
.empty{text-align:center;padding:4rem 1rem;color:var(--muted)}
.empty h2{font-size:1.1rem;margin-bottom:.5rem;color:var(--text)}

/* Grid */
.grid{
  display:grid;
  grid-template-columns:repeat(auto-fill,minmax(240px,1fr));
  gap:1rem;
}
.card{
  background:var(--surface);border:1px solid var(--border);
  border-radius:var(--radius);overflow:hidden;
  transition:border-color .15s,transform .15s;
}
.card:hover{border-color:var(--accent);transform:translateY(-2px)}
.card a{display:block;color:inherit;text-decoration:none}
.card .img-wrap{
  aspect-ratio:1/1;background:#000;overflow:hidden;display:flex;
  align-items:center;justify-content:center;
}
.card img{width:100%;height:100%;object-fit:cover}
.card .info{padding:.75rem 1rem}
.card .title{
  font-size:.9rem;font-weight:600;
  display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;
  overflow:hidden;line-height:1.3;min-height:2.34rem;
}
.card .meta{margin-top:.5rem;display:flex;align-items:flex-end;justify-content:space-between;gap:.5rem}
.card .price{font-weight:700;font-size:1rem;color:var(--accent)}
.price-block{display:flex;flex-direction:column;gap:.2rem;min-width:0}
.price-block--hero{gap:.35rem;margin-bottom:1rem}
.price-original{font-size:.8rem;color:var(--muted);line-height:1.2}
.price-original s{text-decoration:line-through;opacity:.85}
.price-row{display:flex;align-items:center;flex-wrap:wrap;gap:.45rem}
.discount-badge{
  font-size:.7rem;font-weight:700;letter-spacing:.03em;
  color:#fff;background:linear-gradient(135deg,#f59e0b,#ef4444);
  padding:2px 8px;border-radius:6px;white-space:nowrap;
}
.card .mkt{
  font-size:.7rem;text-transform:uppercase;letter-spacing:.05em;
  color:var(--muted);background:var(--bg);padding:2px 8px;border-radius:4px;
}

/* Single offer page */
.offer-hero{
  display:flex;gap:2rem;align-items:flex-start;flex-wrap:wrap;
}
.offer-hero .img-wrap{
  flex:0 0 400px;max-width:100%;aspect-ratio:1/1;
  background:#000;border-radius:var(--radius);overflow:hidden;
}
.offer-hero img{width:100%;height:100%;object-fit:cover}
.offer-hero .details{flex:1;min-width:260px}
.offer-hero h1{font-size:1.5rem;line-height:1.3;margin-bottom:.75rem}
.offer-hero .price-big{font-size:2rem;font-weight:800;color:var(--accent);line-height:1.1}
.offer-hero .price-block--hero .price-original{font-size:1rem}
.offer-hero .mkt-tag{
  display:inline-block;font-size:.75rem;text-transform:uppercase;
  letter-spacing:.05em;color:var(--muted);background:var(--surface);
  padding:4px 12px;border-radius:6px;margin-bottom:1.5rem;
}
.btn{
  display:inline-block;padding:.85rem 2rem;border-radius:8px;
  font-weight:700;font-size:1rem;text-align:center;text-decoration:none;
  transition:background .15s;cursor:pointer;border:none;
}
.btn-primary{background:var(--cta);color:#fff}
.btn-primary:hover{background:var(--cta-hover);text-decoration:none}
.btn-secondary{
  background:transparent;color:var(--muted);border:1px solid var(--border);
  margin-left:.75rem;
}
.btn-secondary:hover{border-color:var(--accent);color:var(--text);text-decoration:none}
.actions{display:flex;align-items:center;flex-wrap:wrap;gap:.5rem}

/* 404 */
.not-found{text-align:center;padding:4rem 1rem}
.not-found h2{font-size:1.3rem;margin-bottom:1rem}

@media(max-width:600px){
  .offer-hero{flex-direction:column}
  .offer-hero .img-wrap{flex:none;width:100%}
  .btn-secondary{margin-left:0}
}
`;
