# feeds-proxy

Minimal HTTPS-only CORS proxy: `GET /?url=https://...` fetches the target and re-serves it with `access-control-allow-origin: *` and a 15-minute edge cache.

- Optional "CORS proxy prefix" in feedseek's browser reader (`site/reader.html`) for feeds whose origin lacks CORS headers. Not tied to feedseek or kanarek - either one, or anything else in the account, can point at it.
- Same Worker exposes Feedseek's read-only remote MCP endpoint at `POST https://rss.bartek.lol/mcp`; route composed in `src/app.js`, the existing constrained proxy implementation stays independent.

## Behavior

- `POST /mcp` exposes the read-only MCP tools: `search`, `fetch`, `recent`, `list_feeds`, `feedseek_reader_open`, `feedseek_mentions`, `feedseek_skill`.
- `GET /download-soundtracks?path=/...` - host-locked fetch path for `download-soundtracks.com`, browser user-agent, 20-second timeout. Exists so scheduled Feedseek generation can avoid origin blocks on GitHub-hosted runner IPs without turning the Worker into a general forward proxy.
- No `url` param, or non-`https://` target → `400`
- Upstream fetch fails or times out (8s) → `502`
- Otherwise: passes through status + body, forces `access-control-allow-origin: *` and `cache-control: public, max-age=900`, defaults content-type to `application/xml; charset=utf-8` when upstream doesn't send one

ChatGPT app data flow, testing, installation, submission: [`../docs/chatgpt/`](../docs/chatgpt/).

## Deploy

From `feeds-proxy/`:

```
npm install
npm run deploy
```

- Live proxy: `https://feeds.bartek.lol`. MCP: `https://rss.bartek.lol/mcp`.
- Direct `workers.dev` access disabled to prevent bypassing the zone WAF.
- Edge rate limit: 30 requests per 10s per IP/colo across the Feedseek hosts within the zone; mitigates bursts, not a hard account-wide quota. Cloudflare dashboard: WAF → Rate limiting rules, `Feedseek edge request guard`.
- Directory and Reader favicon probes share the protected-host request pacer with feed requests: 500ms between starts per tab; preload within 200px of the viewport, scroll/resize fallback without IntersectionObserver.
- Only one icon waits in the feed queue; duplicate probes coalesce; detached consumers cancel unused work. Memory cache byte-bounded; managed icon bytes reused without a second HTTP request.
- Failed icons retry once, no persistent failures; network timeouts start after queueing. Media requests and other tabs still share the edge limit; failed feeds retain their last good entries.

## Endpoints

- `/?url=https://…` - constrained public HTTPS fetch for the browser Reader.
- `/favicon?domain=example.com&sz=64` - stable favicon resolver used by generated feeds, the directory and Reader. Optional `url=` keeps a source-provided icon as the first candidate; `provider=duckduckgo` changes resolver preference.
- `/thumbnail?url=https://…` - Reader raster images. Bounded HTTPS fetch, 24-hour success cache. Unavailable or unsupported media returns 404.

## Public site alias

`rss.bartek.lol` - read-only alias of GitHub Pages. Pages owns publication; generated HTML declares the alias as canonical page host while keeping existing feed URLs and IDs. Alias passes through published crawl directives. XML and JSON default to `noindex` on the alias, except published XML sitemaps.

Hostname routing runs before Workers Cache; site and proxy use separate cached entrypoints because Workers Cache keys omit the hostname.
