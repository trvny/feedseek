#!/usr/bin/env python3
"""Build a portable Feedseek plugin ZIP."""

import argparse
import importlib.util
import json
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

PLUGIN_DIR = Path(__file__).resolve().parents[1] / "plugins/feedseek"
SYNC_SCRIPT = Path(__file__).resolve().with_name("sync_feedseek_plugin.py")
CODEX_MANIFEST = ".codex-plugin/plugin.json"
PACKAGE_FILES = (
    "plugin.json",
    "mcp.json",
    ".mcp.json",
    CODEX_MANIFEST,
    ".claude-plugin/plugin.json",
    ".antigravity-plugin/plugin.json",
    "mcp_config.json",
    "gemini-extension.json",
    "skills/feedseek-discovery/SKILL.md",
    "skills/feedseek-discovery/scripts/shortlist.py",
    "skills/feedseek-discovery/agents/openai.yaml",
    "skills/feedseek-discovery/assets/icon.svg",
    "assets/feedseek-icon.png",
    "README.md",
)


def _sync():
    """Load the adapter generator that sits next to this script."""
    spec = importlib.util.spec_from_file_location("sync_feedseek_plugin", SYNC_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def build_zip(destination: Path, connection: str | None = None) -> None:
    """Zip the checked-in package and optionally bind a private ChatGPT app."""
    if _sync().stale_adapters():
        raise ValueError("host adapters are stale: run tools/sync_feedseek_plugin.py --write")
    overlays = {}
    if connection:
        if not re.fullmatch(r"plugin_asdk_app_[a-zA-Z0-9]+", connection):
            raise ValueError("--chatgpt-connection expects a registered plugin_asdk_app ID")
        portable = json.loads((PLUGIN_DIR / "plugin.json").read_text(encoding="utf-8"))
        legacy = json.loads((PLUGIN_DIR / CODEX_MANIFEST).read_text(encoding="utf-8"))
        servers = json.loads((PLUGIN_DIR / "mcp.json").read_text(encoding="utf-8"))["mcpServers"]
        if len(servers) != 1:
            raise ValueError("--chatgpt-connection binds exactly one MCP server in mcp.json")
        (alias,) = servers
        portable["extensions"]["com.openai"]["apps"] = "./.app.json"
        legacy["apps"] = "./.app.json"
        overlays = {
            "plugin.json": portable,
            CODEX_MANIFEST: legacy,
            ".app.json": {
                # Keyed by the declared MCP server alias (mcp.json), not a free label.
                "apps": {alias: {"id": connection.removeprefix("plugin_")}},
            },
        }

    destination.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(destination, "w", ZIP_DEFLATED) as archive:
        for path in PACKAGE_FILES:
            if path not in overlays:
                archive.write(PLUGIN_DIR / path, path)
        for path, data in overlays.items():
            archive.writestr(path, json.dumps(data, indent=2) + "\n")


def main() -> None:
    """Parse the output path and optional private binding."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Output ZIP")
    parser.add_argument("--chatgpt-connection", help="Verified private plugin_asdk_app ID")
    args = parser.parse_args()
    try:
        build_zip(args.archive, args.chatgpt_connection)
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
