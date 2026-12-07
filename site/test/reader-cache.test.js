import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import vm from "node:vm";

const source = await readFile(new URL("../reader-cache.js", import.meta.url), "utf8");

function memoryIndexedDB() {
  const records = new Map();
  const db = {
    objectStoreNames: { contains: () => false },
    createObjectStore() { return { createIndex() {} }; },
    close() {},
    transaction(_store, _mode) {
      const tx = {
        oncomplete: null, onabort: null, error: null,
        objectStore() {
          return {
            getAll() {
              const request = { result: null, onsuccess: null, onerror: null };
              queueMicrotask(() => {
                request.result = [...records.values()];
                request.onsuccess?.();
              });
              return request;
            },
            clear() {
              records.clear();
              queueMicrotask(() => tx.oncomplete?.());
            },
            put(row) { records.set(row.key, structuredClone(row)); },
          };
        },
      };
      return tx;
    },
  };
  return {
    open() {
      const request = { result: db, onsuccess: null, onerror: null, onupgradeneeded: null };
      queueMicrotask(() => {
        request.onupgradeneeded?.();
        request.onsuccess?.();
      });
      return request;
    },
    records,
  };
}

function makeCache(storage = new Map(), indexedDB = undefined, aliases = {},
  href = "https://trvny.github.io/feedseek/reader/") {
  const context = vm.createContext({
    window: { indexedDB },
    console, URL, FeedseekPublicNames: aliases, location: { href },
    localStorage: {
      getItem: key => storage.get(key) ?? null,
      setItem: (key, value) => storage.set(key, value),
      removeItem: key => storage.delete(key),
    },
  });
  vm.runInContext(source, context);
  return { cache: context.window.FeedseekReaderCache, storage };
}

const entry = (id, ts, source = "Source") => ({
  id, ts, source, feedUrl: "https://example.test/feed", url: "https://example.test/" + id,
});

test("migrates the legacy snapshot into IndexedDB before deleting it", async () => {
  const db = memoryIndexedDB();
  const storage = new Map([["fs:snap", JSON.stringify({
    _v: 1, t: 123, items: [entry("a", 1), entry("b", 2)],
  })]]);
  const first = makeCache(storage, db).cache;
  assert.deepEqual(JSON.parse(JSON.stringify(await first.load())), [entry("a", 1), entry("b", 2)]);
  assert.equal(storage.has("fs:snap"), false);
  const second = makeCache(storage, db).cache;
  assert.deepEqual(JSON.parse(JSON.stringify(await second.load())), [entry("b", 2), entry("a", 1)]);
});

test("IndexedDB persists entries without localStorage snapshots", async () => {
  const db = memoryIndexedDB();
  const { cache, storage } = makeCache(new Map(), db);
  assert.equal(await cache.save([entry("a", 1), entry("b", 2)]), true);
  assert.equal(db.records.size, 2);
  assert.equal(storage.has("fs:snap"), false);
  assert.deepEqual(JSON.parse(JSON.stringify(await makeCache(storage, db).cache.load())),
    [entry("b", 2), entry("a", 1)]);
  await cache.save([entry("b", 3)]);
  assert.equal(db.records.size, 1);
});

test("unavailable IndexedDB falls back to quota-bounded legacy storage", async () => {
  const storage = new Map();
  const { cache } = makeCache(storage, { open() { throw new Error("disabled"); } });
  const many = Array.from({ length: 5100 }, (_, i) => entry(String(i), i));
  assert.equal(await cache.save(many), false);
  assert.equal(JSON.parse(storage.get("fs:snap")).items.length, 5000);
  assert.equal((await cache.load()).length, 5000);
});

test("history stays source-scoped and prefers fresh entry revisions", () => {
  const { cache } = makeCache();
  const feeds = [{ xmlUrl: "https://example.test/feed", title: "Source" }];
  const old = [entry("a", 1), entry("b", 2), entry("unsubscribed", 0, "Other")];
  const fresh = [entry("b", 4), entry("c", 5)];
  const merged = cache.mergeHistory(feeds, fresh, old);
  assert.deepEqual(JSON.parse(JSON.stringify(merged)), [entry("c", 5), entry("b", 4), entry("a", 1)]);
});

test("legacy same-origin feed_ URLs migrate to short names", async () => {
  const context = vm.createContext({
    window: {}, console, URL,
    location: { href: "https://trvny.github.io/feedseek/reader/" },
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  });
  vm.runInContext(source, context);
  const canon = context.window.FeedseekReaderCache.canonicalFeedUrl;
  assert.equal(canon("https://trvny.github.io/feedseek/feed_wykop.xml"), "https://rss.bartek.lol/wykop.xml");
  assert.equal(canon("https://trvny.github.io/feedseek/feed_wykop.json"), "https://rss.bartek.lol/wykop.json");
  assert.equal(canon("https://other.example/feed_wykop.xml"), "https://other.example/feed_wykop.xml");
  assert.equal(canon("https://trvny.github.io/feedseek/wykop.xml"), "https://rss.bartek.lol/wykop.xml");
  assert.equal(canon("https://trvny.github.io/other/feed_news.xml"), "https://trvny.github.io/other/feed_news.xml");
});

test("future entries from all feeds are scrubbed; near-future entries remain", async () => {
  const now = Date.now();
  const govUrl = "https://trvny.github.io/feedseek/govpl_news.xml";
  const future = { ...entry("future", now + 3 * 86400000, "Gov.pl"), feedUrl: govUrl };
  const oldFuture = { ...entry("old-future", now + 4 * 86400000, "Gov.pl"),
    feedUrl: "https://trvny.github.io/feedseek/feed_govpl_news.xml" };
  const noFeedUrl = { id: "legacy", ts: now + 5 * 86400000, source: "Gov.pl",
    url: "https://www.gov.pl/web/premier/future-story" };
  const oldHistory = { ...entry("old-history", now + 4 * 86400000, "Gov.pl"),
    feedUrl: govUrl };
  const past = { ...entry("past", now - 86400000, "Gov.pl"), feedUrl: govUrl };
  const near = { ...entry("near", now + 2 * 3600000, "Gov.pl"), feedUrl: govUrl };
  const forecast = entry("forecast", now + 3 * 86400000, "Forecast");
  const lookalike = { ...entry("lookalike", now + 3 * 86400000, "Elsewhere"),
    feedUrl: "https://elsewhere.test/feeds/govpl_news.xml" };
  const storage = new Map([["fs:snap", JSON.stringify({
    _v: 1, t: now, items: [future, oldFuture, noFeedUrl, past, near, forecast, lookalike],
  })]]);
  const { cache } = makeCache(storage);
  const original = storage.get("fs:snap");
  const loaded = await cache.load();
  assert.deepEqual(Array.from(loaded, item => item.id), ["past", "near"]);
  // Restore filters in memory without rewriting a potentially stale snapshot.
  assert.equal(storage.get("fs:snap"), original);
  const feeds = [{ xmlUrl: govUrl, title: "Gov.pl" },
    { xmlUrl: forecast.feedUrl, title: "Forecast" },
    { xmlUrl: lookalike.feedUrl, title: "Elsewhere" }];
  const merged = cache.mergeHistory(feeds, [future, forecast, lookalike], [oldHistory, past, near]);
  assert.deepEqual(Array.from(merged, item => item.id),
    ["near", "past"]);
  await cache.save([future, past, near, forecast, lookalike]);
  assert.deepEqual(JSON.parse(storage.get("fs:snap")).items.map(item => item.id),
    ["past", "near"]);
});

test("canonicalizes saved Pages URLs without touching third-party feeds", () => {
  const { cache } = makeCache();
  assert.equal(cache.canonicalFeedUrl("https://trvny.github.io/feedseek/feed_jbzd.xml"),
    "https://rss.bartek.lol/jbzd.xml");
  assert.equal(cache.canonicalFeedUrl("https://rss.bartek.lol/feed_memy.xml"),
    "https://rss.bartek.lol/memy.xml");
  assert.equal(cache.canonicalFeedUrl("https://elsewhere.test/feed_jbzd.xml"),
    "https://elsewhere.test/feed_jbzd.xml");
});

test("IndexedDB filters future articles on load without rewriting storage", async () => {
  const db = memoryIndexedDB();
  const now = Date.now();
  const govUrl = "https://trvny.github.io/feedseek/govpl_news.xml";
  const safe = { ...entry("safe", now - 86400000, "Gov.pl"), feedUrl: govUrl };
  const future = { ...entry("bad-date", now + 8 * 86400000, "Gov.pl"), feedUrl: govUrl };
  const { cache } = makeCache(new Map(), db);
  await cache.save([safe, future]);
  // Simulate an older persisted snapshot that predated the quarantine.
  const [key, row] = [...db.records][0];
  db.records.set(JSON.stringify([future.feedUrl, future.source, "id", future.id]),
    { key: JSON.stringify([future.feedUrl, future.source, "id", future.id]), ts: future.ts, item: future });
  assert.ok(db.records.size >= 2);
  const original = structuredClone([...db.records]);
  assert.deepEqual(Array.from(await cache.load(), item => item.id), ["safe"]);
  assert.deepEqual([...db.records], original);
  await cache.save(await cache.load());
  assert.deepEqual([...db.records.values()].map(row => row.item.id), ["safe"]);
});

test("canonical public names migrate stored URLs without changing external URLs", () => {
  const { cache } = makeCache(new Map(), undefined, {
    govpl_news: "govpl", meta_newsroom: "meta",
  });
  const root = "https://trvny.github.io/feedseek/";
  const publicRoot = "https://rss.bartek.lol/";
  assert.equal(cache.canonicalFeedUrl(root + "feed_govpl_news.xml"), publicRoot + "govpl.xml");
  assert.equal(cache.canonicalFeedUrl(root + "meta_newsroom.json"), publicRoot + "meta.json");
  assert.equal(cache.canonicalFeedUrl(root + "feed_meta_newsroom.xml"), publicRoot + "meta.xml");
  assert.equal(cache.canonicalFeedUrl(root + "reuters.xml"), publicRoot + "reuters.xml");
  assert.equal(cache.canonicalFeedUrl("https://elsewhere.test/meta_newsroom.xml"),
               "https://elsewhere.test/meta_newsroom.xml");
});

test("24-hour tolerance also applies to external feeds and undated entries", () => {
  const { cache } = makeCache();
  const feeds = [{ xmlUrl: "https://example.test/feed", title: "Source" }];
  const now = Date.now();
  const near = entry("holiday", now + 23 * 3600000);
  const far = entry("future", now + 25 * 3600000);
  const undated = entry("undated", 0);
  assert.deepEqual(Array.from(cache.mergeHistory(feeds, [far, near, undated], []), item => item.id),
    ["holiday", "undated"]);
});

test("only trusted legacy weather entries survive the future-date guard", () => {
  const { cache } = makeCache();
  const future = Date.now() + 3 * 86400000;
  const forecast = {
    ...entry("urn:open-meteo:region:day:2027-01-02", future, "Open-Meteo"),
    feedUrl: "https://rss.bartek.lol/open_meteo.xml",
  };
  const oldAlias = { ...forecast, feedUrl: "https://trvny.github.io/feedseek/feed_open_meteo.xml" };
  const spoof = { ...forecast, feedUrl: "https://example.test/open_meteo.xml" };
  const wrongId = { ...forecast, id: "ordinary-article" };
  assert.deepEqual(Array.from(cache.omitFutureEntries([forecast, oldAlias, spoof, wrongId])),
    [forecast, oldAlias]);
});

test("legacy weather exception respects deployment root and includes advance alerts", () => {
  const { cache } = makeCache(new Map(), undefined, {}, "https://alice.github.io/feedseek/reader/");
  const future = Date.now() + 3 * 86400000;
  const forecast = {
    ...entry("urn:visualcrossing:region:2027-01-02", future, "Visual Crossing"),
    feedUrl: "https://alice.github.io/feedseek/feed_visualcrossing.xml",
  };
  const sibling = { ...forecast, feedUrl: "https://alice.github.io/other/visualcrossing.xml" };
  const alert = { ...forecast, id: "urn:visualcrossing:region:alert:abc123" };
  const official = { ...forecast, feedUrl: "https://rss.bartek.lol/visualcrossing.xml" };
  assert.deepEqual(Array.from(cache.omitFutureEntries([forecast, sibling, alert, official])),
    [forecast, alert, official]);
});

test("misdated current conditions and solar observations are not forecasts", () => {
  const { cache } = makeCache();
  const future = Date.now() + 3 * 86400000;
  const forecast = {
    ...entry("urn:open-meteo:region:day:2027-01-02", future, "Open-Meteo"),
    feedUrl: "https://rss.bartek.lol/open_meteo.xml",
  };
  const current = { ...forecast, id: "urn:open-meteo:region:current:2027-01-02" };
  const solar = { ...forecast, id: "urn:open-meteo:region:solar:2027-01-02" };
  assert.deepEqual(Array.from(cache.omitFutureEntries([current, solar, forecast])), [forecast]);
});
