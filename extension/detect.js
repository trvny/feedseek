// Feed detection, ported from plugins/Feed-Catcher--feedseek.user.js. A classic script:
// content scripts cannot be modules, and the side panel loads the same file.
(() => {
  'use strict';

  const READER = 'https://rss.bartek.lol/reader/';

  // Relative on purpose: each is tried at the site root and next to the current page.
  const PROBE_PATHS = [
    'feed', 'feed/', 'rss', 'rss/', 'atom', 'rss.xml', 'feed.xml', 'atom.xml', 'index.xml',
    'index.rdf', 'feed.json', 'feeds/posts/default', '?feed=rss2', 'blog/feed', 'blog/rss.xml',
  ];

  // Exact types only: "json+oembed", "activity+json" and the like are not feeds.
  const FEED_TYPES = {
    'application/rss+xml': 'RSS',
    'application/atom+xml': 'Atom',
    'application/rdf+xml': 'RDF',
    'application/feed+json': 'JSON',
  };
  // Also used for manifests and sitemaps, so the URL has to look like a feed.
  const GENERIC_TYPES = ['application/json', 'application/xml', 'text/xml'];

  const isWeb = (url) => /^https?:\/\//i.test(url || '');

  const GITHUB_SECTIONS = ('about advisories apps codespaces collections dashboard discussions explore features '
    + 'issues login marketplace new notifications organizations orgs pricing pulls search settings sponsors topics '
    + 'trending users watching').split(' ');

  const PRIVATE_HOST = new RegExp([
    '^localhost$', '\\.(localhost|local|internal|lan|home\\.arpa)$',
    '^(0|10|127)\\.', '^192\\.168\\.', '^172\\.(1[6-9]|2\\d|3[01])\\.', '^169\\.254\\.',
    '^\\[(::1?\\]|::ffff:|f[cd]|fe80:)',
    '^[^.\\[]+$', // single-label intranet names
  ].join('|'), 'i');

  /** Web addresses only; a local one just while the user is on that same host. */
  function mayProbe(url, pageHost) {
    if (!isWeb(url)) return false;
    let host;
    try { host = new URL(url).hostname; } catch { return false; }
    return host === pageHost || !PRIVATE_HOST.test(host.replace(/\.$/, ''));
  }

  /** Guess from the address alone. */
  function formatFromUrl(url) {
    if (/\.json($|\?)/i.test(url)) return 'JSON';
    if (/\.atom($|\?)|atom\.xml/i.test(url)) return 'Atom';
    if (/\.rdf($|\?)/i.test(url)) return 'RDF';
    if (/\.rss($|\?)|rss/i.test(url)) return 'RSS';
    return '';
  }

  /** Feed <link> tags of a document as [url, title, format]; honours <base href>. */
  function declaredFeeds(doc, pageUrl) {
    let base = pageUrl;
    try { base = new URL(doc.querySelector('base[href]')?.getAttribute('href') || '', pageUrl).href; } catch { /* keep */ }
    const out = [];
    for (const link of doc.querySelectorAll('link[rel~="alternate"][type], link[rel~="feed"]')) {
      const type = (link.getAttribute('type') || '').split(';')[0].trim().toLowerCase();
      const target = link.getAttribute('href');
      // An empty href would resolve to the page itself.
      if (!target) continue;
      let url;
      try { url = new URL(target, base).href; } catch { continue; }
      if (type && !FEED_TYPES[type] && !(GENERIC_TYPES.includes(type) && /feed|rss|atom/i.test(url))) continue;
      // A plain-JSON alternate is a JSON Feed even without ".json" in its URL.
      const format = FEED_TYPES[type] || (type === 'application/json' ? 'JSON' : formatFromUrl(url));
      out.push([url, link.getAttribute('title'), format]);
    }
    return out;
  }

  /** Sites that hide a feed they are known to have, as [url, title, format]. */
  function hostFeeds(doc, page) {
    const { hostname, pathname, href, origin } = page;
    const out = [];
    const add = (...feed) => out.push(feed);

    if (/(^|\.)youtube\.com$/.test(hostname)) {
      const m = doc.documentElement.innerHTML.match(/"(?:channelId|externalId)":"(UC[\w-]{20,})"/);
      const channel = m ? m[1] : (pathname.match(/\/channel\/(UC[\w-]{20,})/) || [])[1];
      if (channel) add(`https://www.youtube.com/feeds/videos.xml?channel_id=${channel}`, `YouTube: ${doc.title}`, 'Atom');
      const list = (href.match(/[?&]list=([\w-]+)/) || [])[1];
      if (list) add(`https://www.youtube.com/feeds/videos.xml?playlist_id=${list}`, `YouTube playlist ${list}`, 'Atom');
    }

    if (/(^|\.)reddit\.com$/.test(hostname)) {
      const sub = (pathname.match(/^\/r\/(\w+)/) || [])[1];
      if (sub) add(`https://www.reddit.com/r/${sub}/.rss`, `r/${sub}`, 'Atom');
      const user = (pathname.match(/^\/(?:user|u)\/([\w-]+)/) || [])[1];
      if (user) add(`https://www.reddit.com/user/${user}/.rss`, `u/${user}`, 'Atom');
    }

    if (hostname === 'github.com') {
      const [owner, repo] = pathname.split('/').filter(Boolean);
      // GitHub's own sections look like an owner but have no feeds.
      const section = GITHUB_SECTIONS.includes(owner);
      if (repo && !section) {
        add(`https://github.com/${owner}/${repo}/releases.atom`, `${owner}/${repo} releases`, 'Atom');
        add(`https://github.com/${owner}/${repo}/commits.atom`, `${owner}/${repo} commits`, 'Atom');
      } else if (owner && !section) {
        add(`https://github.com/${owner}.atom`, `${owner} activity`, 'Atom');
      }
    }

    if (/(^|\.)substack\.com$/.test(hostname)) add(`${origin}/feed`, doc.title, 'RSS');
    if (/(^|\.)medium\.com$/.test(hostname)) {
      const user = (pathname.match(/^\/(@[\w.-]+)/) || [])[1];
      add(user ? `https://medium.com/feed/${user}` : `${origin}/feed`, doc.title, 'RSS');
    }
    if (/(^|\.)tumblr\.com$/.test(hostname)) add(`${origin}/rss`, doc.title, 'RSS');
    return out;
  }

  /**
   * Adds to a Map of url -> { url, title, format, guess }. `guess` marks a URL that only looks
   * like a feed; a site search drops it unless it turns out to be one.
   */
  function addFeed(found, [url, title, format], fallbackTitle, guess = false) {
    if (!isWeb(url)) return;
    const old = found.get(url);
    if (old) {
      // A guess from the address never overrides a format the page or a search stated.
      if (format && (!guess || !old.format)) old.format = format;
      if (!guess) old.guess = false;
      return;
    }
    const name = (title || fallbackTitle || url).trim().slice(0, 120);
    found.set(url, { url, title: name, format: format || '', guess });
  }

  /** Everything the page itself shows, as a list. */
  function pageFeeds(doc, page) {
    const found = new Map();
    for (const feed of declaredFeeds(doc, page.href)) addFeed(found, feed, doc.title);
    for (const feed of hostFeeds(doc, page)) addFeed(found, feed, doc.title);
    for (const a of doc.querySelectorAll('a[href]')) {
      const href = String(a.href);
      // The query is not part of the file name: feed.xml?hl=pl is still feed.xml.
      const path = href.split(/[?#]/)[0];
      if (!/(\/feed\/?$|\/rss\/?$|\.rss$|\.atom$|\.rdf$|(feed|rss|atom|index)\.xml$|feed\.json$)/i.test(path)) continue;
      addFeed(found, [href, a.textContent, formatFromUrl(path)], doc.title, true);
    }
    return [...found.values()];
  }

  /** What a fetched document really is; '' for anything that is not a feed. */
  function sniff(text) {
    let rest = (text || '').slice(0, 20000).trimStart();
    if (rest.startsWith('{')) return /"version"\s*:\s*"https?:(\\?\/){2}jsonfeed\.org/.test(rest) ? 'JSON' : '';
    // Step over the XML declaration, comments and doctype to reach the root element.
    for (;;) {
      const end = rest.startsWith('<?') ? '?>' : rest.startsWith('<!--') ? '-->' : rest.startsWith('<!') ? '>' : '';
      if (!end) break;
      const at = rest.indexOf(end);
      if (at === -1) return '';
      rest = rest.slice(at + end.length).trimStart();
    }
    if (/^<rss[\s>]/i.test(rest)) return 'RSS';
    if (/^<(\w+:)?feed[\s>]/i.test(rest)) return 'Atom';
    if (/^<rdf:RDF[\s>]/i.test(rest)) return 'RDF';
    return '';
  }

  function feedTitle(text, format) {
    if (format === 'JSON') {
      // The root title, not the first "title" in the file (that can be an item's).
      try { return String(JSON.parse(text).title || '').trim(); } catch { return ''; }
    }
    const m = /<title[^>]*>\s*(?:<!\[CDATA\[)?([^<\]]{1,200})/i.exec(text);
    return m ? m[1].trim() : '';
  }

  /** The Reader only fills its form from this link; nothing is stored until Add is pressed. */
  const readerLink = (feed) => `${READER}#${new URLSearchParams({ add: feed.url, title: feed.title })}`;

  globalThis.FeedCatcher = {
    READER, PROBE_PATHS, isWeb, mayProbe, declaredFeeds, addFeed, pageFeeds, sniff, feedTitle, readerLink,
  };
})();
