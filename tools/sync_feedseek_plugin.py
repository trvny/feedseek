#!/usr/bin/env python3
"""Generate Feedseek's per-host plugin adapters from the canonical portable sources.

Canonical: plugins/feedseek/plugin.json (Agent Plugins 1.0 + com.openai) and mcp.json.
Generated and committed, so the directory installs as-is everywhere:
- Claude Code / Grok Build: .claude-plugin/plugin.json, .mcp.json,
  repo .claude-plugin/marketplace.json
- Codex legacy: .codex-plugin/plugin.json (shares .mcp.json)
- Antigravity: .antigravity-plugin/plugin.json + mcp_config.json (serverUrl)
- Gemini CLI: gemini-extension.json (httpUrl)
- Skill MCP dependency: skills/feedseek-discovery/agents/openai.yaml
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
ANTIGRAVITY_KEYS = (
    "name", "description", "version", "author", "homepage", "repository", "license", "keywords",
)
CLAUDE_KEYS = (
    "name", "version", "description", "author", "homepage", "repository", "license", "keywords",
)


def _load(name: str) -> dict:
    return json.loads((PLUGIN_DIR / name).read_text(encoding="utf-8"))


def _pick(manifest: dict, keys: tuple[str, ...]) -> dict:
    return {key: manifest[key] for key in keys if key in manifest}


def _codex(manifest: dict) -> dict:
    skipped = {"$schema", "extensions", "icon"}
    codex = {key: value for key, value in manifest.items() if key not in skipped}
    openai = manifest["extensions"]["com.openai"]
    codex.update({key: value for key, value in openai.items() if key != "apps"})
    codex.update(mcpServers="./.mcp.json", skills="./skills/")
    return codex


def _antigravity(manifest: dict) -> dict:
    interface = manifest["extensions"]["com.openai"]["interface"]
    agy = {"$schema": ANTIGRAVITY_SCHEMA, **_pick(manifest, ANTIGRAVITY_KEYS)}
    agy.update(displayName=interface["displayName"], logo=interface["logo"].removeprefix("./"))
    prompts = interface.get("defaultPrompt") or []
    prompts = [prompts] if isinstance(prompts, str) else prompts
    if prompts:
        agy["suggestedPrompts"] = prompts[:3]
    return agy


def _marketplace(manifest: dict) -> dict:
    entry = {
        "name": manifest["name"],
        "source": "./plugins/feedseek",
        "description": manifest["description"],
        "version": manifest["version"],
    }
    owner = {"name": manifest["author"]["name"]}
    return {"name": manifest["name"], "owner": owner, "plugins": [entry]}


SKILL_YAML = """interface:
  display_name: Feedseek Discovery
  short_description: Find feeds, recent articles and full text through Feedseek
  icon_small: ./assets/icon.svg
  icon_large: ./assets/icon.svg
  default_prompt: Use $feedseek-discovery to find recent articles on this topic, with sources and links.
policy:
  products:
  - CHAT
  - CODEX
  allow_implicit_invocation: true
dependencies:
  tools:
{tools}"""
SKILL_TOOL = """  - type: mcp
    value: {name}
    description: Public read-only Feedseek MCP
    transport: {transport}
    url: {url}
"""


def skill_yaml(servers: dict) -> str:
    """Skill metadata whose MCP dependency mirrors mcp.json."""
    tools = "".join(
        SKILL_TOOL.format(name=name, url=s["url"], transport=s["type"].replace("-", "_"))
        for name, s in servers.items()
    )
    return SKILL_YAML.format(tools=tools)


def adapters() -> dict[Path, dict]:
    """Path -> JSON document for every generated adapter."""
    manifest = _load("plugin.json")
    servers = _load("mcp.json")["mcpServers"]
    logo = manifest["extensions"]["com.openai"]["interface"]["logo"]
    gemini = _pick(manifest, ("name", "version", "description"))
    gemini["mcpServers"] = {name: {"httpUrl": s["url"]} for name, s in servers.items()}
    return {
        PLUGIN_DIR / ".claude-plugin/plugin.json": {**_pick(manifest, CLAUDE_KEYS), "icon": logo},
        # Shared by Claude Code and the Codex overlay; Claude Code takes streamable-http as http.
        PLUGIN_DIR / ".mcp.json": {
            "mcpServers": {
                name: {"type": s["type"], "url": s["url"]} for name, s in servers.items()
            },
        },
        PLUGIN_DIR / ".codex-plugin/plugin.json": _codex(manifest),
        PLUGIN_DIR / ".antigravity-plugin/plugin.json": _antigravity(manifest),
        PLUGIN_DIR / "mcp_config.json": {
            "mcpServers": {name: {"serverUrl": s["url"]} for name, s in servers.items()},
        },
        PLUGIN_DIR / "gemini-extension.json": gemini,
        ROOT / ".claude-plugin/marketplace.json": _marketplace(manifest),
    }


def render(data: dict) -> str:
    """Serialize one adapter exactly as committed."""
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def rendered() -> dict[Path, str]:
    """Path -> exact committed text for every generated file."""
    files = {path: render(data) for path, data in adapters().items()}
    servers = _load("mcp.json")["mcpServers"]
    files[PLUGIN_DIR / "skills/feedseek-discovery/agents/openai.yaml"] = skill_yaml(servers)
    return files


def stale_adapters() -> list[Path]:
    """Generated files whose committed bytes differ from the canonical sources."""
    return [path for path, text in rendered().items()
            if not path.is_file() or path.read_text(encoding="utf-8") != text]


def main() -> int:
    """Check or rewrite the generated adapters."""
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="fail when an adapter is stale")
    mode.add_argument("--write", action="store_true", help="rewrite stale adapters")
    args = parser.parse_args()
    stale = stale_adapters()
    if args.write:
        generated = rendered()
        for path in stale:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(generated[path], encoding="utf-8")
            print(f"updated {path.relative_to(ROOT)}")
        return 0
    for path in stale:
        print(f"stale: {path.relative_to(ROOT)} (run tools/sync_feedseek_plugin.py --write)",
              file=sys.stderr)
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
