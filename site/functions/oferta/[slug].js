/**
 * Pages Function — GET /oferta/:slug
 *
 * Renders a single-offer landing page with a prominent "Comprar" CTA linking
 * directly to the affiliate URL stored in KV.
 *
 * KV binding: OFFERS_KV (configured in wrangler.toml).
 * KV key: "offer:<slug>" — JSON object with all offer fields including
 *   affiliate_url (older entries may still carry affiliate_link).
 *
 * IMPORTANT business rule: the "Comprar" <a href> must be a plain link
 * (target="_blank") so the browser records the Referer when navigating to
 * the marketplace.  No server-side redirects, no rel="noreferrer".
 */

import {
  escapeHTML,
  marketplaceLabel,
  formatDateTime,
  formatPrice,
  htmlPage,
  offerOgMetaTags,
  priceDisplayHtml,
  requestPageUrl,
  siteHeaderHtml,
  siteFooterHtml,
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
  const priceHtml = priceDisplayHtml(offer, { variant: "hero" });
  const mkt = marketplaceLabel(offer.marketplace);
  const inMkt = `${mkt === "Mercado Livre" ? "no" : "na"} ${mkt}`; // "no Mercado Livre" / "na Shopee"
  const date = formatDateTime(offer.created_at);
  const saving = Number(offer.original_price) - Number(offer.price);
  const savingHtml = saving > 0
    ? `<p class="save">Você economiza ${escapeHTML(formatPrice(saving))}</p>`
    : "";
  const affiliate = escapeHTML(offer.affiliate_url || offer.affiliate_link /* legacy */ || "#");
  const img = offer.image_url
    ? `<img src="${escapeHTML(offer.image_url)}" alt="${title}">`
    : "";

  const body = `
${siteHeaderHtml()}
<main class="main" id="main">
  <a class="back" href="/">&larr; Todas as ofertas</a>
  <article>
    <div class="offer-hero">
      <div class="img-wrap">${img}</div>
      <div class="details">
        <h1>${title}</h1>
        <p class="sold-by">Vendido ${escapeHTML(inMkt)}</p>
        <div class="pricebox">
          ${priceHtml}
          ${savingHtml}
        </div>
        <a class="btn btn-primary btn-block" href="${affiliate}" target="_blank" rel="noopener">
          Comprar agora ${escapeHTML(inMkt)} &#8599;
        </a>
        <ul class="trust">
          ${date ? `<li>Oferta encontrada em ${date} (o preço pode mudar na loja)</li>` : ""}
          <li>Você finaliza a compra no site da loja</li>
        </ul>
      </div>
    </div>
  </article>
</main>
${siteFooterHtml()}`;

  const pageUrl = requestPageUrl(context.request);
  const headExtra = offerOgMetaTags(offer, pageUrl);
  return new Response(htmlPage(offer.title || "Oferta", body, headExtra), {
    headers: {
      "content-type": "text/html;charset=utf-8",
      // 1 min no navegador: ofertas mudam algumas vezes ao dia, remoções aparecem logo.
      "cache-control": "public, max-age=60",
    },
  });
}

// ---------------------------------------------------------------------------
// 404 helper
// ---------------------------------------------------------------------------

function notFound() {
  const body = `
${siteHeaderHtml()}
<main class="main" id="main">
  <div class="not-found">
    <h2>Oferta não encontrada ou expirada</h2>
    <p style="color:var(--muted);margin-bottom:1.5rem">
      Essa oferta pode ter sido removida ou o link está incorreto.
    </p>
    <a class="btn btn-primary" href="/">Ver ofertas</a>
  </div>
</main>
${siteFooterHtml()}`;

  return new Response(htmlPage("Oferta não encontrada", body), {
    status: 404,
    headers: { "content-type": "text/html;charset=utf-8" },
  });
}
