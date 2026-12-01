#!/usr/bin/env python3
"""Build a portable Feedseek plugin ZIP."""

import argparse
import json
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
NAME = "feedseek"
VERSION = "1.1.0"
HOME = "https://rss.bartek.lol/"
MCP = HOME + "mcp"
REPOSITORY = "https://github.com/trvny/feedseek"
DESCRIPTION = "Discover public feeds, search recent articles, and retrieve their text."
ICON = "assets/feedseek-icon.png"
DISCOVERY_SKILL = "feedseek-discovery/SKILL.md"
SCHEMAS = "https://agent-plugins.org/schemas/1.0.0/"


def manifests(connection_id: str | None) -> dict:
    identity = {"name": NAME, "version": VERSION, "description": DESCRIPTION}
    project = {**identity, "author": {"name": "travny"}, "homepage": HOME, "repository": REPOSITORY}
    interface = {
        "displayName": "Feedseek",
        "developerName": "travny",
        "shortDescription": "Search public RSS feeds",
        "longDescription": DESCRIPTION,
        "defaultPrompt": "Find interesting recent articles across all Feedseek sources, with original links and source names.",
        "logo": f"./{ICON}",
        "composerIcon": f"./{ICON}",
    }
    openai = {"interface": interface, "requires_local_executor": False}
    if connection_id:
        openai["apps"] = "./.app.json"
    portable_mcp = {"mcpServers": {NAME: {
        "type": "streamable-http", "url": MCP, "extensions": {"com.openai": {"auth": {"type": "none"}}},
    }}}
    files = {
        "plugin.json": {
            "$schema": SCHEMAS + "plugin.schema.json",
            **project,
            "extensions": {"com.openai": openai},
        },
        "mcp.json": {"$schema": SCHEMAS + "mcp.schema.json", **portable_mcp},
        ".mcp.json": portable_mcp,
        ".codex-plugin/plugin.json": {
            **project, **openai, "mcpServers": "./.mcp.json", "skills": "./skills/",
        },
        ".claude-plugin/plugin.json": {**project, "mcpServers": {NAME: {"type": "http", "url": MCP}}},
        "gemini-extension.json": {**identity, "mcpServers": {NAME: {"httpUrl": MCP}}},
    }
    if connection_id:
        files[".app.json"] = {"apps": {"feedseek-remote": {"id": connection_id.removeprefix("plugin_")}}}
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Output ZIP")
    parser.add_argument("--chatgpt-connection", help="Verified private plugin_asdk_app ID")
    args = parser.parse_args()
    if args.chatgpt_connection and not re.fullmatch(r"plugin_asdk_app_[a-zA-Z0-9]+", args.chatgpt_connection):
        parser.error("--chatgpt-connection expects a registered plugin_asdk_app ID")

    with ZipFile(args.archive, "w", ZIP_DEFLATED) as archive:
        for path, data in manifests(args.chatgpt_connection).items():
            archive.writestr(path, json.dumps(data, indent=2) + "\n")
        archive.write(ROOT / "site" / "agent-skills" / DISCOVERY_SKILL, f"skills/{DISCOVERY_SKILL}")
        archive.write(ROOT / "assets/icons/android-chrome-512x512.png", ICON)


if __name__ == "__main__":
    main()
