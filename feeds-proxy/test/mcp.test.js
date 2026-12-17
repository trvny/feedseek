import { JSDOM, VirtualConsole } from "jsdom";
import assert from "node:assert/strict";
import test from "node:test";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";

import { htmlToText, legacyTextToText, mcpResponse, parseWhen, recentEntries } from "../src/mcp.js";

const call = (method, params = {}, id = 1, protocol = "2026-07-28", headers = {}, query = "") =>
  mcpResponse(
    new Request(`https://feeds.bartek.lol/mcp${query}`, {
      method: "POST",
      headers: {
        "content-type": "application/json",
        ...(protocol ? { "mcp-protocol-version": protocol } : {}),
        ...(protocol === "2026-07-28" && method !== "initialize" ? {
          "mcp-method": method,
          ...(params?.name || params?.uri ? { "mcp-name": params.name || params.uri } : {}),
        } : {}),
        ...headers,
      },
      body: JSON.stringify({
        jsonrpc: "2.0", id, method,
        params: protocol === "2026-07-28" && method !== "initialize"
          ? { _meta: { "io.modelcontextprotocol/protocolVersion": protocol }, ...params }
          : params,
      }),
    }),
  );

async function withFetch(mockFetch, run) {
  const original = globalThis.fetch;
  globalThis.fetch = mockFetch;
  try {
    return await run();
  } finally {
    globalThis.fetch = original;
  }
}

const revision = "a".repeat(40);
const opaqueId = `${revision}.openai:dGFnOmV4YW1wbGU`;
const indexPayload = {
  indexed_from: "2026-09-02T00:00:00Z",
  truncated: true,
  skipped_feeds: [{ source_key: "broken", reason: "invalid_json_feed" }],
  revision,
  items: [
    {
      id: opaqueId,
      source_key: "openai",
      source: "OpenAI",
      title: "Żółć coding model",
      url: "https://example.com/a",
      image: "https://media.example.com/a.webp",
      summary: "Agents and coding",
      text_kind: "summary",
      published_at: "2026-08-01T10:00:00Z",
      modified_at: "2026-09-07T10:00:00Z",
      tags: ["AI"],
    },
    {
      id: `${revision}.reuters:eA`,
      source_key: "reuters",
      source: "Reuters",
      title: "Markets",
      url: "https://example.com/b",
      summary: "Daily markets",
      text_kind: "content",
      published_at: "2026-09-07T11:00:00Z",
      modified_at: null,
      tags: [],
    },
  ],
};

test("MCP rejects oversized declared request bodies before parsing", async () => {
  const response = await mcpResponse(new Request("https://proxy.test/mcp", {
    method: "POST",
    headers: { "content-length": String(64 * 1024 + 1) },
    body: "{}",
  }));
  assert.equal(response.status, 413);
  assert.equal((await response.json()).error.code, -32600);
});

test("MCP cancels oversized streamed requests without trusting Content-Length", async () => {
  let cancelled = false;
  const body = new ReadableStream({
    start(controller) { controller.enqueue(new Uint8Array(64 * 1024 + 1)); },
    cancel() { cancelled = true; },
  });
  const response = await mcpResponse(new Request("https://proxy.test/mcp", {
    method: "POST", body, duplex: "half",
  }));
  assert.equal(response.status, 413);
  assert.equal(cancelled, true);
});

test("MCP accepts valid JSON-RPC requests at the size boundary", async () => {
  const message = { jsonrpc: "2.0", id: 1, method: "ping", padding: "" };
  message.padding = "a".repeat(64 * 1024 - JSON.stringify(message).length);
  const body = JSON.stringify(message);
  const response = await mcpResponse(new Request("https://proxy.test/mcp", {
    method: "POST", body, headers: { "content-length": String(body.length) },
  }));
  assert.equal(body.length, 64 * 1024);
  assert.equal(response.status, 200);
  assert.ok((await response.json()).result);
});

test("MCP reports oversized upstream JSON as a tool error", async () => {
  await withFetch(() => Promise.resolve(new Response("{}", {
    headers: { "content-length": String(16 * 1024 * 1024 + 1) },
  })), async () => {
    const response = await call("tools/call", { name: "recent", arguments: {} });
    const result = (await response.json()).result;
    assert.equal(result.isError, true);
    assert.match(result.content[0].text, /response too large/);
  });
});

test("reader is an app-only entrypoint with a fixed self-contained resource", async () => {
  const tools = (await (await call("tools/list")).json()).result.tools;
  const reader = tools.find((tool) => tool.name === "feedseek_reader_open");
  assert.deepEqual(reader._meta.ui.visibility, ["app"]);
  assert.equal(reader.icons[0].src, "https://rss.bartek.lol/icons/android-chrome-192x192.png");
  assert.equal(reader.icons[0].mimeType, "image/png");
  assert.deepEqual(reader._meta["openai/ui"].entrypoints, [{ type: "global" }, { type: "thread" }]);
  const uri = reader._meta.ui.resourceUri;
  const resource = (await (await call("resources/read", { uri })).json()).result.contents[0];
  assert.equal(resource.mimeType, "text/html;profile=mcp-app");
  // Check markup, not HTML-like strings inside bundled JavaScript.
  const dom = new JSDOM(resource.text, { virtualConsole: new VirtualConsole() });
  try {
    assert.equal(dom.window.document.querySelectorAll("script[src], link[href]").length, 0);
  } finally { dom.window.close(); }
  assert.ok(resource.text.includes("request('ui/message'"));
  assert.ok(resource.text.includes("role:'user'"));
  assert.ok(resource.text.includes("host&&host.widgetState"));
  assert.ok(resource.text.includes("host.setWidgetState"));
  assert.ok(resource.text.includes("selected:Array.from(selection.values())"));
  assert.ok(resource.text.includes("sendUncertainKey=key"));
  assert.ok(resource.text.includes("init?.hostCapabilities?.message?.text"));
  assert.ok(resource.text.includes("sendPending||!canSendMessage"));
  assert.ok(resource.text.includes("sendPending=false;selectionState()"));
  assert.ok(resource.text.includes("messageResult&&messageResult.isError"));
  assert.doesNotMatch(resource.text, /else selection\.delete\(entry\.id\);sendUncertainKey=null/);
  assert.ok(resource.text.includes("if (restoredFilters || !hasSnapshot) await refresh()"));
  assert.ok(resource.text.includes("init?.hostContext"));
  assert.ok(resource.text.includes("ui/notifications/host-context-changed"));
  assert.deepEqual(resource._meta.ui.csp.connectDomains, []);
  assert.deepEqual(resource._meta.ui.csp.resourceDomains, ["https://feeds.bartek.lol"]);
  const invalid = await (await call("resources/read", { uri: "https://example.com/private" })).json();
  assert.equal(invalid.error.code, -32602);
});

test("reader filters share recent validation, coverage and immutable ids", async () => {
  await withFetch(() => Promise.resolve(new Response(JSON.stringify(indexPayload))), async () => {
    const body = await (await call("tools/call", { name: "feedseek_reader_open", arguments: { sources: ["openai"], query: "coding", limit: 1 } })).json();
    assert.equal(body.result.structuredContent.count, 1);
    assert.equal(body.result.structuredContent.entries[0].id, opaqueId);
    assert.equal(body.result.structuredContent.entries[0].image, "https://media.example.com/a.webp");
    assert.equal(body.result.structuredContent.truncated, true);
    const recent = await (await call("tools/call", { name: "recent", arguments: { sources: ["openai"] } })).json();
    assert.equal(Object.hasOwn(recent.result.structuredContent.entries[0], "image"), false);
    const oldIndex = await (await call("tools/call", { name: "feedseek_reader_open", arguments: { sources: ["reuters"] } })).json();
    assert.equal(oldIndex.result.structuredContent.entries[0].image, null);
    const bad = await (await call("tools/call", { name: "feedseek_reader_open", arguments: { since: "2026-02-30T00:00:00Z" } })).json();
    assert.equal(bad.result.isError, true);
  });
});

test("negotiates initialize and advertises tool capability", async () => {
  const response = await call("initialize", {
    protocolVersion: "2026-07-28",
    capabilities: {},
    clientInfo: { name: "test", version: "1" },
  });
  const body = await response.json();
  assert.equal(response.status, 200);
  assert.equal(body.result.protocolVersion, "2026-07-28");
  assert.equal(body.result.resultType, "complete");
  assert.deepEqual(body.result.capabilities, { tools: {}, resources: {}, extensions: { "io.modelcontextprotocol/skills": {}, "openai/mentions": { searchTool: "feedseek_mentions" } } });
});

test("legacy initialize offers a supported handshake version when the requested version is unknown", async () => {
  const response = await call("initialize", { protocolVersion: "1900-01-01" }, 1, "");
  const body = await response.json();
  assert.equal(response.status, 200);
  assert.equal(body.result.protocolVersion, "2025-11-25");
  assert.ok(!Object.hasOwn(body.result, "resultType"));
});

test("unsupported modern protocol returns version hints with HTTP 400", async () => {
  const response = await call("server/discover", {}, 1, "2099-01-01");
  const body = await response.json();
  assert.equal(response.status, 400);
  assert.equal(body.error.code, -32022);
  assert.equal(body.error.data.requested, "2099-01-01");
  assert.ok(body.error.data.supported.includes("2026-07-28"));
});

test("supports modern server discovery", async () => {
  const body = await (await call("server/discover")).json();
  assert.equal(body.result.resultType, "complete");
  assert.ok(body.result.supportedVersions.includes("2026-07-28"));
  assert.equal(body.result.cacheScope, "public");
  assert.equal(body.result._meta["io.modelcontextprotocol/serverInfo"].icons[0].src, "https://rss.bartek.lol/icons/android-chrome-192x192.png");
});

test("checks modern request metadata and allows the standard browser preflight headers", async () => {
  const origin = "https://example.com";
  const options = await mcpResponse(new Request("https://feeds.bartek.lol/mcp", {
    method: "OPTIONS", headers: { origin },
  }));
  assert.equal(options.status, 204);
  assert.match(options.headers.get("access-control-allow-headers"), /mcp-method, mcp-name/);
  assert.equal((await call("tools/list", {}, 1, "2026-07-28", { origin: "null" })).status, 403);
  for (const response of [
    await call("server/discover", {}, 1, ""),
    await call("tools/list", { _meta: { "io.modelcontextprotocol/protocolVersion": "2026-07-28" } }, 1, ""),
    await call("tools/list", { _meta: {} }),
    await call("tools/list", {}, 1, "2026-07-28", { "mcp-method": "ping" }),
    await call("tools/call", { name: "fetch" }, 1, "2026-07-28", { "mcp-name": "" }),
    await call("resources/read", { uri: "ui://feedseek/reader/v1" }, 1, "2026-07-28", { "mcp-name": "=?base64?///?=" }),
  ]) {
    assert.equal(response.status, 400);
    assert.equal((await response.json()).error.code, -32020);
  }
  const uri = "ui://feedseek/reader/v1";
  const valid = await call("resources/read", { uri }, 1, "2026-07-28", {
    "mcp-name": `=?base64?${btoa(uri)}?=`,
  });
  const resource = (await valid.json()).result;
  assert.equal(resource.contents[0].uri, uri);
  assert.equal(resource.cacheScope, "public");
  assert.equal((await call("unsupported/method")).status, 404);
  const templates = await (await call("resources/templates/list")).json();
  assert.deepEqual(templates.result.resourceTemplates.map(r => r.uriTemplate), ["feedseek://source/{key}", "feedseek://entry/{id}"]);
  assert.equal(templates.result.cacheScope, "public");
  const listed = (await (await call("resources/list")).json()).result;
  assert.equal(listed.cacheScope, "public");
  assert.ok(Number.isInteger(listed.ttlMs));
});

test("modern tools/list includes cache metadata", async () => {
  const body = await (await call("tools/list")).json();
  assert.equal(body.result.resultType, "complete");
  assert.equal(body.result.cacheScope, "public");
  assert.ok(Number.isInteger(body.result.ttlMs));
  assert.deepEqual(body.result.tools.map((tool) => tool.name), ["search", "fetch", "recent", "feedseek_reader_open", "list_feeds", "feedseek_skill", "feedseek_mentions"]);
  for (const tool of body.result.tools) {
    assert.equal(tool.annotations.readOnlyHint, true);
    assert.equal(tool.annotations.destructiveHint, false);
    assert.ok(tool.outputSchema);
  }
});

test("legacy tools/list remains compatible", async () => {
  const body = await (await call("tools/list", {}, 1, "2025-11-25", { "mcp-method": "tools/list" })).json();
  assert.equal(body.result.resultType, undefined);
  assert.equal(body.result.ttlMs, undefined);
  assert.equal(body.result.tools.length, 7);
  const headerless = await call("tools/list", {}, 1, "");
  assert.equal(headerless.headers.get("mcp-protocol-version"), "2025-03-26");
  assert.ok(!Object.hasOwn((await headerless.json()).result, "resultType"));
});

test("strict RFC 3339 parser rejects loose and impossible dates", () => {
  assert.notEqual(parseWhen("2026-09-07T10:00:00Z"), null);
  assert.notEqual(parseWhen("2026-09-07T12:00:00+02:00"), null);
  assert.equal(parseWhen("2026-09-07"), null);
  assert.equal(parseWhen("2026-09-07T10:00:00"), null);
  assert.equal(parseWhen("2026-02-30T10:00:00Z"), null);
  assert.equal(parseWhen("09/07/2026 10:00"), null);
});

test("recent accepts legacy ISO-like timestamps from the index only", async () => {
  const payload = {
    indexed_from: "2026-09-01T00:00:00Z",
    truncated: false,
    skipped_feeds: [],
    revision,
    items: [
      {
        id: opaqueId,
        source_key: "openai",
        source: "OpenAI",
        title: "Legacy timestamp",
        url: "https://example.com/legacy",
        summary: "legacy",
        published_at: "2026-09-07 10:00:00+0200",
        modified_at: null,
        tags: [],
      },
    ],
  };
  await withFetch(
    async () => new Response(JSON.stringify(payload), { status: 200 }),
    async () => {
      const body = await (
        await call("tools/call", {
          name: "recent",
          arguments: { since: "2026-09-07T07:30:00Z" },
        })
      ).json();
      assert.equal(body.result.structuredContent.count, 1);
    },
  );
});

test("standard search normalizes diacritics and returns connector shape", async () => {
  await withFetch(
    async () => new Response(JSON.stringify(indexPayload), { status: 200 }),
    async () => {
      const body = await (
        await call("tools/call", { name: "search", arguments: { query: "zolc" } })
      ).json();
      assert.deepEqual(body.result.structuredContent.results[0], {
        id: opaqueId,
        title: "Żółć coding model",
        url: "https://example.com/a",
      });
    },
  );
});

test("recent reports coverage and uses newest publication or modification time", async () => {
  await withFetch(
    async () => new Response(JSON.stringify(indexPayload), { status: 200 }),
    async () => {
      const body = await (
        await call("tools/call", {
          name: "recent",
          arguments: { query: "coding", sources: ["openai"], since: "2026-09-07T00:00:00Z" },
        })
      ).json();
      const result = body.result.structuredContent;
      assert.equal(result.count, 1);
      assert.equal(result.truncated, true);
      assert.deepEqual(result.skipped_sources, ["broken"]);
      assert.equal(result.entries[0].modified_at, "2026-09-07T10:00:00Z");
      assert.equal(result.entries[0].text_kind, "summary");
    },
  );
});

test("recent rejects non-RFC and impossible cutoffs before fetching", async () => {
  for (const since of ["2026-09-07", "2026-09-07T10:00:00", "2026-02-30T10:00:00Z"]) {
    const body = await (
      await call("tools/call", { name: "recent", arguments: { since } })
    ).json();
    assert.equal(body.result.isError, true);
    assert.match(body.result.content[0].text, /RFC 3339/);
  }
});

test("fetch uses the live Pages Model Feed first", async () => {
  await withFetch(
    async (url) => {
      assert.equal(String(url), "https://trvny.github.io/feedseek/openai.json");
      return new Response(JSON.stringify({
        format: "feedseek-model-feed",
        title: "OpenAI",
        items: [{
          id: "tag:example",
          title: "Normalized story",
          external_url: "https://example.com/full",
          text: "Use <T> & keep it",
          text_kind: "content",
          tags: ["AI"],
        }],
      }), { status: 200 });
    },
    async () => {
      const body = await (
        await call("tools/call", { name: "fetch", arguments: { id: opaqueId } })
      ).json();
      const result = body.result.structuredContent;
      assert.equal(result.text, "Use <T> & keep it");
      assert.equal(result.url, "https://example.com/full");
      assert.equal(result.metadata.text_kind, "content");
    },
  );
});

test("fetch falls back to JSON Feed for pre-Model-Feed revisions", async () => {
  const seen = [];
  await withFetch(
    async (url) => {
      seen.push(String(url));
      if (String(url).startsWith("https://trvny.github.io/")) return new Response("gone", { status: 404 });
      if (String(url).endsWith(".model.json")) {
        return new Response("not found", { status: 404 });
      }
      return new Response(JSON.stringify({
        title: "OpenAI",
        items: [{
          id: "tag:example",
          title: "Legacy story",
          external_url: "https://example.com/legacy",
          content_text: "<dl><dt>Legacy</dt><dd>text</dd></dl>",
          _feedseek: { textKind: "content" },
        }],
      }), { status: 200 });
    },
    async () => {
      const body = await (
        await call("tools/call", { name: "fetch", arguments: { id: opaqueId } })
      ).json();
      const result = body.result.structuredContent;
      assert.equal(result.text, "Legacy\ntext");
      assert.equal(result.metadata.text_kind, "content");
    },
  );
  assert.deepEqual(seen, [
    "https://trvny.github.io/feedseek/openai.json",
    `https://raw.githubusercontent.com/trvny/feedseek/${revision}/feeds/feed_openai.json`,
    `https://raw.githubusercontent.com/trvny/feedseek/${revision}/feeds/feed_openai.model.json`,
  ]);
});

test("fetch supports older revisions with separate Model Feed sidecars", async () => {
  const seen = [];
  await withFetch(
    async (url) => {
      seen.push(String(url));
      if (String(url).startsWith("https://trvny.github.io/")) return new Response("gone", { status: 404 });
      if (String(url).endsWith(".model.json")) {
        return new Response(JSON.stringify({
          format: "feedseek-model-feed",
          title: "OpenAI",
          items: [{
            id: "tag:example",
            title: "Old model story",
            url: "https://example.com/old-model",
            text: "Original normalized text",
            text_kind: "summary",
          }],
        }), { status: 200 });
      }
      return new Response(JSON.stringify({
        version: "https://jsonfeed.org/version/1.1",
        title: "OpenAI",
        items: [{
          id: "tag:example",
          title: "Old story",
          url: "https://example.com/old",
          content_html: "<p>Legacy content</p>",
        }],
      }), { status: 200 });
    },
    async () => {
      const body = await (
        await call("tools/call", { name: "fetch", arguments: { id: opaqueId } })
      ).json();
      const result = body.result.structuredContent;
      assert.equal(result.text, "Original normalized text");
      assert.equal(result.url, "https://example.com/old-model");
      assert.equal(result.metadata.text_kind, "summary");
    },
  );
  assert.deepEqual(seen, [
    "https://trvny.github.io/feedseek/openai.json",
    `https://raw.githubusercontent.com/trvny/feedseek/${revision}/feeds/feed_openai.json`,
    `https://raw.githubusercontent.com/trvny/feedseek/${revision}/feeds/feed_openai.model.json`,
  ]);
});

test("fetch falls back to the id revision when the live feed lacks the item", async () => {
  const seen = [];
  await withFetch(
    async (url) => {
      seen.push(String(url));
      const live = String(url).startsWith("https://trvny.github.io/");
      return new Response(JSON.stringify({
        format: "feedseek-model-feed",
        title: "OpenAI",
        items: live ? [] : [{ id: "tag:example", title: "Old", url: "https://example.com/o", text: "Old text", text_kind: "summary" }],
      }), { status: 200 });
    },
    async () => {
      const body = await (
        await call("tools/call", { name: "fetch", arguments: { id: opaqueId } })
      ).json();
      assert.equal(body.result.structuredContent.text, "Old text");
    },
  );
  assert.deepEqual(seen, [
    "https://trvny.github.io/feedseek/openai.json",
    `https://raw.githubusercontent.com/trvny/feedseek/${revision}/feeds/feed_openai.json`,
  ]);
});

test("fetch falls back to the search index row when feeds rotated the entry out", async () => {
  await withFetch(
    async (url) => {
      const target = String(url);
      if (target.endsWith("feedseek-search-index.json")) {
        return new Response(JSON.stringify({
          revision,
          items: [{ id: opaqueId, source_key: "openai", source: "OpenAI", title: "Rotated", url: "https://example.com/r", summary: "Index summary" }],
        }), { status: 200 });
      }
      if (target.startsWith("https://trvny.github.io/")) {
        return new Response(JSON.stringify({ format: "feedseek-model-feed", items: [] }), { status: 200 });
      }
      return new Response("gone", { status: 404 });
    },
    async () => {
      const body = await (
        await call("tools/call", { name: "fetch", arguments: { id: opaqueId } })
      ).json();
      const result = body.result.structuredContent;
      assert.equal(result.text, "Index summary");
      assert.equal(result.url, "https://example.com/r");
      assert.equal(result.metadata.text_kind, "summary");
    },
  );
});

test("legacy plaintext keeps spacing while hidden HTML is still rendered", () => {
  assert.equal(
    legacyTextToText("Paragraph one\n\n- item\tvalue\n  code"),
    "Paragraph one\n\n- item\tvalue\n  code",
  );
  assert.equal(
    legacyTextToText("<dl><dt>Term</dt><dd>Definition</dd></dl>"),
    "Term\nDefinition",
  );
});

test("HTML conversion covers definition lists and escaped literal markup", () => {
  assert.equal(
    htmlToText("<dl><dt>Term</dt><dd>Definition</dd></dl>"),
    "Term\nDefinition",
  );
  assert.equal(
    htmlToText("&lt;script&gt;keep()&lt;/script&gt;"),
    "<script>keep()</script>",
  );
});

test("HTML conversion preserves text-like angle brackets and block structure", () => {
  assert.equal(
    htmlToText("<p>Hello &amp; <strong>world</strong>.</p><script>bad()</script>"),
    "Hello & world.",
  );
  assert.equal(htmlToText("<p>2 < 3 and 4 > 1</p>"), "2 < 3 and 4 > 1");
  assert.equal(
    htmlToText("<p>List<T> and x < y and z > q</p>"),
    "List<T> and x < y and z > q",
  );
  assert.equal(
    htmlToText("<p>First</p><ul><li>One</li><li>Two</li></ul><pre>if (x) {\n  y();\n}</pre>"),
    "First\nOne\nTwo\nif (x) {\n  y();\n}",
  );
});

test("tool arguments are validated server-side", async () => {
  const extra = await (
    await call("tools/call", { name: "search", arguments: { query: "AI", limit: 10 } })
  ).json();
  assert.equal(extra.result.isError, true);
  assert.match(extra.result.content[0].text, /unexpected argument: limit/);
});

test("tool errors are model-visible and preflight permits POST", async () => {
  const malformed = await (
    await call("tools/call", { name: "fetch", arguments: { id: "nope" } })
  ).json();
  assert.equal(malformed.result.isError, true);
  const options = await mcpResponse(new Request("https://feeds.bartek.lol/mcp", { method: "OPTIONS" }));
  assert.equal(options.status, 204);
  assert.match(options.headers.get("access-control-allow-methods"), /POST/);
});

test("notifications are accepted without a JSON-RPC response body", async () => {
  for (const protocol of ["", "2026-07-28"]) {
    const response = await mcpResponse(new Request("https://feeds.bartek.lol/mcp", {
      method: "POST",
      headers: {
        "content-type": "application/json",
        ...(protocol ? { "mcp-protocol-version": protocol } : {}),
      },
      body: JSON.stringify({ jsonrpc: "2.0", method: "notifications/initialized" }),
    }));
    assert.equal(response.status, 202);
    assert.equal(await response.text(), "");
  }
});

test("list_feeds discovers published sources independently of the recent index", async () => {
  const catalog = {
    format: "feedseek-model-feed-catalog", version: 1,
    feeds: ["openai", "other-ai", "weather"].map((key) => ({
      key, title: key, description: key.includes("ai") ? "Żółć AI" : "",
      source_url: "https://example.com/" + key,
      feed_url: "https://trvny.github.io/feedseek/" + key + ".xml",
      model_feed_url: "https://trvny.github.io/feedseek/" + key + ".json",
      entry_count: 2, updated_at: null,
    })),
  };
  await withFetch((url) => {
    assert.equal(url, "https://trvny.github.io/feedseek/model-feeds.json");
    return Promise.resolve(new Response(JSON.stringify(catalog)));
  }, async () => {
    const list = async (args) => (await (await call("tools/call", {
      name: "list_feeds", arguments: args,
    })).json()).result;
    const first = (await list({ query: " zolc ", limit: 1 })).structuredContent;
    assert.equal(first.count, 2);
    assert.equal(first.next_offset, 1);
    assert.equal(first.feeds[0].key, "openai");
    const last = (await list({ query: "AI", limit: 1, offset: 1 })).structuredContent;
    assert.equal(last.feeds[0].key, "other-ai");
    assert.equal(last.next_offset, null);
    assert.equal((await list({ offset: -1 })).isError, true);
  });
});

test("native skill and fallback serve exact canonical bytes; Reader remains listed", async () => {
  const uri = "skill://feedseek-discovery/SKILL.md";
  const discovery = (await (await call("server/discover")).json()).result;
  assert.deepEqual(discovery.capabilities.extensions["io.modelcontextprotocol/skills"], {});
  const list = (await (await call("skills/list")).json()).result;
  assert.equal(list.cacheScope, "public");
  assert.equal(list.skills.length, 1);
  const entry = list.skills[0];
  assert.equal(entry.uri, uri);
  assert.equal(entry.frontmatter.name, "feedseek-discovery");
  assert.ok(entry.frontmatter.description);
  const legacyList = (await (await call("skills/list", {}, 1, "2025-11-25")).json()).result;
  assert.deepEqual(legacyList, { skills: [entry] });
  const legacyGet = (await (await call("skills/get", { uri }, 1, "2025-11-25")).json()).result;
  assert.deepEqual(legacyGet, { skill: entry });
  const bytes = readFileSync(new URL("../../plugins/feedseek/skills/feedseek-discovery/SKILL.md", import.meta.url));
  assert.deepEqual(entry.resources, [{ uri, digest: `sha256:${createHash("sha256").update(bytes).digest("hex")}`, size: bytes.length }]);
  assert.deepEqual((await (await call("skills/get", { uri })).json()).result.skill, entry);
  const listed = (await (await call("resources/list")).json()).result.resources;
  assert.deepEqual(listed.map(r => r.uri), ["ui://feedseek/reader/v1", uri]);
  assert.equal(listed[1].description, entry.frontmatter.description);
  const resource = (await (await call("resources/read", { uri })).json()).result.contents[0];
  assert.deepEqual(Buffer.from(resource.text), bytes);
  const legacy = (await (await call("resources/read", { uri }, 1, "2025-11-25")).json()).result;
  assert.ok(!Object.hasOwn(legacy, "resultType"));
  assert.deepEqual(legacy.contents, [resource]);
  const fallback = (await (await call("tools/call", { name: "feedseek_skill" })).json()).result;
  assert.deepEqual(fallback.structuredContent, { uri, text: resource.text });
  assert.equal((await (await call("skills/get", { uri: "file:///etc/passwd" })).json()).error.code, -32602);
  assert.equal((await (await call("skills/list", { cursor: "bad" })).json()).error.code, -32602);
  assert.equal((await (await call("tools/call", { name: "feedseek_skill", arguments: { uri: "file:///etc/passwd" } })).json()).result.isError, true);
});

test("lean digest defaults and summary cap do not change Reader output", async () => {
  const payload = { ...indexPayload, items: Array.from({ length: 60 }, (_, i) => ({
    ...indexPayload.items[0], id: `entry-${i}`, summary: "📰".repeat(600),
  })) };
  await withFetch(() => Promise.resolve(new Response(JSON.stringify(payload))), async () => {
    const run = async (name, args = {}) => (await (await call("tools/call", { name, arguments: args })).json()).result.structuredContent;
    const recent = await run("recent");
    assert.equal(recent.count, 15);
    assert.equal(Array.from(recent.entries[0].summary).length, 500);
    assert.ok(recent.entries[0].summary.endsWith("…"));
    assert.equal((await run("recent", { limit: 60 })).count, 60);
    const reader = await run("feedseek_reader_open");
    assert.equal(reader.count, 50);
    assert.equal(reader.entries[0].summary, payload.items[0].summary);
    const api = await recentEntries({ limit: 1 });
    assert.equal(api.entries[0].summary, payload.items[0].summary);
    assert.ok(!Object.hasOwn(api.entries[0], "image"));
  });
});

test("catalog defaults to ten sources; explicit pagination remains available", async () => {
  const catalog = {
    format: "feedseek-model-feed-catalog", version: 1,
    feeds: Array.from({ length: 25 }, (_, i) => ({
      key: `source-${i}`, title: `Source ${i}`, description: "", source_url: "https://example.com/",
      feed_url: `https://rss.bartek.lol/source-${i}.xml`,
      model_feed_url: `https://rss.bartek.lol/source-${i}.json`, entry_count: 2, updated_at: null,
    })),
  };
  await withFetch(() => Promise.resolve(new Response(JSON.stringify(catalog))), async () => {
    const run = async (args = {}) => (await (await call("tools/call", { name: "list_feeds", arguments: args })).json()).result.structuredContent;
    const first = await run();
    assert.equal(first.feeds.length, 10);
    assert.equal(first.count, 25);
    assert.equal(first.next_offset, 10);
    const rest = await run({ limit: 20, offset: first.next_offset });
    assert.equal(rest.feeds[0].key, "source-10");
    assert.equal(rest.feeds.length, 15);
    assert.equal(rest.next_offset, null);
  });
});

test("composer mentions validate identities before limits and dereference resources", async () => {
  const feed = { key: "openai", title: "OpenAI", description: "AI research", source_url: "https://example.com/", feed_url: "https://example.com/rss", model_feed_url: "https://example.com/json", entry_count: 2, updated_at: null };
  const invalidSources = Array.from({ length: 14 }, (_, i) => ({ ...feed, key: `!invalid${i}` }));
  const invalidItems = Array.from({ length: 14 }, (_, i) => ({ ...indexPayload.items[0], id: `invalid${i}` }));
  const duplicate = { ...indexPayload.items[0], id: `${revision}.openai:ZHVw` };
  const currentIndex = { ...indexPayload, items: [...invalidItems, duplicate, { ...duplicate, title: "Different coding article" }, ...indexPayload.items] };
  const staleIndex = { ...indexPayload, items: [{ ...indexPayload.items[0], title: "Stale coding article" }] };
  const { promise: oldPending, resolve: releaseOld } = Promise.withResolvers();
  const { promise: oldRequested, resolve: oldStarted } = Promise.withResolvers();
  let indexRequests = 0;
  let requests = 0;
  let publishedIndex = currentIndex;
  let liveMissing = false;
  let duplicateLive = false;
  const liveItem = { id: "tag:example", title: "Example", text: "Article text", url: "https://example.com/a" };
  async function mockUpstream(url) {
    requests++;
    if (String(url).endsWith("model-feeds.json")) return new Response(JSON.stringify({ format: "feedseek-model-feed-catalog", version: 1, feeds: [...invalidSources, feed] }));
    if (String(url).endsWith("feedseek-search-index.json")) {
      if (++indexRequests === 1) return new Response(JSON.stringify({ error: "broken index" }));
      if (indexRequests === 2) {
        oldStarted();
        await oldPending;
        return new Response(JSON.stringify(staleIndex));
      }
      return new Response(JSON.stringify(publishedIndex));
    }
    if (String(url).endsWith("openai.json")) return new Response(JSON.stringify({ format: "feedseek-model-feed", title: "OpenAI", items: liveMissing ? [] : duplicateLive ? [liveItem, { ...liveItem, text: "Different article" }] : [liveItem] }));
    throw new Error(`unexpected upstream ${url}`);
  }

  const run = async (query, protocol = "2026-07-28") => (await (await call("tools/call", { name: "feedseek_mentions", arguments: { query } }, 1, protocol)).json()).result;

  async function checkSources() {
    const tools = (await (await call("tools/list")).json()).result.tools;
    assert.deepEqual(tools.find(t => t.name === "feedseek_mentions")._meta.ui.visibility, ["app"]);
    assert.deepEqual((await run("article: a")).structuredContent.items, []);
    assert.equal(requests, 0);
    const source = (await run("openai")).structuredContent.items[0];
    assert.equal(source.uri, "feedseek://source/openai");
    const catalogRequests = requests;
    const legacy = await run("openai", "2025-03-26");
    assert.equal(JSON.parse(legacy.content[0].text).items[0].uri, source.uri);
    const resource = (await (await call("resources/read", { uri: source.uri })).json()).result;
    assert.equal(resource.cacheScope, "public");
    assert.equal(JSON.parse(resource.contents[0].text).key, "openai");
    assert.equal(requests, catalogRequests);
    assert.ok(!(await run("𠮷".repeat(101))).isError);
    assert.equal((await run("x".repeat(201))).isError, true);
  }

  async function checkArticleSearch() {
    assert.equal((await run("article: coding")).isError, true);
    const old = run("article: coding");
    await oldRequested;
    const fresh = await run("article: cod");
    releaseOld();
    assert.deepEqual((await old).structuredContent, fresh.structuredContent);
    assert.equal(fresh.structuredContent.items.length, 1);
    const entry = fresh.structuredContent.items[0];
    assert.equal(entry.uri, `feedseek://entry/${encodeURIComponent(opaqueId)}`);
    assert.equal(entry.name, indexPayload.items[0].title);
    const cachedRequests = requests;
    assert.deepEqual((await run("article: coding")).structuredContent, fresh.structuredContent);
    assert.equal(requests, cachedRequests);
    return entry.uri;
  }

  async function checkArticleRead(uri) {
    const article = (await (await call("resources/read", { uri })).json()).result;
    assert.equal(article.cacheScope, "public");
    assert.equal(JSON.parse(article.contents[0].text).text, "Article text");
    duplicateLive = true;
    const ambiguous = await (await call("resources/read", { uri })).json();
    assert.equal(ambiguous.error.code, -32602);
    duplicateLive = false;
  }

  async function checkIndexFallback(uri) {
    liveMissing = true;
    const updated = { ...indexPayload.items[0], id: opaqueId.replace(revision, "b".repeat(40)) };
    publishedIndex = { ...indexPayload, items: [updated] };
    const rotated = (await (await call("resources/read", { uri })).json()).result;
    assert.equal(JSON.parse(rotated.contents[0].text).id, opaqueId);
    assert.equal(JSON.parse(rotated.contents[0].text).text, updated.summary);
    publishedIndex.items = [updated, indexPayload.items[0]];
    const ambiguous = await (await call("resources/read", { uri })).json();
    assert.equal(ambiguous.error.code, -32602);
    publishedIndex = currentIndex;
    liveMissing = false;
  }

  async function checkInvalidResources() {
    const before = requests;
    assert.ok((await (await call("resources/read", { uri: "feedseek://source/../secret" })).json()).error);
    assert.ok((await (await call("resources/read", { uri: "feedseek://entry/%ZZ" })).json()).error);
    assert.equal(requests, before);
    const missingUri = `feedseek://entry/${encodeURIComponent(`${revision}.openai:bWlzc2luZw`)}`;
    const missing = await (await call("resources/read", { uri: missingUri })).json();
    assert.equal(missing.error.code, -32602);
  }

  await withFetch(mockUpstream, async () => {
    await checkSources();
    const uri = await checkArticleSearch();
    await checkArticleRead(uri);
    await checkIndexFallback(uri);
    await checkInvalidResources();
  });
});

test("?skills=0 hides the Skills extension; resources, mentions and feedseek_skill stay", async () => {
  const uri = "skill://feedseek-discovery/SKILL.md";
  for (const method of ["server/discover", "initialize"]) {
    const caps = (await (await call(method, {}, 1, "2026-07-28", {}, "?skills=0")).json()).result.capabilities;
    assert.ok(!("io.modelcontextprotocol/skills" in caps.extensions), method);
    assert.deepEqual(caps.extensions["openai/mentions"], { searchTool: "feedseek_mentions" });
    assert.deepEqual(caps.resources, {});
  }
  const list = await call("skills/list", {}, 1, "2026-07-28", {}, "?skills=false");
  assert.equal(list.status, 404);
  assert.equal((await list.json()).error.code, -32601);
  assert.equal((await (await call("skills/get", { uri }, 1, "2025-11-25", {}, "?skills=off")).json()).error.code, -32601);
  assert.ok((await (await call("resources/read", { uri }, 1, "2026-07-28", {}, "?skills=0")).json()).result.contents.length);
  const tools = (await (await call("tools/list", {}, 1, "2026-07-28", {}, "?skills=0")).json()).result.tools;
  assert.ok(tools.some(tool => tool.name === "feedseek_skill"));
  const on = (await (await call("server/discover", {}, 1, "2026-07-28", {}, "?skills=1")).json()).result.capabilities;
  assert.deepEqual(on.extensions["io.modelcontextprotocol/skills"], {});
});
