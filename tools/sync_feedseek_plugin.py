#!/usr/bin/env python3
"""Generate Feedseek's per-host plugin adapters from the canonical portable sources.

Canonical: plugins/feedseek/plugin.json (Agent Plugins 1.0 + com.openai) and mcp.json.
Generated, committed so the directory installs as-is everywhere:
- Claude Code / Grok Build: .claude-plugin/plugin.json, .mcp.json, repo .claude-plugin/marketplace.json
- Codex legacy: .codex-plugin/plugin.json
- Antigravity: .antigravity-plugin/plugin.json + mcp_config.json (serverUrl)
- Gemini CLI: gemini-extension.json (httpUrl)
Copilot CLI reads the portable root plugin.json + mcp.json directly.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN_DIR = ROOT / "plugins/feedseek"
ANTIGRAVITY_SCHEMA = "https://antigravity.google/schemas/v1/plugin.json"
# Antigravity's schema rejects unknown top-level keys.
ANTIGRAVITY_KEYS = ("name", "description", "version", "author", "homepage", "repository", "license", "keywords")
CLAUDE_KEYS = ("name", "version", "description", "author", "homepage", "repository", "license", "keywords")


def _load(name: str) -> dict:
    return json.loads((PLUGIN_DIR / name).read_text(encoding="utf-8"))


def adapters() -> dict[Path, dict]:
    """Path -> JSON document for every generated adapter."""
    manifest = _load("plugin.json")
    servers = _load("mcp.json")["mcpServers"]
    openai = manifest["extensions"]["com.openai"]
    interface = openai["interface"]
    pick = lambda keys: {key: manifest[key] for key in keys if key in manifest}  # noqa: E731

    claude = {**pick(CLAUDE_KEYS), "icon": interface["logo"]}
    codex = {key: value for key, value in manifest.items() if key not in {"$schema", "extensions", "icon"}}
    codex.update({k: v for k, v in openai.items() if k != "apps"})
    codex.update(mcpServers="./.mcp.json", skills="./skills/")
    agy = {"$schema": ANTIGRAVITY_SCHEMA, **pick(ANTIGRAVITY_KEYS), "displayName": interface["displayName"],
           "logo": interface["logo"].removeprefix("./")}
    prompts = interface.get("defaultPrompt") or []
    prompts = [prompts] if isinstance(prompts, str) else prompts
    if prompts:
        agy["suggestedPrompts"] = prompts[:3]
    marketplace = {
        "name": manifest["name"],
        "owner": {"name": manifest["author"]["name"]},
        "plugins": [{"name": manifest["name"], "source": "./plugins/feedseek",
                     "description": manifest["description"], "version": manifest["version"]}],
    }
    return {
        PLUGIN_DIR / ".claude-plugin/plugin.json": claude,
        # Shared by Claude Code and the Codex overlay; Claude Code takes streamable-http as an alias of http.
        PLUGIN_DIR / ".mcp.json": {"mcpServers": {n: {"type": s["type"], "url": s["url"]} for n, s in servers.items()}},
        PLUGIN_DIR / ".codex-plugin/plugin.json": codex,
        PLUGIN_DIR / ".antigravity-plugin/plugin.json": agy,
        PLUGIN_DIR / "mcp_config.json": {"mcpServers": {n: {"serverUrl": s["url"]} for n, s in servers.items()}},
        PLUGIN_DIR / "gemini-extension.json": {**pick(("name", "version", "description")),
                                               "mcpServers": {n: {"httpUrl": s["url"]} for n, s in servers.items()}},
        ROOT / ".claude-plugin/marketplace.json": marketplace,
    }


def render(data: dict) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="fail when an adapter is stale")
    mode.add_argument("--write", action="store_true", help="rewrite stale adapters")
    args = parser.parse_args()
    stale = [path for path, data in adapters().items()
             if not path.is_file() or path.read_text(encoding="utf-8") != render(data)]
    if args.write:
        for path in stale:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(render(adapters()[path]), encoding="utf-8")
            print(f"updated {path.relative_to(ROOT)}")
        return 0
    for path in stale:
        print(f"stale: {path.relative_to(ROOT)} (run tools/sync_feedseek_plugin.py --write)", file=sys.stderr)
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
