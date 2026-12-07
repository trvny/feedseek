(() => {
  const DB_NAME = "feedseek-reader";
  const STORE = "entries";
  const DB_VERSION = 1;
  const SNAPSHOT_VERSION = 1;
  const MAX_STORED = 20000;
  const LEGACY_LIMIT = 5000;
  const LEGACY_KEY = "fs:snap";
  let dbPromise;
  let writeTail = Promise.resolve();

  function entryKey(item) {
    return JSON.stringify([
      item.feedUrl || item.source, item.source,
      item.id ? "id" : "url", item.id || item.url,
    ]);
  }

  // Canonicalize old Pages subscriptions and feed_* aliases; never rewrite third-party URLs.
  function canonicalFeedUrl(url) {
    if (typeof url !== "string") return url;
    try {
      const pageRoot = new URL("../", globalThis.location?.href);
      const publicRoot = new URL("https://rss.bartek.lol/");
      const legacyRoot = new URL("https://trvny.github.io/feedseek/");
      const parsed = new URL(url);
      const isOfficialReader = [publicRoot.href, legacyRoot.href].includes(pageRoot.href);
      const validRoot = isOfficialReader
        ? [publicRoot, legacyRoot].find(root => parsed.origin === root.origin && parsed.pathname.startsWith(root.pathname))
        : (parsed.origin === pageRoot.origin && parsed.pathname.startsWith(pageRoot.pathname) ? pageRoot : null);
      if (!validRoot) return url;
      const path = parsed.pathname.slice(validRoot.pathname.length);
      const match = path.match(/^(?:feed_)?([A-Za-z0-9_-]+)\.(xml|json)$/);
      if (!match) return url;
      const aliases = globalThis.FeedseekPublicNames || {};
      const name = Object.prototype.hasOwnProperty.call(aliases, match[1])
        ? aliases[match[1]] : match[1];
      const targetRoot = isOfficialReader ? publicRoot : pageRoot;
      return new URL(name + "." + match[2] + parsed.search + parsed.hash, targetRoot).href;
    } catch { return url; }
  }

  function migrateItems(items) {
    return items.map(item => {
      const feedUrl = canonicalFeedUrl(item.feedUrl);
      return feedUrl === item.feedUrl ? item : { ...item, feedUrl };
    });
  }

  /** Legacy weather used target dates instead of publication clocks. */
  function legacyWeatherProvider(feedUrl) {
    try {
      const url = new URL(canonicalFeedUrl(feedUrl));
      const roots = [
        new URL("../", globalThis.location.href),
        new URL("https://rss.bartek.lol/"),
        new URL("https://trvny.github.io/feedseek/"),
      ];
      const root = roots.find(candidate =>
        url.origin === candidate.origin && url.pathname.startsWith(candidate.pathname));
      if (!root) return null;
      const match = url.pathname.slice(root.pathname.length).match(
        /^(?:feed_)?(open_meteo|openweather|visualcrossing)\.(?:xml|json)$/
      );
      return match?.[1] ?? null;
    } catch { return null; }
  }

  /** Permit only known target-date entry types, including advance alerts. */
  function isLegacyForecast(item) {
    const provider = legacyWeatherProvider(item.feedUrl);
    const id = item.id;
    if (typeof id !== "string") return false;
    if (provider === "open_meteo") return /^urn:open-meteo:[^:]+:day:\d{4}-\d{2}-\d{2}$/.test(id);
    if (provider === "openweather") return /^urn:openweather:[^:]+:\d{4}-\d{2}-\d{2}$/.test(id);
    if (provider === "visualcrossing") return /^urn:visualcrossing:[^:]+:(?:\d{4}-\d{2}-\d{2}|alert:[a-f0-9]+)$/.test(id);
    return false;
  }

  /** Match the index's 24-hour publication window, except legacy weather target dates. */
  function omitFutureEntries(items) {
    const cutoff = Date.now() + 86400000;
    return items.filter(item => !(Number(item.ts) > cutoff) || isLegacyForecast(item));
  }

  /** Newest first; undated last. */
  function byDate(a, b) {
    return (Number(b.ts) || 0) - (Number(a.ts) || 0);
  }

  function readLegacy() {
    try {
      const snap = JSON.parse(localStorage.getItem(LEGACY_KEY) || "null");
      return snap?._v === SNAPSHOT_VERSION && Array.isArray(snap.items) ? snap.items : [];
    } catch { return []; }
  }

  function writeLegacy(items) {
    if (!items.length) {
      try { localStorage.removeItem(LEGACY_KEY); } catch {}
      return;
    }
    const limit = Math.min(items.length, LEGACY_LIMIT);
    const write = count => {
      try {
        localStorage.setItem(LEGACY_KEY, JSON.stringify({
          _v: SNAPSHOT_VERSION, t: Date.now(), items: items.slice(0, count),
        }));
        return true;
      } catch { return false; }
    };
    if (write(limit)) return;
    let low = 1, high = limit - 1;
    while (low <= high) {
      const count = Math.floor((low + high) / 2);
      if (write(count)) low = count + 1;
      else high = count - 1;
    }
  }

  function clearLegacy() {
    try { localStorage.removeItem(LEGACY_KEY); } catch {}
  }

  function database() {
    if (!window.indexedDB) return Promise.resolve(null);
    if (!dbPromise) {
      dbPromise = new Promise(resolve => {
        let request;
        try { request = window.indexedDB.open(DB_NAME, DB_VERSION); }
        catch { resolve(null); return; }
        request.onupgradeneeded = () => {
          const db = request.result;
          if (!db.objectStoreNames.contains(STORE)) {
            const store = db.createObjectStore(STORE, { keyPath: "key" });
            store.createIndex("by_date", "ts");
          }
        };
        request.onsuccess = () => {
          const db = request.result;
          db.onversionchange = () => db.close();
          resolve(db);
        };
        request.onerror = () => resolve(null);
        request.onblocked = () => resolve(null);
      });
    }
    return dbPromise;
  }

  function readAll(db) {
    return new Promise((resolve, reject) => {
      const request = db.transaction(STORE, "readonly").objectStore(STORE).getAll();
      request.onsuccess = () => resolve(request.result.map(row => row.item).sort(byDate));
      request.onerror = () => reject(request.error);
    });
  }

  function replaceEntries(db, items) {
    const snapshot = [...items].sort(byDate).slice(0, MAX_STORED);
    return new Promise((resolve, reject) => {
      const tx = db.transaction(STORE, "readwrite");
      tx.oncomplete = () => resolve();
      tx.onabort = () => reject(tx.error || new Error("IndexedDB transaction aborted"));
      tx.onerror = () => reject(tx.error || new Error("IndexedDB transaction failed"));
      const store = tx.objectStore(STORE);
      try {
        store.clear();
        for (const item of snapshot) {
          store.put({ key: entryKey(item), ts: Number(item.ts) || 0, item });
        }
      } catch (error) {
        tx.abort();
        reject(error);
      }
    });
  }

  async function loadRaw() {
    const legacy = readLegacy();
    const db = await database();
    if (!db) return legacy;
    try {
      const stored = await readAll(db);
      if (stored.length) {
        clearLegacy();
        return stored;
      }
      if (legacy.length) {
        await replaceEntries(db, legacy);
        clearLegacy();
      }
      return legacy;
    } catch (error) {
      console.warn("Reader cache load failed; using local snapshot", error);
      return legacy;
    }
  }

  /** Filter on restore; never replace storage from a stale read. */
  async function load() {
    return omitFutureEntries(migrateItems(await loadRaw()));
  }

  async function persist(items) {
    const db = await database();
    if (db) {
      try {
        await replaceEntries(db, items);
        clearLegacy();
        return true;
      } catch (error) {
        console.warn("Reader IndexedDB write failed; using local snapshot", error);
      }
    }
    writeLegacy(items);
    return false;
  }

  /** Serialize writes without poisoning the queue on failure. */
  function save(items) {
    const snapshot = omitFutureEntries([...items]);
    const next = writeTail.then(() => persist(snapshot), () => persist(snapshot));
    writeTail = next.then(() => undefined, () => undefined);
    return next;
  }

  /** Keep eligible subscribed history; fresh identity wins. */
  function mergeHistory(feeds, fresh, previous) {
    fresh = omitFutureEntries(fresh);
    previous = omitFutureEntries(previous);
    const active = new Set(feeds.map(feed => JSON.stringify([feed.xmlUrl, feed.title])));
    const seen = new Set(fresh.map(entryKey));
    const history = [];
    for (const item of previous) {
      if (!active.has(JSON.stringify([item.feedUrl, item.source]))) continue;
      const key = entryKey(item);
      if (seen.has(key)) continue;
      seen.add(key);
      history.push(item);
    }
    history.sort(byDate);
    const slots = Math.max(0, MAX_STORED - fresh.length);
    return [...fresh, ...history.slice(0, slots)].sort(byDate);
  }

  window.FeedseekReaderCache = { load, save, mergeHistory, canonicalFeedUrl, omitFutureEntries };
})();
