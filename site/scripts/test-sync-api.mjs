/**
 * Testes da API de escrita do site (run: node scripts/test-sync-api.mjs).
 * KV falso em memória; nada de rede.
 */
import { onRequestPost as postOffer } from "../functions/api/offers.js";
import { onRequestPost as postRemove } from "../functions/api/offers/remove.js";
import { isAuthorized, timingSafeEqual } from "../functions/_shared/sync_api.js";

function assert(cond, msg) {
  if (!cond) throw new Error(msg);
}

function fakeKv() {
  const m = new Map();
  return {
    m,
    async get(k, opts) {
      const v = m.get(k);
      if (v === undefined) return null;
      return opts?.type === "json" ? JSON.parse(v) : v;
    },
    async put(k, v) { m.set(k, v); },
    async delete(k) { m.delete(k); },
  };
}

const TOKEN = "tok-123";
function call(handler, body, { token = TOKEN, kv = fakeKv() } = {}) {
  const headers = { "content-type": "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  const request = new Request("https://x.test/api", { method: "POST", headers, body: JSON.stringify(body) });
  return handler({ request, env: { SYNC_API_TOKEN: TOKEN, OFFERS_KV: kv } }).then(async (r) => ({ status: r.status, kv, json: await r.json() }));
}

const offer = {
  slug: "a-1", marketplace: "shopee", title: "T", price: 10, image_url: "",
  affiliate_url: "https://s.shopee.com.br/x", source: "bot", created_at: "2026-12-14T10:00:00Z",
};

// Autenticação
assert((await call(postOffer, offer, { token: null })).status === 401, "sem token deve dar 401");
assert((await call(postOffer, offer, { token: "errado" })).status === 401, "token errado deve dar 401");
assert(timingSafeEqual("abc", "abc") && !timingSafeEqual("abc", "abd") && !timingSafeEqual("abc", "abcd"), "timingSafeEqual");
assert(!isAuthorized(new Request("https://x.test"), { SYNC_API_TOKEN: "" }), "sem segredo configurado nunca autoriza");

// Validação
const { slug: _omit, ...semSlug } = offer;
assert((await call(postOffer, semSlug)).status === 400, "sem slug deve dar 400");
assert((await call(postOffer, { ...offer, affiliate_url: "javascript:alert(1)" })).status === 400, "javascript: deve dar 400");
assert((await call(postOffer, { ...offer, price: "10" })).status === 400, "preço string deve dar 400");

// Gravação: LP sempre; grade só com list_on_homepage
let r = await call(postOffer, offer);
assert(r.status === 200 && r.kv.m.has("offer:a-1") && !r.kv.m.has("offers:recent"), "LP sem grade");
const kv = fakeKv();
await call(postOffer, { ...offer, list_on_homepage: true }, { kv });
await call(postOffer, { ...offer, slug: "b-2", list_on_homepage: true }, { kv });
const recent = JSON.parse(kv.m.get("offers:recent"));
assert(recent.length === 2 && recent[0].slug === "b-2", "grade: mais nova primeiro");
assert(!("affiliate_url" in recent[0]), "grade não leva affiliate_url");

// Remoção
assert((await call(postRemove, { slugs: [], remove_lp: true }, { kv })).status === 400, "remove: lista vazia");
assert((await call(postRemove, { slugs: ["a-1"] }, { kv })).status === 400, "remove: sem ação");
r = await call(postRemove, { slugs: ["a-1"], remove_from_homepage: true, remove_lp: true }, { kv });
assert(r.status === 200 && JSON.parse(kv.m.get("offers:recent")).length === 1 && !kv.m.has("offer:a-1"), "remove grade e LP");

console.log("test-sync-api.mjs: all assertions passed");
