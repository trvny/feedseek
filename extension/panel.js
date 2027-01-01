// Side panel: feeds of the active tab, a site search, and the web Reader in a frame.
// With host access to rss.bartek.lol the framed Reader sees the same storage as its own tab.
/* global chrome */
(() => {
  'use strict';
  const {
    READER, PROBE_PATHS, isWeb, mayProbe, declaredFeeds, addFeed, sniff, feedTitle, readerLink,
  } = globalThis.FeedCatcher;
  const $ = (id) => document.getElementById(id);
  const views = { page: $('page'), reader: $('reader') };
  const MAX_BODY = 2 * 1024 * 1024;

  let windowId = null;
  let tab = null;
  let fromPage = []; // what the content script reports now: { url, title, format, guess }
  let searched = new Map(); // url -> feed the site search proved, for this page
  const rejected = new Set(); // guesses a search proved wrong; a rescan must not bring them back
  const moved = new Map(); // address -> the feed it redirects to
  let visit = 0; // bumped on every refresh, so an older answer cannot overwrite a newer one
  let search = null; // AbortController of the running site search

  /** Switches between the two views. */
  function show(name) {
    for (const [key, section] of Object.entries(views)) {
      section.hidden = key !== name;
      $(`tab-${key}`).setAttribute('aria-pressed', String(key === name));
    }
    if (name === 'reader') frame();
  }

  /** The Reader is loaded on first use and then kept. */
  function frame(url = READER) {
    let node = views.reader.querySelector('iframe');
    if (!node) {
      node = document.createElement('iframe');
      node.title = 'Feedseek Reader';
      node.src = url;
      views.reader.append(node);
    } else if (url !== READER) {
      node.src = url;
    }
  }

  /** A button; `primary` paints it in the accent colour. */
  function button(text, onClick, primary) {
    const node = document.createElement('button');
    node.type = 'button';
    node.textContent = text;
    if (primary) node.className = 'primary';
    node.addEventListener('click', () => onClick(node));
    return node;
  }

  /** One feed in the list. Titles and addresses come from pages: text only. */
  function row(feed) {
    const item = document.createElement('li');
    const title = document.createElement('strong');
    title.textContent = `${feed.format ? `[${feed.format}] ` : ''}${feed.title}`;
    const link = document.createElement('a');
    link.href = feed.url;
    link.textContent = feed.url;
    link.target = '_blank';
    link.rel = 'noopener';
    const actions = document.createElement('div');
    actions.className = 'actions';
    actions.append(button('Copy', async (node) => {
      await navigator.clipboard.writeText(feed.url);
      node.textContent = 'Copied';
    }));
    // The Reader parses XML feeds only.
    if (feed.format !== 'JSON') {
      actions.append(button('Add to reader', () => {
        frame(readerLink(feed));
        show('reader');
      }, true));
    }
    item.append(title, link, actions);
    return item;
  }

  /** The page's feeds and the search's, without proven misses and with redirects resolved. */
  function listed() {
    const known = new Map();
    for (const feed of fromPage) {
      if (!rejected.has(feed.url)) known.set(feed.url, feed);
    }
    // What a search has read beats what the page only hints at.
    for (const feed of searched.values()) known.set(feed.url, feed);
    const feeds = new Map();
    for (const feed of known.values()) {
      const shown = moved.get(feed.url) || feed;
      if (isWeb(shown.url) && !feeds.has(shown.url)) feeds.set(shown.url, shown);
    }
    return [...feeds.values()];
  }

  /** Redraws the list; without a status of its own the line counts the feeds. */
  function render(status = '') {
    const feeds = listed();
    const summary = feeds.length ? `${feeds.length} found` : 'Nothing declared here. Try the site search.';
    $('status').textContent = status || summary;
    $('feeds').replaceChildren(...feeds.map(row));
  }

  /** The page's own feeds, injecting the content script where it is missing. */
  async function askPage(id) {
    try {
      return await chrome.tabs.sendMessage(id, { type: 'list' });
    } catch {
      await chrome.scripting.executeScript({ target: { tabId: id }, files: ['detect.js', 'content.js'] });
      return chrome.tabs.sendMessage(id, { type: 'list' });
    }
  }

  /** Starts over for the active tab. */
  async function refresh() {
    visit += 1;
    const started = visit;
    search?.abort();
    search = null;
    // Before the first await: neither a search nor a late report may act on the previous tab.
    $('search').disabled = true;
    tab = null;
    fromPage = [];
    searched = new Map();
    rejected.clear();
    moved.clear();
    const [active] = await chrome.tabs.query({ active: true, windowId });
    if (started !== visit) return;
    tab = active || null;
    if (!isWeb(tab?.url)) {
      render('This page cannot be read.');
      return;
    }
    render('Looking...');
    let answer;
    try {
      answer = await askPage(tab.id);
    } catch {
      // Store pages and error pages refuse scripts.
      if (started === visit) render('This page cannot be read.');
      return;
    }
    if (started !== visit) return;
    fromPage = answer?.feeds || [];
    $('search').disabled = false;
    render();
  }

  /** The page's feeds changed while it was open. */
  async function merge() {
    const started = visit;
    const answer = await chrome.tabs.sendMessage(tab.id, { type: 'list' }).catch(() => null);
    if (!answer || started !== visit) return;
    fromPage = answer.feeds || [];
    render(search ? 'Searching the site...' : '');
  }

  /** At most MAX_BODY of a response: a feed's root and title are at the top. */
  async function readCapped(response) {
    const reader = response.body?.getReader();
    if (!reader) return '';
    const decoder = new TextDecoder();
    let text = '';
    let size = 0;
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      text += decoder.decode(value, { stream: true });
      if (size >= MAX_BODY) {
        await reader.cancel();
        break;
      }
    }
    return text;
  }

  /** null when nothing answered; `text` is empty for an error status. */
  async function request(url, signal) {
    try {
      const response = await fetch(url, {
        credentials: 'omit',
        signal: AbortSignal.any([signal, AbortSignal.timeout(8000)]),
        headers: { Accept: 'application/rss+xml, application/atom+xml, application/feed+json, application/xml;q=0.9, */*;q=0.5' },
      });
      return { text: response.ok ? await readCapped(response) : '', url: response.url };
    } catch {
      return null;
    }
  }

  /** Fetches the site's homepage and the usual feed addresses and lists what really is a feed. */
  async function searchSite() {
    if (!isWeb(tab?.url)) return;
    search?.abort();
    const controller = new AbortController();
    search = controller;
    const { signal } = controller;
    const page = new URL(tab.url);
    const results = searched;
    const guesses = new Set(fromPage.filter((feed) => feed.guess).map((feed) => feed.url));
    const home = `${page.origin}/`;
    render('Searching the site...');

    // url -> title; homepage links are listed only once they prove to be feeds.
    const candidates = new Map(listed().map((feed) => [feed.url, feed.title]));
    const homepage = await request(home, signal);
    let reached = Boolean(homepage);
    if (homepage?.text && mayProbe(homepage.url, page.hostname)) {
      const doc = new DOMParser().parseFromString(homepage.text, 'text/html');
      for (const [url, title] of declaredFeeds(doc, homepage.url || home)) {
        if (!candidates.has(url)) candidates.set(url, title || '');
      }
    }
    const here = new URL('.', page).href;
    for (const base of [home, here]) {
      for (const path of PROBE_PATHS) {
        const url = new URL(path, base).href;
        if (!candidates.has(url)) candidates.set(url, '');
      }
    }

    // A public page must not make the extension call addresses on the local network.
    const queue = [...candidates.keys()].filter((url) => mayProbe(url, page.hostname));
    await Promise.all(Array.from({ length: 6 }, async () => {
      for (let url = queue.shift(); url && !signal.aborted; url = queue.shift()) {
        const response = await request(url, signal);
        if (signal.aborted) return;
        if (!response) continue;
        reached = true;
        // The Reader needs the address after redirects (http -> https, /feed -> /feed/).
        const final = response.url || url;
        // fetch follows redirects unseen, so what one brought from the local network is dropped.
        const format = mayProbe(final, page.hostname) ? sniff(response.text) : '';
        if (!format) {
          if (guesses.has(url)) rejected.add(url);
          continue;
        }
        const title = candidates.get(url) || feedTitle(response.text, format);
        addFeed(results, [final, title, format], page.hostname);
        if (final !== url && results.has(final)) moved.set(url, results.get(final));
        render('Searching the site...');
      }
    }));
    if (signal.aborted) return;
    search = null;
    let status = '';
    if (!listed().length) status = reached ? 'Nothing found.' : 'Could not reach the site.';
    render(status);
  }

  $('tab-page').addEventListener('click', () => show('page'));
  $('tab-reader').addEventListener('click', () => show('reader'));
  $('search').addEventListener('click', searchSite);

  chrome.runtime.onMessage.addListener((message, sender) => {
    if (message?.type === 'count' && sender.tab && sender.tab.id === tab?.id) merge();
  });
  chrome.tabs.onActivated.addListener((info) => {
    if (info.windowId === windowId) refresh();
  });
  chrome.tabs.onUpdated.addListener((id, change) => {
    if (id === tab?.id && (change.url || change.status === 'complete')) refresh();
  });

  chrome.windows.getCurrent().then((current) => {
    windowId = current.id;
    refresh();
  });
})();
