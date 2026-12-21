# Feedseek for ChatGPT

Feedseek exposes its public feed data as a small read-only remote MCP app for ChatGPT.
The production endpoint is:

```text
https://rss.bartek.lol/mcp
```

Streamable HTTP, no authentication. MCP 2026-07-28 uses `server/discover` and
standard request metadata headers. Clients on 2025-03-26 through 2025-11-25 use
`initialize`. Legacy clients can use the same URL.

## Tools

| Tool | Purpose |
| --- | --- |
| `list_feeds` | Discover all published source keys and direct feed URLs. |
| `search` | Standard connector/deep-research search over the recent Feedseek index. |
| `fetch` | Standard connector fetch for the full entry behind a search result id. |
| `recent` | Bulk digest input with optional time, topic and source filters. |
| `feedseek_reader_open` | App-only sidebar/thread reader; original summary and image fields. |
| `feedseek_mentions` | App-only source and article mentions. |
| `feedseek_skill` | Read the canonical discovery skill on legacy hosts. |

Article mentions: `article: <topic>`, at least 3 topic characters.

`search` and `fetch` intentionally follow OpenAI's standard read-only connector contract.
`recent` exists so a 24/72-hour digest can retrieve compact summaries in one call instead
of fetching every candidate separately. Defaults: `recent` 15 entries (max 100), summaries capped at 500 characters; `list_feeds` 10 sources (max 50). Reader retains its original 50-entry default and full indexed summaries.

## Skills over MCP

Canonical `plugins/feedseek/skills/feedseek-discovery/SKILL.md`. Build embeds only this explicit public file, exact bytes and SHA-256 digest. Native `skills/list`, `skills/get`, `resources/read`; legacy `feedseek_skill`. `https://rss.bartek.lol/mcp?skills=0` (or `false`/`off`/`no`) hides the Skills extension and `skills/*`; resources and `feedseek_skill` stay. Default on. Plugin optional. No runtime source fetch.

### Client-side shortlist

For multi-topic digests in clients with Python 3 and outbound HTTPS. From the
repository root:

```sh
python3 plugins/feedseek/skills/feedseek-discovery/scripts/shortlist.py --query AI --query Cloudflare --hours 72 --limit 5
```

The packaged skill exposes the same script. It runs bounded `recent` calls in
parallel, interleaves topics, deduplicates by ID and URL, then fetches at most
the requested number of entries. Output includes original URLs, text kinds,
excerpts (up to 1,200 characters), failed queries and Feedseek coverage. A failed
fetch falls back to the indexed summary. A total query failure exits nonzero.
Runs with Python's standard library and the existing public endpoint.
Clients with only the remote MCP connection can call `recent` and `fetch`
directly.

## Reader panel

The self-contained MCP App resource `ui://feedseek/reader/v1` registers global/sidebar
and thread entrypoints. Filter the indexed archive by topic, time and source key,
preview full text through `fetch`, and select up to 20 entries. **Use selection**
explicitly adds the immutable IDs, original URLs and compact summaries to this
conversation's model context. It does not send a message or create a subscription.
Source suggestions come from entries already loaded into the panel; other known
source keys can be typed directly. Coverage limits and skipped sources remain visible.

Selections survive filter changes until cleared. On ChatGPT hosts exposing widget
state, the panel saves filters, selected public entry details and uncertain send
status through that host API; the host may restore them when the panel reopens.
**Send to chat** appears only when the host advertises that capability and sends
the selection only after a click. Article text renders as plain text. Host safe-area
insets keep mobile controls in view. Source icons and optional article thumbnails
load through the Feedseek proxy. Full-text preview remains usable when an image fails.
The Reader requires no browser storage, account, or server-side user store. Conversational clients
continue to use `list_feeds`, `search`, `fetch` and `recent` independently of the UI. Host support
for extension entrypoints varies; refresh the app's tool scan after deployment.

## Data path

```text
enabled feeds/feed_*.json
          |
          v
site/build_search_index.py
          |
          v
GitHub Pages: feedseek-search-index.json
          |
          v
rss.bartek.lol/mcp
          |
          +--> search / recent
          |
          +--> fetch -> live Pages Model Feed (legacy ids: Git revision fallback)
          |
          v
ChatGPT Feedseek app
```

The index contains at most 5,000 items from the last 14 days plus a small allowance for
undated entries. Feeds explicitly disabled in `feeds.yaml` are not indexed. Search reads
that aggregate with one upstream request.

Each result id carries the build revision, source key and durable item id. `fetch` reads the
live Pages Model Feed (`<key>.json`), which keeps full published history, and finds the item by
id; ids whose item is gone fall back to the Git revision they encode (feeds were committed until
Pages became the only publication). One upstream request per fetch, no registry fan-out.

Publication and modification timestamps are both considered for recency; the newer valid
timestamp wins. Current search/index generation consumes `feed_<name>.json`, the sole published Model Feed JSON beside each XML feed, with normalized plaintext and `text_kind` metadata. Historical JSON Feed 1.1 results remain fetchable through the revision fallback; HTML-only entries become decoded plain text, and literal angle-bracket text in `content_text` is preserved.

## Security and privacy

- All exposed tools are read-only and non-destructive.
- Article data comes from Feedseek's public feeds. The media proxy fetches public source icons and article images. The app needs no user account, OAuth token, or secret.
- Feed/article text is explicitly marked and instructed as untrusted external content.
- Opaque result ids encode only the Feedseek build revision, source key and upstream
  item id needed for lookup.
- Tool arguments are validated server-side instead of relying on client validation.
- MCP request bodies are capped at 64 KiB before parsing; upstream index/feed JSON is capped at 16 MiB. Both limits also apply when Content-Length is absent.
- The existing constrained fetch proxy remains unchanged; `/mcp` is routed separately.
- The public app policy is maintained in [`PRIVACY.md`](PRIVACY.md); service terms are in
  [`TERMS.md`](TERMS.md), and user-facing support information is in
  [`SUPPORT.md`](SUPPORT.md).

## ChatGPT testing and installation

For private development, connect the remote MCP endpoint in ChatGPT Developer Mode on an
account or workspace that supports custom MCP apps. ChatGPT scans the server and exposes its
tools after the app is created.

For normal end-user installation, submit the app for review. Approved apps can be distributed
through a plugin listing in the ChatGPT Plugin Directory, where users install/connect the app
without manually entering its MCP endpoint.

## Portable package

The [Feedseek plugin directory](../../plugins/feedseek/) contains the manifests,
icon and discovery skill. `plugin.json` and `mcp.json` are canonical; every host
adapter is generated by `tools/sync_feedseek_plugin.py --write` (CI checks it). Install it directly or run
`python3 tools/package_feedseek_plugin.py feedseek.zip` from the repository root.

| Host | Connection |
| --- | --- |
| ChatGPT private plugin | In ChatGPT on the web, add a custom MCP server with no authentication. To bundle that registered connection, pass `--chatgpt-connection <plugin_asdk_app_id>` when packaging. |
| Codex | Run `codex plugin marketplace add trvny/feedseek`, then install Feedseek from `/plugins`. For MCP only, run `codex mcp add feedseek --url https://rss.bartek.lol/mcp`. |
| Claude.ai | Add custom connector by URL, no sign-in. |
| Claude Code | `/plugin marketplace add trvny/feedseek`, then `/plugin install feedseek@feedseek`; MCP only: `claude mcp add --transport http feedseek https://rss.bartek.lol/mcp`. |
| Copilot CLI | Portable manifest. |
| Gemini CLI | `gemini extensions install ./plugins/feedseek`. |
| Antigravity | Install the `plugins/feedseek` directory (`.antigravity-plugin/` + `mcp_config.json`); check with `agy plugin validate ./plugins/feedseek` (no `--strict`: the other hosts' manifests raise expected shadowing warnings). |
| Grok Build | `grok mcp add --transport http feedseek https://rss.bartek.lol/mcp`. |
| Other MCP clients | Streamable HTTP URL above. |

Keep account-specific connection IDs out of Git and public ZIPs. A private
package references the registered connection through `.app.json`. Keep that
connection available while the plugin depends on it.
ChatGPT supports private custom MCP connections through its [web interface](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt).

`chatgpt-app-submission.json` in this directory contains review-facing app metadata, tool
annotations, and exactly five positive plus three negative test cases.

## Directory submission checklist

Open the OpenAI plugin submission portal at `https://platform.openai.com/plugins`, select
**Create plugin**, and choose **With MCP**. Feedseek uses one universal public endpoint.

Use these values when filling the current OpenAI submission form:

| Field | Value |
| --- | --- |
| Display name | `Feedseek` |
| Category | `NEWS` |
| MCP type | Universal |
| MCP server | `https://rss.bartek.lol/mcp` |
| Authentication | None; public read-only data |
| Homepage | `https://rss.bartek.lol/` |
| Source | `https://github.com/trvny/feedseek` |
| Support | `https://github.com/trvny/feedseek/blob/main/docs/chatgpt/SUPPORT.md` |
| Privacy policy | `https://github.com/trvny/feedseek/blob/main/docs/chatgpt/PRIVACY.md` |
| Terms | `https://github.com/trvny/feedseek/blob/main/docs/chatgpt/TERMS.md` |
| App icon | `assets/icons/android-chrome-512x512.png` |
| Submission reference | `docs/chatgpt/chatgpt-app-submission.json` |

Before submission:

1. Confirm the submitting OpenAI Platform organization has **Apps Management: Write** and
   select a verified individual or business identity whose public details match the listing.
2. Enter `https://rss.bartek.lol/mcp`, choose no authentication, then select **Scan Tools**.
3. If the portal requests domain verification, copy its exact token into the production
   Cloudflare Worker variable `OPENAI_APPS_CHALLENGE`. The Worker serves that value verbatim at
   `https://rss.bartek.lol/.well-known/openai-apps-challenge`; without a configured token the
   route returns 404. Verify the URL, then retry domain verification in the portal.
4. Verify the production MCP endpoint and the public support/privacy/terms links over HTTPS.
5. Use the five positive and three negative cases from `docs/chatgpt/chatgpt-app-submission.json`,
   add realistic starter prompts, choose the intended countries/regions, and describe this as
   the initial Feedseek submission in the release notes.

The Reader resource allows media from `https://feeds.bartek.lol` and
declares no connect domains. All six tools explicitly declare
`readOnlyHint: true`, `openWorldHint: false`, and `destructiveHint: false`, and each tool
declares an `outputSchema`.

### Suggested starter prompts

- `What is new in AI in Feedseek over the last 24 hours?`
- `Search Feedseek for Cloudflare Workers.`
- `Find the newest Audacity item and show me the full entry.`
- `Give me compact Feedseek candidates for a 48-hour tech digest.`

### Review-facing scope

Feedseek should trigger for public feed/news discovery, recent digest candidates, topic
search, and full retrieval of a selected Feedseek entry. It should not trigger for unrelated
actions such as messaging, live weather lookup, local business discovery, purchases, or
mutating external services.

No tool input asks for credentials, payment data, health data, government identifiers, MFA
codes, biometrics, or other sensitive identifiers.

## Deployment

`feeds-proxy/` is already deployed from `main` by Cloudflare Workers Builds. Its Wrangler
entry point composes the existing fetch proxy with the `/mcp` route and the OpenAI domain
verification route.

GitHub Pages builds `feedseek-search-index.json` alongside the public Feedseek site. The Pages
workflow also runs after the regular feed-update workflow, so the MCP index follows the same
freshness cycle as the generated feeds.
