// Opens the side panel from the toolbar and keeps the per-tab badge. Holds no state.
chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(console.error);
chrome.action.setBadgeBackgroundColor({ color: '#d6541a' });

chrome.runtime.onMessage.addListener((message, sender) => {
  if (message?.type !== 'count' || sender.tab?.id === undefined) return;
  const count = Number(message.count) || 0;
  chrome.action.setBadgeText({ tabId: sender.tab.id, text: count > 0 ? String(Math.min(count, 99)) : '' });
});

// A single-page navigation keeps the old badge until the page is scanned again.
chrome.tabs.onUpdated.addListener((tabId, change) => {
  if (change.url) chrome.tabs.sendMessage(tabId, { type: 'rescan' }).catch(() => {});
});
