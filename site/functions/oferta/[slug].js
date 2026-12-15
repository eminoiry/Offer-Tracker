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
  marketplaceLabel,
  formatDate,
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
  const date = formatDate(offer.created_at);
  const affiliate = escapeHTML(offer.affiliate_url || offer.affiliate_link || "#");
  const img = offer.image_url
    ? `<img src="${escapeHTML(offer.image_url)}" alt="${title}">`
    : "";

  const body = `
${siteHeaderHtml({ href: "/", label: "Ver todas as ofertas" })}
<main class="main" id="main">
  <article>
    <div class="offer-hero">
      <div class="img-wrap">${img}</div>
      <div class="details">
        <span class="mkt-tag">${escapeHTML(mkt)}</span>
        <h1>${title}</h1>
        ${priceHtml}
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
${siteFooterHtml()}`;

  const pageUrl = requestPageUrl(context.request);
  const headExtra = offerOgMetaTags(offer, pageUrl);
  return new Response(htmlPage(offer.title || "Oferta", body, headExtra), {
    headers: { "content-type": "text/html;charset=utf-8" },
  });
}

// ---------------------------------------------------------------------------
// 404 helper
// ---------------------------------------------------------------------------

function notFound() {
  const body = `
${siteHeaderHtml({ href: "/", label: "Voltar" })}
<main class="main" id="main">
  <div class="not-found">
    <h2>Oferta nao encontrada ou expirada</h2>
    <p style="color:var(--muted);margin-bottom:1.5rem">
      Essa oferta pode ter sido removida ou o link esta incorreto.
    </p>
    <a class="btn btn-primary" href="/">Ver ofertas</a>
  </div>
</main>
${siteFooterHtml()}`;

  return new Response(htmlPage("Oferta nao encontrada", body), {
    status: 404,
    headers: { "content-type": "text/html;charset=utf-8" },
  });
}
