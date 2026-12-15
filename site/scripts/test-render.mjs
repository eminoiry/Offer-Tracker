/**
 * Smoke tests for site/functions/_shared/render.js (run: node scripts/test-render.mjs)
 */
import {
  escapeHTML,
  htmlPage,
  priceDisplayHtml,
  offerOgMetaTags,
  homeOgMetaTags,
  metaTagsHtml,
  siteHeaderHtml,
  formatDateTime,
} from "../functions/_shared/render.js";

function assert(cond, msg) {
  if (!cond) throw new Error(msg);
}

const withDiscount = {
  title: "Fone Bluetooth",
  price: 49.9,
  original_price: 120,
  discount_percent: 58.4,
  image_url: "https://example.com/img.jpg",
};

const plain = { title: "Cabo USB", price: 19.9 };

// Strikethrough + badge
const cardHtml = priceDisplayHtml(withDiscount, { variant: "card" });
assert(cardHtml.includes("<s>"), "card: missing strikethrough");
assert(cardHtml.includes("58% OFF"), "card: missing discount badge");
assert(cardHtml.includes("R$"), "card: missing formatted price");

// Plain price only
const plainHtml = priceDisplayHtml(plain, { variant: "card" });
assert(!plainHtml.includes("<s>"), "plain: should not strikethrough");
assert(!plainHtml.includes("OFF"), "plain: should not show badge");

// OG tags escaped
const evil = {
  title: 'Test "quote" <script>',
  price: 10,
  original_price: 20,
  discount_percent: 50,
  image_url: "https://example.com/x.jpg",
};
const og = offerOgMetaTags(evil, "https://site.example/oferta/x");
assert(og.includes("&quot;"), "og: must escape quotes");
assert(!og.includes("<script>"), "og: must escape html");
assert(og.includes('property="og:image"'), "og: image tag");
assert(og.includes('property="og:title"'), "og: title tag");
assert(og.includes('name="twitter:card"'), "twitter card");

const page = htmlPage("LP", "<main></main>", og);
assert(page.includes('rel="icon"'), "favicon link");
assert(page.includes("/favicon.svg"), "favicon path");
assert(page.includes('property="og:title"'), "og in page head");

const home = htmlPage("Ofertas", "<main></main>", homeOgMetaTags("https://site.example/"));
assert(home.includes('property="og:type"'), "home og:type");

const escaped = metaTagsHtml([
  { property: "og:description", content: "A & B" },
]);
assert(escaped.includes("A &amp; B"), "meta escape ampersand");

const header = siteHeaderHtml();
assert(header.includes('class="header-logo"'), "header: logo class");
assert(header.includes('src="/favicon.svg"'), "header: favicon path");
assert(header.includes('class="brand-text"'), "header: brand text");

const headerLp = siteHeaderHtml({ href: "/", label: "Ver todas" });
assert(headerLp.includes("Ver todas"), "header: sub link");

// Data/hora em horário de Brasília (UTC-3)
assert(
  formatDateTime("2026-12-14T23:05:00Z") === "14/12/2026 às 20:05",
  "formatDateTime: expected Brasilia time",
);
assert(formatDateTime("") === "" && formatDateTime("lixo") === "", "formatDateTime: invalid input");

console.log("test-render.mjs: all assertions passed");
