(() => {
  const nativeFetch = window.fetch.bind(window);
  const FAVICON_PROXY_ORIGIN = "https://feeds.bartek.lol/favicon";
  const RETIRED_PROXY_HOST = "feeds-proxy.travny.workers.dev";

  /** Resolve source icons through the protected proxy, preserving legacy metadata. */
  function faviconCandidates(iconUrl, siteUrl, size = 32) {
    /** Parse public HTTP(S) icon and site URLs. */
    const httpUrl = value => {
      try {
        const url = new URL(String(value || ""));
        return url.protocol === "http:" || url.protocol === "https:" ? url : null;
      } catch {
        return null;
      }
    };

    const icon = httpUrl(iconUrl);
    const site = httpUrl(siteUrl);
    const isManagedResolver = icon?.pathname === "/favicon"
      && [RETIRED_PROXY_HOST, "feeds.bartek.lol", "feeds.trfny.com"].includes(icon.hostname);
    const domain = (isManagedResolver ? icon.searchParams.get("domain") : null)
      || site?.hostname || icon?.hostname || "";
    if (!domain) return icon ? [icon.href] : [];

    const managed = new URL(FAVICON_PROXY_ORIGIN);
    if (isManagedResolver) {
      // Keep source-provided assets and provider preferences during migration.
      for (const key of ["url", "provider"]) {
        const value = icon.searchParams.get(key);
        if (value) managed.searchParams.set(key, value);
      }
    }
    managed.searchParams.set("domain", domain);
    managed.searchParams.set("sz", String(size));

    const rootGuess = site ? new URL("/favicon.ico", site).href : "";
    const isOldResolver = icon && (
      icon.hostname === "www.google.com"
      || icon.hostname === "icons.duckduckgo.com"
    );
    const preferredExplicit = icon
      && icon.href !== rootGuess
      && !isOldResolver
      && !isManagedResolver;

    const candidates = [];
    if (preferredExplicit) candidates.push(icon.href);
    candidates.push(managed.href);
    if (icon && icon.hostname !== RETIRED_PROXY_HOST) candidates.push(icon.href);
    return [...new Set(candidates)];
  }

  async function allSettledLimited(items, limit, task) {
    const results = new Array(items.length);
    let next = 0;
    const concurrency = Math.min(items.length, Math.max(1, Math.floor(limit) || 1));

    async function worker() {
      while (true) {
        const index = next++;
        if (index >= items.length) return;
        try {
          results[index] = { status: "fulfilled", value: await task(items[index], index) };
        } catch (reason) {
          results[index] = { status: "rejected", reason };
        }
      }
    }

    await Promise.all(Array.from({ length: concurrency }, () => worker()));
    return results;
  }

  async function readTextLimited(response, maxBytes) {
    if (Number(response.headers.get("content-length")) > maxBytes) {
      await response.body?.cancel();
      throw new Error("feed exceeds byte limit");
    }
    if (!response.body) return "";
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    const chunks = [];
    let bytes = 0;
    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        bytes += value.byteLength;
        if (bytes > maxBytes) throw new Error("feed exceeds byte limit");
        chunks.push(decoder.decode(value, { stream: true }));
      }
      chunks.push(decoder.decode());
      return chunks.join("");
    } finally {
      await reader.cancel();
      reader.releaseLock();
    }
  }

  function migrateLegacyFeedMetadata(items, feeds) {
    const feedsByUrl = new Map(feeds.map(feed => [feed.xmlUrl, feed]));
    const feedsByTitle = new Map();
    for (const feed of feeds) {
      if (!feedsByTitle.has(feed.title)) feedsByTitle.set(feed.title, feed);
      else feedsByTitle.set(feed.title, null);
    }
    return items.map(item => {
      const feed = (item.feedUrl && feedsByUrl.get(item.feedUrl))
        || feedsByTitle.get(item.source);
      if (!feed) return item;
      return {
        ...item,
        feedUrl: item.feedUrl || feed.xmlUrl,
        feedSite: item.feedSite || feed.htmlUrl || "",
      };
    });
  }

  function mergeRefreshResults(feeds, results, previousItems) {
    const items = [];
    const failed = [];
    const failedSubscriptions = new Set();
    const feedsByUrl = new Map();
    for (const feed of feeds) {
      if (!feedsByUrl.has(feed.xmlUrl)) feedsByUrl.set(feed.xmlUrl, []);
      feedsByUrl.get(feed.xmlUrl).push(feed);
    }
    const cachedItems = migrateLegacyFeedMetadata(previousItems, feeds);

    results.forEach((result, index) => {
      const feed = feeds[index];
      if (result.status === "fulfilled") items.push(...result.value);
      else {
        failed.push(feed.title);
        failedSubscriptions.add(JSON.stringify([feed.xmlUrl, feed.title]));
      }
    });

    for (const item of cachedItems) {
      const subscriptions = feedsByUrl.get(item.feedUrl) || [];
      const subscription = subscriptions.find(feed => feed.title === item.source)
        || (subscriptions.length === 1 ? subscriptions[0] : null);
      if (!subscription || !failedSubscriptions.has(JSON.stringify([subscription.xmlUrl, subscription.title]))) continue;
      items.push({ ...item, source: subscription.title });
    }

    return { items, failed };
  }


  // Only the same-origin published catalog opts a feed into Model Feed reads.
  function modelFeedUrls(catalog, siteBase) {
    const urls = new Map();
    if (catalog?.format !== "feedseek-model-feed-catalog" ||
        catalog.version !== 1 || !Array.isArray(catalog.feeds)) return urls;
    let origin;
    try { origin = new URL(siteBase).origin; }
    catch { return urls; }

    for (const entry of catalog.feeds) {
      if (!entry || typeof entry.feed_url !== "string" ||
          typeof entry.model_feed_url !== "string") continue;
      try {
        const xml = new URL(entry.feed_url);
        const json = new URL(entry.model_feed_url);
        if (xml.origin !== origin || json.origin !== origin ||
            !xml.pathname.endsWith(".xml") || !json.pathname.endsWith(".json") ||
            xml.username || xml.password || json.username || json.password) continue;
        // Key by canonical URL: OPML subscriptions are canonicalized on parse.
        const canon = globalThis.window?.FeedseekReaderCache?.canonicalFeedUrl || (u => u);
        const key = canon(xml.href);
        if (!urls.has(key)) urls.set(key, json.href);
      } catch {
        // Ignore malformed catalog rows. Ordinary XML remains available.
      }
    }
    return urls;
  }

  function parseModelFeed(payload, feed, expectedJsonUrl, maxItems = 10000) {
    const doc = JSON.parse(payload);
    if (!doc || doc.format !== "feedseek-model-feed" || doc.version !== 1 ||
        !Array.isArray(doc.items) || !doc.items.length || doc.items.length > maxItems) {
      throw new Error("unsupported Model Feed");
    }

    function httpUrl(value) {
      if (typeof value !== "string" || !value.trim()) return "";
      try {
        const url = new URL(value);
        return url.protocol === "https:" || url.protocol === "http:" ? url.href : "";
      } catch { return ""; }
    }

    if (httpUrl(doc.source_feed) !== httpUrl(feed.xmlUrl) ||
        httpUrl(doc.feed_url) !== httpUrl(expectedJsonUrl)) {
      throw new Error("Model Feed source mismatch");
    }

    const feedSite = httpUrl(doc.home_page_url) || httpUrl(feed.htmlUrl);
    const feedIcon = httpUrl(feed.icon);
    const items = [];
    for (const raw of doc.items) {
      if (!raw || typeof raw.id !== "string" || !raw.id.trim() ||
          typeof raw.title !== "string" || typeof raw.text !== "string" ||
          !["content", "summary", "title"].includes(raw.text_kind)) {
        throw new Error("invalid Model Feed entry");
      }
      const url = httpUrl(raw.url) || httpUrl(raw.external_url);
      if (!url) continue; // Valid model-only entries can lack an article URL.
      const title = raw.title.trim() || "(untitled)";
      let desc = raw.text_kind === "title" ? "" : raw.text.replace(/\s+/gu, " ").trim();
      // Reader previews do not need the complete article body retained by the JSON.
      desc = desc.slice(0, 2048);
      if (desc.toLowerCase() === title.toLowerCase()) desc = "";
      let ts = 0;
      for (const value of [raw.date_published, raw.date_modified]) {
        if (typeof value !== "string") continue;
        const parsed = Date.parse(value);
        if (Number.isFinite(parsed)) { ts = parsed; break; }
      }
      const author = Array.isArray(raw.authors)
        ? raw.authors.find(name => typeof name === "string" && name.trim()) || ""
        : "";
      const categories = Array.isArray(raw.tags)
        ? raw.tags.filter(tag => typeof tag === "string" && tag.trim())
        : [];
      items.push({
        id: raw.id, source: feed.title, feedUrl: feed.xmlUrl, feedIcon, feedSite,
        title, desc, url, author, categories, ts, img: httpUrl(raw.image),
      });
    }
    if (!items.length) throw new Error("Model Feed has no linked entries");
    return items;
  }

  /** Replace the retired ingress without changing custom proxy prefixes. */
  function migrateProxyPrefix(prefix) {
    const retiredOrigin = `https://${RETIRED_PROXY_HOST}/`;
    if (typeof prefix === "string" && prefix.startsWith(retiredOrigin)) {
      return `https://feeds.bartek.lol/${prefix.slice(retiredOrigin.length)}`;
    }
    return prefix;
  }

  /** Wait for a slot without consuming the request's network timeout. */
  function waitForSlot(ms, signal) {
    return new Promise((resolve, reject) => {
      if (signal?.aborted) {
        reject(signal.reason);
        return;
      }
      const listener = new AbortController();
      const timer = setTimeout(() => {
        listener.abort();
        resolve();
      }, ms);
      signal?.addEventListener("abort", () => {
        clearTimeout(timer);
        listener.abort();
        reject(signal.reason);
      }, { once: true, signal: listener.signal });
    });
  }

  /** Serialize request starts, not response reads. Aborted jobs consume no slot. */
  function createRequestPacer(intervalMs = 500, now = () => Date.now(), wait = waitForSlot) {
    let nextStart = 0;
    let tail = Promise.resolve();
    return signal => {
      const slot = tail.then(async () => {
        signal?.throwIfAborted();
        const delay = nextStart - now();
        if (delay > 0) await wait(delay, signal);
        signal?.throwIfAborted();
        nextStart = now() + intervalMs;
      });
      tail = slot.catch(() => undefined);
      return slot;
    };
  }

  const pace = createRequestPacer();
  const guardedHosts = new Set(["rss.bartek.lol", "feeds.bartek.lol", "feeds.trfny.com"]);

  /** Share the zone budget between catalog, local feeds and proxied feeds. */
  async function waitForFeedRequest(input, signal) {
    const target = new URL(resolveFetchUrl(input), document.baseURI);
    if (guardedHosts.has(target.hostname)) await pace(signal);
  }


  /** Coalesce icon loads; transient failures expire, never persist. */
  function createFaviconResolver(probe, now = Date.now, retryMs = 15000) {
    const cache = new Map();
    return candidates => {
      const key = JSON.stringify(candidates);
      const cached = cache.get(key);
      if (cached && cached.until > now()) return cached.promise;
      const entry = { until: Infinity, promise: null };
      entry.promise = (async () => {
        for (const url of candidates) {
          try {
            if (await probe(url)) return url;
          } catch { /* Try the next candidate. */ }
        }
        return "";
      })().then(url => {
        entry.until = now() + (url ? 86400000 : retryMs);
        // Keep pending requests shared; bound completed entries.
        for (const [oldKey, old] of cache) {
          if (cache.size <= 500) break;
          if (old.until !== Infinity && oldKey !== key) cache.delete(oldKey);
        }
        return url;
      });
      cache.delete(key);
      cache.set(key, entry);
      return entry.promise;
    };
  }

  /** Pace image probes; start timeout after acquiring a slot. */
  async function probeFavicon(url) {
    await waitForFeedRequest(url);
    return new Promise(resolve => {
      const image = new Image();
      let timer = null;
      /** Release probe resources on success, error or timeout. */
      const finish = ok => {
        clearTimeout(timer);
        image.onload = image.onerror = null;
        if (!ok) image.removeAttribute("src");
        resolve(ok);
      };
      timer = setTimeout(() => finish(false), 12000);
      image.onload = () => finish(image.naturalWidth > 1 && image.naturalHeight > 1);
      image.onerror = () => finish(false);
      image.src = url;
    });
  }

  const resolveFavicon = createFaviconResolver(probeFavicon);
  const observedIcons = new Map();
  let iconObserver = null;
  let pruneScheduled = false;

  /** Visible icons share the feed request pacer. Retry one transient failure. */
  function loadFavicon(image, candidates, fallback) {
    image.src = fallback;
    const urls = [...new Set(candidates.filter(url => /^https?:\/\//i.test(url)))];
    if (!urls.length) return;
    /** Resolve once, retry transient misses only while attached. */
    const load = (retry = true) => {
      if (!image.isConnected) return;
      resolveFavicon(urls).then(url => {
        if (!image.isConnected) return;
        if (url) image.src = url;
        else if (retry) setTimeout(() => load(false), 16000);
      });
    };
    if (typeof IntersectionObserver !== "function") {
      Promise.resolve().then(() => load());
      return;
    }
    iconObserver ??= new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        const start = observedIcons.get(entry.target);
        observedIcons.delete(entry.target);
        iconObserver.unobserve(entry.target);
        start?.();
      }
    }, { rootMargin: "200px" });
    observedIcons.set(image, load);
    iconObserver.observe(image);
    // Reader renders synchronously; discard detached targets after the batch.
    if (!pruneScheduled) {
      pruneScheduled = true;
      Promise.resolve().then(() => {
        pruneScheduled = false;
        for (const target of observedIcons.keys()) {
          if (target.isConnected) continue;
          observedIcons.delete(target);
          iconObserver.unobserve(target);
        }
      });
    }
  }

  window.FeedseekReaderUtils = {
    createFaviconResolver,
    loadFavicon,
    createRequestPacer,
    waitForFeedRequest,
    migrateProxyPrefix,
    allSettledLimited,
    modelFeedUrls,
    parseModelFeed,
    faviconCandidates,
    mergeRefreshResults,
    readTextLimited,
  };

  /** Read the effective proxy even when migration could not be persisted. */
  function configuredProxy() {
    try {
      return migrateProxyPrefix(JSON.parse(localStorage.getItem("fs:cfg") || "{}").proxy || "");
    } catch {
      return "";
    }
  }

  /** Apply the same migration before checking the same-origin bypass. */
  function resolveFetchUrl(inputUrl) {
    const migrated = migrateProxyPrefix(inputUrl);
    const proxy = configuredProxy();
    if (proxy && migrated.startsWith(proxy)) {
      try {
        const requestUrl = new URL(migrated, document.baseURI);
        const target = requestUrl.searchParams.get("url");
        if (target) {
          const directUrl = new URL(target, document.baseURI);
          if (directUrl.origin === location.origin) return directUrl.href;
        }
      } catch {
        // Preserve fetch's normal invalid-URL behavior.
      }
    }
    return migrated;
  }

  window.fetch = (input, init) => {
    const inputUrl = typeof input === "string" ? input : input instanceof URL ? input.href : "";
    if (inputUrl) {
      const resolved = resolveFetchUrl(inputUrl);
      if (resolved !== inputUrl) return nativeFetch(resolved, init);
    }
    return nativeFetch(input, init);
  };
})();
