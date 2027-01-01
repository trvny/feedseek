// Counts the page's feeds for the toolbar badge and lists them when the side panel asks.
(() => {
  'use strict';
  // The panel injects both files into tabs opened before installation; run once.
  if (globalThis.feedCatcherContent) return;
  globalThis.feedCatcherContent = true;

  const scan = () => globalThis.FeedCatcher.pageFeeds(document, new URL(location.href));
  let last = -1;
  let seen = '';
  let tries = 0;

  function report(force = false) {
    const count = scan().length;
    if (!force && count === last) return;
    last = count;
    chrome.runtime.sendMessage({ type: 'count', count }).catch(() => {});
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

  // Late <link> tags and single-page navigations, a few tries per address.
  let queued = false;
  new MutationObserver(() => {
    if (location.href !== seen) {
      seen = location.href;
      tries = 0;
      last = -1;
    }
    if (queued || last > 0 || tries >= 5) return;
    queued = true;
    setTimeout(() => {
      queued = false;
      tries += 1;
      report();
    }, 1200);
  }).observe(document.documentElement, { childList: true, subtree: true });
})();
