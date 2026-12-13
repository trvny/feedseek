import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SYNC = load("sync_feedseek_plugin")
PACK = load("package_feedseek_plugin")
ANTIGRAVITY_ALLOWED = {"$schema", "name", "displayName", "description", "version", "logo", "suggestedPrompts",
                       "skills", "disabled", "author", "homepage", "repository", "license", "keywords", "extensions"}


class FeedseekPluginTests(unittest.TestCase):
    def test_committed_adapters_match_canonical_sources(self):
        for path, data in SYNC.adapters().items():
            with self.subTest(path=path.relative_to(ROOT)):
                self.assertEqual(path.read_text(encoding="utf-8"), SYNC.render(data))

    def test_every_host_points_at_the_same_server_and_version(self):
        plugin = SYNC.PLUGIN_DIR
        manifest = json.loads((plugin / "plugin.json").read_text())
        canonical = json.loads((plugin / "mcp.json").read_text())["mcpServers"]["feedseek"]
        url = canonical["url"]
        self.assertEqual(json.loads((plugin / ".mcp.json").read_text())["mcpServers"]["feedseek"], canonical)
        self.assertEqual(canonical["type"], "streamable-http")
        self.assertEqual(json.loads((plugin / "mcp_config.json").read_text())["mcpServers"]["feedseek"]["serverUrl"], url)
        gemini = json.loads((plugin / "gemini-extension.json").read_text())
        self.assertEqual(gemini["mcpServers"]["feedseek"]["httpUrl"], url)
        agy = json.loads((plugin / ".antigravity-plugin/plugin.json").read_text())
        self.assertLessEqual(set(agy), ANTIGRAVITY_ALLOWED)
        self.assertTrue((plugin / agy["logo"]).is_file())
        for doc in (gemini, agy, json.loads((plugin / ".claude-plugin/plugin.json").read_text()),
                    json.loads((plugin / ".codex-plugin/plugin.json").read_text())):
            self.assertEqual(doc["version"], manifest["version"])
        market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
        self.assertEqual(market["plugins"][0]["source"], "./plugins/feedseek")

    def test_zip_carries_every_adapter_and_binds_the_declared_alias(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "feedseek.zip"
            PACK.build_zip(archive, "plugin_asdk_app_" + "a" * 32)
            with ZipFile(archive) as zipped:
                names = set(zipped.namelist())
                self.assertLessEqual({".antigravity-plugin/plugin.json", "mcp_config.json", "gemini-extension.json",
                                      ".claude-plugin/plugin.json", ".codex-plugin/plugin.json",
                                      "skills/feedseek-discovery/agents/openai.yaml"}, names)
                apps = json.loads(zipped.read(".app.json"))["apps"]
        self.assertEqual(set(apps), set(json.loads((SYNC.PLUGIN_DIR / "mcp.json").read_text())["mcpServers"]))


if __name__ == "__main__":
    unittest.main()
