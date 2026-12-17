import importlib.util
import io
import json
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "templates/plugin-repo/scripts/sync_market_entry.py"
spec = importlib.util.spec_from_file_location("market_sync_template", SCRIPT)
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)


class MarketSyncTemplateTests(unittest.TestCase):
    def test_build_new_entry_and_dedupe(self):
        asset = {
            "browser_download_url": "https://github.com/a/b/releases/download/v1.2.3/Demo.opk",
        }
        rec = sync.release_record(
            "Demo", "v1.2.3", "1.2.3", 7, asset, "a" * 64, 123,
            {"prerelease": False, "published_at": "2026-01-01T00:00:00Z", "body": "notes"},
        )
        entry = sync.build_entry(
            None, namespace="Demo", repository="a/b",
            manifest_path="olivos-plugin.json", tag="v1.2.3", record=rec,
        )
        self.assertEqual(entry["trust_tier"], "community")
        self.assertEqual(entry["sync_policy"], "pinned")
        self.assertEqual(entry["manifest_ref"], "v1.2.3")
        self.assertEqual(entry["releases"][0]["sha256"], "a" * 64)

        old = {
            "trust_tier": "verified",
            "releases": [{"tag": "v1.2.3"}, {"tag": "v1.2.2"}],
        }
        updated = sync.build_entry(
            old, namespace="Demo", repository="a/b",
            manifest_path="olivos-plugin.json", tag="v1.2.3", record=rec,
        )
        self.assertEqual(updated["trust_tier"], "verified")
        self.assertEqual([r["tag"] for r in updated["releases"]], ["v1.2.3", "v1.2.2"])

    def test_parse_opk_requires_app_json_fields(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            archive.writestr("app.json", json.dumps({"namespace": "Demo", "version": "1.0.0", "svn": 1}))
        app = sync.parse_opk(buf.getvalue())
        self.assertEqual(app["namespace"], "Demo")

        bad = io.BytesIO()
        with zipfile.ZipFile(bad, "w") as archive:
            archive.writestr("app.json", json.dumps({"namespace": "Demo"}))
        with self.assertRaises(sync.SyncError):
            sync.parse_opk(bad.getvalue())


if __name__ == "__main__":
    unittest.main()
