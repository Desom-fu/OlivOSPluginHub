import importlib.util
import io
import json
import sys
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
import build_index  # noqa: E402

SCRIPT = ROOT / "templates/plugin-repo/scripts/sync_market_entry.py"
spec = importlib.util.spec_from_file_location("market_sync_template", SCRIPT)
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)


class MarketSyncTemplateTests(unittest.TestCase):
    def test_tag_pattern_is_bounded(self):
        matched, error = build_index._bounded_tag_matches(
            r"^(a+)+$", ["a" * 40 + "!"], timeout=1.0
        )
        self.assertIsNone(matched)
        self.assertIsNotNone(error)
        matched, error = build_index._bounded_tag_matches(
            r"^v[0-9]+\.[0-9]+\.[0-9]+$", ["v1.2.3", "bad", "v2.0.0"]
        )
        self.assertIsNone(error)
        self.assertEqual(matched, ["v1.2.3", "v2.0.0"])

    def test_repository_mismatch_rejected(self):
        existing = {"repository": "https://github.com/OlivOS-Team/OlivaDiceCore"}
        with self.assertRaises(sync.SyncError):
            sync.check_repository_match(existing, "attacker/fake")
        sync.check_repository_match(
            {"repository": "https://github.com/OlivOS-Team/OlivaDiceCore/"},
            "olivos-team/olivadicecore",
        )

    def test_namespace_must_be_registry_identifier(self):
        for bad in ("", "../plugins/OtherPlugin", "A/B", "A.B", "123", "a" * 129):
            with self.assertRaises(sync.SyncError):
                sync.validate_namespace(bad)
        self.assertEqual(sync.validate_namespace("OlivaDiceTA"), "OlivaDiceTA")

    def test_app_metadata_must_be_valid(self):
        for app in (
            {"version": "", "svn": 1},
            {"version": "1.0.0", "svn": -1},
            {"version": "1.0.0", "svn": True},
        ):
            with self.assertRaises(sync.SyncError):
                sync.validate_app_metadata(app)
        self.assertEqual(sync.validate_app_metadata({"version": "1.0.0", "svn": 2}), ("1.0.0", 2))

    def test_manifest_repository_must_match(self):
        sync.check_manifest_repository({}, "a/b")
        sync.check_manifest_repository(
            {"repository": "https://github.com/A/B/"}, "a/b"
        )
        with self.assertRaises(sync.SyncError):
            sync.check_manifest_repository(
                {"repository": "https://github.com/other/repo"}, "a/b"
            )

    def test_large_app_json_rejected_before_parse(self):
        buf = io.BytesIO()
        payload = json.dumps({
            "namespace": "Demo",
            "version": "1.0.0",
            "svn": 1,
            "pad": "x" * (sync.MAX_APP_JSON_BYTES + 100),
        })
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("app.json", payload)
        with self.assertRaisesRegex(sync.SyncError, "解压大小超过上限"):
            sync.parse_opk(buf.getvalue())

    def test_prerelease_sorts_before_stable(self):
        prerelease = {
            "tag": "v1.2.0-beta.1", "version": "1.2.0-beta.1", "svn": 21,
            "channel": "beta",
            "asset_name": "Demo.opk",
            "download_url": "https://github.com/a/b/releases/download/v1.2.0-beta.1/Demo.opk",
            "sha256": "b" * 64, "size": 1,
        }
        stable = {
            "tag": "v1.2.0", "version": "1.2.0", "svn": 20,
            "channel": "stable",
            "asset_name": "Demo.opk",
            "download_url": "https://github.com/a/b/releases/download/v1.2.0/Demo.opk",
            "sha256": "a" * 64, "size": 1,
        }
        entry = sync.build_entry(
            {"releases": [prerelease]}, namespace="Demo", repository="a/b",
            manifest_path="olivos-plugin.json", tag="v1.2.0", record=stable,
        )
        self.assertEqual([r["tag"] for r in entry["releases"]], ["v1.2.0", "v1.2.0-beta.1"])
        self.assertEqual(entry["manifest_ref"], "v1.2.0")

    def test_merge_moderator_fields_from_current_main(self):
        main_entry = {
            "trust_tier": "official",
            "status": "active",
            "review_note": "main note",
            "releases": [{"tag": "v1.0.0"}],
        }
        branch_entry = {
            "trust_tier": "community",
            "status": "blocked",
            "review_note": "stale note",
            "releases": [{"tag": "v1.1.0"}],
        }
        merged = sync.merge_entry_from_main(branch_entry, main_entry)
        self.assertEqual(merged["trust_tier"], "official")
        self.assertEqual(merged["status"], "active")
        self.assertEqual(merged["review_note"], "main note")
        self.assertEqual({r["tag"] for r in merged["releases"]}, {"v1.0.0", "v1.1.0"})

    def test_older_release_does_not_become_latest(self):
        newer = {
            "tag": "v2.0.0", "version": "2.0.0", "svn": 20,
            "asset_name": "Demo.opk", "download_url": "https://github.com/a/b/releases/download/v2.0.0/Demo.opk",
            "sha256": "b" * 64, "size": 1,
        }
        older = {
            "tag": "v1.0.0", "version": "1.0.0", "svn": 10,
            "asset_name": "Demo.opk", "download_url": "https://github.com/a/b/releases/download/v1.0.0/Demo.opk",
            "sha256": "a" * 64, "size": 1,
        }
        existing = {"trust_tier": "community", "releases": [newer]}
        entry = sync.build_entry(
            existing, namespace="Demo", repository="a/b",
            manifest_path="olivos-plugin.json", tag="v1.0.0", record=older,
        )
        self.assertEqual([r["tag"] for r in entry["releases"]], ["v2.0.0", "v1.0.0"])
        self.assertEqual(entry["manifest_ref"], "v2.0.0")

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
