/**
 * Pages Function — GET /
 *
 * Renders a responsive grid of recent offers read from Cloudflare KV.
 * KV binding: OFFERS_KV (configured in wrangler.toml).
 * KV key: "offers:recent" — JSON array of up to 100 offer objects.
 *
 * Offer shape (NO affiliate_link on the grid — that only appears on the LP):
 *   { slug, marketplace, title, price, image_url, created_at }
 */

import {
  escapeHTML,
  formatPrice,
  marketplaceLabel,
  formatDate,
  htmlPage,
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
         <h2>Nenhuma oferta ainda</h2>
         <p>Volte em breve — estamos buscando as melhores ofertas pra voce!</p>
       </div>`;

  const body = `
<header class="header">
  <h1><span>Ofertas</span> Bat Caverna</h1>
</header>
<main class="main">
  <div class="grid">
    ${cardsHTML}
  </div>
</main>
<footer class="footer">
  Ofertas Bat Caverna &mdash; Shopee &amp; Mercado Livre
</footer>`;

  return new Response(htmlPage("Ofertas", body), {
    headers: { "content-type": "text/html;charset=utf-8" },
  });
}

// ---------------------------------------------------------------------------
// Card HTML for a single offer (grid item)
// ---------------------------------------------------------------------------

function cardHTML(offer) {
  const slug = escapeHTML(offer.slug);
  const title = escapeHTML(offer.title || "Oferta");
  const price = formatPrice(offer.price);
  const mkt = marketplaceLabel(offer.marketplace);
  const date = formatDate(offer.created_at);
  const img = offer.image_url
    ? `<img src="${escapeHTML(offer.image_url)}" alt="${title}" loading="lazy">`
    : `<div style="padding:2rem;color:var(--muted);font-size:.85rem">Sem imagem</div>`;

  return `
  <article class="card">
    <a href="/oferta/${slug}">
      <div class="img-wrap">${img}</div>
      <div class="info">
        <div class="title">${title}</div>
        <div class="meta">
          <span class="price">${price}</span>
          <span class="mkt">${escapeHTML(mkt)}</span>
        </div>
      </div>
    </a>
  </article>`;
}
