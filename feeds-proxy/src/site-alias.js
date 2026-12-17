export const SITE_ALIAS_HOST = "rss.bartek.lol";
export const WEBSUB_PILOT_PATHS = new Set(["/jbzd.xml", "/memy.xml", "/rssboard.xml"]);
const WEBMCP_SCRIPT_PATH = "/webmcp.js";
export const UNCACHED_SITE_PATHS = new Set([...WEBSUB_PILOT_PATHS, WEBMCP_SCRIPT_PATH]);
const PAGES = new URL("https://trvny.github.io/feedseek/");
const READER_DISCOVERY = new Set(["/subscriptions.opml", "/model-feeds.json", "/index.md", "/llms.txt", "/llms-full.txt", "/reader/index.md"]);
// Markdown twins point at their HTML page; same content, one indexable URL.
const MARKDOWN_CANONICAL = new Map([["/index.md", "/"], ["/reader/index.md", "/reader/"]]);
const CRAWL_DOCUMENTS = new Map([
  ["/robots.txt", "text/plain"], ["/sitemap.txt", "text/plain"],
  ["/sitemap.xml", "application/xml"], ["/sitemap-atom.xml", "application/xml"],
  ["/sitemap-rss.xml", "application/xml"],
]);
const AGENT_DISCOVERY = new Map([
  ["/openapi.json", "application/json"],
  ["/.well-known/ard.json", "application/ard+json"],
  ["/.well-known/ai-catalog.json", "application/ai-catalog+json"],
  ["/.well-known/mcp/server-card.json", "application/mcp-server-card+json"],
  ["/.well-known/api-catalog", 'application/linkset+json; profile="https://www.rfc-editor.org/info/rfc9727"'],
  ["/.well-known/agent-skills/index.json", "application/json"],
  ["/.well-known/agent-skills/feedseek-discovery/SKILL.md", "text/markdown"],
]);
const REQUEST_HEADERS = ["accept", "if-none-match", "if-modified-since", "if-range", "range"];

/** @param {Request} request @param {typeof fetch} fetchImpl */
export async function siteAliasResponse(request, fetchImpl = fetch) {
  const { method } = request;
  if (method !== "GET" && method !== "HEAD") {
    return new Response(null, { status: 405, headers: { allow: "GET, HEAD" } });
  }

  const alias = new URL(request.url);
  if (["/index.html", "/feedseek", "/feedseek/", "/reader", "/reader/index.html"].includes(alias.pathname)) {
    // /feedseek/ is the GitHub Pages project path; on the alias host it is a
    // dead URL that Search Console reports as the property's only 404.
    alias.pathname = alias.pathname.startsWith("/reader") ? "/reader/" : "/";
    return Response.redirect(alias.href, 301);
  }
  const source = new URL(PAGES);
  source.pathname += alias.pathname.slice(1);
  source.search = alias.search;
  const readerDiscovery = READER_DISCOVERY.has(alias.pathname);
  const crawlMediaType = CRAWL_DOCUMENTS.get(alias.pathname);
  const agentMediaType = AGENT_DISCOVERY.get(alias.pathname);
  const uncached = UNCACHED_SITE_PATHS.has(alias.pathname);
  const cacheOptions = alias.pathname === WEBMCP_SCRIPT_PATH ? { cache: /** @type {const} */ ("no-store") }
    : uncached ? { cf: { cacheTtl: 0 } } : {};
  const headers = new Headers();
  // Full sitemap response to replace cached crawl headers.
  for (const name of readerDiscovery || crawlMediaType || uncached || agentMediaType ? ["accept"] : REQUEST_HEADERS) {
    const value = request.headers.get(name);
    if (value !== null) headers.set(name, value);
  }

  try {
    const upstream = await fetchImpl(source, {
      method, headers, redirect: "manual", signal: AbortSignal.timeout(12000),
      ...cacheOptions,
    });
    const responseHeaders = new Headers(upstream.headers);
    responseHeaders.delete("set-cookie");
    if (agentMediaType && upstream.ok) {
      responseHeaders.set("content-type", `${agentMediaType}; charset=utf-8`);
      responseHeaders.set("access-control-allow-origin", "*");
      responseHeaders.delete("x-robots-tag");
    }
    if (agentMediaType && alias.pathname === "/.well-known/api-catalog" && upstream.ok) {
      responseHeaders.append("link", '<https://rss.bartek.lol/.well-known/api-catalog>; rel="api-catalog"');
    }
    const canonicalPath = MARKDOWN_CANONICAL.get(alias.pathname);
    if (canonicalPath && upstream.ok) {
      responseHeaders.append("link", `<https://${SITE_ALIAS_HOST}${canonicalPath}>; rel="canonical"`);
    }
    if (crawlMediaType) {
      if (upstream.ok) {
        responseHeaders.set("content-type", `${crawlMediaType}; charset=utf-8`);
        responseHeaders.delete("x-robots-tag");
      }
      responseHeaders.delete("etag");
      responseHeaders.delete("last-modified");
      responseHeaders.delete("accept-ranges");
    } else if (!agentMediaType && /\.(?:xml|json)$/.test(alias.pathname) && !responseHeaders.has("x-robots-tag")) {
      responseHeaders.set("x-robots-tag", "noindex, follow");
    }
    if (uncached) {
      // WebSub topics and browser tool registrations need the current deployment.
      responseHeaders.set("cache-control", "no-store");
      responseHeaders.delete("etag");
      responseHeaders.delete("last-modified");
      responseHeaders.delete("accept-ranges");
    }
    responseHeaders.set("x-content-type-options", "nosniff");
    const location = responseHeaders.get("location");
    if (location && upstream.status >= 300 && upstream.status < 400) {
      const target = new URL(location, source);
      if (target.origin !== PAGES.origin || !target.pathname.startsWith(PAGES.pathname)) {
        throw new Error("Unexpected Pages redirect");
      }
      alias.pathname = "/" + target.pathname.slice(PAGES.pathname.length);
      alias.search = target.search;
      alias.hash = target.hash;
      responseHeaders.set("location", alias.href);
    }
    /** @type {BodyInit | null} */
    let body = method === "HEAD" ? null : upstream.body;
    if (readerDiscovery && upstream.status === 200) {
      // Reader needs same-origin links for feed and Model Feed catalog matching.
      for (const name of ["content-length", "content-encoding", "etag", "content-md5", "accept-ranges"]) {
        responseHeaders.delete(name);
      }
      if (method === "GET") {
        body = (await upstream.text()).replaceAll(PAGES.href, `https://${SITE_ALIAS_HOST}/`);
      }
    }
    return new Response(body, { status: upstream.status, headers: responseHeaders });
  } catch (error) {
    console.warn("Feedseek Pages alias unavailable", error instanceof Error ? error.name : "UnknownError");
    return new Response(method === "HEAD" ? null : "Feedseek temporarily unavailable", {
      status: 502,
      headers: { "cache-control": "no-store", "content-type": "text/plain; charset=utf-8" },
    });
  }
}
