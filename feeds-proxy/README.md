# feeds-proxy

Minimal HTTPS-only CORS proxy: `GET /?url=https://...` fetches the target and
re-serves it with `access-control-allow-origin: *` and a 15-minute edge cache.

Used as the optional "CORS proxy prefix" in feedseek's browser reader
(`site/reader.html`) for feeds whose origin doesn't send CORS
headers. Not tied to feedseek or kanarek specifically — either one, or
anything else in the account, can point at it.

The same Worker also exposes Feedseek's read-only remote MCP endpoint at
`POST https://rss.bartek.lol/mcp`. The MCP route is composed in `src/app.js`
so the existing constrained proxy implementation remains independent.

## Behavior

- `POST /mcp` exposes the read-only `search`, `fetch`, and `recent` Feedseek tools.
- `GET /download-soundtracks?path=/...` is a host-locked fetch path for `download-soundtracks.com`, with a browser user-agent and a 20-second timeout. It exists so scheduled Feedseek generation can avoid origin blocks on GitHub-hosted runner IPs without turning the Worker into a general forward proxy.
- No `url` param, or non-`https://` target → `400`
- Upstream fetch fails or times out (8s) → `502`
- Otherwise: passes through status + body, forces `access-control-allow-origin: *`
  and `cache-control: public, max-age=900`, defaults content-type to
  `application/xml; charset=utf-8` when upstream doesn't send one

See [`../docs/chatgpt/`](../docs/chatgpt/) for the ChatGPT app data flow,
testing, installation, and submission notes.

## Deploy

```
npm install
npm run deploy
```

Live proxy: `https://feeds.bartek.lol`. MCP: `https://rss.bartek.lol/mcp`.
The `feeds.trfny.com` compatibility alias remains protected. Direct
`workers.dev` access is disabled to prevent bypassing the zone WAF.
Edge rate limit: 30 requests per 10s per IP/colo across the Feedseek hosts
within each zone; mitigates bursts, not a hard account-wide quota.
Cloudflare dashboard: WAF → Rate limiting rules, `Feedseek edge request guard`
(bartek.lol) and `Legacy Feedseek edge request guard` (trfny.com).
Directory and Reader favicon probes share the protected-host request pacer
with feed requests: 500ms between starts per tab. Preload within 200px of the
viewport, including scroll/resize fallback without IntersectionObserver. Only
one icon waits in the feed queue. Duplicate probes coalesce; detached consumers
cancel unused work. The memory cache is byte-bounded. Managed icon bytes are reused
without a second HTTP request. Failed icons retry once; no persistent failures.
Network timeouts start after queueing. Media requests and other tabs still share
the edge limit; failed feeds retain their last good entries.


## Endpoints

- `/?url=https://…` — constrained public HTTPS fetch for the browser Reader.
- `/favicon?domain=example.com&sz=64` — stable favicon resolver used by generated feeds, the directory and Reader. An optional `url=` keeps a source-provided icon as the first candidate; `provider=duckduckgo` changes resolver preference.
- `/thumbnail?url=https://…` serves Reader raster images. Bounded HTTPS fetch, 24-hour success cache. Unavailable or unsupported media returns 404.

## Public site alias

`rss.bartek.lol`: read-only alias of GitHub Pages. Pages owns publication;
its generated HTML declares the alias as the canonical page host while keeping
existing feed URLs and IDs. The alias passes through published crawl directives.
XML and JSON files default to `noindex` on the alias, with an exception for
published XML sitemaps.

Hostname routing runs before Workers Cache. The site and proxy use separate
cached entrypoints because Workers Cache keys omit the hostname.
