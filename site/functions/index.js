/**
 * Pages Function — GET /
 *
 * Renders a responsive grid of recent offers read from Cloudflare KV.
 * KV binding: OFFERS_KV (configured in wrangler.toml).
 * KV key: "offers:recent" — JSON array of up to 100 offer objects.
 *
 * Offer shape (NO affiliate_url on the grid — that only appears on the LP):
 *   { slug, marketplace, title, price, image_url, created_at }
 */

import {
  escapeHTML,
  formatDiscountBadge,
  marketplaceLabel,
  htmlPage,
  homeOgMetaTags,
  priceDisplayHtml,
  requestPageUrl,
  siteHeaderHtml,
  siteFooterHtml,
} from "./_shared/render.js";
import { getRecentOffers } from "./_shared/kv.js";

export async function onRequestGet(context) {
  let offers = await getRecentOffers(context);

  // Defensive sort: newest first (in case backend didn't sort).
  offers.sort((a, b) => {
    const da = a.created_at || "";
    const db = b.created_at || "";
    return db.localeCompare(da);
  });

  const cardsHTML = offers.length
    ? offers.map(cardHTML).join("\n")
    : `<div class="empty">
         <h2>Nenhuma oferta no momento</h2>
         <p>Volte daqui a pouco: estamos buscando as melhores ofertas para você.</p>
       </div>`;

  const body = `
${siteHeaderHtml()}
<main class="main" id="main">
  <h1 class="sr-only">Ofertas</h1>
  <div class="grid">
    ${cardsHTML}
  </div>
</main>
${siteFooterHtml()}`;

  const headExtra = homeOgMetaTags(requestPageUrl(context.request));
  return new Response(htmlPage("Ofertas", body, headExtra), {
    headers: {
      "content-type": "text/html;charset=utf-8",
      // 1 min no navegador: ofertas mudam algumas vezes ao dia, remoções aparecem logo.
      "cache-control": "public, max-age=60",
    },
  });
}

// ---------------------------------------------------------------------------
// Card HTML for a single offer (grid item)
// ---------------------------------------------------------------------------

function cardHTML(offer) {
  const slug = escapeHTML(offer.slug);
  const title = escapeHTML(offer.title || "Oferta");
  const priceHtml = priceDisplayHtml(offer, { variant: "card", showBadge: false });
  const badge = formatDiscountBadge(offer.discount_percent);
  const mkt = marketplaceLabel(offer.marketplace);
  const img = offer.image_url
    ? `<img src="${escapeHTML(offer.image_url)}" alt="${title}" loading="lazy">`
    : `<div class="no-img">Sem imagem</div>`;

  return `
  <article class="card">
    <a href="/oferta/${slug}">
      <div class="img-wrap">
        ${img}
        ${badge ? `<span class="discount-badge on-img">${escapeHTML(badge)}</span>` : ""}
        <span class="mkt">${escapeHTML(mkt)}</span>
      </div>
      <div class="info">
        <div class="title">${title}</div>
        <div class="meta">${priceHtml}</div>
        <span class="cta">Ver oferta &rarr;</span>
      </div>
    </a>
  </article>`;
}
