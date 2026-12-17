import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import vm from "node:vm";

const source = await readFile(new URL("../reader-fetch.js", import.meta.url), "utf8");

function makeContext(nativeFetch, cfg = {}) {
  const window = { fetch: nativeFetch };
  const context = vm.createContext({
    Request,
    AbortController,
    AbortSignal,
    Blob,
    TextDecoder,
    URL,
    document: { baseURI: "https://reader.test/reader.html" },
    location: { origin: "https://reader.test" },
    localStorage: { getItem: key => key === "fs:cfg" ? JSON.stringify(cfg) : null },
    window,
  });
  vm.runInContext(source, context);
  return window;
}

test("limits feed tasks while preserving input order", async () => {
  const window = makeContext(() => Promise.resolve(new Response("ok")));
  const { allSettledLimited } = window.FeedseekReaderUtils;
  let active = 0;
  let maxActive = 0;

  const results = await allSettledLimited(Array.from({ length: 30 }, (_, i) => i), 12, async item => {
    active += 1;
    maxActive = Math.max(maxActive, active);
    await new Promise(resolve => setTimeout(resolve, 5));
    active -= 1;
    return item * 2;
  });

  assert.equal(maxActive, 12);
  assert.equal(results.length, 30);
  results.forEach((result, index) => {
    assert.equal(result.status, "fulfilled");
    assert.equal(result.value, index * 2);
  });
});

test("bounded response reading preserves UTF-8 across streamed chunks", async () => {
  const { readTextLimited } = makeContext(() => {}).FeedseekReaderUtils;
  const bytes = new TextEncoder().encode("A€B");
  const response = new Response(new ReadableStream({
    start(controller) {
      controller.enqueue(bytes.slice(0, 2));
      controller.enqueue(bytes.slice(2));
      controller.close();
    },
  }));
  assert.equal(await readTextLimited(response, bytes.length), "A€B");
});

test("bounded response reading rejects oversized bodies even without Content-Length", async () => {
  const { readTextLimited } = makeContext(() => {}).FeedseekReaderUtils;
  let cancelled = false;
  const response = new Response(new ReadableStream({
    start(controller) { controller.enqueue(new Uint8Array(11)); },
    cancel() { cancelled = true; },
  }));
  await assert.rejects(readTextLimited(response, 10), /byte limit/);
  assert.equal(cancelled, true);
});

test("bounded response reading rejects a large declared body before reading", async () => {
  const { readTextLimited } = makeContext(() => {}).FeedseekReaderUtils;
  await assert.rejects(
    readTextLimited(new Response("short", { headers: { "Content-Length": "100" } }), 10),
    /byte limit/,
  );
});

test("does not start queued tasks until a worker slot is free", async () => {
  const window = makeContext(() => Promise.resolve(new Response("ok")));
  const { allSettledLimited } = window.FeedseekReaderUtils;
  const releases = [];
  const started = [];

  const run = allSettledLimited([0, 1, 2], 2, async item => {
    started.push(item);
    if (item < 2) await new Promise(resolve => releases.push(resolve));
    return item;
  });

  await new Promise(resolve => setTimeout(resolve, 0));
  assert.deepEqual(started, [0, 1]);
  releases.shift()();
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.deepEqual(started, [0, 1, 2]);
  releases.shift()();
  await run;
});

test("preserves rejected results without stopping other tasks", async () => {
  const window = makeContext(() => Promise.resolve(new Response("ok")));
  const { allSettledLimited } = window.FeedseekReaderUtils;
  const boom = new Error("boom");

  const results = await allSettledLimited(["a", "b", "c"], 2, async item => {
    if (item === "b") throw boom;
    return item.toUpperCase();
  });

  assert.equal(results[0].status, "fulfilled");
  assert.equal(results[0].value, "A");
  assert.equal(results[1].status, "rejected");
  assert.equal(results[1].reason, boom);
  assert.equal(results[2].status, "fulfilled");
  assert.equal(results[2].value, "C");
});



test("reader favicon candidates prefer explicit feed assets, then managed resolver", () => {
  const window = makeContext(() => Promise.resolve(new Response("ok")));
  const { faviconCandidates } = window.FeedseekReaderUtils;

  const wykop = Array.from(faviconCandidates(
    "https://wykop.pl/static/img/favicons/favicon.png",
    "https://wykop.pl/",
    32,
  ));
  assert.equal(wykop[0], "https://wykop.pl/static/img/favicons/favicon.png");
  assert.match(wykop[1], /^https:\/\/feeds\.bartek\.lol\/favicon\?/);
  assert.match(wykop[1], /domain=wykop\.pl/);

  const newsify = Array.from(faviconCandidates(
    "https://newsify.today/favicon.ico",
    "https://newsify.today/polish/PL",
    32,
  ));
  assert.match(newsify[0], /^https:\/\/feeds\.bartek\.lol\/favicon\?/);
  assert.equal(newsify.at(-1), "https://newsify.today/favicon.ico");
});

test("reader favicon candidates move legacy managed icons to protected proxy URL", () => {
  const window = makeContext(() => Promise.resolve(new Response("ok")));
  const { faviconCandidates } = window.FeedseekReaderUtils;
  const managed = "https://feeds-proxy.travny.workers.dev/favicon?domain=jbzd.com.pl&sz=64";

  const candidates = Array.from(faviconCandidates(
    managed,
    "https://jbzd.com.pl/",
    32,
  ));

  assert.match(candidates[0], /^https:\/\/feeds\.bartek\.lol\/favicon\?/);
  assert.match(candidates[0], /domain=jbzd\.com\.pl/);
  assert.match(candidates[0], /sz=32/);
  assert.ok(!candidates.includes(managed));
});

test("managed favicon migration preserves explicit asset and provider", () => {
  const window = makeContext(() => Promise.resolve(new Response("ok")));
  const { faviconCandidates } = window.FeedseekReaderUtils;
  const legacy = "https://feeds-proxy.travny.workers.dev/favicon?domain=wykop.pl&sz=64&provider=duckduckgo&url=https%3A%2F%2Fwykop.pl%2Ffavicon.png";
  const candidates = Array.from(faviconCandidates(legacy, "https://wykop.pl/", 32));
  const [migrated] = candidates;
  const url = new URL(migrated);
  assert.equal(url.origin, "https://feeds.bartek.lol");
  assert.equal(url.searchParams.get("url"), "https://wykop.pl/favicon.png");
  assert.equal(url.searchParams.get("provider"), "duckduckgo");
  assert.equal(url.searchParams.get("domain"), "wykop.pl");
  assert.equal(url.searchParams.get("sz"), "32");
  assert.ok(!candidates.includes(legacy));

  const noSite = faviconCandidates(legacy, "", 32);
  assert.equal(new URL(noSite[0]).searchParams.get("domain"), "wykop.pl");
});

test("managed favicon domain override wins over the feed homepage", () => {
  const window = makeContext(() => Promise.resolve(new Response("ok")));
  const { faviconCandidates } = window.FeedseekReaderUtils;
  const origins = [
    "https://feeds.bartek.lol/favicon",
    "https://feeds-proxy.travny.workers.dev/favicon",
  ];

  for (const origin of origins) {
    const managed = origin + "?domain=en.wikiquote.org&sz=64&provider=duckduckgo";
    const [candidate] = faviconCandidates(
      managed,
      "https://gist.github.com/trvny/quotes",
      32,
    );
    const url = new URL(candidate);
    assert.equal(url.origin, "https://feeds.bartek.lol");
    assert.equal(url.searchParams.get("domain"), "en.wikiquote.org");
    assert.equal(url.searchParams.get("provider"), "duckduckgo");
    assert.equal(url.searchParams.get("sz"), "32");
  }
});

test("keeps same-origin proxy bypass unchanged", async () => {
  const seen = [];
  const nativeFetch = input => {
    seen.push(String(input));
    return Promise.resolve(new Response("ok"));
  };
  const proxy = "https://proxy.test/?url=";
  const window = makeContext(nativeFetch, { proxy });
  const target = "https://reader.test/feed.xml";

  await window.fetch(proxy + encodeURIComponent(target));

  assert.deepEqual(seen, [target]);
});


test("keeps cached items only for feeds that failed", () => {
  const window = makeContext(() => Promise.resolve(new Response("ok")));
  const { mergeRefreshResults } = window.FeedseekReaderUtils;
  const feeds = [
    { title: "Same title", xmlUrl: "https://a.test/feed", htmlUrl: "https://a.test/" },
    { title: "Same title", xmlUrl: "https://b.test/feed", htmlUrl: "https://b.test/" },
  ];
  const fresh = { source: "Same title", feedUrl: feeds[0].xmlUrl, url: "https://a.test/new" };
  const staleA = { source: "Same title", feedUrl: feeds[0].xmlUrl, url: "https://a.test/old" };
  const staleB = { source: "Old title", feedUrl: feeds[1].xmlUrl, url: "https://b.test/old" };
  const results = [
    { status: "fulfilled", value: [fresh] },
    { status: "rejected", reason: new Error("down") },
  ];

  const merged = mergeRefreshResults(feeds, results, [staleA, staleB]);

  assert.deepEqual(Array.from(merged.failed), ["Same title"]);
  assert.equal(merged.items.length, 2);
  assert.equal(merged.items[0].url, fresh.url);
  assert.equal(merged.items[1].url, staleB.url);
  assert.equal(merged.items[1].source, "Same title");
});

test("subscription aliases preserve their own failed cache without restoring successful aliases", () => {
  const { mergeRefreshResults } = makeContext(() => {}).FeedseekReaderUtils;
  const feeds = ["First", "Second"].map(title => ({ title, xmlUrl: "https://feed.test/shared" }));
  const cached = feeds.map(feed => ({ source: feed.title, feedUrl: feed.xmlUrl, id: "old", url: "https://article.test/old" }));
  const fresh = { source: "First", feedUrl: feeds[0].xmlUrl, id: "new", url: "https://article.test/new" };
  const failed = { status: "rejected", reason: new Error("offline") };
  const mixed = mergeRefreshResults(feeds, [{ status: "fulfilled", value: [fresh] }, failed], cached);
  assert.deepEqual(Array.from(mixed.items, item => [item.source, item.id]), [["First", "new"], ["Second", "old"]]);
  const offline = mergeRefreshResults(feeds, [failed, failed], cached);
  assert.deepEqual(Array.from(offline.items, item => item.source), ["First", "Second"]);
});

test("does not keep cached items for unsubscribed feeds", () => {
  const window = makeContext(() => Promise.resolve(new Response("ok")));
  const { mergeRefreshResults } = window.FeedseekReaderUtils;
  const feed = { title: "Current", xmlUrl: "https://current.test/feed" };
  const removed = { source: "Removed", feedUrl: "https://removed.test/feed", url: "https://removed.test/old" };

  const merged = mergeRefreshResults(
    [feed],
    [{ status: "rejected", reason: new Error("down") }],
    [removed],
  );

  assert.equal(merged.items.length, 0);
  assert.deepEqual(Array.from(merged.failed), ["Current"]);
});


test("migrates legacy cached items to a unique feed URL before preserving them", () => {
  const window = makeContext(() => Promise.resolve(new Response("ok")));
  const { mergeRefreshResults } = window.FeedseekReaderUtils;
  const feed = { title: "Legacy", xmlUrl: "https://legacy.test/feed" };
  const cached = { source: "Legacy", url: "https://legacy.test/article" };

  const merged = mergeRefreshResults(
    [feed],
    [{ status: "rejected", reason: new Error("down") }],
    [cached],
  );

  assert.equal(merged.items.length, 1);
  assert.equal(merged.items[0].feedUrl, feed.xmlUrl);
  assert.equal(merged.items[0].url, cached.url);
});


test("legacy cached items inherit the OPML site URL for favicon fallback", () => {
  const window = makeContext(() => Promise.resolve(new Response("ok")));
  const { mergeRefreshResults } = window.FeedseekReaderUtils;
  const feed = {
    title: "Legacy",
    xmlUrl: "https://reader.test/feed_legacy.xml",
    htmlUrl: "https://legacy.example/news",
  };
  const cached = { source: "Legacy", url: "https://other.example/article" };

  const merged = mergeRefreshResults(
    [feed],
    [{ status: "rejected", reason: new Error("down") }],
    [cached],
  );

  assert.equal(merged.items[0].feedUrl, feed.xmlUrl);
  assert.equal(merged.items[0].feedSite, feed.htmlUrl);
});

test("saved retired proxy routes to protected domain", async () => {
  const seen = [];
  const proxy = "https://feeds-proxy.travny.workers.dev/?url=";
  const window = makeContext(input => {
    seen.push(String(input));
    return Promise.resolve(new Response("ok"));
  }, { proxy });
  const target = "https://external.test/feed.xml";
  await window.fetch(proxy + encodeURIComponent(target));
  assert.deepEqual(seen, [`https://feeds.bartek.lol/?url=${encodeURIComponent(target)}`]);
});

test("migrates only the retired public proxy prefix", () => {
  const { migrateProxyPrefix } = makeContext(() => { throw Error('Unexpected fetch'); }).FeedseekReaderUtils;
  assert.equal(migrateProxyPrefix("https://feeds-proxy.travny.workers.dev/?url="), "https://feeds.bartek.lol/?url=");
  for (const prefix of ["", "https://other.example/?url=", "https://feeds.bartek.lol/?url=", "https://feeds-proxy.travny.workers.dev.example/?url="]) {
    assert.equal(migrateProxyPrefix(prefix), prefix);
  }
});

test("migrated proxy still bypasses same-origin requests when storage is unchanged", async () => {
  const seen = [];
  const window = makeContext(input => {
    seen.push(String(input));
    return Promise.resolve(new Response("ok"));
  }, { proxy: "https://feeds-proxy.travny.workers.dev/?url=" });
  const target = "https://reader.test/local.xml";
  await window.fetch(`https://feeds.bartek.lol/?url=${encodeURIComponent(target)}`);
  assert.deepEqual(seen, [target]);
});

test("protected requests start at paced intervals and aborted jobs skip slots", async () => {
  const { createRequestPacer } = makeContext(() => { throw Error("Unexpected fetch"); }).FeedseekReaderUtils;
  let clock = 0;
  const acquire = createRequestPacer(500, () => clock, delay => { clock += delay; return Promise.resolve(); });
  const aborted = new AbortController();
  aborted.abort();
  const starts = [];
  await Promise.all([
    acquire().then(() => starts.push(clock)),
    assert.rejects(acquire(aborted.signal), { name: "AbortError" }),
    acquire().then(() => starts.push(clock)),
    acquire().then(() => starts.push(clock)),
  ]);
  assert.deepEqual(starts, [0, 500, 1000]);
});

test("favicon requests coalesce and successful candidates are reused", async () => {
  const { createFaviconResolver } = makeContext(() => { throw Error('Unexpected fetch'); }).FeedseekReaderUtils;
  const seen = [];
  const resolve = createFaviconResolver(url => {
    seen.push(url);
    return Promise.resolve(url === "second" ? url : "");
  });
  const first = resolve(["first", "second"]);
  assert.equal(first, resolve(["first", "second"]));
  assert.equal(await first, "second");
  assert.equal(await resolve(["first", "second"]), "second");
  assert.deepEqual(seen, ["first", "second"]);
});

test("favicon failures expire and the original source is retried", async () => {
  const { createFaviconResolver } = makeContext(() => { throw Error('Unexpected fetch'); }).FeedseekReaderUtils;
  let clock = 0;
  let attempts = 0;
  const resolve = createFaviconResolver(url => Promise.resolve(++attempts > 1 ? url : ""), () => clock, 15000);
  assert.equal(await resolve(["icon"]), "");
  clock = 14999;
  assert.equal(await resolve(["icon"]), "");
  assert.equal(attempts, 1);
  clock = 15000;
  assert.equal(await resolve(["icon"]), "icon");
  assert.equal(attempts, 2);
});

test("favicon resolver does not let one rejected probe block its fallbacks", async () => {
  const { createFaviconResolver } = makeContext(() => { throw Error('Unexpected fetch'); }).FeedseekReaderUtils;
  const resolve = createFaviconResolver(url => {
    if (url === "broken") return Promise.reject(Error("offline"));
    return Promise.resolve(url);
  });
  assert.equal(await resolve(["broken", "working"]), "working");
});

test("detached favicon consumers cancel only unshared requests", async () => {
  const { createFaviconResolver } = makeContext(() => { throw Error("Unexpected fetch"); }).FeedseekReaderUtils;
  const controllers = [new AbortController(), new AbortController()];
  let release;
  let signal;
  const resolve = createFaviconResolver((url, active) => {
    signal = active;
    return new Promise(done => { release = done; });
  });
  const first = resolve(["icon"], controllers[0].signal);
  const second = resolve(["icon"], controllers[1].signal);
  controllers[0].abort();
  assert.equal(signal.aborted, false);
  controllers[1].abort();
  assert.equal(signal.aborted, true);
  release("icon");
  assert.equal(await first, "");
  assert.equal(await second, "");
});

test("cancelled favicon work does not advance to fallback candidates", async () => {
  const { createFaviconResolver } = makeContext(() => { throw Error("Unexpected fetch"); }).FeedseekReaderUtils;
  const controller = new AbortController();
  const seen = [];
  const resolve = createFaviconResolver((url, signal) => {
    seen.push(url);
    return new Promise((done, reject) => {
      signal.addEventListener("abort", () => reject(signal.reason), { once: true });
    });
  });
  const result = resolve(["one", "two"], controller.signal);
  controller.abort();
  assert.equal(await result, "");
  assert.deepEqual(seen, ["one"]);
});

test("favicon cache evicts completed data URLs by byte budget", async () => {
  const { createFaviconResolver } = makeContext(() => { throw Error("Unexpected fetch"); }).FeedseekReaderUtils;
  const seen = [];
  const resolve = createFaviconResolver(url => {
    seen.push(url);
    return Promise.resolve("data:image/png;base64," + "A".repeat(48));
  }, Date.now, 15000, 200);
  await resolve(["a"]);
  await resolve(["b"]);
  await resolve(["b"]);
  await resolve(["a"]);
  assert.deepEqual(seen, ["a", "b", "a"]);
});
