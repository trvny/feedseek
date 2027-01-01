# Feed Catcher for Feedseek

Browser extension (Edge and Chrome, Manifest V3) that replaces the floating button of the
[Feed Catcher userscript](../plugins/Feed-Catcher--feedseek.user.js) with a sidebar.

- Toolbar badge: number of feeds the page declares or links to.
- **This page**: copy a feed, add it to the Reader, or search the whole site for feeds.
- **Reader**: the [Feedseek Reader](https://rss.bartek.lol/reader/) in a frame, with the same subscriptions as its
  own tab. Nothing is bundled, so it updates with the site and needs the network.

## Install unpacked

1. Open `edge://extensions` (or `chrome://extensions`) and turn on developer mode.
2. **Load unpacked** and pick this folder.
3. Click the toolbar icon to open the sidebar.

Disable the userscript to avoid two interfaces.

## Permissions

| Permission | Why |
|---|---|
| `sidePanel` | The sidebar. |
| `scripting` | Reads feeds of tabs that were already open at install. |
| Access to all sites | Finds feed links on pages, probes a site for feeds, and shares the Reader's storage with the frame. |

Nothing is sent anywhere by the extension. A site search requests the site's usual feed addresses without cookies.
Feeds added to the Reader are fetched as the Reader fetches them, through its configured proxy.

## Test

```sh
node --test extension/test/*.test.js
```
