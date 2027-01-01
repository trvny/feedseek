// Side panel: feeds of the active tab, a site search, and the web Reader in a frame.
// With host access to rss.bartek.lol the framed Reader sees the same storage as its own tab.
(() => {
  'use strict';
  const { READER, PROBE_PATHS, isWeb, declaredFeeds, addFeed, sniff, feedTitle, readerLink } = globalThis.FeedCatcher;
  const $ = (id) => document.getElementById(id);
  const views = { page: $('page'), reader: $('reader') };

  let windowId;
  let tab = null;
  let found = new Map(); // url -> { url, title, format, guess }
  let visit = 0; // bumped on every refresh, so an older answer cannot overwrite a newer one
  let search = null; // AbortController of the running site search

  function show(name) {
    for (const [key, section] of Object.entries(views)) {
      section.hidden = key !== name;
      $(`tab-${key}`).setAttribute('aria-selected', String(key === name));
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

  function button(text, onClick, primary) {
    const node = document.createElement('button');
    node.type = 'button';
    node.textContent = text;
    if (primary) node.className = 'primary';
    node.addEventListener('click', () => onClick(node));
    return node;
  }

  function row(feed) {
    const item = document.createElement('li');
    const title = document.createElement('strong');
    title.textContent = `${feed.format ? `[${feed.format}] ` : ''}${feed.title}`;
    const link = document.createElement('a');
    link.href = link.textContent = feed.url;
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

  function render(status) {
    $('status').textContent = status;
    $('feeds').replaceChildren(...[...found.values()].filter((feed) => isWeb(feed.url)).map(row));
  }

  async function askPage(id) {
    try {
      return await chrome.tabs.sendMessage(id, { type: 'list' });
    } catch {
      // A tab opened before installation has no content script yet.
      await chrome.scripting.executeScript({ target: { tabId: id }, files: ['detect.js', 'content.js'] });
      return chrome.tabs.sendMessage(id, { type: 'list' });
    }
  }

  async function refresh() {
    const started = ++visit;
    search?.abort();
    search = null;
    const [active] = await chrome.tabs.query({ active: true, windowId });
    if (started !== visit) return;
    tab = active || null;
    found = new Map();
    $('search').disabled = true;
    if (!isWeb(tab?.url)) return render('This page cannot be read.');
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
    found = new Map((answer?.feeds || []).map((feed) => [feed.url, feed]));
    $('search').disabled = false;
    render(found.size ? `${found.size} found` : 'Nothing declared here. Try the site search.');
  }

  async function request(url, signal) {
    try {
      const response = await fetch(url, {
        credentials: 'omit',
        signal: AbortSignal.any([signal, AbortSignal.timeout(8000)]),
        headers: { Accept: 'application/rss+xml, application/atom+xml, application/feed+json, application/xml;q=0.9, */*;q=0.5' },
      });
      return response.ok ? { text: await response.text(), url: response.url } : null;
    } catch {
      return null;
    }
  }

  async function searchSite() {
    if (!isWeb(tab?.url)) return;
    search?.abort();
    const controller = new AbortController();
    search = controller;
    const { signal } = controller;
    const page = new URL(tab.url);
    const feeds = found;
    const home = `${page.origin}/`;
    render('Searching the site...');

    // url -> title; homepage links are listed only once they prove to be feeds.
    const candidates = new Map([...feeds.values()].map((feed) => [feed.url, feed.title]));
    const homepage = await request(home, signal);
    if (homepage) {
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

    const queue = [...candidates.keys()].filter(isWeb);
    await Promise.all(Array.from({ length: 6 }, async () => {
      for (let url = queue.shift(); url && !signal.aborted; url = queue.shift()) {
        const response = await request(url, signal);
        if (signal.aborted) return;
        const format = response ? sniff(response.text) : '';
        if (!format) {
          if (feeds.get(url)?.guess) feeds.delete(url);
          continue;
        }
        // The Reader needs the address after redirects (http -> https, /feed -> /feed/).
        const final = response.url || url;
        const title = candidates.get(url) || feedTitle(response.text, format);
        if (final !== url) feeds.delete(url);
        addFeed(feeds, [final, title, format], page.hostname);
        render('Searching the site...');
      }
    }));
    if (signal.aborted) return;
    render(feeds.size ? `${feeds.size} found` : 'Nothing found.');
  }

  $('tab-page').addEventListener('click', () => show('page'));
  $('tab-reader').addEventListener('click', () => show('reader'));
  $('search').addEventListener('click', searchSite);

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
