// Counts the page's feeds for the toolbar badge and lists them when the side panel asks.
/* global chrome */
(() => {
  'use strict';
  const scan = () => globalThis.FeedCatcher.pageFeeds(document, new URL(location.href));
  let last = '';
  let address = location.href;
  let tries = 0;
  let queued = false;

  /** Tells the worker and an open panel when the set of feeds changed. */
  function report(force = false) {
    // A reloaded extension leaves this copy behind, cut off.
    if (!chrome.runtime?.id) return;
    const feeds = scan();
    const key = feeds.map((feed) => feed.url).join('\n');
    if (!force && key === last) return;
    last = key;
    chrome.runtime.sendMessage({ type: 'count', count: feeds.length }).catch(() => undefined);
  }

  chrome.runtime.onMessage.addListener((message, _sender, reply) => {
    if (message?.type === 'list') reply({ feeds: scan() });
    else if (message?.type === 'rescan') report(true);
  });

  // A page restored from the back/forward cache lost its badge but not this script.
  addEventListener('pageshow', (event) => {
    if (event.persisted) report(true);
  });

  report(true);

  // Late <link> tags and single-page navigations. Each scan of one address waits twice as long
  // as the one before, up to 30 s, so a busy page costs little.
  new MutationObserver(() => {
    if (location.href !== address) {
      address = location.href;
      tries = 0;
    }
    if (queued) return;
    queued = true;
    setTimeout(() => {
      queued = false;
      report();
    }, Math.min(1200 * 2 ** tries, 30000));
    tries += 1;
  }).observe(document.documentElement, { childList: true, subtree: true });
})();
