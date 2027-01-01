import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import vm from "node:vm";

const source = await readFile(new URL("../detect.js", import.meta.url), "utf8");
const context = vm.createContext({ URL, URLSearchParams });
vm.runInContext(source, context);
const catcher = context.FeedCatcher;

// Objects made inside the vm have another realm's prototypes.
const plain = (value) => JSON.parse(JSON.stringify(value));

const node = (attributes) => ({ getAttribute: (name) => attributes[name] ?? null });

function page({ links = [], anchors = [], base = null, title = "Site", html = "" } = {}) {
  return {
    title,
    documentElement: { innerHTML: html },
    querySelector: (selector) => (selector === "base[href]" && base ? node({ href: base }) : null),
    querySelectorAll: (selector) => {
      if (selector === 'link[rel~="alternate"][type], link[rel~="feed"]') return links.map(node);
      return selector === "a[href]" ? anchors : [];
    },
  };
}

test("declared feeds resolve against <base> and skip non-feed types", () => {
  const doc = page({
    base: "/blog/",
    links: [
      { type: "application/rss+xml; charset=utf-8", href: "rss.xml", title: "Posts" },
      { type: "application/json", href: "/api/feed" },
      { type: "application/activity+json", href: "/actor" },
      { type: "application/xml", href: "/sitemap.xml" },
      { type: "application/rss+xml" },
      { type: "application/rss+xml", href: "" },
    ],
  });
  assert.deepEqual(plain(catcher.declaredFeeds(doc, "https://example.com/x")), [
    ["https://example.com/blog/rss.xml", "Posts", "RSS"],
    ["https://example.com/api/feed", null, "JSON"],
  ]);
});

test("anchors are guesses, declared links are not, and one address is listed once", () => {
  const doc = page({
    links: [{ type: "application/atom+xml", href: "/atom.xml" }],
    anchors: [
      { href: "https://example.com/atom.xml", textContent: "Subscribe" },
      { href: "https://example.com/news/feed", textContent: "News" },
      { href: "mailto:feed", textContent: "no" },
    ],
  });
  const feeds = plain(catcher.pageFeeds(doc, new URL("https://example.com/")));
  assert.deepEqual(feeds.map((feed) => [feed.url, feed.guess]), [
    ["https://example.com/atom.xml", false],
    ["https://example.com/news/feed", true],
  ]);
  assert.equal(feeds[0].title, "Site");
});

test("known hosts get the feeds they do not declare", () => {
  const urls = (address, options) =>
    plain(catcher.pageFeeds(page(options), new URL(address))).map((feed) => feed.url);
  assert.deepEqual(urls("https://github.com/trvny/feedseek"), [
    "https://github.com/trvny/feedseek/releases.atom",
    "https://github.com/trvny/feedseek/commits.atom",
  ]);
  assert.deepEqual(urls("https://www.reddit.com/r/rss/"), ["https://www.reddit.com/r/rss/.rss"]);
  assert.deepEqual(urls("https://www.youtube.com/@x", { html: '"channelId":"UCabcdefghij0123456789"' }), [
    "https://www.youtube.com/feeds/videos.xml?channel_id=UCabcdefghij0123456789",
  ]);
});

test("GitHub sections are not mistaken for repositories", () => {
  const feeds = (path) => catcher.pageFeeds(page(), new URL(`https://github.com${path}`)).length;
  assert.equal(feeds("/settings/profile"), 0);
  assert.equal(feeds("/notifications"), 0);
  assert.equal(feeds("/owner/repo"), 2);
});

test("a linked feed file is found whatever its query says", () => {
  const anchors = [
    { href: "https://example.com/static/feed.xml?hl=pl", textContent: "RSS" },
    { href: "https://example.com/search?q=/feed", textContent: "no" },
  ];
  const feeds = catcher.pageFeeds(page({ anchors }), new URL("https://example.com/"));
  assert.deepEqual(plain(feeds.map((feed) => feed.url)), ["https://example.com/static/feed.xml?hl=pl"]);
});

test("an address guess does not override the declared format", () => {
  const doc = page({
    links: [{ type: "application/feed+json", href: "https://example.com/rss" }],
    anchors: [
      { href: "https://example.com/rss", textContent: "RSS" },
      { href: "https://example.com/feed.json#latest", textContent: "JSON" },
    ],
  });
  const feeds = catcher.pageFeeds(doc, new URL("https://example.com/"));
  assert.deepEqual(plain(feeds.map((feed) => feed.format)), ["JSON", "JSON"]);
});

test("sniff reads past prologues and rejects look-alikes", () => {
  assert.equal(catcher.sniff('<?xml version="1.0"?><!-- x --><rss version="2.0">'), "RSS");
  assert.equal(catcher.sniff('<feed xmlns="http://www.w3.org/2005/Atom">'), "Atom");
  assert.equal(catcher.sniff('{"version":"https:\\/\\/jsonfeed.org\\/version\\/1.1"}'), "JSON");
  assert.equal(catcher.sniff('<!doctype html><html><title>rss</title>'), "");
  assert.equal(catcher.feedTitle("<rss><channel><title><![CDATA[ Hi ]]></title>", "RSS"), "Hi");
});

test("a public page cannot send the search into the local network", () => {
  const may = (url) => catcher.mayProbe(url, "example.com");
  assert.equal(may("https://feeds.feedburner.com/x"), true);
  for (const host of ["localhost", "127.0.0.1", "0x7f.1", "192.168.0.1", "10.1.2.3", "172.20.0.1", "169.254.1.1",
    "[::1]", "[::ffff:127.0.0.1]", "[fd00::1]", "router", "nas.local", "localhost.", "nas.local."]) {
    assert.equal(may(`http://${host}/feed`), false, host);
  }
  assert.equal(catcher.mayProbe("http://127.0.0.1:8000/feed", "127.0.0.1"), true);
  assert.equal(may("file:///etc/passwd"), false);
});

test("the Reader hand-off carries address and title in the hash", () => {
  const link = new URL(catcher.readerLink({ url: "https://example.com/f?a=1&b=2", title: "A & B" }));
  assert.equal(link.origin + link.pathname, "https://rss.bartek.lol/reader/");
  const params = new URLSearchParams(link.hash.slice(1));
  assert.deepEqual([params.get("add"), params.get("title")], ["https://example.com/f?a=1&b=2", "A & B"]);
});
