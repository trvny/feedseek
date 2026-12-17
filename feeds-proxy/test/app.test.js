import assert from "node:assert/strict";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { unstable_readConfig } from "wrangler";

import app from "../src/app.js";

const challengeUrl = "https://feeds.bartek.lol/.well-known/openai-apps-challenge";

test("serves the OpenAI domain verification token as plain text", async () => {
  const response = await app.fetch(new Request(challengeUrl), {
    OPENAI_APPS_CHALLENGE: "challenge-token-123",
  });

  assert.equal(response.status, 200);
  assert.equal(response.headers.get("content-type"), "text/plain; charset=utf-8");
  assert.equal(response.headers.get("cache-control"), "no-store");
  assert.equal(await response.text(), "challenge-token-123");
});

test("serves verification on the canonical Feedseek MCP hostname", async () => {
  const ctx = { exports: {
    FeedseekSite: { fetch() { throw Error("Verification must not hit Pages"); } },
    FeedseekProxy: { fetch() { throw Error("Verification must not hit proxy"); } },
  } };
  const response = await app.fetch(new Request("https://rss.bartek.lol/.well-known/openai-apps-challenge"),
    { OPENAI_APPS_CHALLENGE: "canonical-token" }, ctx);
  assert.equal(response.status, 200);
  assert.equal(await response.text(), "canonical-token");
});

test("keeps the verification endpoint closed until a token is configured", async () => {
  const response = await app.fetch(new Request(challengeUrl), {});
  assert.equal(response.status, 404);
});

test("rejects write methods on the verification endpoint", async () => {
  const response = await app.fetch(
    new Request(challengeUrl, { method: "POST" }),
    { OPENAI_APPS_CHALLENGE: "challenge-token-123" },
  );

  assert.equal(response.status, 405);
  assert.equal(response.headers.get("allow"), "GET, HEAD");
});

test("routes WebSub topic requests around the cached subworker", async () => {
  const ctx = { exports: {
    FeedseekSite: { fetch() { throw Error("Cached site entrypoint must not receive WebSub topics"); } },
    FeedseekProxy: { fetch() { throw Error("Wrong proxy"); } },
  } };
  const originalFetch = globalThis.fetch;
  try {
    globalThis.fetch = async () => new Response("<feed/>");
    const result = await app.fetch(new Request("https://rss.bartek.lol/jbzd.xml"), {}, ctx);
    assert.equal(result.status, 200);
    assert.equal(await result.text(), "<feed/>");
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("loads the current WebMCP script without cached validators", async () => {
  const ctx = { exports: {
    FeedseekSite: { fetch() { throw Error("WebMCP must bypass the cached site entrypoint"); } },
  } };
  const originalFetch = globalThis.fetch;
  try {
    globalThis.fetch = async (target, init) => {
      assert.equal(String(target), "https://trvny.github.io/feedseek/webmcp.js");
      assert.equal(init.cache, "no-store");
      assert.equal(init.cf, undefined);
      assert.equal(init.headers.has("if-none-match"), false);
      return new Response("registerTool()", {
        headers: { "content-type": "text/javascript", "cache-control": "max-age=600" },
      });
    };
    const request = new Request("https://rss.bartek.lol/webmcp.js", { headers: { "if-none-match": '"old"' } });
    const result = await app.fetch(request, {}, ctx);
    assert.equal(result.headers.get("content-type"), "text/javascript");
    assert.equal(result.headers.get("cache-control"), "no-store");
    assert.equal(await result.text(), "registerTool()");
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("serves remote MCP on canonical and protected proxy domains", async () => {
  const ctx = { exports: {
    FeedseekSite: { fetch: () => { throw new Error("MCP must not hit Pages"); } },
    FeedseekProxy: { fetch: () => { throw new Error("MCP must not hit proxy"); } },
  } };
  for (const hostname of ["rss.bartek.lol", "feeds.bartek.lol"]) {
    const response = await app.fetch(new Request(`https://${hostname}/mcp`, {
      method: "POST",
      headers: {"content-type":"application/json"},
      body: JSON.stringify({jsonrpc:"2.0",id:1,method:"ping"}),
    }), {}, ctx);
    assert.equal(response.status, 200);
    assert.ok((await response.json()).result);
  }
});

test("routes the same path on each hostname to separate cache entrypoints", async () => {
  const configPath = fileURLToPath(new URL("../wrangler.jsonc", import.meta.url));
  const config = unstable_readConfig({ config: configPath });
  assert.equal(config.workers_dev, false);
  assert.equal(config.exports.default?.cache?.enabled ?? config.cache.enabled, false);

  const ctx = { exports: {
    FeedseekSite: { fetch: () => new Response("Allow: /") },
    FeedseekProxy: { fetch: () => new Response("Disallow: /") },
  } };
  for (const name of Object.keys(ctx.exports)) {
    assert.equal(config.exports[name]?.cache?.enabled, true, name);
  }

  const inputs = [
    ["rss.bartek.lol", "Allow: /"],
    ["feeds.bartek.lol", "Disallow: /"],
  ];
  for (const [host, policy] of inputs) {
    const result = await app.fetch(new Request(`https://${host}/robots.txt`), {}, ctx);
    assert.equal(await result.text(), policy);
  }
});

test("health checks the published catalog without claiming source health", async () => {
  const { healthResponse } = await import("../src/app.js");
  const good = await healthResponse(new Request("https://rss.bartek.lol/health"), async (_target, init) => {
    assert.equal(init.method, "HEAD");
    return new Response(null, { status: 200 });
  });
  assert.equal(good.status, 200);
  assert.equal(good.headers.get("cache-control"), "no-store");
  assert.deepEqual(await good.json(), { status: "ok", service: "feedseek", checks: { publishedCatalog: "ok" } });

  const bad = await healthResponse(new Request("https://rss.bartek.lol/health", { method: "HEAD" }),
    async () => new Response(null, { status: 404 }));
  assert.equal(bad.status, 503);
  assert.equal(await bad.text(), "");
  const write = await healthResponse(new Request("https://rss.bartek.lol/health", { method: "POST" }));
  assert.equal(write.status, 405);
});

test("one public card for both MCP hosts, no proxy or credential reflection", async () => {
  for (const host of ["rss", "feeds"]) {
    for (const path of ["/mcp/server-card", "/.well-known/mcp/server-card.json"]) {
      const url = "https://" + host + ".bartek.lol" + path + "?url=https://unused.example/";
      const res = await app.fetch(new Request(url));
      assert.match(res.headers.get("content-type"), /^application\/mcp-server-card\+json/);
      const card = await res.json();
      assert.equal(card.remotes[0].url, "https://rss.bartek.lol/mcp");
      assert.equal(card.icons[0].mimeType, "image/png");
      assert.equal((await app.fetch(new Request(url, { method: "HEAD" }))).body, null);
      assert.equal((await app.fetch(new Request(url, { method: "POST" }))).status, 405);
    }
  }
  const redirect = await app.fetch(new Request("https://feeds.bartek.lol/.well-known/ai-catalog.json?url=private"));
  assert.equal(redirect.headers.get("location"), "https://rss.bartek.lol/.well-known/ai-catalog.json");
});
