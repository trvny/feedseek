# Feed notes

Per-feed background: why each non-trivial feed exists, where the data comes from, and the trade-offs involved.

## About the Topaz Labs feed

**One combined feed** from seven Topaz Labs surfaces:

- Four community release-announcement categories (Topaz Photo, Topaz Video, Web Apps, API): Discourse forums with native RSS (category URL + `.rss` suffix) - primary source, upstream dates, full post text.
- `www.topazlabs.com` (Webflow, no feed): `/news`, `/learn`, `/updates` server-rendered card lists, scraped. Learn/updates cards carry date inline (updates also blurb + image); news cards carry no date - each new news article page fetched once for its visible date label and body excerpt.
- New-entry caps apply after known links are skipped, so older cards backfill through the cache on later runs.
- Per-source `<category>` labels; deduplicated across sources.

## About the Figma feed

**One combined feed** from [Figma Newsroom](https://www.figma.com/newsroom/?lang=pl-pl), [Shortcut / Figma Blog](https://www.figma.com/blog/) and [Figma release notes](https://www.figma.com/release-notes/):

- Blog and release notes publish native Atom at `/blog/feed/atom.xml` and `/release-notes/feed/atom.xml` - primary sources, upstream publication dates and descriptions.
- Newsroom landing page also checked for dated article cards; entries usually link to articles already in the blog, so links normalized and deduplicated instead of creating a second copy. Undated cards, unrelated navigation, future announcements excluded.
- Cached Newsroom articles linking to `/blog/` promoted to the Blog source for native metadata refresh, stable entry identity preserved.
- Native media retained; generic image backfill disabled so untrusted article links are not fetched for images.
- Each upstream failure isolated by the shared `multi_rss` pipeline; existing cache history retained.
- The localized newsroom URL is the requested landing page, not a promise that every source publishes Polish-language text.

## About the Foundry feed

**One combined feed** for Foundry/IDG's [Foundry](https://foundryco.com/sitemap/) resources, [CSO](https://www.csoonline.com/), [CIO](https://www.cio.com/), [PCWorld](https://www.pcworld.com/), [Computerworld](https://www.computerworld.com/) and [InfoWorld](https://www.infoworld.com/):

- All six sites have native RSS at `/feed` - preferred source for their latest articles.
- Foundry's HTML sitemap additionally parsed for dated resource cards on its first page: research, press releases, reports may not appear in the blog RSS. External resource/PDF URLs kept as published. Navigation, undated cards, future event dates excluded.
- Shared `multi_rss` pipeline tags entries with their publication, refreshes native metadata, deduplicates overlaps, keeps a rolling cache. Each source fails independently; no empty scrape overwrites an existing feed.

## About Anthropic Alignment and claude.dev

- `anthropic` aggregate covers the main [Research](https://www.anthropic.com/research) and [Engineering](https://www.anthropic.com/engineering) listings; the additional [Alignment team index](https://www.anthropic.com/research/team/alignment) gives a narrower view that can expose older papers absent from the current Research listing.
- These are **not** separate versions of the articles: collectors share seen article URLs within each run, so overlapping publications are fetched and published once, preferring the broad Research source label. The existing `alignment.anthropic.com` research blog remains independent.
- The [Science](https://www.anthropic.com/science) index links the same `/research/` posts; dates rows from the text beside each link, as the Alignment index does, and skips the undated featured cards.
- The `claude` aggregate includes the official [claude.dev developer blog](https://claude.dev/) via its native [`rss.xml`](https://claude.dev/rss.xml), alongside Claude product, Code and Platform updates, the [product changelog](https://claude.com/changelog/rss.xml) (native RSS) and the Cowork, Claude Science and Claude Desktop configuration changelog RSS feeds.
- Mintlify changelog feeds carry entry bodies only in `content:encoded`, read when `<description>` is missing. Already-seen article URLs ignored via the existing rolling cache and normal feed deduplication.

## About the AccuWeather News feed

**One combined feed** from three AccuWeather surfaces:

- News covers every editorial category (weather-news, space-news, climate, health-wellness, leisure-recreation, blogs-webinars, severe-weather, weather-forecasts, travel, sports, and more). Category landing pages client-rendered; AccuWeather publishes a Google-News sitemap at `/sitemaps_v2/articles/news/` with the ~40 most recent articles (title + publication date); category from the `/en/<category>/` URL segment.
- Corporate press releases: native WordPress RSS at `name.accuweather.com/corporate/feed/` (canonical `corporate.accuweather.com/feed/` currently empty, so the populated `name.` mirror is used).
- API change log scraped from `apidev.accuweather.com/developers/change-log`: each change an `<h2 id=...>` titled "Month YYYY — summary" (month/year gives the date, id is the anchor).
- Per-source/category `<category>` labels; deduplicated by URL.
- Public site 403s a plain User-Agent, so fetches use curl_cffi Chrome impersonation.
- Not a source, deliberately: `cms.accuweather.com` (WordPress backend) gated behind Microsoft auth, so the public Google-News sitemap is used for news instead.

## About the Beatport feed

- [Beatport Top 100](https://www.beatport.com/top-100) is a ranking, not a release-date stream. Entries represent **tracks as first observed on the chart**, entry rank and first-seen time preserved by `cache/beatport_top100_posts.json`.
- Beatport returns Cloudflare managed challenges (HTTP 403) to unattended fetches. Generator attempts the `__NEXT_DATA__` HTML contract first; if blocked or changed, reads the public [Soundcharts Beatport Global ranking](https://soundcharts.com/en/charts/beatport/worldwide).
- Mirror is **weekly**, not Beatport's live daily ranking, and exposes **95 of 100 track identities** without an account. Generator requires a fresh (up to 14 days), ordered, sufficiently complete chart; rejects masked rows, missing positions, stale data.
- Mirror entries link to their Soundcharts track page and include the mirror/week attribution. Beatport-origin entries keep Beatport URLs.
- Exact, unambiguous artist+title+mix matches across the two providers keep their **first-observed permalink and Atom ID**, even when Beatport later recovers. Beatport slug changes with an unchanged numeric track ID retain the existing identity. Distinct catalog IDs within one provider are never collapsed.
- Without shared recording IDs (ISRC not public in the weekly chart), cross-provider matches remain best-effort; ambiguous tracks keep distinct IDs, not fabricated equivalence. Existing cache preserves first-seen dates.
- No Beatport login, third-party API key, paid proxy or browser challenge bypass. If neither public source is valid, the generator refuses to write; the runner retains the last validated XML + Model Feed pair.

## About the Daily Digest feed

A single Atom feed combining small JSON APIs into one stream: ZenQuotes [quote of the day](https://zenquotes.io/api/today), ViewBits' [useless fact](https://api.viewbits.com/v1/uselessfacts?mode=today), [life hack](https://api.viewbits.com/v1/lifehacks?mode=today), [fortune cookie](https://api.viewbits.com/v1/fortunecookie?mode=today), [joke](https://api.viewbits.com/v1/jester?mode=today), [news headlines](https://api.viewbits.com/v1/headlines) and [on this day](https://api.viewbits.com/v1/onthisday), Polish public holidays from [Nager.Date](https://date.nager.at), and one cat or dog and one absurd product a day (both below). Sources fetched independently; one down never sinks the run.

- Cache `cache/daily_digest_posts.json` accumulates history across scheduled runs, dedupes by `guid`. Headlines keyed by article URL.
- All other sources are once-a-day with no per-day permalink - quote, fact, life hack, fortune cookie, joke, on this day, critter, product - keyed by a synthetic `{kind}:{date}` guid dated to that day; clickable link still points at the original source. Re-runs within a day don't churn the feed; each new day's set added fresh.
- Merged feed capped at the newest 100 entries; if every source fails, the run skips writing so the last good feed is preserved.

### Critter of the day

One extra entry a day: cat or dog fact **and** picture of the same animal in one item - fact as text, picture attached as MRSS so a reader shows them together. Species and first-asked API come from an RNG seeded with the UTC date (same trick as the Daily Quote feed), so a re-run within the day reaches for the same sources instead of rolling a second animal.

- Sources: of the nine animal APIs considered, five answer (probed 16.08.2026) - [Cat Fact Ninja](https://catfact.ninja/) and [meowfacts](https://github.com/wh-iterabb-it/meowfacts) (cat facts), [TheCatAPI](https://thecatapi.com/) and [Cataas](https://cataas.com/) (cat pictures), [random.dog](https://random.dog/) (dog pictures, `?filter=mp4,webm,mov` keeping video files out). TheCatAPI works without a key; a key only raises the rate limit.
- Picture URLs resolved against their host before publishing; site-relative URLs (Cataas `/cat/<id>`) render as broken images in every reader.
- Dead dog-fact hosts: `dog-facts-api.herokuapp.com` answers "No such app", `cat-fact.herokuapp.com` 503s (both Heroku free-tier casualties), `dog-api.kinduff.com` returns HTTP 200 with `{"facts": [], "success": false}` - [dogapi.dog](https://dogapi.dog/) stands in for dog facts.
- Guid `critter:{date}`; `merge_entries` never replaces a guid it already holds, so the day's **first** successful run sticks - the other eleven runs see the guid cached and skip the fetch rather than spending free-API calls on a discarded result.
- If no fact host answers, the day gets no critter entry; if no picture host answers, the fact is published on its own.

### Product of the day

- One absurd product a day from [anycrap.shop](https://anycrap.shop/) - name, blurb, categories, product picture, linking to `https://anycrap.shop/product/<slug>` (path from the site's own sitemap; API payload carries only the slug). Guid'd `anycrap:{date}`, skipped once cached, exactly like the critter.
- Only source here behind a key. `ANYCRAP_API_KEY` repository secret reaches the generator through `update-feeds.yml`; key travels in an `Authorization: Bearer` header, never in the URL (the URL is the only part `fetch_json` ever logs). Without the key the endpoint answers 401: the source sits the run out instead of failing it, same on a local run where the secret is not available.

## About the Daily Quote feed

- One quote per day from a curated [`quotes.json` gist](https://gist.github.com/trvny/167d2271e3cf7d21e118aa7d906a7d2c) of `{quote, author}` objects (~11k usable entries).
- Pick is **deterministic per calendar day** - the UTC date seeds the RNG - so every reader sees the same quote on a given day and the feed gains exactly one new entry each day.
- Cache `cache/daily_quote_posts.json` accumulates history, dedupes on a synthetic per-day id (`<gist-url>#YYYY-MM-DD`); re-runs within a day add no duplicate; once the day's quote is cached, the run rebuilds the feed from cache without re-fetching the large quote list.
- When the quote's author has an English Wikiquote page, the entry links there; otherwise the gist. Existence resolved via the MediaWiki `action=query` API (missing page carries a `missing` flag) - lookup at most once per day.
- Author-name redirects can occasionally resolve to a same-named but different person - the link is best-effort, while title and summary always carry the correct author.
- Feed capped at the newest 200 days; an empty quote list skips the write so the last good feed survives.

## About the Lenovo feed

**One combined feed** from four native Lenovo sources: global [StoryHub newsroom](https://news.lenovo.com/), Polish partner news site [lenovo24.pl](https://lenovo24.pl/news) (hides a native RSS at `/rss.xml`), [lenovogaming.pl](https://lenovogaming.pl/), [CDRT Think Deploy blog](https://blog.lenovocdrt.com/).

- Per-source `<category>` label; deduplicated across sources by normalized URL and title.
- lenovo24.pl items ship no dates, so they surface as dateless entries.
- Legion Gaming Community forum (gaming.lenovo.com) skipped: reCAPTCHA-gated, returns empty bodies to automated clients.

## About the RA feed

[RA (Resident Advisor)](https://ra.co/magazine) has no native feed; Next.js + Apollo app behind DataDome bot protection. Listings load client-side, but the server ships the Apollo cache in the page's `__NEXT_DATA__` blob (`props.apolloState`): one `curl_cffi` (Chrome impersonation) fetch per section suffices - no browser, no GraphQL calls.

**One combined feed** from three sections: `/magazine` (news + featured pieces), `/features` (long-form articles), `/music` (reviews, podcasts, music news).

- Sections overlap: entries **deduplicated by content URL** across all three; a piece appearing both dated (e.g. `/magazine`) and dateless (slimmer `/music` projection) - the dated copy wins regardless of fetch order.
- News and Features carry real publish dates; Reviews, Podcasts, music-only News have none in the listing, so - like the Beatport feed - they're dated when first seen, timestamp preserved in `cache/ra_posts.json` across scheduled runs.
- If no section can be fetched, the run skips writing so the last good feed is preserved.

## About the Nexus Mods News feed

- No native feed for the [news section](https://www.nexusmods.com/news); like Beatport, behind Cloudflare (HTTP 403 to plain `requests`). Listing server-rendered, so no browser automation needed: `curl_cffi` (Chrome impersonation) clears the bot check, parses `div.tile-content` cards for title, link, date, author, category, summary.
- Cache `cache/nexusmods_news_posts.json` accumulates history across scheduled runs, dedupes by article URL.
- Incremental runs fetch only page 1 and merge; `make feeds_nexusmods_news_full` (or `--full`) walks several `?page=N` pages to backfill the archive.
- A run returning no articles skips writing so the last good feed is preserved.

## About the OpenWeather feed

- Daily forecast feed for Chrzanów from OpenWeather's free [5 day / 3 hour forecast](https://openweathermap.org/forecast5) endpoint (standard API key - no One Call subscription needed).
- 3-hour slots aggregated into one entry per calendar day in the city's own timezone: daytime headline condition, high/low, chance of precipitation, wind, humidity, rain/snow totals.
- Cache `cache/openweather_posts.json` accumulates history across scheduled runs: past days preserved as record, upcoming refreshed in place as the forecast is revised; `updated` changes only when the summary actually changes, so unchanged days don't churn the feed.
- API key from the `OPENWEATHER_API_KEY` environment variable (GitHub Actions secret in CI), never committed; `OPENWEATHER_LOCATION` and `OPENWEATHER_UNITS` override the default location and units.

## About the Visual Crossing feed

- Daily forecast feed for Chrzanów from the [Visual Crossing Timeline API](https://www.visualcrossing.com/resources/documentation/weather-api/timeline-weather-api/).
- Unlike raw 3-hourly sources, returns ready-made **daily** aggregates (high/low, precip probability, wind, humidity, UV, sunrise/sunset); with `lang=pl`, `conditions` and `description` come back localized to Polish - each entry reads naturally, no rollup on our side. Weather **alerts** returned by the API emitted as their own entries.
- Cache `cache/visualcrossing_posts.json` accumulates history across scheduled runs: past days preserved, upcoming refreshed in place; `updated` changes only when the summary changes, so unchanged days don't churn the feed.
- API key from `VISUALCROSSING_API_KEY` (GitHub Actions secret in CI), never committed; `VISUALCROSSING_LOCATION`, `VISUALCROSSING_UNITS`, `VISUALCROSSING_LANG` (default `pl`) override the defaults.
- Free tier 1000 records/day; a forecast call costs ~1 record, so a run every 2 hours (~12/day) stays well within budget - but `include=hours` raises the per-call cost.

## About the IMGW feed

Combined observations-and-warnings feed from IMGW-PIB's open API ([danepubliczne.imgw.pl](https://danepubliczne.imgw.pl/)) - no API key needed. Five sources into one Atom feed:

- **synop** observations for one station (default Kraków, `12566`): one entry per day accumulating the day's hourly readings into a table
- **hydro** water levels for nearby gauges (default Smolice/Wisła and Jeleń/Przemsza)
- **meteo** telemetry for nearby stations (default Chrzanów)
- **meteo/hydro warnings** filtered to the relevant area (meteo by TERYT powiat prefix, default `1203` - chrzanowski; hydro by voivodeship, default małopolskie + śląskie)

Each source fetched in isolation - one failing endpoint never blocks the others; the run skips writing only when *every* source comes back empty, preserving the last good feed.

- Cache `cache/imgw_posts.json` accumulates history; `updated` changes only when content actually changes, so unchanged days don't churn the feed.
- Defaults overridable via `IMGW_SYNOP_ID`, `IMGW_HYDRO_IDS`, `IMGW_METEO_IDS`, `IMGW_TERYT_PREFIXES`, `IMGW_WOJEWODZTWA`.

## About the Open-Meteo feed

Keyless weather feed for one location (default Trzebinia) from three free [Open-Meteo](https://open-meteo.com/) APIs:

- **forecast API**: one Polish-language entry per day (WMO condition, real and apparent temperatures, precipitation, wind, UV, sunshine/daylight, sunrise/sunset, CAPE), refreshed in place as the forecast is revised
- forecast `current` block + **air-quality API**: one per-day "current conditions" entry (European AQI, PM2.5/PM10, gases, pollen) refreshed with the latest reading
- **satellite radiation archive**: one entry per completed past day with measured shortwave radiation sum and sunshine duration (daily aggregates null for the satellite models, so hourly values aggregated per day in the generator; data lags ~1-2 days)

Each endpoint fetched in isolation; the run skips writing only when everything fails, preserving the last good feed.

- Cache `cache/open_meteo_posts.json` accumulates history; `updated` timestamps hash-gated so unchanged days don't churn.
- Location overridable via `OPEN_METEO_LAT`, `OPEN_METEO_LON`, `OPEN_METEO_PLACE`, `OPEN_METEO_DAYS`.

## About the YouTube feed

`blog.youtube` ships native RSS at `/rss/`, but omits whole sections - Inside YouTube posts (CEO's annual letter) and some News & Events articles never appear; Culture & Trends (`youtube.com/trends`) has no feed at all. `youtube.py` merges three sources into one Atom feed:

- the native RSS
- the blog's "Latest" page ItemList (each genuinely new URL fetched once for article metadata, gated by the cache so steady-state runs cost zero extra requests)
- Culture & Trends Discover cards (dateless articles get a stable fallback date so they never churn)

Entries deduplicated across sources by canonical URL or normalized title, tagged with their section via an Atom `<category>`.

## About the Sony feed

**One combined feed** from seven Sony sources:

- Sony Group press releases (sony.co.jp news page JS-rendered, but its data source is a hidden RSS at `assets_revamp2025/xml/en/rss_new.xml` - relative links resolved, `[Company]` title prefixes lifted into descriptions)
- Sony Electronics US (native mediaroom RSS)
- SIE press releases (WordPress with feeds and REST API disabled, so listing cards scraped)
- PlayStation Blog (FeedBurner RSS)
- Sony Music PL and its Prowly newsroom (native RSS)
- Sony PL community wallpapers (board RSS)

Per-source `<category>` labels; deduplicated across sources. Not sources, deliberately: www.sony.com, sony.pl/presscentre, sonymusic.com, sonypictures.com all sit behind Akamai and return 403 to non-residential clients (including Chrome-impersonated requests); the sony.co.jp hidden RSS covers the same Sony Group press content as the blocked www.sony.com XML.

## About the Apple feed

**One combined feed** from Apple's news and developer-documentation surfaces: Apple Newsroom PL (native Atom), Apple Developer News and Developer Releases (native RSS, the latter carrying OS/Xcode/TestFlight build announcements), developer documentation site.

- Docs site JS-rendered, but every page has a JSON twin under `/tutorials/data/documentation/<path>.json`; topic indexes for Technotes and the iOS/iPadOS, macOS, Safari release notes read from there - newest 12 per topic, dated when first seen (doc pages carry no dates), timestamp cached so newly published release notes surface at the top.
- Developer Account release notes scraped from dated `h5.rn-date` entries, keyed by a date fragment on the page URL.
- Apple News Format release notes are a single prose page with no per-version subpages, so not an item source.

## About the Electronic Arts feed

**One combined feed** from five EA.com pages:

- EA News PL, EA Research & Technology, EA Sports News PL, SEED use dated `<ea-tile>` cards; EA Sports FC News PL covers the franchise.
- Featured article and items from `props.pageProps.initialNewsData`; rendered article links matched by game and slug.
- Per-source `<category>` labels; URL deduplication.

## About the Reuters feed

- Reuters discontinued its public RSS feeds in 2020; `reuters.com` blocks automated requests, so it can't be scraped directly. This feed pulls recent Reuters articles from the Google News RSS proxy and republishes them as a clean **Atom 1.0** feed.
- Small JSON cache (`cache/reuters_posts.json`; gitignored, restored from R2 like the other caches) accumulates article history across scheduled runs rather than being limited to the latest fetch window.
- Note: article links point to `news.google.com` redirect URLs (resolve to the original Reuters article) - an inherent trade-off of using the proxy.

## About the Bethesda News feed

**One combined feed** from three Bethesda.net news pages, none offering native RSS:

- Bethesda.net News PL (all-games hub), server-rendered `<a data-element="feed-card">` cards: game label + abbreviated Polish date like "11 cze 2026" in `feed-card-sidecar-topic`, title in `<h2>`, blurb in `feed-card-sidecar-body`; occasional stray trailing `}` in a card href (Bethesda's own bug) stripped
- Elder Scrolls News PL, server-rendered `<article class="news-module-feed-item">` cards: title in `news-module-feed-item-title-link`, game + full-name Polish date like "09 grudnia 2025" in `news-module-feed-item-details-*`
- Fallout News PL, client-rendered but backed by a clean JSON endpoint at `/_api/v1/components/news?locale=pl` (title, blurb, ISO `date_raw`, game, relative `url` rewritten to the canonical `/pl/article/...` link)

Per-game `<category>` labels; deduplicated across sources.

Creations / mod-browser pages (`creations.bethesda.net/pl/{fallout4,skyrim}/...`) deliberately excluded: pure SPA backed by the `api.bethesda.net/ugcmods/v2/` API, a POST search returning 403 without an attunement auth token (can't be scraped from CI), listing mods rather than news.

## About the Steam feed

News Hub exposes per-app and per-group RSS at `store.steampowered.com/feeds/news/...` (with `?cc=PL&l=polish` for Polish). **One combined feed** bundles the global Steam news feed plus hand-picked games (Half-Life: Alyx, Baldur's Gate 3, Half-Life 2, Left 4 Dead 2, eFootball, S.T.A.L.K.E.R. 2, EA SPORTS FC 26, GTA V Enhanced, Gothic 1 Remake, Football Manager 26, Forza Horizon 5, Euro Truck Simulator 2, Cyberpunk 2077, Steam News app) and groups (Steam Promotions, PC Gamer, Steamworks Development, GRYOnline.pl, Square Enix).

- Per-source `<category>` labels; deduplicated across sources.
- RSS channel titles are just numeric IDs, so source labels are resolved once (app names via the store `appdetails` API, group names via the community `memberslistxml`) and baked into the generator.
- Collection/browse pages also referenced (`/news/collection/featured/`, `/news/collection/steam/`, `/explore/new/`, `/soundtracks`) are not separate RSS endpoints: `collection/steam` is the official-announcements view already covered by the global news feed and the Steam News app; `explore/new` and `soundtracks` are store-browse pages with no feed.

## About the 4chan feed

- No native per-board feed, but a documented read-only JSON API (`a.4cdn.org/{board}/catalog.json`) returns every OP thread on a board with subject, comment, timestamps.
- **One combined feed** pulls the newest threads from hand-picked topical boards - worksafe `/news/`, `/g/`, `/o/`, `/tv/`, `/v/`, `/mu/`, `/vip/` and adult `/b/`, `/gif/`, `/s/`, `/hc/`, `/h/`, `/e/`, `/u/`, `/y/`, `/d/`, `/aco/`, `/hm/` - and folds in the official WordPress blog (blog.4chan.org) as a native RSS source.
- Per-source `<category>` label; adult-board entries and titles marked `[NSFW]`.
- Threads ranked by OP **creation** time rather than bump time, so the feed doesn't churn every run as old threads get bumped; history accumulates in the cache across runs.
- Comment HTML stripped to plain text and truncated.
- Shared image backfilling explicitly disabled: **no OP pictures, thumbnails or videos are automatically embedded**, including media metadata advertised by the thread page.
- Each board and the blog fetched in isolation, so one dead source never sinks the run.
- Source contains unmoderated public user content and **may contain graphic adult language**; `[NSFW]` is a content notice, not an endorsement. Public feed remains bounded and text-only.
- Boards `/trash/`, `/int/`, `/bant/`, `/t/`, `/s4s/` remain excluded for noise, flame/nationalism and warez-heavy content.
- Maintained board allowlist lives in `feed_generators/fourchan.py`; source docs are generated from it.

## About the Cloudflare feed

**One combined feed** of four Cloudflare sources. Three native RSS via the shared `multi_rss` pipeline:

- Cloudflare Blog (`blog.cloudflare.com/rss`)
- developer Changelog (`developers.cloudflare.com/changelog/rss/index.xml`, capped per run since it carries the full product-change history)
- Community top topics (`community.cloudflare.com/top.rss`) - behind Cloudflare's own bot protection, 403s plain requests, so the pipeline's `curl_cffi` Chrome impersonation gets through; a 403 there is isolated and never sinks the run

Fourth source, Cloudflare Research, has no native feed:

- `scrape_research` reads the research home page, listing publications as top-level `author+year` slugs (e.g. `/nikulin2026`)
- no per-post date beyond the year in the slug, so entries are dated to that year; clean title read from each publication's `<h1>`
- only links not already cached trigger a page fetch, so steady-state runs stay cheap
- entries from all four sources carry per-source `<category>` labels, deduplicated by normalized URL and title

## About the Wikipedia (PL) feed

Pure aggregation of native Polish Wikimedia feeds into one Atom stream: [Wikimedia Polska](https://wikimedia.pl/feed/) chapter blog, [Diff (PL)](https://diff.wikimedia.org/pl/feed/) movement blog, pl.wikipedia `featuredfeed` API (featured article, *Czy wiesz…?* / Did you know, *Tego dnia* / On this day), Polish-localized Wikimedia Commons picture and media of the day. Per-source `<category>` tags; cross-source duplicates dropped.

pl.wikipedia picture-of-the-day (`feed=potd`) featured feed deliberately **excluded** - returns no items, because the Polish POTD is published by Commons (`commons … feed=potd&language=pl`), the source used here instead.

## About the Mozilla feed

Combined Atom from Mozilla's native feeds - the Mozilla, Firefox Nightly, Add-ons, Hacks, Thunderbird, SpiderMonkey and Mozilla Connect blogs, the Planet Mozilla community firehose, the Firefox Nightly release-notes feed.

- Only the Nightly channel exposes a release-notes feed; release-channel desktop and Android notes have none. Shipped builds covered via Mozilla's [product-details API](https://product-details.mozilla.org/1.0/) (`firefox.json`, `mobile_versions.json`): latest desktop releases (`major`, `stability` categories) and the current Android build, linked to their `releasenotes/` pages, dated by published date - tracks new Firefox versions automatically as they ship. ESR and beta/dev builds excluded to keep the stream to mainstream releases with stable release-notes URLs.
- Mozilla security advisories (MFSA) not emitted - one machine-generated entry per CVE batch, 78% of the feed, drowning everything editorial. `cache_filter` evicts already-stored `Security Advisories` entries rather than waiting for them to age out.

## About the Spider's Web feed

Pure aggregation of the Spider's Web group's native `feed-gn` RSS feeds into one Atom stream: main [spidersweb.pl](https://spidersweb.pl/) tech site, *Rozrywka* (entertainment), *Autoblog* (automotive), *Bizblog* (business), sibling *Bezprawnik* (law/consumer). Per-source `<category>` label; cross-source dedupe by normalized URL and title.

## About the Pekao feed

**One combined feed** from Bank Pekao SA's official news and media pages:

- Google News RSS queries scoped to `site:pekao.com.pl` and `site:media.pekao.com.pl` (Polish locale, 14-day window) provide the primary reliable content.
- Four direct HTML scrapers supplement from the tracked pages: `media.pekao.com.pl/informacje-prasowe` (press releases), `media.pekao.com.pl/peoview` (Peoview magazine), `pekao.com.pl/o-banku/aktualnosci.html` (bank news/updates), `pekao.com.pl/private-banking/` (private banking).
- Scrapers use curl_cffi Chrome impersonation, trying article elements and common news-card class patterns; if no selector matches the page structure, an empty list is returned without failing the run, so the Google News sources carry the feed.
- Per-source `<category>` labels; deduplicated across sources.

## About the GitLab feed

**One combined feed** from GitLab's blog, release notes, patch releases, press releases, what's new highlights:

- Three native RSS/Atom feeds form the primary content - GitLab Blog (`about.gitlab.com/atom.xml`), GitLab Release Notes (`docs.gitlab.com/releases/releases.xml`), GitLab Patch Releases (`docs.gitlab.com/releases/patch-releases.xml`) - via the shared `multi_rss` pipeline.
- Two HTML scrapers supplement pages without native feeds: `about.gitlab.com/press/` (press releases listing), `about.gitlab.com/whats-new/` (feature highlights per release).
- `about.gitlab.com` is statically generated, so plain HTTP fetching suffices; curl_cffi impersonation available as fallback via `get_html()` but not required for this site.
- Per-source `<category>` labels; deduplicated across sources.

## About the Open Source feed

`opensource.py` covers open-licensing and open-standards bodies generally. All sources native RSS/Atom via the shared `multi_rss` pipeline - no scraping:

- Creative Commons (WordPress): native feed at `https://creativecommons.org/feed/` - the `/blog/feed/` path is a stale comments feed carrying a single 2016 item (common WP gotcha), so the main `/feed/` is used
- Open Source Initiative (`opensource.org/feed`) and SPDX (`spdx.dev/feed/`): plain WordPress feeds; Posit Open Source (`opensource.posit.co/blog/index.xml`) and FOSSA blog (`fossa.com/blog/rss.xml`): native feeds
- Linux Foundation: two separate native feeds on the same site - blog (`www.linuxfoundation.org/blog/rss.xml`) and press wire (`www.linuxfoundation.org/press/rss.xml`)
- Open Geospatial Consortium: requested as two separate URLs (`/blog/` and `/news/`), but the site exposes only one WordPress feed for the whole domain (`ogc.org/feed/`) - no per-section split upstream, so both requests map to the same source
- RFC Editor (`rfc-editor.org/rfcatom.xml`) and IETF status (`status.ietf.org/history.atom`, incident log capped low like the other status feeds elsewhere)
- OpenSourceMalware (`opensourcemalware.com/rss.xml`): community threat intel on open-source supply chain attacks; the `?severity=critical` view is a client-side filter - the RSS carries all severities, so the filter URL adds nothing

Cache key follows the feed name (`cache/opensource_posts.json`): a feed-name change starts from an empty cache and re-ingests each source's current feed window as "new" - a one-time bump in `feed_opensource.xml`, not a bug.

## About the HackerOne feed

- HackerOne (Drupal) has no native feed. Blog and newsroom both server-rendered, so a plain browser-UA request returns the `div.views-row` article cards directly (no JS/Cloudflare workarounds needed).
- Two sources combined into one feed: all `/blog/` posts plus HackerOne's own `/press-release/` items from the newsroom.
- Newsroom "in the news" links to external outlets (WSJ, Forbes, ...) intentionally dropped - only on-domain HackerOne content kept.
- Deduped by URL, accumulated via cache.
