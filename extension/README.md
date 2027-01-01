# Feed Catcher for Feedseek

Browser extension (Edge and Chrome, Manifest V3) that replaces the floating button of the
[Feed Catcher userscript](../plugins/Feed-Catcher--feedseek.user.js) with a sidebar.

- Toolbar badge: number of feeds detected on the page (declared, linked, or known for that site).
- **This page**: copy a feed, add an XML feed to the Reader (it does not read JSON Feed), or probe the site's
  homepage and usual feed addresses.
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

No telemetry. A site search requests the homepage and feed candidates without cookies, and skips local network
addresses unless you are on that host. The framed Reader is a web page and loads as one.
Feeds added to the Reader are fetched as the Reader fetches them, through its configured proxy.

## Test

```sh
node --test extension/test/*.test.js
```
