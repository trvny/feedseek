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

  const found = new Map(); // url -> { url, title, format }
  let host = null;
  let button = null;
  let panel = null;
  let status = '';

  // Versions before 1.0 could keep a GitHub token here.
  GM_deleteValue('gh_token');
  GM_deleteValue('repo');

  // ---------- detection ----------

  function add(url, title, format) {
    if (!/^https?:\/\//i.test(url || '')) return;
    const old = found.get(url);
    if (old) {
      if (format) old.format = format;
      return;
    }
    found.set(url, { url, title: (title || document.title || url).trim().slice(0, 120), format: format || '' });
  }

  /** Format named by a MIME type or, failing that, by the URL. */
  function guessFormat(type, url) {
    if (/feed\+json/i.test(type) || /\.json($|\?)/i.test(url)) return 'JSON';
    if (/atom/i.test(type) || /\.atom($|\?)|atom\.xml/i.test(url)) return 'Atom';
    if (/rdf/i.test(type) || /\.rdf($|\?)/i.test(url)) return 'RDF';
    if (/rss/i.test(type) || /\.rss($|\?)|rss/i.test(url)) return 'RSS';
    return '';
  }

  function fromLinkTags(doc, base) {
    doc.querySelectorAll('link[rel~="alternate"][type], link[rel~="feed"]').forEach((link) => {
      const type = (link.getAttribute('type') || '').toLowerCase();
      let url;
      try { url = new URL(link.getAttribute('href') || '', base).href; } catch { return; }
      if (type && !/rss|atom|rdf|feed\+json|json|xml/.test(type)) return;
      // Plain JSON and XML alternates are mostly manifests and sitemaps.
      if (/^(application|text)\/(json|xml)$/.test(type) && !/feed|rss|atom/i.test(url)) return;
      add(url, link.getAttribute('title'), guessFormat(type, url));
    });
  }

  function fromAnchors() {
    document.querySelectorAll('a[href]').forEach((a) => {
      if (!/(\/feed\/?$|\/rss\/?$|\.rss$|\.atom$|\.rdf$|(feed|rss|atom|index)\.xml$|feed\.json$)/i.test(a.href)) return;
      add(a.href, a.textContent, guessFormat('', a.href));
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
    fromLinkTags(document, location.href);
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
    const head = (text || '').slice(0, 4000).trimStart();
    if (head.startsWith('{')) return /"version"\s*:\s*"https?:(\\?\/){2}jsonfeed\.org/.test(head) ? 'JSON' : '';
    const root = head.replace(/<\?[\s\S]*?\?>|<!--[\s\S]*?-->|<!DOCTYPE[^>]*>/gi, '').trimStart();
    if (/^<rss[\s>]/i.test(root)) return 'RSS';
    if (/^<(\w+:)?feed[\s>]/i.test(root)) return 'Atom';
    if (/^<rdf:RDF[\s>]/i.test(root)) return 'RDF';
    return '';
  }

  function feedTitle(text, format) {
    const m = format === 'JSON'
      ? /"title"\s*:\s*"([^"\\]{1,200})"/.exec(text)
      : /<title[^>]*>\s*(?:<!\[CDATA\[)?([^<\]]{1,200})/i.exec(text);
    return m ? m[1].trim() : '';
  }

  async function searchSite() {
    setStatus('searching the site...');
    const home = `${location.origin}/`;
    const homepage = await request(home);
    if (homepage) {
      try {
        fromLinkTags(new DOMParser().parseFromString(homepage.responseText, 'text/html'), homepage.finalUrl || home);
      } catch { /* Trusted Types pages refuse DOMParser; the probes below still run. */ }
    }

    const here = new URL('.', location.href).href;
    const candidates = new Set([...found.keys()]);
    for (const base of [home, here]) {
      for (const path of PROBE_PATHS) candidates.add(new URL(path, base).href);
    }

    const queue = [...candidates];
    const seenFinal = new Set();
    await Promise.all(Array.from({ length: 6 }, async () => {
      for (let url = queue.shift(); url; url = queue.shift()) {
        const response = await request(url);
        const format = response ? sniff(response.responseText) : '';
        if (!format) continue;
        // /feed and /feed/ usually redirect to one address: list it once.
        const final = response.finalUrl || url;
        if (seenFinal.has(final) && !found.has(url)) continue;
        seenFinal.add(final);
        add(url, found.get(url)?.title || feedTitle(response.responseText, format), format);
      }
    }));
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
    node.addEventListener('click', () => onClick(node));
    return node;
  }

  function mount() {
    if (host) return;
    // A shadow root keeps the page's CSS out.
    host = el('div', { all: 'initial', position: 'fixed', zIndex: '2147483647', right: '12px', bottom: '12px' });
    const root = host.attachShadow({ mode: 'open' });
    panel = el('div', {
      display: 'none', width: 'min(360px, calc(100vw - 40px))', maxHeight: '60vh', overflow: 'auto',
      marginBottom: '8px', padding: '10px', borderRadius: '10px', background: '#fff', color: '#111',
      boxShadow: '0 4px 18px rgba(0,0,0,.35)', font: '13px system-ui, sans-serif',
    });
    button = action('', () => {
      panel.style.display = panel.style.display === 'none' ? 'block' : 'none';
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

  function render() {
    if (!found.size && !status && !GM_getValue('always_show', false)) return;
    mount();
    button.textContent = found.size ? `${found.size} feed${found.size > 1 ? 's' : ''}` : 'feed?';
    if (panel.style.display === 'none') return;
    const top = el('div', { display: 'flex', gap: '8px', alignItems: 'center', paddingBottom: '6px' });
    top.append(action('Search this site', searchSite), el('span', { color: '#666' }, status));
    panel.replaceChildren(top, ...[...found.values()].map(row));
  }

  function setStatus(text) {
    status = text;
    render();
  }

  function open() {
    mount();
    panel.style.display = 'block';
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
    found.clear();
    status = '';
    if (host) {
      host.remove();
      host = null;
    }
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
