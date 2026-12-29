// ==UserScript==
// @name         Feed-Catcher->feedseek
// @namespace    trvny
// @version      1.0.0
// @description  Find RSS, Atom, RDF and JSON feeds of a page or site; open, copy or add them to the Feedseek Reader
// @match        *://*/*
// @grant        GM_getValue
// @grant        GM_setValue
// @grant        GM_deleteValue
// @grant        GM_setClipboard
// @grant        GM_registerMenuCommand
// @grant        GM_xmlhttpRequest
// @connect      *
// @run-at       document-idle
// @homepageURL  https://rss.bartek.lol/reader/
// @downloadURL  https://raw.githubusercontent.com/trvny/feedseek/main/plugins/Feed-Catcher--feedseek.user.js
// @updateURL    https://raw.githubusercontent.com/trvny/feedseek/main/plugins/Feed-Catcher--feedseek.user.js
// @icon         https://www.mozilla.org/media/img/trademarks/feed-icon-28x28.e077f1f611f0.png
// @noframes
// ==/UserScript==

(function () {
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

  const found = new Map(); // url -> { url, title, format, guess }
  const rejected = new Set(); // guesses a search proved wrong; a rescan must not bring them back
  let visit = 0; // bumped on SPA navigation, so an older search cannot write into the new page
  let opened = false;
  let host = null;
  let button = null;
  let panel = null;
  let status = '';

  // Versions before 1.0 could keep a GitHub token here.
  GM_deleteValue('gh_token');
  GM_deleteValue('repo');

  // ---------- detection ----------

  /** `guess` marks a URL that only looks like a feed; a site search drops it unless it is one. */
  function add(url, title, format, guess = false) {
    if (!/^https?:\/\//i.test(url || '') || (guess && rejected.has(url))) return;
    const old = found.get(url);
    if (old) {
      if (format) old.format = format;
      if (!guess) old.guess = false;
      return;
    }
    const name = (title || document.title || url).trim().slice(0, 120);
    found.set(url, { url, title: name, format: format || '', guess });
  }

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
    doc.querySelectorAll('link[rel~="alternate"][type], link[rel~="feed"]').forEach((link) => {
      const type = (link.getAttribute('type') || '').split(';')[0].trim().toLowerCase();
      let url;
      try { url = new URL(link.getAttribute('href') || '', base).href; } catch { return; }
      if (type && !FEED_TYPES[type] && !(GENERIC_TYPES.includes(type) && /feed|rss|atom/i.test(url))) return;
      // A plain-JSON alternate is a JSON Feed even without ".json" in its URL.
      const format = FEED_TYPES[type] || (type === 'application/json' ? 'JSON' : formatFromUrl(url));
      out.push([url, link.getAttribute('title'), format]);
    });
    return out;
  }

  function fromAnchors() {
    document.querySelectorAll('a[href]').forEach((a) => {
      if (!/(\/feed\/?$|\/rss\/?$|\.rss$|\.atom$|\.rdf$|(feed|rss|atom|index)\.xml$|feed\.json$)/i.test(a.href)) return;
      add(a.href, a.textContent, formatFromUrl(a.href), true);
    });
  }

  // Sites that hide a feed they are known to have.
  function fromHostRules() {
    const { hostname, pathname, href, origin } = location;

    if (/(^|\.)youtube\.com$/.test(hostname)) {
      const m = document.documentElement.innerHTML.match(/"(?:channelId|externalId)":"(UC[\w-]{20,})"/);
      const channel = m ? m[1] : (pathname.match(/\/channel\/(UC[\w-]{20,})/) || [])[1];
      if (channel) add(`https://www.youtube.com/feeds/videos.xml?channel_id=${channel}`, `YouTube: ${document.title}`, 'Atom');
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
      if (repo) {
        add(`https://github.com/${owner}/${repo}/releases.atom`, `${owner}/${repo} releases`, 'Atom');
        add(`https://github.com/${owner}/${repo}/commits.atom`, `${owner}/${repo} commits`, 'Atom');
      } else if (owner) {
        add(`https://github.com/${owner}.atom`, `${owner} activity`, 'Atom');
      }
    }

    if (/(^|\.)substack\.com$/.test(hostname)) add(`${origin}/feed`, document.title, 'RSS');
    if (/(^|\.)medium\.com$/.test(hostname)) {
      const user = (pathname.match(/^\/(@[\w.-]+)/) || [])[1];
      add(user ? `https://medium.com/feed/${user}` : `${origin}/feed`, document.title, 'RSS');
    }
    if (/(^|\.)tumblr\.com$/.test(hostname)) add(`${origin}/rss`, document.title, 'RSS');
  }

  function scan() {
    for (const feed of declaredFeeds(document, location.href)) add(...feed);
    fromHostRules();
    fromAnchors();
    render();
  }

  // ---------- site search: fetch and look inside ----------

  function request(url) {
    return new Promise((resolve) => {
      GM_xmlhttpRequest({
        method: 'GET',
        url,
        timeout: 8000,
        headers: { Accept: 'application/rss+xml, application/atom+xml, application/feed+json, application/xml;q=0.9, */*;q=0.5' },
        onload: (r) => resolve(r.status >= 200 && r.status < 300 ? r : null),
        onerror: () => resolve(null),
        ontimeout: () => resolve(null),
      });
    });
  }

  /** What the document really is; '' for anything that is not a feed. */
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

  async function searchSite() {
    const started = visit;
    setStatus('searching the site...');
    const home = `${location.origin}/`;
    // url -> title; homepage links are listed only once they prove to be feeds.
    const candidates = new Map([...found.values()].map((feed) => [feed.url, feed.title]));
    const homepage = await request(home);
    if (homepage) {
      try {
        const doc = new DOMParser().parseFromString(homepage.responseText, 'text/html');
        for (const [url, title] of declaredFeeds(doc, homepage.finalUrl || home)) {
          if (!candidates.has(url)) candidates.set(url, title || '');
        }
      } catch { /* Trusted Types pages refuse DOMParser; the probes below still run. */ }
    }

    const here = new URL('.', location.href).href;
    for (const base of [home, here]) {
      for (const path of PROBE_PATHS) {
        const url = new URL(path, base).href;
        if (!candidates.has(url)) candidates.set(url, '');
      }
    }

    const queue = [...candidates.keys()];
    await Promise.all(Array.from({ length: 6 }, async () => {
      for (let url = queue.shift(); url; url = queue.shift()) {
        const response = await request(url);
        if (started !== visit) return;
        const format = response ? sniff(response.responseText) : '';
        if (!format) {
          if (found.get(url)?.guess) {
            found.delete(url);
            rejected.add(url);
          }
          continue;
        }
        // The reader needs the address after redirects (http -> https, /feed -> /feed/).
        const final = response.finalUrl || url;
        const title = candidates.get(url) || feedTitle(response.responseText, format);
        if (final !== url) found.delete(url);
        add(final, title, format);
      }
    }));
    if (started !== visit) return;
    setStatus(found.size ? `${found.size} found` : 'nothing found');
  }

  // ---------- UI ----------

  function el(tag, style, text) {
    const node = document.createElement(tag);
    Object.assign(node.style, style);
    if (text !== undefined) node.textContent = text;
    return node;
  }

  const BUTTON = {
    font: '600 13px system-ui, sans-serif', border: '0', borderRadius: '6px', padding: '6px 10px',
    cursor: 'pointer', background: '#e8e8e8', color: '#111',
  };

  function action(text, onClick, primary) {
    const node = el('button', primary ? { ...BUTTON, background: '#d6541a', color: '#fff' } : BUTTON, text);
    node.type = 'button';
    // isTrusted: a page script must not be able to press Copy or Add for the user.
    node.addEventListener('click', (event) => {
      if (event.isTrusted) onClick(node);
    });
    return node;
  }

  function mount() {
    if (host) return;
    // A shadow root keeps the page's CSS out.
    host = el('div', { all: 'initial', position: 'fixed', zIndex: '2147483647', right: '12px', bottom: '12px' });
    const root = host.attachShadow({ mode: 'closed' });
    panel = el('div', {
      display: 'none', width: 'min(360px, calc(100vw - 40px))', maxHeight: '60vh', overflow: 'auto',
      marginBottom: '8px', padding: '10px', borderRadius: '10px', background: '#fff', color: '#111',
      boxShadow: '0 4px 18px rgba(0,0,0,.35)', font: '13px system-ui, sans-serif',
    });
    button = action('', () => {
      opened = !opened;
      render();
    }, true);
    Object.assign(button.style, { display: 'block', marginLeft: 'auto', borderRadius: '999px', padding: '10px 14px' });
    root.append(panel, button);
    (document.body || document.documentElement).appendChild(host);
  }

  function row(feed) {
    const box = el('div', { padding: '8px 0', borderTop: '1px solid #ddd' });
    box.append(el('div', { fontWeight: '600' }, `${feed.format ? `[${feed.format}] ` : ''}${feed.title}`));
    const link = el('a', { display: 'block', color: '#06c', wordBreak: 'break-all', margin: '2px 0 6px' }, feed.url);
    link.href = feed.url;
    link.target = '_blank';
    link.rel = 'noopener';
    const actions = el('div', { display: 'flex', gap: '6px' });
    actions.append(action('Copy', (node) => {
      GM_setClipboard(feed.url);
      node.textContent = 'Copied';
    }));
    // The reader parses XML feeds only.
    if (feed.format !== 'JSON') {
      actions.append(action('Add to reader', () => {
        const params = new URLSearchParams({ add: feed.url, title: feed.title });
        window.open(`${READER}#${params}`, '_blank', 'noopener');
      }, true));
    }
    box.append(link, actions);
    return box;
  }

  function unmount() {
    host?.remove();
    host = null;
  }

  function render() {
    if (!found.size && !opened && !GM_getValue('always_show', false)) return unmount();
    mount();
    button.textContent = found.size ? `${found.size} feed${found.size > 1 ? 's' : ''}` : 'feed?';
    panel.style.display = opened ? 'block' : 'none';
    if (!opened) return;
    const top = el('div', { display: 'flex', gap: '8px', alignItems: 'center', paddingBottom: '6px' });
    top.append(action('Search this site', searchSite), el('span', { color: '#666' }, status));
    panel.replaceChildren(top, ...[...found.values()].map(row));
  }

  function setStatus(text) {
    status = text;
    render();
  }

  function open() {
    opened = true;
    render();
  }

  // ---------- menu, boot, SPA navigation ----------

  GM_registerMenuCommand('Search this site for feeds', () => {
    open();
    searchSite();
  });
  GM_registerMenuCommand('Show feeds of this page', () => {
    scan();
    open();
  });
  GM_registerMenuCommand(`Always show button: ${GM_getValue('always_show', false) ? 'ON' : 'OFF'}`, () => {
    GM_setValue('always_show', !GM_getValue('always_show', false));
    render();
  });

  scan();

  let last = location.href;
  setInterval(() => {
    if (location.href === last) return;
    last = location.href;
    visit += 1;
    found.clear();
    rejected.clear();
    status = '';
    opened = false;
    unmount();
    scan();
  }, 1500);

  let queued = false;
  new MutationObserver(() => {
    if (queued || found.size) return;
    queued = true;
    setTimeout(() => {
      queued = false;
      scan();
    }, 1200);
  }).observe(document.documentElement, { childList: true, subtree: true });
})();
