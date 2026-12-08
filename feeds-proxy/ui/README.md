# Reader UI

- Official Apps SDK UI 0.2.2, React islands, Tailwind 4. No new service, CDN or network permissions.
- Reader controller remains canonical: filters, preview, selected IDs, MCP RPCs, persisted state, uncertain sends.
- SDK: coverage badges and selection action bar. Native article list and filter controls remain.
- Build: npm run build:ui -> ignored .cache/reader-ui.js. Wrangler custom build + npm checks generate it.
- Production bundle <= 500 KB (JS + CSS); asset-free CSS (no URL/import/image-set references). Unused KaTeX font declarations stripped.
- Behavioral smoke: test/reader-ui.test.js executes both actual inline scripts with a mocked host. Not a real ChatGPT viewport test.

Upstream: https://github.com/openai/apps-sdk-ui
