/**
 * Tests for site/functions/_shared/list_offers.js (run: node scripts/test-list-offers.mjs)
 */
import { listSiteOffers } from "../functions/_shared/list_offers.js";

function assert(cond, msg) {
  if (!cond) throw new Error(msg);
}

function createMockKv({ recent = [], offers = {} }) {
  const offerKeys = new Set(Object.keys(offers).map((slug) => `offer:${slug}`));

  return {
    async get(key, opts) {
      if (key === "offers:recent") {
        if (opts?.type === "json") {
          return recent;
        }
        return JSON.stringify(recent);
      }
      if (key.startsWith("offer:")) {
        const slug = key.replace(/^offer:/, "");
        const data = offers[slug];
        if (opts?.type === "json") {
          return data ?? null;
        }
        return data ? JSON.stringify(data) : null;
      }
      return null;
    },
    async list({ prefix, cursor }) {
      const keys = [...offerKeys]
        .filter((name) => name.startsWith(prefix))
        .map((name) => ({ name }));
      if (cursor) {
        return { keys: [], list_complete: true };
      }
      return { keys, list_complete: true };
    },
  };
}

async function testHomepageWithLp() {
  const kv = createMockKv({
    recent: [
      {
        slug: "fone-bt",
        title: "Fone Bluetooth",
        price: 49.9,
        marketplace: "shopee",
        created_at: "2026-03-01T10:00:00Z",
      },
    ],
    offers: {
      "fone-bt": {
        slug: "fone-bt",
        title: "Fone Bluetooth",
        price: 49.9,
        marketplace: "shopee",
        created_at: "2026-03-01T10:00:00Z",
      },
    },
  });

  const offers = await listSiteOffers(kv);
  assert(offers.length === 1, "expected one offer");
  assert(offers[0].slug === "fone-bt", "slug mismatch");
  assert(offers[0].on_homepage === true, "should be on homepage");
  assert(offers[0].has_lp === true, "should have LP");
  assert(offers[0].title === "Fone Bluetooth", "title from recent");
}

async function testLpOnlyOrphan() {
  const kv = createMockKv({
    recent: [],
    offers: {
      "orphan-lp": {
        slug: "orphan-lp",
        title: "Só LP",
        price: 19.9,
        marketplace: "shopee",
        created_at: "2026-03-02T12:00:00Z",
      },
    },
  });

  const offers = await listSiteOffers(kv);
  assert(offers.length === 1, "expected one orphan");
  assert(offers[0].slug === "orphan-lp", "slug mismatch");
  assert(offers[0].on_homepage === false, "not on homepage");
  assert(offers[0].has_lp === true, "has LP");
  assert(offers[0].title === "Só LP", "title from LP get");
}

async function testNoRedundantGetsForHomepage() {
  let getCount = 0;
  const kv = createMockKv({
    recent: [
      {
        slug: "grade-only",
        title: "Na Grade",
        price: 10,
        marketplace: "shopee",
        created_at: "2026-03-03T08:00:00Z",
      },
    ],
    offers: {
      "grade-only": {
        slug: "grade-only",
        title: "Na Grade",
        price: 10,
        marketplace: "shopee",
        created_at: "2026-03-03T08:00:00Z",
      },
    },
  });
  const origGet = kv.get.bind(kv);
  kv.get = async (...args) => {
    getCount += 1;
    return origGet(...args);
  };

  await listSiteOffers(kv);
  assert(getCount === 1, `expected 1 kv.get (offers:recent only), got ${getCount}`);
}

async function testSortByCreatedAtDesc() {
  const kv = createMockKv({
    recent: [
      { slug: "older", title: "Older", price: 1, created_at: "2026-01-01T00:00:00Z" },
      { slug: "newer", title: "Newer", price: 2, created_at: "2026-06-01T00:00:00Z" },
    ],
    offers: {},
  });

  const offers = await listSiteOffers(kv);
  assert(offers[0].slug === "newer", "newer first");
  assert(offers[1].slug === "older", "older second");
}

async function run() {
  await testHomepageWithLp();
  await testLpOnlyOrphan();
  await testNoRedundantGetsForHomepage();
  await testSortByCreatedAtDesc();
  console.log("test-list-offers.mjs: all passed");
}

run().catch((err) => {
  console.error(err);
  process.exit(1);
});
