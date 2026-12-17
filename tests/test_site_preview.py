from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import preview_site  # noqa: E402
from schema_validation import load_json_file, validate as validate_schema  # noqa: E402


def make_fake_frontend_dist(base: Path) -> Path:
    frontend = base / "frontend-dist"
    (frontend / "assets").mkdir(parents=True)
    (frontend / "index.html").write_text(
        '<!DOCTYPE html><html lang="zh-CN"><head><title>OlivOS 插件市场</title></head>'
        '<body><div id="root"></div><script type="module" src="./assets/market.js"></script></body></html>',
        encoding="utf-8",
    )
    (frontend / "CNAME").write_text("plugin.olivos.run\n", encoding="utf-8")
    (frontend / "assets" / "market.js").write_text("console.log('fake');\n", encoding="utf-8")
    (frontend / "assets" / "market.css").write_text(".plugin-grid{}\n", encoding="utf-8")
    return frontend


class SitePreviewTests(unittest.TestCase):
    def test_demo_dist_matches_market_schema_and_layout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            frontend = make_fake_frontend_dist(Path(tmp))
            dist = preview_site.build_preview_dist(
                REPO_ROOT, Path(tmp) / "dist", "demo", frontend_dist=frontend
            )
            index = load_json_file(dist / "api" / "v1" / "feed" / "index.html")
            schema = load_json_file(REPO_ROOT / "schemas" / "market-index.schema.json")
            self.assertEqual(validate_schema(index, schema), [])
            self.assertGreater(len(index["plugins"]), 24)

            feed_text = (dist / "api" / "v1" / "feed" / "index.html").read_text(encoding="utf-8")
            api_v1_text = (dist / "api" / "v1" / "index.html").read_text(encoding="utf-8")
            self.assertEqual(feed_text, api_v1_text)
            self.assertTrue(feed_text.lstrip().startswith("{"))

            html = (dist / "index.html").read_text(encoding="utf-8")
            self.assertIn("OlivOS 插件市场", html)
            self.assertIn("assets/market.js", html)
            for asset in ("market.css", "market.js"):
                self.assertTrue((dist / "assets" / asset).is_file(), asset)
            self.assertEqual((dist / "CNAME").read_text(encoding="utf-8").strip(), "plugin.olivos.run")
            self.assertTrue((dist / "api" / "v1" / "feed" / "mirrors.json").is_file())
            self.assertTrue((dist / "api" / "v1" / "feed" / "schemas" / "market-index.schema.json").is_file())

            details_dir = dist / "api" / "v1" / "feed" / "plugins"
            for plugin in index["plugins"]:
                detail_path = details_dir / f"{plugin['namespace']}.json"
                self.assertTrue(detail_path.is_file(), plugin["namespace"])
                detail = load_json_file(detail_path)
                self.assertEqual(detail["namespace"], plugin["namespace"])
                self.assertIn("description", detail)

            self.assertTrue(index.get("bundles"))
            bundle_detail_path = dist / "api" / "v1" / "feed" / "bundles" / "demo-starter.json"
            self.assertTrue(bundle_detail_path.is_file())
            bundle_detail = load_json_file(bundle_detail_path)
            self.assertEqual(bundle_detail["bundle_id"], "demo-starter")
            self.assertTrue(
                (dist / "api" / "v1" / "feed" / "schemas" / "bundle-entry.schema.json").is_file()
            )

    def test_preview_http_server_mimics_pages_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            frontend = make_fake_frontend_dist(Path(tmp))
            dist = preview_site.build_preview_dist(
                REPO_ROOT, Path(tmp) / "dist", "demo", frontend_dist=frontend
            )
            server = preview_site.create_server(dist, host="127.0.0.1", port=0)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"http://127.0.0.1:{port}"
                with urllib.request.urlopen(f"{base}/", timeout=5) as resp:
                    html = resp.read().decode("utf-8")
                    self.assertIn("charset=utf-8", resp.headers.get("Content-Type", ""))
                self.assertIn("OlivOS 插件市场", html)
                self.assertIn("assets/market.js", html)

                with urllib.request.urlopen(f"{base}/api/v1/feed/", timeout=5) as resp:
                    self.assertIn("charset=utf-8", resp.headers.get("Content-Type", ""))
                    feed_raw = resp.read().decode("utf-8")
                data = json.loads(feed_raw)
                self.assertIn("plugins", data)
                self.assertGreater(len(data["plugins"]), 0)

                with urllib.request.urlopen(f"{base}/api/v1/index.html", timeout=5) as resp:
                    api_v1_raw = resp.read().decode("utf-8")
                self.assertEqual(feed_raw, api_v1_raw)

                with urllib.request.urlopen(
                    f"{base}/api/v1/feed/plugins/OlivOSAIChatAssassin.json", timeout=5
                ) as resp:
                    detail = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(detail["namespace"], "OlivOSAIChatAssassin")
                self.assertIn("description", detail)

                with urllib.request.urlopen(
                    f"{base}/api/v1/feed/bundles/demo-starter.json", timeout=5
                ) as resp:
                    bundle_detail = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(bundle_detail["bundle_id"], "demo-starter")

                with urllib.request.urlopen(f"{base}/assets/market.css", timeout=5) as resp:
                    css = resp.read().decode("utf-8")
                self.assertIn(".plugin-grid", css)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=3)


if __name__ == "__main__":
    unittest.main()
