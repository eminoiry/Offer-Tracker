/**
 * Pages Function — GET /oferta/:slug
 *
 * Renders a single-offer landing page with a prominent "Comprar" CTA linking
 * directly to the affiliate URL stored in KV.
 *
 * KV binding: OFFERS_KV (configured in wrangler.toml).
 * KV key: "offer:<slug>" — JSON object with all offer fields including
 *   affiliate_link.
 *
 * IMPORTANT business rule: the "Comprar" <a href> must be a plain link
 * (target="_blank") so the browser records the Referer when navigating to
 * the marketplace.  No server-side redirects, no rel="noreferrer".
 */

import {
  escapeHTML,
  formatPrice,
  marketplaceLabel,
  formatDate,
  htmlPage,
} from "../_shared/render.js";
import { getOfferBySlug } from "../_shared/kv.js";

export async function onRequestGet(context) {
  const slug = context.params.slug;

  if (!slug) {
    return notFound();
  }

  const offer = await getOfferBySlug(context, slug);

  if (!offer) {
    return notFound();
  }

  // Render -----------------------------------------------------------------
  const title = escapeHTML(offer.title || "Oferta");
  const price = formatPrice(offer.price);
  const mkt = marketplaceLabel(offer.marketplace);
  const date = formatDate(offer.created_at);
  const affiliate = escapeHTML(offer.affiliate_url || offer.affiliate_link || "#");
  const img = offer.image_url
    ? `<img src="${escapeHTML(offer.image_url)}" alt="${title}">`
    : "";

  const body = `
<header class="header">
  <h1><span>Ofertas</span> Bat Caverna</h1>
  <a class="sub" href="/">Ver todas as ofertas</a>
</header>
<main class="main">
  <article>
    <div class="offer-hero">
      <div class="img-wrap">${img}</div>
      <div class="details">
        <span class="mkt-tag">${escapeHTML(mkt)}</span>
        <h1>${title}</h1>
        <div class="price-big">${price}</div>
        ${date ? `<p style="color:var(--muted);margin-bottom:1.5rem;font-size:.85rem">Publicado em ${date}</p>` : ""}
        <div class="actions">
          <a class="btn btn-primary" href="${affiliate}" target="_blank" rel="noopener">
            Comprar agora
          </a>
          <a class="btn btn-secondary" href="/">Ver mais ofertas</a>
        </div>
      </div>
    </div>
  </article>
</main>
<footer class="footer">
  Ofertas Bat Caverna &mdash; Shopee &amp; Mercado Livre
</footer>`;

  return new Response(htmlPage(offer.title || "Oferta", body), {
    headers: { "content-type": "text/html;charset=utf-8" },
  });
}

// ---------------------------------------------------------------------------
// 404 helper
// ---------------------------------------------------------------------------

function notFound() {
  const body = `
<header class="header">
  <h1><span>Ofertas</span> Bat Caverna</h1>
  <a class="sub" href="/">Voltar</a>
</header>
<main class="main">
  <div class="not-found">
    <h2>Oferta nao encontrada ou expirada</h2>
    <p style="color:var(--muted);margin-bottom:1.5rem">
      Essa oferta pode ter sido removida ou o link esta incorreto.
    </p>
    <a class="btn btn-primary" href="/">Ver ofertas</a>
  </div>
</main>
<footer class="footer">
  Ofertas Bat Caverna &mdash; Shopee &amp; Mercado Livre
</footer>`;

  return new Response(htmlPage("Oferta nao encontrada", body), {
    status: 404,
    headers: { "content-type": "text/html;charset=utf-8" },
  });
}
