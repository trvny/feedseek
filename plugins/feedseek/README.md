# Feedseek plugin

Public, read-only remote MCP over Streamable HTTP. No credentials required.

Endpoint: `https://rss.bartek.lol/mcp`.

- Local plugin: use this directory. Codex: `codex plugin marketplace add trvny/feedseek`, then open `/plugins` and install Feedseek.
- ZIP builds, private ChatGPT connections, other clients: [installation guide](https://github.com/trvny/feedseek/blob/main/docs/chatgpt/README.md#portable-package).
- Composer mentions: search source names/keys, or `article: <topic>` (at least 3 characters) for indexed articles. Resources resolve through the public MCP endpoint. No account or write access required.
- Discovery skill bundles a Python shortlist for code-capable clients: multi-topic candidate selection, deduplication and excerpt trimming run locally against the existing MCP endpoint. [Usage](https://github.com/trvny/feedseek/blob/main/docs/chatgpt/README.md#client-side-shortlist).
