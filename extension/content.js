// Counts the page's feeds for the toolbar badge and lists them when the side panel asks.
/* global chrome */
(() => {
  'use strict';
  // The panel can inject this file before the manifest does, and an update leaves a cut-off copy
  // behind: only the newest one keeps running.
  try {
    globalThis.feedCatcherStop?.();
  } catch {
    // A cut-off copy cannot reach the extension API any more; its page listeners are gone already.
  }
  const scan = () => globalThis.FeedCatcher.pageFeeds(document, new URL(location.href));
  let last = '';
  let address = location.href;
  let tries = 0;
  let timer = 0;

  /** Tells the worker and an open panel when the set of feeds changed. */
  function report(force = false) {
    // A reloaded extension leaves this copy behind, cut off.
    if (!chrome.runtime?.id) return;
    const feeds = scan();
    // The whole entry: a changed type or title matters to the panel as much as a changed address.
    const key = JSON.stringify(feeds);
    if (!force && key === last) return;
    last = key;
    chrome.runtime.sendMessage({ type: 'count', count: feeds.length }).catch(() => undefined);
  }

  /** Answers the panel and the worker. */
  function onMessage(message, _sender, reply) {
    if (message?.type === 'list') reply({ feeds: scan() });
    else if (message?.type === 'rescan') report(true);
  }

  /** A page restored from the back/forward cache lost its badge but not this script. */
  function onPageShow(event) {
    if (event.persisted) report(true);
  }

  // Late <link> tags and single-page navigations. Each scan of one address waits twice as long
  // as the one before, up to 30 s, so a busy page costs little.
  const observer = new MutationObserver(() => {
    if (location.href !== address) {
      address = location.href;
      tries = 0;
    }
    if (timer) return;
    timer = setTimeout(() => {
      timer = 0;
      report();
    }, Math.min(1200 * 2 ** tries, 30000));
    tries += 1;
  });

  globalThis.feedCatcherStop = () => {
    observer.disconnect();
    clearTimeout(timer);
    removeEventListener('pageshow', onPageShow);
    chrome.runtime.onMessage.removeListener(onMessage);
  };

  chrome.runtime.onMessage.addListener(onMessage);
  addEventListener('pageshow', onPageShow);
  report(true);
  // A feed <link> can also be filled in or swapped in place.
  observer.observe(document.documentElement, {
    childList: true, subtree: true, attributes: true, attributeFilter: ['href', 'rel', 'type'],
  });
})();
