// Opens the side panel from the toolbar and keeps the per-tab badge. Holds no state.
/* global chrome */
chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(console.error);
chrome.action.setBadgeBackgroundColor({ color: '#d6541a' });

chrome.runtime.onMessage.addListener((message, sender) => {
  if (message?.type !== 'count' || sender.tab?.id === undefined) return;
  const count = Number(message.count) || 0;
  let text = count > 0 ? String(count) : '';
  if (count > 99) text = '99+';
  chrome.action.setBadgeText({ tabId: sender.tab.id, text });
});

// A single-page navigation keeps the old badge until the page is scanned again. Chrome clears
// it by itself when a new document loads.
chrome.tabs.onUpdated.addListener((tabId, change) => {
  if (change.url) chrome.tabs.sendMessage(tabId, { type: 'rescan' }).catch(() => undefined);
});

// Tabs that were open before installation get their badge too.
chrome.runtime.onInstalled.addListener(async ({ reason }) => {
  // After a browser update the tabs already have the manifest's content script.
  if (reason !== 'install' && reason !== 'update') return;
  for (const tab of await chrome.tabs.query({ url: '*://*/*' })) {
    chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ['detect.js', 'content.js'] })
      .catch(() => undefined);
  }
});
