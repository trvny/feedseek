# Feedseek internals

Feedseek turns native feeds, public APIs and carefully selected web pages into stable, enriched RSS/Atom output plus one LLM-friendly Model Feed JSON file per XML feed. Native feeds are treated as upstream material rather than an automatic final form: the pipeline may normalize, repair or enrich them when that improves fidelity, stability or interoperability. The public README stays focused on using the project; implementation details live here.

## Pipeline

```text
feeds.yaml
   │
   ▼
fetch / parse / normalize / deduplicate
   │
   ├──▶ feeds/feed_<name>.xml + feed_<name>.json
   ├──▶ cache/                 last-known state
   └──▶ site/                  GitHub Pages + reader + generated model-feeds.json
             │
             ▼
     rss.bartek.lol/ (backed by GitHub Pages)
```

The defaults are intentionally conservative:

- prefer consuming a reliable native RSS/Atom feed over scraping HTML, while still normalizing or enriching the published output when useful;
- isolate source failures so one broken site does not block unrelated feeds;
- never replace the last good output with an empty result after a failed fetch;
- keep entry identity stable and hash-gate `updated` timestamps so unchanged items do not churn;
- deduplicate by normalized URL/title where sources overlap;
- keep generated `feeds/` and `cache/` data separate from maintained generator code.

## Publication cadence

The scheduled generator runs every three hours. Every publishable run backs
up incremental state to R2, then builds and deploys GitHub Pages **directly
from the generated files**, even when no Git commit is made. In incremental
batches, a failed upstream with a validated, restored XML + Model Feed pair
is reported as stale through a GitHub warning and job summary, not as a failed
run. Missing/invalid backups, invalid registry entries, failed normalization,
full-run generator failures, and batches with more restored stale sources
than successful generators still fail the gate.
This keeps public URLs for every generated feed (including
`https://rss.bartek.lol/<public-name>.xml` and its `<public-name>.json` Model Feed
sibling; optional registry `public_name` shortens public URLs only, while generator keys, cache paths and item IDs stay stable; legacy `<key>.*` and `feed_<key>.*` copies remain for subscribers) current without a fresh pack of generated blobs in `main`. Generators
write Atom self links and Model Feed URLs as the canonical short Pages URLs
(`utils.public_feed_url`); `normalize_feed_self_links.py` migrates retired raw
URLs in cached files.
The remote MCP search index is rebuilt from the freshly generated feeds on
every publish; MCP `fetch` resolves result ids from the live Pages Model Feed.

`feeds/` is not tracked in Git. GitHub Pages is the only publication and the
last-known-good state: every run first restores all published pairs listed in
`model-feeds.json` (`tools/restore_published_feeds.py`, all-or-nothing, fails
closed), so generators keep preserving dates and last good output across runs.
Git only receives low-churn generated docs (`docs/sources.md`,
`docs/model-feeds.md`). Old `raw.githubusercontent.com/.../main/feeds/` URLs no
longer update; subscribe on Pages.

`Deploy Pages` remains a manual fallback; normal live deployment happens in
`Update Feeds`. When a trusted main-branch refresh fails before deploying,
`Deploy Pages` can automatically rebuild site code from main with the last
published feeds, but only after checking that no successful live Pages
deployment occurred in that run, no newer refresh exists and main has not
advanced. This avoids overwriting healthy partial publications.

## Feed quality contract

The publication gate has a small universal core. Every enabled feed must produce non-empty, parseable XML and one valid `feed_<name>.json` Model Feed with the same item count. Model Feed v1 requires unique non-empty IDs, non-empty plaintext and valid `text_kind` (`content`, `summary` or `title`); it preserves canonical links, dates, provenance-friendly authors/tags and optional imagery without reader-specific markup. JSON Feed 1.1 is used only as an internal projection, not an additional public artifact. Old `*.model.json` sidecars are no longer published. The public contract is [`schemas/model-feed.v1.schema.json`](schemas/model-feed.v1.schema.json); consumer-facing access is in [agents.md](agents.md).

The Pages build also emits `model-feeds.json`, a small catalog of public URLs, source metadata and per-feed timestamps for every published feed pair. `feeds.yaml` → `published_feeds` only curates landing-page cards and `subscriptions.opml`; `llms.txt`, `llms-full.txt` and `index.md` list every feed too; the sitemap lists HTML pages only (directory, Reader). It contains **no copied articles** and is advertised in `llms.txt` and the HTML directory. Apps (including a future Sites dashboard) can read this static catalog, then fetch the original `feed_<name>.json` file directly without duplicating feed generation or adding a Cloudflare proxy.

The repository's [Model Feed index](model-feeds.md) covers every published `feeds/feed_*.json`, including feeds outside the curated website selection. `feed_generators/model_feed.py` refreshes it after generating JSON sidecars; Update Feeds commits only this index and `docs/sources.md`. Regenerate the index alone with `uv run --locked feed_generators/docs_model_feeds.py`; add `--check` to detect drift.

Everything that depends on upstream richness stays adaptive. Images, authors, categories, provenance, summaries and publication/update dates should be preserved or enriched whenever the source gives enough evidence, but their absence alone does not fail a feed. A weather endpoint, a changelog and a newsroom should not be forced through the same editorial cookie cutter. When metadata is present, shared helpers should normalize it without inventing facts.

## Reader coverage

Planned site and reader improvements are tracked in [the roadmap](roadmap.md).

The browser Reader identifies entries by subscription feed URL and label plus Atom ID or RSS GUID, with a separate article-URL fallback when no ID is present. Distinct changelog versions, forecasts and observations may share one source-page URL and remain separate entries.

The browser Reader retains usable, deduplicated subscription entries, excluding parsed entry timestamps more than 24 hours ahead (except legacy target dates of trusted weather forecasts and alerts). Restore filters in memory; the next save removes excluded entries without a stale cleanup write. Source filtering runs before display pagination: 250 entries per view, with **Show more** for the rest. The counter reports displayed and available entries. Responses above 16 MiB or 10,000 entries fail that feed's refresh, preserving its last loaded entries. Offline snapshots keep up to 5,000 recent entries and shrink further when browser storage is full; refresh reloads the feeds.

Browser WebMCP tools read the currently displayed page and share its source filter. The separate [remote MCP app](chatgpt/README.md) uses a recent index: up to 5,000 entries from 14 days, reserving up to five qualifying entries per source when capped. Neither MCP search nor its reader panel uses the browser Reader's pagination. Direct Model Feed JSON files contain the full published feed history, beyond the recent MCP index.

## Link and image enrichment

Before a generator writes its feed it can call `enrich_entries()` from `feed_generators/enrich.py`.

- **Links:** Google News wrapper URLs can be resolved to the real article URL while the wrapper remains the stable entry identity.
- **Images:** images already present in feed HTML are reused first; missing images can be filled from article Open Graph metadata.

Both paths are bounded and cache settled hits and misses, so repeated scheduled runs do not keep paying for the same lookup. The runtime knobs retained from the original README are:

- `FEEDSEEK_IMAGE_LOOKUPS=40` and `FEEDSEEK_GNEWS_LOOKUPS=40` cap lookups per feed/run;
- `FEEDSEEK_IMAGE_SECONDS=25` and `FEEDSEEK_GNEWS_SECONDS=25` cap time spent on each enrichment path;
- setting a lookup budget to `0` skips that enrichment path for the run.

## Local usage

Requires [uv](https://docs.astral.sh/uv/) or an equivalent Python environment using `pyproject.toml`.

Linux: Rust 1.100.0+ and Cargo required to build the locked `feedparser-rs` source distribution.

```bash
make install        # install dependencies
make test           # run unit tests without regenerating feeds
make feeds          # generate all feeds incrementally
make feeds-full     # rebuild from scratch, ignoring the cache
make validate       # validate generated feeds
```

For the direct commands used by the repository checks:

```bash
uv sync --locked
make test
uv run --locked feed_generators/validate_feeds.py
```

In CI, feed `rel="self"` URLs are derived from `GITHUB_REPOSITORY`, so repository renames do not require hard-coded URL edits.

## Distribution boundary

The current `pyproject.toml` intentionally sets `[tool.uv] package = false`.
It manages an **application/repository workspace**, not an installable PyPI
distribution. Keeping `uv.lock` and `make test` reproducible benefits everyday
maintenance even if no external package is released.

Before making a distributable Python package, first ensure that its supported
entry points run from outside the repository checkout, with an explicit way to
find a caller-supplied `feeds.yaml` and output directory. Today
`feed_generators/models.py` resolves the registry relative to the checkout,
and site builders load code by adding `feed_generators/` to `sys.path`.
Packaging must not silently change scheduled behavior by moving those files.

Keep the existing ownership boundaries:

- `feed_generators/` plus its shared normalization and registry tools are
  candidates for a reusable **generator CLI/library**, once paths and resources
  are made portable and tested.
- `feeds.yaml` is the maintained source registry. Generated `feeds/`,
  `public/`, and local `cache/` are **runtime artifacts**, not wheel contents.
- `site/` is the GitHub Pages/reader publisher; `feeds-proxy/` is a separate
  Cloudflare Worker. Neither needs to be repackaged into the Python CLI.
- The private R2 snapshot is the authoritative incremental cache. A pip/uv
  installation must never rebuild or overwrite it automatically.

An independent packaging smoke test should eventually install the wheel in a
clean environment and invoke the supported CLI from another working directory,
using a temporary registry and destination. Until such a test exists, leave
`package = false` in place and treat publishing as a separate decision.

## Source diagnostics

A successful publication can contain stale entries from individual sources.
The `Generate feeds` job summary lists verified last-known-good fallbacks and
GitHub Actions emits a warning for each. Inspect recent
[Update Feeds runs](https://github.com/trvny/feedseek/actions/workflows/update-feeds.yml)
for repeated fetch errors, empty parses and selector warnings. Compare upstream
publication dates rather than trusting the feed's update timestamp alone.
Run `make feed NAME=<key>` when diagnosing a specific source: named runs
remain strict and surface its real generator exit status.

- `uv run --locked tools/check_sources.py --broken`: HTTP probe across the inventory. Use `--feed <key>` for targeted checks. HTTP 200 alone does not prove the parser still works; blocked or rate-limited responses are unverified, not necessarily dead.
- `uv run --locked feed_generators/docs_sources.py --check`: source coverage report without writing.
- `uv run --locked feed_generators/docs_sources.py`: regenerate the source inventory after changes. The source ownership test in `tests/test_docs_sources_collection.py` rejects identical upstream URLs across enabled feeds.
- Verify parser changes with targeted fixtures and a local full/stateless run where practical; do not overwrite the durable R2 cache during diagnostics.

## Adding a feed

0. Scout first: `uv run --locked feed_generators/discover.py <url>`. Native feeds for the site and its sections are upstream input (consume, normalize or combine via `multi_rss.py`); scraper candidates are sections that genuinely need a generator.
1. Create `feed_generators/<name>.py` exposing `main(full: bool)` and publish through the shared writer, which maintains the XML + single Model Feed JSON publication pair.
2. Register it in `feeds.yaml`.
3. Reuse shared HTTP, normalization, cache and feed helpers instead of creating local copies.
4. Add the source/feed row to the registry table in `README.md`; tests keep that table aligned with `feeds.yaml`.
5. Keep the source-count badges in all three language READMEs and the `registry-count` marker in `README_pl.md` aligned with `feeds.yaml`; tests enforce the current registry count.
6. Add it to `feeds.yaml` → `published_feeds` when it should get a landing-page card and an OPML entry (its files are published either way).
7. Optionally add a per-feed Make target when a convenient dedicated or `*_full` command is useful.
8. Run the relevant tests and `make validate`.

`run_all_feeds.py` reads `feeds.yaml`, so the scheduled workflow discovers registered generators automatically.

## Repository layout

```text
.
├── .github/workflows/update-feeds.yml   # generate + validate + publish every 3 h
├── feeds.yaml                           # source registry
├── feed_generators/                     # maintained generators + shared helpers
├── feeds/                               # untracked: generated RSS/Atom + Model Feed JSON, restored from Pages
├── cache/                               # incremental state / last-known data
├── site/                                # GitHub Pages site and reader
├── feeds-proxy/                         # supporting Cloudflare Worker
├── tools/                               # manual diagnostics
└── docs/
    ├── architecture.md                  # this file
    ├── feeds.md                         # per-feed background and trade-offs
    ├── sources.md                       # generated source inventory
    ├── model-feeds.md                   # generated Model Feed URL index
    ├── agents.md                        # LLM/agent surfaces: MCP, WebMCP, llms.txt
    ├── schemas/                         # Model Feed JSON Schema
    └── cache.md                         # cache behavior and maintenance
```

For source-specific implementation notes see [feeds.md](feeds.md). For the generated source inventory see [sources.md](sources.md), and for cache details see [cache.md](cache.md).

### Parser backends

- Headline-only RSS/Atom: feedparser-rs (Linux), Python feedparser on incomplete, unsupported input or unavailable native package. `FEEDSEEK_FEED_PARSER=python` forces legacy. Rich metadata / Model Feed projection unchanged.
- Article image metadata: Selectolax first, BeautifulSoup fallback. `FEEDSEEK_HTML_PARSER=beautifulsoup` bypasses fast path. Article-marked pages only: rtrafilatura then Trafilatura on a missing declared image, using already-fetched HTML.
- Manual discovery (`uv run --locked feed_generators/discover.py <url> [--sections N]`): feedsearch-crawler → Feed Seeker → hosted API, then nearby sources — ranked llms.txt links and same-site section links (approximate registrable-domain heuristic for section links only; no public-suffix list; multi-tenant hosts such as `*.github.io` stay per tenant), keyed on blog, news, changelog, release notes, aktualności; article-like links skipped; default 6, `0` disables; soft 180 s budget, no new probe after it. Sections without a native feed print as scraper candidates. `uv sync --group discover-portable` installs Feed Seeker without uvloop. Signal-free crawl deadline, pinned public HTTP(S) transport, bounded requests and partial results on timeout.
- No new fetching in parsing/extraction backends. Existing request budgets, cache and source policies remain in force.
