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
    querySelector: () => (base ? node({ href: base }) : null),
    querySelectorAll: (selector) => (selector.startsWith("link") ? links.map(node) : anchors),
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

test("sniff reads past prologues and rejects look-alikes", () => {
  assert.equal(catcher.sniff('<?xml version="1.0"?><!-- x --><rss version="2.0">'), "RSS");
  assert.equal(catcher.sniff('<feed xmlns="http://www.w3.org/2005/Atom">'), "Atom");
  assert.equal(catcher.sniff('{"version":"https:\\/\\/jsonfeed.org\\/version\\/1.1"}'), "JSON");
  assert.equal(catcher.sniff('<!doctype html><html><title>rss</title>'), "");
  assert.equal(catcher.feedTitle("<rss><channel><title><![CDATA[ Hi ]]></title>", "RSS"), "Hi");
});

test("the Reader hand-off carries address and title in the hash", () => {
  const link = new URL(catcher.readerLink({ url: "https://example.com/f?a=1&b=2", title: "A & B" }));
  assert.equal(link.origin + link.pathname, "https://rss.bartek.lol/reader/");
  const params = new URLSearchParams(link.hash.slice(1));
  assert.deepEqual([params.get("add"), params.get("title")], ["https://example.com/f?a=1&b=2", "A & B"]);
});
