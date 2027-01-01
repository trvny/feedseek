import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import vm from "node:vm";

const reader = await readFile(new URL("../reader.js", import.meta.url), "utf8");
const utils = await readFile(new URL("../reader-fetch.js", import.meta.url), "utf8");
const cache = await readFile(new URL("../reader-cache.js", import.meta.url), "utf8");

class Element {
  children = [];
  style = {};
  dataset = {};
  textContent = "";
  value = "";
  constructor(tagName) { this.tagName = tagName; }
  get childNodes() { return this.children; }
  appendChild(child) {
    if (child.tagName === "fragment") this.children.push(...child.children);
    else this.children.push(child);
  }
  append(...children) { children.forEach(child => this.appendChild(child)); }
  replaceChildren(...children) { this.children = []; this.append(...children); }
  setAttribute() {}
  removeAttribute() {}
  showModal() { this.open = true; }
  close() { this.open = false; this.onclose?.(); }
  focus() { this.focused = true; }
  closest(selector) { return selector === `.${this.className}` ? this : null; }
}

async function makeReader(feeds, entries, snapshotQuota = Infinity, initialStorage = null, search = "") {
  const nodes = new Map();
  const storage = initialStorage || new Map([["fs:cfg", JSON.stringify({ favs: false, thumbs: false })]]);
  const listeners = {};
  const document = {
    baseURI: "https://reader.test/reader/",
    querySelector(selector) {
      if (!nodes.has(selector)) nodes.set(selector, new Element("div"));
      return nodes.get(selector);
    },
    querySelectorAll(selector) {
      return selector === "#list .item"
        ? nodes.get("#list").children.filter(n => n.className === "item") : [];
    },
    createElement: tag => new Element(tag),
    createTextNode: text => ({ textContent: text }),
    createDocumentFragment: () => new Element("fragment"),
    addEventListener: (name, handler) => { listeners[name] = handler; },
  };
  const opml = `<opml><body>${feeds.map(f =>
    `<outline title="${f.title}" xmlUrl="${f.xmlUrl}"/>`
  ).join("")}</body></opml>`;
  const window = {
    fetch: async () => new Response(opml),
    addEventListener: (name, handler) => { listeners[name] = handler; },
  };
  const context = vm.createContext({
    document, window, URL, URLSearchParams, Request, TextDecoder, AbortController, setTimeout, clearTimeout, console,
    location: { origin: "https://reader.test", href: `https://reader.test/reader/${search}` },
    localStorage: {
      getItem: key => storage.get(key) ?? null,
      setItem: (key, value) => {
        if (key === "fs:snap" && JSON.parse(value).items.length > snapshotQuota) {
          throw new Error("Quota exceeded");
        }
        storage.set(key, value);
      },
      removeItem: key => storage.delete(key),
    },
  });
  context.history = { replaceState: (_, __, href) => { context.location.href = href; } };
  context.fetch = (...args) => window.fetch(...args);
  vm.runInContext(utils, context);
  vm.runInContext(cache, context);
  vm.runInContext(reader, context);
  const nativeLoadFeed = vm.runInContext("loadFeed", context);
  context.loadFeed = async feed => entries.get(feed.xmlUrl);
  await vm.runInContext("startupPromise", context);
  const articles = () => nodes.get("#list").children.filter(n => n.className === "item");
  const click = element => listeners.click({ target: element });
  const filter = source => {
    const chip = new Element("button");
    chip.className = "chip";
    chip.dataset.source = source;
    if (source === "All") chip.dataset.all = "true";
    click(chip);
  };
  return { context, storage, nodes, articles, click, filter, nativeLoadFeed, listeners };
}

function fixture(counts) {
  const feeds = [], entries = new Map();
  counts.forEach((count, source) => {
    const feed = { title: `Source ${source}`, xmlUrl: `https://feed.test/${source}.xml` };
    feeds.push(feed);
    entries.set(feed.xmlUrl, Array.from({ length: count }, (_, i) => ({
      id: `entry-${source}-${i}`,
      source: feed.title, feedUrl: feed.xmlUrl, title: `Article ${source}/${i}`,
      url: `https://article.test/${source}/${i}`, ts: source * 10000 + i,
    })));
  });
  return { feeds, entries };
}

test("#add= fills the form, stores nothing until Add, and turns the proxy on with it", async () => {
  const { feeds, entries } = fixture([1]);
  const wanted = "https://other.test/feed.xml";
  const hash = `#${new URLSearchParams({ add: wanted, title: "Other" })}`;
  const { nodes, storage, context } = await makeReader(feeds, entries, Infinity, null, hash);

  assert.equal(nodes.get("#settings").open, true);
  assert.equal(nodes.get("#addUrl").value, wanted);
  assert.equal(nodes.get("#addTitle").value, "Other");
  assert.equal(context.location.href, `https://reader.test/reader/${hash}`);
  assert.equal(storage.has("fs:overlay"), false);
  assert.equal(JSON.parse(storage.get("fs:cfg")).proxy, undefined);

  entries.set(wanted, []);
  nodes.get("#addFeed").onclick();
  assert.equal(context.location.href, "https://reader.test/reader/");
  assert.deepEqual(JSON.parse(storage.get("fs:overlay")).added, [{ title: "Other", xmlUrl: wanted }]);
  assert.equal(JSON.parse(storage.get("fs:cfg")).proxy, "https://feeds.bartek.lol/?url=");
});

test("adding a feed keeps what another open Reader saved meanwhile", async () => {
  const { feeds, entries } = fixture([1]);
  const { nodes, storage, context } = await makeReader(feeds, entries);
  const other = { title: "Elsewhere", xmlUrl: "https://elsewhere.test/feed.xml" };
  storage.set("fs:overlay", JSON.stringify({ removed: [], added: [other] }));
  const mine = "https://mine.test/feed.xml";
  entries.set(mine, []);
  context.document.querySelector("#addUrl").value = mine;
  nodes.get("#addFeed").onclick();
  assert.deepEqual(JSON.parse(storage.get("fs:overlay")).added.map((feed) => feed.xmlUrl), [other.xmlUrl, mine]);
});

test("a feed added under its old address can be removed again at once", async () => {
  const { feeds, entries } = fixture([1]);
  const { nodes, storage, context } = await makeReader(feeds, entries);
  entries.set("https://reader.test/example.xml", []);
  context.document.querySelector("#addUrl").value = "https://reader.test/feed_example.xml";
  nodes.get("#addFeed").onclick();
  nodes.get("#manageList").onclick({ target: { closest: () => ({ dataset: { index: "1" } }) } });
  assert.deepEqual(JSON.parse(storage.get("fs:overlay")).added, []);
});

test("closing the #add= offer drops the hash and stores nothing", async () => {
  const { feeds, entries } = fixture([1]);
  const hash = `#${new URLSearchParams({ add: "https://other.test/feed.xml" })}`;
  const { nodes, storage, context } = await makeReader(feeds, entries, Infinity, null, hash);

  nodes.get("#settings").close();
  assert.equal(context.location.href, "https://reader.test/reader/");
  assert.equal(storage.has("fs:overlay"), false);
});

test("#add= offer changes no settings on Save and upgrades http", async () => {
  const { feeds, entries } = fixture([1]);
  const hash = `#${new URLSearchParams({ add: "http://other.test/feed.xml" })}`;
  const { nodes, storage } = await makeReader(feeds, entries, Infinity, null, hash);

  assert.equal(nodes.get("#addUrl").value, "https://other.test/feed.xml");
  nodes.get("#opml").value = "../subscriptions.opml";
  nodes.get("#save").onclick();
  assert.equal(JSON.parse(storage.get("fs:cfg")).proxy, "");
});

test("#add= ignores anything but an absolute http(s) URL", async () => {
  for (const bad of ["javascript:alert(1)", "feed.xml", "data:text/xml,x"]) {
    const { feeds, entries } = fixture([1]);
    const { nodes } = await makeReader(feeds, entries, Infinity, null, `#${new URLSearchParams({ add: bad })}`);
    assert.notEqual(nodes.get("#settings")?.open, true);
  }
});

test("personal GitHub milestone styling survives the public URL alias", async () => {
  for (const stem of ["trvny", "github_personal", "feed_github_personal"]) {
    const xmlUrl = `https://feed.test/${stem}.xml`;
    const feed = { title: "trvny + travnie", xmlUrl };
    const entry = {
      id: "pr-1", source: feed.title, feedUrl: xmlUrl,
      title: "Merged PR", url: "https://github.com/trvny/feedseek/pull/654",
      ts: Date.now(), categories: ["Pull request"], author: "GPTomek",
    };
    const r = await makeReader([feed], new Map([[xmlUrl, [entry]]]));
    const card = r.nodes.get("#list").children.find(node => node.className?.split(/\s+/).includes("item-github-personal"));
    assert.match(card.className, /item-github-personal/);
    const text = card.children[0];
    assert.equal(text.children[0].children.find(child => child.className === "kind")?.textContent, "Pull request");
    assert.match(text.children.at(-1).textContent, /GPTomek/);
  }
});

test("refresh retains and snapshots all sources before filtering and pagination", async () => {
  const { feeds, entries } = fixture(Array(110).fill(10));
  const r = await makeReader(feeds, entries);
  assert.equal(vm.runInContext("ITEMS.length", r.context), 1100);
  assert.equal(JSON.parse(r.storage.get("fs:snap")).items.length, 1100);
  assert.equal(r.articles().length, 250);
  assert.match(r.nodes.get("#count").textContent, /^250 of 1100 items/);

  r.filter("Source 0");
  assert.equal(r.articles().length, 10);
  assert.equal(r.articles()[0].href, "https://article.test/0/9");
  assert.match(r.nodes.get("#count").textContent, /^10 items/);
});

test("source search narrows chips without changing subscriptions or the selected source", async () => {
  const { feeds, entries } = fixture([2, 3, 4]);
  const r = await makeReader(feeds, entries);
  r.filter("Source 0");
  const search = r.nodes.get("#sourceSearch");
  search.value = "source 2";
  search.oninput();
  const chips = r.nodes.get("#chips").children;
  assert.deepEqual(chips.filter(row => !row.hidden).map(row => row.dataset.source), ["All", "Source 0", "Source 2"]);
  assert.equal(r.articles().length, 2);
  r.filter("Source 2");
  assert.equal(r.articles().length, 4);
  assert.equal(vm.runInContext("FEEDS.length", r.context), 3);
  search.value = "";
  search.oninput();
  assert.equal(r.nodes.get("#chips").children.filter(chip => !chip.hidden).length, 4);
});

test("pinned sources stay first after reload without changing subscriptions or the selected source", async () => {
  const { feeds, entries } = fixture([2, 3, 4]);
  const r = await makeReader(feeds, entries);
  r.filter("Source 0");
  const source2 = r.nodes.get("#chips").children.find(row => row.dataset.source === "Source 2");
  r.click(source2.children[1]);
  assert.deepEqual(r.nodes.get("#chips").children.map(row => row.dataset.source), ["All", "Source 2", "Source 0", "Source 1"]);
  assert.equal(r.articles().length, 2);
  assert.equal(vm.runInContext("FEEDS.length", r.context), 3);
  assert.deepEqual(JSON.parse(r.storage.get("fs:sourceFavorites")), [feeds[2].xmlUrl]);
  const reloaded = await makeReader(feeds, entries, Infinity, r.storage);
  assert.equal(reloaded.nodes.get("#chips").children[1].dataset.source, "Source 2");
  reloaded.click(reloaded.nodes.get("#chips").children[1].children[1]);
  assert.deepEqual(JSON.parse(reloaded.storage.get("fs:sourceFavorites")), []);
});

test("pin survives source rename and migrates existing name-based favorites", async () => {
  const { feeds, entries } = fixture([1, 1]);
  const storage = new Map([["fs:cfg", JSON.stringify({ favs: false, thumbs: false })], ["fs:sourceFavorites", JSON.stringify(["Source 1"])]]);
  const first = await makeReader(feeds, entries, Infinity, storage);
  assert.equal(first.nodes.get("#chips").children[1].dataset.source, "Source 1");
  assert.deepEqual(JSON.parse(storage.get("fs:sourceFavorites")), [feeds[1].xmlUrl]);
  feeds[1].title = "Renamed source";
  entries.get(feeds[1].xmlUrl).forEach(item => { item.source = feeds[1].title; });
  const reloaded = await makeReader(feeds, entries, Infinity, storage);
  assert.equal(reloaded.nodes.get("#chips").children[1].dataset.source, "Renamed source");
  assert.equal(reloaded.nodes.get("#chips").children[1].children[1].textContent, "★");
});

test("legacy name-based favorites migrate for feeds with no current items", async () => {
  const { feeds, entries } = fixture([1, 1]);
  entries.set(feeds[1].xmlUrl, []);
  const storage = new Map([["fs:cfg", JSON.stringify({ favs: false, thumbs: false })], ["fs:sourceFavorites", JSON.stringify(["Source 1"])]]);
  await makeReader(feeds, entries, Infinity, storage);
  assert.deepEqual(JSON.parse(storage.get("fs:sourceFavorites")), [feeds[1].xmlUrl]);
  feeds[1].title = "Renamed source";
  entries.set(feeds[1].xmlUrl, [{
    id: "entry-1-0", source: feeds[1].title, feedUrl: feeds[1].xmlUrl, title: "Article 1/0",
    url: "https://article.test/1/0", ts: 10000,
  }]);
  const reloaded = await makeReader(feeds, entries, Infinity, storage);
  assert.equal(reloaded.nodes.get("#chips").children[1].dataset.source, "Renamed source");
  assert.equal(reloaded.nodes.get("#chips").children[1].children[1].textContent, "★");
});

test("failed pin writes leave the previous selection intact and show an error", async () => {
  const { feeds, entries } = fixture([1, 1]);
  const reader = await makeReader(feeds, entries);
  reader.filter("Source 0");
  const setItem = reader.context.localStorage.setItem;
  reader.context.localStorage.setItem = (key, value) => {
    if (key === "fs:sourceFavorites") throw new Error("Quota exceeded");
    setItem(key, value);
  };
  reader.click(reader.nodes.get("#chips").children[2].children[1]);
  assert.equal(reader.nodes.get("#chips").children[2].children[1].textContent, "☆");
  assert.equal(reader.nodes.get("#sourceSelection").textContent, "Source 0");
  assert.equal(reader.articles().length, 1);
  assert.match(reader.nodes.get("#sourceError").textContent, /Could not save/);
  assert.equal(reader.storage.has("fs:sourceFavorites"), false);
  reader.context.localStorage.setItem = setItem;
  reader.click(reader.nodes.get("#chips").children[2].children[1]);
  assert.equal(reader.nodes.get("#sourceError").textContent, "");
  assert.deepEqual(JSON.parse(reader.storage.get("fs:sourceFavorites")), [feeds[1].xmlUrl]);
});

test("a source named All is distinct from the All filter and can be pinned", async () => {
  const { feeds, entries } = fixture([2, 1]);
  feeds[0].title = "All";
  entries.get(feeds[0].xmlUrl).forEach(item => { item.source = "All"; });
  const reader = await makeReader(feeds, entries);
  const allSource = reader.nodes.get("#chips").children.find(row => row.dataset.source === "All" && !row.dataset.all);
  assert.equal(allSource.children[0].textContent, "All (source)");
  reader.click(allSource.children[1]);
  assert.deepEqual(JSON.parse(reader.storage.get("fs:sourceFavorites")), [feeds[0].xmlUrl]);
  const pinned = reader.nodes.get("#chips").children.find(row => row.dataset.source === "All" && !row.dataset.all);
  reader.click(pinned.children[0]);
  assert.equal(reader.articles().length, 2);
  assert.equal(reader.nodes.get("#sourceSelection").textContent, "All (source)");
  reader.click(reader.nodes.get("#chips").children[0].children[0]);
  assert.equal(reader.articles().length, 3);
});

test("shared page URLs keep distinct entry IDs and independent source memberships", async () => {
  const { feeds, entries } = fixture([3, 1]);
  const first = entries.get(feeds[0].xmlUrl);
  first.forEach(item => { item.url = "https://article.test/changelog"; });
  first[2].id = first[0].id;
  const other = entries.get(feeds[1].xmlUrl)[0];
  other.url = first[0].url;
  other.id = first[0].id;
  const r = await makeReader(feeds, entries);
  assert.equal(vm.runInContext("ITEMS.length", r.context), 3);
  r.filter("Source 0");
  assert.equal(r.articles().length, 2);
  r.filter("Source 1");
  assert.equal(r.articles().length, 1);
});

test("future duplicate cannot suppress an eligible article", async () => {
  const { feeds, entries } = fixture([2]);
  const items = entries.get(feeds[0].xmlUrl);
  items[0].id = items[1].id;
  items[0].ts = Date.now() + 3 * 86400000;
  items[1].ts = Date.now() - 1000;
  const reader = await makeReader(feeds, entries);
  assert.equal(vm.runInContext("ITEMS.length", reader.context), 1);
  assert.equal(vm.runInContext("ITEMS[0].ts", reader.context), items[1].ts);
});

test("subscription aliases and explicit IDs remain distinct from URL fallbacks", async () => {
  const { feeds, entries } = fixture([3]);
  const items = entries.get(feeds[0].xmlUrl);
  items[0].id = "https://article.test/fallback";
  items[0].url = "https://article.test/explicit";
  items[1].id = "";
  items[1].url = items[0].id;
  items[2].id = "last";
  feeds.push({ ...feeds[0], title: "Alias" });
  const r = await makeReader(feeds, entries);
  r.context.loadFeed = async feed => items.map(item => ({ ...item, source: feed.title }));
  await vm.runInContext("run()", r.context);
  assert.equal(vm.runInContext("ITEMS.length", r.context), 6);
  r.filter("Alias");
  assert.equal(r.articles().length, 3);
});

test("Atom IDs and RSS GUIDs survive parsing when entries reuse a page URL", async () => {
  const { feeds, entries } = fixture([1]);
  const r = await makeReader(feeds, entries);
  for (const [rootName, idTag] of [["feed", "id"], ["rss", "guid"]]) {
    r.context.DOMParser = class {
      parseFromString() {
        return {
          documentElement: { tagName: rootName, children: [] },
          querySelector: () => null,
          querySelectorAll: () => ["first", "second"].map(id => ({
            children: [
              { tagName: idTag, textContent: id },
              { tagName: "title", textContent: id },
              { tagName: "link", textContent: "https://article.test/changelog", getAttribute: () => null },
            ],
            getElementsByTagName: () => [],
          })),
        };
      }
    };
    const parsed = vm.runInContext('parseFeed("xml", "Feed", "https://feed.test/feed")', r.context);
    assert.deepEqual(Array.from(parsed, item => item.id), ["first", "second"]);
    assert.equal(parsed[0].url, parsed[1].url);
  }
});

test("publication dates take precedence over update dates regardless of XML order", async () => {
  const { feeds, entries } = fixture([1]);
  const r = await makeReader(feeds, entries);
  r.context.DOMParser = class {
    parseFromString() {
      return {
        documentElement: { tagName: "feed", children: [] },
        querySelector: () => null,
        querySelectorAll: () => [{
          children: [
            { tagName: "updated", textContent: "2026-11-01T12:00:00Z" },
            { tagName: "published", textContent: "2026-10-01T12:00:00Z" },
            { tagName: "title", textContent: "Article" },
            { tagName: "link", textContent: "https://article.test/story", getAttribute: () => null },
          ],
          getElementsByTagName: () => [],
        }],
      };
    }
  };
  const parsed = vm.runInContext('parseFeed("xml", "Feed", "https://feed.test/feed")', r.context);
  assert.equal(parsed[0].ts, Date.parse("2026-10-01T12:00:00Z"));
});

test("a dc:date takes precedence over an updated timestamp", async () => {
  const { feeds, entries } = fixture([1]);
  const reader = await makeReader(feeds, entries);
  reader.context.DOMParser = class {
    parseFromString() {
      return {
        documentElement: { tagName: "feed", children: [] },
        querySelector: () => null,
        querySelectorAll: () => [{
          children: [
            { tagName: "updated", textContent: "2026-11-01T12:00:00Z" },
            { tagName: "dc:date", textContent: "2026-10-01T12:00:00Z" },
            { tagName: "title", textContent: "Article" },
            { tagName: "link", textContent: "https://article.test/story", getAttribute: () => null },
          ],
          getElementsByTagName: () => [],
        }],
      };
    }
  };
  const parsed = vm.runInContext('parseFeed("xml", "Feed", "https://feed.test/feed")', reader.context);
  assert.equal(parsed[0].ts, Date.parse("2026-10-01T12:00:00Z"));
});

test("invalid dates fall back to the first parseable timestamp", async () => {
  const { feeds, entries } = fixture([1]);
  const reader = await makeReader(feeds, entries);
  reader.context.DOMParser = class {
    parseFromString() {
      return {
        documentElement: { tagName: "feed", children: [] },
        querySelector: () => null,
        querySelectorAll: () => [{
          children: [
            { tagName: "published", textContent: "invalid date" },
            { tagName: "dc:date", textContent: "also invalid" },
            { tagName: "updated", textContent: "2026-11-01T12:00:00Z" },
            { tagName: "title", textContent: "Article" },
            { tagName: "link", textContent: "https://article.test/story", getAttribute: () => null },
          ],
          getElementsByTagName: () => [],
        }, {
          children: [
            { tagName: "published", textContent: "invalid date" },
            { tagName: "updated", textContent: "also invalid" },
            { tagName: "title", textContent: "Undated article" },
            { tagName: "link", textContent: "https://article.test/undated", getAttribute: () => null },
          ],
          getElementsByTagName: () => [],
        }],
      };
    }
  };
  const parsed = vm.runInContext('parseFeed("xml", "Feed", "https://feed.test/feed")', reader.context);
  assert.equal(parsed[0].ts, Date.parse("2026-11-01T12:00:00Z"));
  assert.equal(parsed[1].ts, 0);
});

test("future dates display their actual date instead of a false one-minute age", async () => {
  const { feeds, entries } = fixture([1]);
  const r = await makeReader(feeds, entries);
  const future = Date.now() + 30 * 86400000;
  assert.equal(r.context.rel(future), new Date(future).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" }));
});

test("Show more reaches the complete source and resets on source changes and refresh", async () => {
  const { feeds, entries } = fixture([600, 10]);
  const r = await makeReader(feeds, entries);
  r.filter("Source 0");
  const more = () => r.nodes.get("#list").children.find(n => n.className === "load-more");
  assert.equal(r.articles().length, 250);
  r.click(more());
  assert.equal(r.articles().length, 500);
  assert.equal(r.articles()[250].focused, true);
  r.filter("Source 0");
  assert.equal(r.articles().length, 500);
  assert.equal(more().textContent, "Show 100 more");
  r.click(more());
  assert.equal(r.articles().length, 600);
  assert.equal(more(), undefined);
  assert.equal(r.articles().at(-1).href, "https://article.test/0/0");
  assert.equal(r.articles()[500].focused, true);

  r.filter("All");
  assert.equal(r.articles().length, 250);
  r.click(more());
  await vm.runInContext("run()", r.context);
  assert.equal(r.articles().length, 250);
  assert.equal(vm.runInContext("ITEMS.length", r.context), 610);
});

test("a failed refresh preserves cached source entries beyond the first display page", async () => {
  const { feeds, entries } = fixture([600, 10]);
  const r = await makeReader(feeds, entries);
  r.context.loadFeed = async feed => {
    if (feed.xmlUrl === feeds[0].xmlUrl) throw new Error("offline");
    return entries.get(feed.xmlUrl);
  };
  await vm.runInContext("run()", r.context);
  r.filter("Source 0");
  assert.equal(vm.runInContext("ITEMS.filter(i => i.source === FILTER).length", r.context), 600);
  assert.match(r.nodes.get("#count").textContent, /^250 of 600 items.*1 failed/);
});

test("offline snapshot bounds do not discard loaded source history", async () => {
  const { feeds, entries } = fixture([6000]);
  const r = await makeReader(feeds, entries);
  assert.equal(vm.runInContext("ITEMS.length", r.context), 6000);
  assert.equal(JSON.parse(r.storage.get("fs:snap")).items.length, 5000);
});

test("quota-limited snapshots retain the largest fitting prefix", async () => {
  const { feeds, entries } = fixture([1100]);
  const r = await makeReader(feeds, entries, 250);
  assert.equal(JSON.parse(r.storage.get("fs:snap")).items.length, 250);
  assert.equal(vm.runInContext("ITEMS.length", r.context), 1100);
});

test("oversized entry lists fail before materializing individual articles", async () => {
  const { feeds, entries } = fixture([1]);
  const r = await makeReader(feeds, entries);
  r.context.DOMParser = class {
    parseFromString() {
      return {
        documentElement: { tagName: "rss", children: [] },
        querySelector: () => null,
        querySelectorAll: () => ({ length: 10001 }),
      };
    }
  };
  assert.throws(
    () => vm.runInContext('parseFeed("xml", "Large", "https://feed.test/large")', r.context),
    /entry limit/,
  );
});

test("refresh retains earlier articles from subscribed sources", async () => {
  const { feeds, entries } = fixture([3, 1]);
  const r = await makeReader(feeds, entries);
  const old = entries.get(feeds[0].xmlUrl);
  entries.set(feeds[0].xmlUrl, [{ ...old[2], id: "newer", title: "Newer", ts: 20000 }]);
  await vm.runInContext("run()", r.context);
  r.filter("Source 0");
  assert.equal(r.articles().length, 4);
  assert.equal(vm.runInContext("ITEMS.filter(i => i.source === 'Source 0').length", r.context), 4);
  assert.equal(JSON.parse(r.storage.get("fs:snap")).items.length, 5);
});

test("unsubscribed sources are excluded from retained history", async () => {
  const { feeds, entries } = fixture([2, 2]);
  const r = await makeReader(feeds, entries);
  vm.runInContext("overlay.removed.push('https://feed.test/0.xml')", r.context);
  await vm.runInContext("run()", r.context);
  assert.equal(vm.runInContext("ITEMS.length", r.context), 2);
  assert.equal(JSON.parse(r.storage.get("fs:snap")).items.length, 2);
});

test("Reader prefers published Model Feed JSON instead of refetching XML", async () => {
  const xmlUrl = "https://reader.test/demo.xml";
  const jsonUrl = "https://reader.test/demo.json";
  const feed = { title: "Demo alias", xmlUrl, icon: "https://example.test/icon.png" };
  const r = await makeReader([feed], new Map([[xmlUrl, []]]));
  const calls = [];
  r.context.fetch = async url => {
    calls.push(url);
    if (url !== jsonUrl) throw new Error("unexpected network request");
    return new Response(JSON.stringify({
      format: "feedseek-model-feed", version: 1, source_key: "demo",
      title: "Demo", feed_url: jsonUrl, source_feed: xmlUrl,
      items: [{ id: "urn:one", title: "Article", text: "Article summary",
        text_kind: "summary", url: "https://example.test/article" }],
    }));
  };
  const items = await r.nativeLoadFeed(feed, undefined, jsonUrl);
  assert.equal(items.length, 1);
  assert.equal(items[0].source, "Demo alias");
  assert.equal(items[0].desc, "Article summary");
  assert.deepEqual(calls, [jsonUrl]);
});

test("Reader falls back to XML for malformed or mismatched Model Feed JSON", async () => {
  const xmlUrl = "https://reader.test/demo.xml";
  const jsonUrl = "https://reader.test/demo.json";
  const feed = { title: "Demo", xmlUrl };
  const r = await makeReader([feed], new Map([[xmlUrl, []]]));
  const calls = [];
  r.context.fetch = async url => {
    calls.push(url);
    return new Response(url === jsonUrl
      ? JSON.stringify({ format: "not-feedseek", items: [] })
      : "<rss><channel/></rss>");
  };
  r.context.parseFeed = (_xml, source, feedUrl) =>
    [{ source, feedUrl, title: "XML fallback", url: "https://example.test/xml" }];
  const items = await r.nativeLoadFeed(feed, undefined, jsonUrl);
  assert.equal(items[0].title, "XML fallback");
  assert.deepEqual(calls, [jsonUrl, xmlUrl]);
});

test("Reader selects JSON only for same-origin feeds in published catalog", async () => {
  const xmlUrl = "https://reader.test/demo.xml";
  const jsonUrl = "https://reader.test/demo.json";
  const foreign = "https://other.test/rss.xml";
  const feeds = [{ title: "Demo", xmlUrl }, { title: "Foreign", xmlUrl: foreign }];
  const entries = new Map(feeds.map(f => [f.xmlUrl, [{
    id: f.title, source: f.title, feedUrl: f.xmlUrl, title: f.title,
    url: "https://article.test/" + f.title, ts: 1,
  }]]));
  const r = await makeReader(feeds, entries);
  const calls = [];
  const opml = '<opml><body>' + feeds.map(f =>
    '<outline title="' + f.title + '" xmlUrl="' + f.xmlUrl + '"/>'
  ).join("") + '</body></opml>';
  r.context.fetch = async url => new Response(
    url === "https://reader.test/model-feeds.json"
      ? JSON.stringify({
        format: "feedseek-model-feed-catalog", version: 1, feeds: [
          { feed_url: xmlUrl, model_feed_url: jsonUrl },
          { feed_url: foreign, model_feed_url: "https://other.test/rss.json" },
        ],
      })
      : opml
  );
  r.context.loadFeed = async (feed, _signal, modelUrl) => {
    calls.push([feed.xmlUrl, modelUrl]);
    return entries.get(feed.xmlUrl);
  };
  await vm.runInContext("run()", r.context);
  assert.deepEqual(new Map(calls), new Map([[xmlUrl, jsonUrl], [foreign, undefined]]));
});


test("foreign-only subscriptions refresh without requesting the local Model Feed catalog", async () => {
  const { feeds, entries } = fixture([2, 1]);
  const r = await makeReader(feeds, entries);
  const calls = [];
  const opml = '<opml><body>' + feeds.map(f =>
    '<outline title="' + f.title + '" xmlUrl="' + f.xmlUrl + '"/>'
  ).join("") + '</body></opml>';
  r.context.fetch = async url => {
    calls.push(url);
    if (url.endsWith("model-feeds.json")) throw new Error("catalog must not be requested");
    return new Response(opml);
  };
  const loaded = [];
  r.context.loadFeed = async (feed, _signal, modelUrl) => {
    loaded.push([feed.xmlUrl, modelUrl]);
    return entries.get(feed.xmlUrl);
  };
  await vm.runInContext("run()", r.context);
  assert.deepEqual(calls, ["https://reader.test/subscriptions.opml"]);
  assert.deepEqual(loaded, feeds.map(f => [f.xmlUrl, undefined]));
});

test("foreign feed loads while the first 12 local feeds wait for the catalog", async () => {
  const localFeeds = Array.from({ length: 12 }, (_, i) => ({
    title: "Local " + i, xmlUrl: "https://reader.test/local_" + i + ".xml",
  }));
  const foreign = { title: "Foreign", xmlUrl: "https://outside.test/rss.xml" };
  const feeds = [...localFeeds, foreign];
  const entries = new Map(feeds.map(f => [f.xmlUrl, [{
    id: f.title, source: f.title, feedUrl: f.xmlUrl,
    title: f.title, url: "https://article.test/" + f.title, ts: 1,
  }]]));
  const r = await makeReader(feeds, entries);
  const opml = '<opml><body>' + feeds.map(f =>
    '<outline title="' + f.title + '" xmlUrl="' + f.xmlUrl + '"/>'
  ).join("") + '</body></opml>';
  let resolveCatalog;
  const pendingCatalog = new Promise(resolve => { resolveCatalog = resolve; });
  let catalogCalls = 0;
  r.context.fetch = async url => {
    if (url === "https://reader.test/model-feeds.json") {
      catalogCalls++;
      return pendingCatalog;
    }
    return new Response(opml);
  };
  let foreignStarted;
  const foreignRead = new Promise(resolve => { foreignStarted = resolve; });
  const loaded = [];
  r.context.loadFeed = async (feed, _signal, modelUrl) => {
    loaded.push([feed.xmlUrl, modelUrl]);
    if (feed.xmlUrl === foreign.xmlUrl) foreignStarted();
    return entries.get(feed.xmlUrl);
  };
  const refresh = vm.runInContext("run()", r.context);
  let timer;
  try {
    await Promise.race([
      foreignRead,
      new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error("foreign feed blocked by catalog")), 1000);
      }),
    ]);
    assert.equal(catalogCalls, 1);
    assert.deepEqual(loaded, [[foreign.xmlUrl, undefined]]);
  } finally {
    clearTimeout(timer);
    resolveCatalog(new Response(JSON.stringify({
      format: "feedseek-model-feed-catalog", version: 1,
      feeds: localFeeds.map((feed, i) => ({
        feed_url: feed.xmlUrl, model_feed_url: `https://reader.test/local_${i}.json`,
      })),
    })));
    await refresh;
  }
  assert.equal(loaded.length, 13);
  assert.equal(loaded[0][0], foreign.xmlUrl);
  assert.deepEqual(new Map(loaded), new Map([
    [foreign.xmlUrl, undefined],
    ...localFeeds.map((feed, i) => [feed.xmlUrl, `https://reader.test/local_${i}.json`]),
  ]));
});

test("startup persists retired proxy migration without losing settings", async () => {
  const { feeds, entries } = fixture([1]);
  const storage = new Map([["fs:cfg", JSON.stringify({
    proxy: "https://feeds-proxy.travny.workers.dev/?url=",
    favs: false, thumbs: false, custom: "preserved",
  })]]);
  const reader = await makeReader(feeds, entries, Infinity, storage);
  assert.equal(JSON.parse(storage.get("fs:cfg")).proxy, "https://feeds.bartek.lol/?url=");
  assert.equal(JSON.parse(storage.get("fs:cfg")).custom, "preserved");
  assert.equal(vm.runInContext("cfg.proxy", reader.context), "https://feeds.bartek.lol/?url=");
});

test("directory deep link opens the requested source and All clears it", async () => {
  const { feeds, entries } = fixture([2, 3]);
  const oldUrl = feeds[0].xmlUrl;
  feeds[0].xmlUrl = "https://reader.test/0.xml";
  feeds[0].title = "Renamed subscription";
  entries.set(feeds[0].xmlUrl, entries.get(oldUrl).map(i => ({...i, feedUrl: feeds[0].xmlUrl, source: feeds[0].title})));
  const r = await makeReader(feeds, entries, Infinity, null, "?feed=0.xml&legacy=1#test");
  assert.equal(r.articles().length, 2);
  assert.equal(r.nodes.get("#sourceSelection").textContent, "Renamed subscription");
  r.filter("Renamed subscription");
  assert.equal(r.articles().length, 2);
  r.filter("All");
  assert.equal(r.articles().length, 5);
  assert.equal(r.context.location.href, "https://reader.test/reader/?legacy=1#test");
});

test("fragment deep link opens the requested source and All clears it", async () => {
  const { feeds, entries } = fixture([2, 3]);
  const oldUrl = feeds[0].xmlUrl;
  feeds[0].xmlUrl = "https://reader.test/0.xml";
  entries.set(feeds[0].xmlUrl, entries.get(oldUrl).map(i => ({...i, feedUrl: feeds[0].xmlUrl})));
  const r = await makeReader(feeds, entries, Infinity, null, "#feed=0.xml");
  assert.equal(r.articles().length, 2);
  r.filter("All");
  assert.equal(r.articles().length, 5);
  assert.equal(r.context.location.href, "https://reader.test/reader/");
});

test("fragment changes switch the source in an open reader", async () => {
  const { feeds, entries } = fixture([2, 3]);
  feeds.forEach((feed, index) => {
    const items = entries.get(feed.xmlUrl);
    feed.xmlUrl = `https://reader.test/${index}.xml`;
    entries.set(feed.xmlUrl, items.map(i => ({...i, feedUrl: feed.xmlUrl})));
  });
  const r = await makeReader(feeds, entries, Infinity, null, "#feed=0.xml");
  const go = hash => {
    r.context.location.href = "https://reader.test/reader/" + hash;
    r.listeners.hashchange();
  };
  assert.equal(r.articles().length, 2);
  go("#feed=1.xml");
  assert.equal(r.articles().length, 3);
  go("");
  assert.equal(r.articles().length, 5);
  go("#feed=0.xml");
  assert.equal(r.articles().length, 2);
});

test("missing linked source does not silently show unrelated articles", async () => {
  const { feeds, entries } = fixture([2, 3]);
  const r = await makeReader(feeds, entries, Infinity, null, "?feed=Missing.xml");
  assert.equal(r.articles().length, 0);
  assert.equal(r.nodes.get("#sourceSelection").textContent, "Requested feed");
  assert.ok(!r.nodes.get("#chips").children.some(row => row.dataset.source === "Missing"));
  const star = r.nodes.get("#chips").children.find(row => row.dataset.source === "Source 0").children[1];
  r.click(star);
  assert.equal(r.nodes.get("#sourceSelection").textContent, "Requested feed");
  assert.equal(r.articles().length, 0);
  r.filter("All");
  assert.equal(r.articles().length, 5);
});

/** Second run() with per-feed gates; the harness has already finished startup. */
async function coldRun(r, feeds, entries) {
  const gates = new Map(feeds.map(f => {
    let open;
    const wait = new Promise(resolve => { open = resolve; });
    return [f.xmlUrl, { wait, open }];
  }));
  const order = [];
  vm.runInContext("ITEMS=[]; SOURCES=[]; hydrated=false", r.context);
  r.context.loadFeed = async feed => {
    order.push(feed.title);
    await gates.get(feed.xmlUrl).wait;
    return entries.get(feed.xmlUrl);
  };
  const done = vm.runInContext("run()", r.context);
  const flush = () => new Promise(resolve => setTimeout(resolve, 5));
  await flush();
  return { done, order, release: async i => { gates.get(feeds[i].xmlUrl).open(); await flush(); } };
}

test("cold start renders the first feed before the last one arrives", async () => {
  const { feeds, entries } = fixture([2, 3]);
  const r = await makeReader(feeds, entries);
  const cold = await coldRun(r, feeds, entries);
  assert.equal(r.articles().length, 0);
  await cold.release(0);
  assert.equal(r.articles().length, 2);
  await cold.release(1);
  await cold.done;
  assert.equal(r.articles().length, 5);
});

test("partial results never redraw a scrolled list", async () => {
  const { feeds, entries } = fixture([2, 3]);
  const r = await makeReader(feeds, entries);
  const cold = await coldRun(r, feeds, entries);
  r.context.window.scrollY = 300;
  await cold.release(0);
  assert.equal(r.articles().length, 0);
  r.context.window.scrollY = 0;
  await cold.release(1);
  await cold.done;
  assert.equal(r.articles().length, 5);
});

test("cached list stays put until the refresh ends", async () => {
  const { feeds, entries } = fixture([1, 1]);
  const r = await makeReader(feeds, entries);
  const cold = await coldRun(r, feeds, entries);
  vm.runInContext("hydrated=true", r.context);
  await cold.release(0);
  assert.equal(r.articles().length, 0);
  await cold.release(1);
  await cold.done;
  assert.equal(r.articles().length, 2);
});

test("a deep-linked feed loads first", async () => {
  const feeds = [0, 1, 2].map(i => ({ title: `Source ${i}`, xmlUrl: `https://reader.test/f${i}.xml` }));
  const entries = new Map(feeds.map((f, i) => [f.xmlUrl, [
    { id: `e${i}`, source: f.title, feedUrl: f.xmlUrl, title: "t", url: `https://article.test/${i}`, ts: i }]]));
  const r = await makeReader(feeds, entries, Infinity, null, "#feed=f2.xml");
  const cold = await coldRun(r, feeds, entries);
  assert.equal(cold.order[0], "Source 2");
  await cold.release(2);
  assert.equal(r.articles().length, 1);
  for (const i of [0, 1]) await cold.release(i);
  await cold.done;
});

test("refresh keeps the reading position when entries share a page URL", async () => {
  const { feeds, entries } = fixture([8]);
  for (const item of entries.get(feeds[0].xmlUrl)) item.url = "https://article.test/changelog";
  const r = await makeReader(feeds, entries);
  const { window } = r.context;
  // 100 px rows; three rows are scrolled past.
  Element.prototype.getBoundingClientRect = function () {
    const top = r.articles().indexOf(this) * 100 - window.scrollY;
    return { top, bottom: top + 100 };
  };
  try {
    window.scrollY = 300;
    window.scrollBy = (_, y) => { window.scrollY += y; };
    const key = r.articles()[3].dataset.key;
    const [first] = entries.get(feeds[0].xmlUrl);
    entries.get(feeds[0].xmlUrl).push({ ...first, id: "new-1", ts: 90 }, { ...first, id: "new-2", ts: 91 });
    await vm.runInContext("run()", r.context);
    assert.equal(window.scrollY, 500, "two new rows above the anchor");
    assert.equal(r.articles()[5].dataset.key, key);
  } finally {
    delete Element.prototype.getBoundingClientRect;
  }
});

test("an empty deep-linked feed does not hold back the others", async () => {
  const feeds = [0, 1].map(i => ({ title: `Source ${i}`, xmlUrl: `https://reader.test/f${i}.xml` }));
  const entries = new Map([[feeds[0].xmlUrl, [
    { id: "a", source: "Source 0", feedUrl: feeds[0].xmlUrl, title: "t", url: "https://article.test/a", ts: 1 }]],
  [feeds[1].xmlUrl, []]]);
  const r = await makeReader(feeds, entries, Infinity, null, "#feed=f1.xml");
  const cold = await coldRun(r, feeds, entries);
  await cold.release(1);
  assert.equal(vm.runInContext("ITEMS.length", r.context), 0);
  await cold.release(0);
  assert.equal(vm.runInContext("ITEMS.length", r.context), 1);
  await cold.done;
});

test("throttled results are drawn even when the next feed stalls", async () => {
  const { feeds, entries } = fixture([1, 2, 1]);
  const r = await makeReader(feeds, entries);
  const cold = await coldRun(r, feeds, entries);
  await cold.release(0);
  await cold.release(1);
  assert.equal(r.articles().length, 1);
  for (let i = 0; i < 100 && r.articles().length < 3; i++) await new Promise(resolve => setTimeout(resolve, 50));
  assert.equal(r.articles().length, 3);
  await cold.release(2);
  await cold.done;
});

test("the final render gives focus back to the same article", async () => {
  const { feeds, entries } = fixture([2, 1]);
  const r = await makeReader(feeds, entries);
  const cold = await coldRun(r, feeds, entries);
  await cold.release(0);
  const before = r.articles()[1];
  r.context.document.activeElement = { closest: () => before };
  before.getBoundingClientRect = () => ({ top: 100, bottom: 200 });
  Element.prototype.getBoundingClientRect = () => ({ top: 100, bottom: 200 });
  r.context.window.scrollBy = () => {};
  try {
    await cold.release(1);
    await cold.done;
  } finally {
    delete Element.prototype.getBoundingClientRect;
  }
  const after = r.articles().find(item => item.dataset.key === before.dataset.key);
  assert.notEqual(after, before);
  assert.equal(after.focused, true);
});

test("switching feeds mid-load stops waiting for the original deep link", async () => {
  const feeds = [0, 1].map(i => ({ title: `Source ${i}`, xmlUrl: `https://reader.test/f${i}.xml` }));
  const entries = new Map(feeds.map((f, i) => [f.xmlUrl, [
    { id: `e${i}`, source: f.title, feedUrl: f.xmlUrl, title: "t", url: `https://article.test/${i}`, ts: i }]]));
  const r = await makeReader(feeds, entries, Infinity, null, "#feed=f1.xml");
  const cold = await coldRun(r, feeds, entries);
  vm.runInContext('linkedFeed = canonicalFeed("https://reader.test/f0.xml")', r.context);
  await cold.release(0);
  assert.equal(r.articles().length, 1);
  await cold.release(1);
  await cold.done;
});
