#!/usr/bin/env python3
"""本地预览根目录插件市场 SPA。

默认从线上真实接口拉取当前市场数据快照（不修改 plugins/ 与 dist/）：
    python scripts/preview_site.py
    # 打开 http://127.0.0.1:8000/

也可使用演示数据或本地构建数据：
    python scripts/preview_site.py --data demo
    python scripts/preview_site.py --data real
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import http.server
import json
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError, as_completed
from functools import partial
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from http_util import http_get_json  # noqa: E402
from market_registry import ROOT  # noqa: E402

DEMO_DATA_PATH = SCRIPTS_DIR / "preview_demo_data.json"
DEMO_VARIANT_COUNT = 20
LIVE_FEED_BASE = "https://plugin.olivos.run/api/v1/feed"


def _dumps_pretty(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def _demo_variant(index_no: int, generated_at: str) -> tuple[dict[str, Any], dict[str, Any]]:
    namespace = f"DemoVariant{index_no:02d}"
    version = f"1.0.{index_no}"
    svn = 100 + index_no
    categories = ["utility", "other", "entertainment", "admin"]
    category = categories[index_no % len(categories)]
    sha256 = hashlib.sha256(f"demo-variant-{index_no}".encode("utf-8")).hexdigest()
    month = (index_no % 12) + 1
    published_at = f"2026-{month:02d}-15T12:00:00Z"
    asset = {
        "filename": f"{namespace}.opk",
        "size": 10000 + index_no,
        "sha256": sha256,
        "origin_url": f"https://github.com/ExampleAuthor/{namespace}/releases/download/{version}/{namespace}.opk",
        "direct_urls": [],
        "allow_proxy_rewrite": True,
    }
    plugin = {
        "namespace": namespace,
        "name": f"演示插件 {index_no:02d}",
        "author": "DemoAuthor",
        "summary": f"用于演示分页与筛选的第 {index_no} 个示例插件",
        "category": category,
        "tags": ["demo", f"group-{index_no % 3 + 1}"],
        "license": "MIT",
        "trust_tier": "community",
        "status": "active",
        "status_reason": "",
        "icon_url": "",
        "links": {
            "homepage": f"https://github.com/ExampleAuthor/{namespace}",
            "repository": f"https://github.com/ExampleAuthor/{namespace}",
            "docs": "",
            "issues": f"https://github.com/ExampleAuthor/{namespace}/issues",
            "forum": "",
        },
        "detail_url": f"https://plugin.olivos.run/api/v1/feed/plugins/{namespace}.json",
        "latest": {
            "channel": "stable",
            "version": version,
            "svn": svn,
            "tag": version,
            "published_at": published_at,
            "compatible_svn": 190,
            "min_olivos_svn": 190,
            "min_olivos_version": "1.0.0",
            "max_olivos_svn": None,
            "priority": 100,
            "message_mode": "olivos_string",
            "support": [{"sdk": "all", "platform": "all", "model": "all"}],
            "features": {"has_webui": False, "has_menu": False, "has_schedule": False},
            "asset": asset,
            "dependencies": {
                "plugins": [],
                "optional_plugins": [],
                "conflicts": [],
                "python": [],
            },
            "audit": {
                "has_binaries": False,
                "binary_files": [],
                "checked_at": generated_at,
                "ci_passed": True,
            },
        },
        "versions": [
            {
                "channel": "stable",
                "version": version,
                "svn": svn,
                "tag": version,
                "published_at": published_at,
                "compatible_svn": 190,
                "min_olivos_svn": 190,
                "asset": asset,
                "changelog": f"演示变体版本 {version}",
            }
        ],
    }
    detail = {
        "description": f"演示插件 {index_no:02d} 的详情描述，用于预览分页、筛选与详情页。",
        "maintainers": [{"name": "DemoAuthor", "github": "ExampleAuthor"}],
        "screenshots": [],
    }
    return plugin, detail


def _load_demo_data() -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    raw = json.loads(DEMO_DATA_PATH.read_text(encoding="utf-8"))
    index = copy.deepcopy(raw["index"])
    details = copy.deepcopy(raw.get("details") or {})
    generated_at = index.get("generated_at") or "2026-12-17T00:00:00Z"
    existing = {plugin["namespace"] for plugin in index["plugins"]}
    for number in range(1, DEMO_VARIANT_COUNT + 1):
        plugin, detail = _demo_variant(number, generated_at)
        if plugin["namespace"] not in existing:
            index["plugins"].append(plugin)
            details.setdefault(plugin["namespace"], detail)
    return index, details


def _write_demo_feed(root: Path, dist_dir: Path) -> None:
    index, detail_overrides = _load_demo_data()
    feed_dir = dist_dir / "api" / "v1" / "feed"
    details_dir = feed_dir / "plugins"
    details_dir.mkdir(parents=True, exist_ok=True)
    bundles_dir = feed_dir / "bundles"
    bundles_dir.mkdir(parents=True, exist_ok=True)

    active_namespaces = [
        plugin["namespace"]
        for plugin in index["plugins"]
        if plugin.get("status") == "active"
        and isinstance(plugin.get("namespace"), str)
    ]
    if len(active_namespaces) >= 2:
        selected = active_namespaces[:3]
        refs = [
            {
                "namespace": namespace,
                "note": "推荐搭配的示例插件",
                "optional": index_no > 0,
            }
            for index_no, namespace in enumerate(selected)
        ]
        bundle_summary = {
            "bundle_id": "demo-starter",
            "name": "演示入门组合",
            "summary": "用于预览组合包列表与详情页的示例插件组合。",
            "tags": ["demo"],
            "maintainers": [{"name": "DemoMaintainer", "github": "ExampleAuthor"}],
            "plugins": refs,
            "detail_url": "https://plugin.olivos.run/api/v1/feed/bundles/demo-starter.json",
        }
        index["bundles"] = [bundle_summary]
        bundle_detail = {
            "schema_version": 1,
            "bundle_id": bundle_summary["bundle_id"],
            "name": bundle_summary["name"],
            "summary": bundle_summary["summary"],
            "description": "这是本地演示数据生成的组合包详情，用于预览组合包交互。",
            "tags": bundle_summary["tags"],
            "maintainers": [{"name": "DemoMaintainer", "github": "ExampleAuthor"}],
            "links": {
                "homepage": "https://github.com/OlivOS-Team/OlivOSPluginHub",
                "repository": "https://github.com/OlivOS-Team/OlivOSPluginHub",
                "docs": "",
            },
            "plugins": refs,
            "generated_at": index["generated_at"],
        }
        (bundles_dir / "demo-starter.json").write_text(
            _dumps_pretty(bundle_detail), encoding="utf-8", newline="\n"
        )
    else:
        index["bundles"] = []

    index_text = _dumps_pretty(index)
    # 与 build_index.py 一致：/api/v1/ 与 /api/v1/feed/ 直接提供同一份原始 JSON 数据
    (feed_dir / "index.html").write_text(index_text, encoding="utf-8", newline="\n")
    (dist_dir / "api" / "v1" / "index.html").write_text(index_text, encoding="utf-8", newline="\n")

    for plugin in index["plugins"]:
        namespace = plugin["namespace"]
        override = detail_overrides.get(namespace) or {}
        detail = copy.deepcopy(plugin)
        detail["description"] = override.get(
            "description", f"{plugin.get('summary', '')}\n\n（本地演示数据）"
        )
        detail["maintainers"] = override.get("maintainers") or [
            {"name": plugin.get("author") or "DemoAuthor"}
        ]
        detail["screenshots"] = override.get("screenshots") or []
        detail["generated_at"] = index["generated_at"]
        (details_dir / f"{namespace}.json").write_text(
            _dumps_pretty(detail), encoding="utf-8", newline="\n"
        )

    mirrors_src = root / "config" / "mirrors.json"
    if mirrors_src.is_file():
        shutil.copyfile(mirrors_src, feed_dir / "mirrors.json")
    schemas_src = root / "schemas"
    if schemas_src.is_dir():
        schemas_dst = feed_dir / "schemas"
        schemas_dst.mkdir(parents=True, exist_ok=True)
        for schema_file in sorted(schemas_src.glob("*.schema.json")):
            shutil.copyfile(schema_file, schemas_dst / schema_file.name)


def _write_live_feed(root: Path, dist_dir: Path, feed_base: str = LIVE_FEED_BASE) -> None:
    """从线上接口拉取当前真实市场数据快照（索引、插件详情、组合包、镜像、Schema）到预览目录。"""
    base = feed_base.rstrip("/")
    try:
        index, _ = http_get_json(f"{base}/", timeout=20)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"无法读取线上聚合索引 {base}/: {exc}") from exc
    if not isinstance(index, dict) or not isinstance(index.get("plugins"), list):
        raise RuntimeError("线上聚合索引格式异常")

    feed_dir = dist_dir / "api" / "v1" / "feed"
    details_dir = feed_dir / "plugins"
    details_dir.mkdir(parents=True, exist_ok=True)
    bundles_dir = feed_dir / "bundles"
    bundles_dir.mkdir(parents=True, exist_ok=True)
    index_text = _dumps_pretty(index)
    (feed_dir / "index.html").write_text(index_text, encoding="utf-8", newline="\n")
    (dist_dir / "api" / "v1" / "index.html").write_text(
        index_text, encoding="utf-8", newline="\n"
    )

    plugins = index["plugins"]

    def fetch_detail(plugin: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
        namespace = plugin.get("namespace")
        if not isinstance(namespace, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", namespace):
            return None
        detail_url = plugin.get("detail_url")
        if not isinstance(detail_url, str) or not detail_url.startswith("https://"):
            detail_url = f"{base}/plugins/{namespace}.json"
        try:
            detail, _ = http_get_json(detail_url, timeout=8)
            if not isinstance(detail, dict):
                detail = dict(plugin)
        except Exception as exc:  # noqa: BLE001
            print(f"WARN 线上详情获取失败 {namespace}: {exc}", file=sys.stderr)
            detail = dict(plugin)
        return namespace, detail

    # 先为每个插件写入索引兜底详情，再并发拉取线上详情覆盖，保证详情页始终可用
    valid_plugins = [
        plugin
        for plugin in plugins
        if isinstance(plugin.get("namespace"), str)
        and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", plugin["namespace"])
    ]
    for plugin in valid_plugins:
        (details_dir / f"{plugin['namespace']}.json").write_text(
            _dumps_pretty(plugin), encoding="utf-8", newline="\n"
        )

    executor = ThreadPoolExecutor(max_workers=12)
    futures = [executor.submit(fetch_detail, plugin) for plugin in valid_plugins]
    try:
        for future in as_completed(futures, timeout=25):
            result = future.result()
            if result is None:
                continue
            namespace, detail = result
            (details_dir / f"{namespace}.json").write_text(
                _dumps_pretty(detail), encoding="utf-8", newline="\n"
            )
    except FuturesTimeoutError:
        print("WARN 线上详情快照拉取超时，部分详情使用索引兜底数据", file=sys.stderr)
    finally:
        executor.shutdown(wait=False, cancel_futures=True)

    bundles = index.get("bundles") if isinstance(index.get("bundles"), list) else []
    valid_bundles = [
        bundle
        for bundle in bundles
        if isinstance(bundle, dict)
        and isinstance(bundle.get("bundle_id"), str)
        and re.fullmatch(r"[a-z0-9][a-z0-9-]{1,47}", bundle["bundle_id"])
    ]

    def fallback_bundle_detail(bundle: dict[str, Any]) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "bundle_id": bundle["bundle_id"],
            "name": bundle.get("name") or bundle["bundle_id"],
            "summary": bundle.get("summary") or "",
            "description": "",
            "tags": bundle.get("tags") if isinstance(bundle.get("tags"), list) else [],
            "maintainers": [],
            "links": {"homepage": "", "repository": "", "docs": ""},
            "plugins": bundle.get("plugins") if isinstance(bundle.get("plugins"), list) else [],
            "generated_at": index.get("generated_at") or "",
        }

    for bundle in valid_bundles:
        (bundles_dir / f"{bundle['bundle_id']}.json").write_text(
            _dumps_pretty(fallback_bundle_detail(bundle)), encoding="utf-8", newline="\n"
        )

    if valid_bundles:
        bundle_executor = ThreadPoolExecutor(max_workers=min(6, len(valid_bundles)))

        def fetch_bundle_detail(bundle: dict[str, Any]) -> tuple[str, dict[str, Any]]:
            bundle_id = bundle["bundle_id"]
            try:
                detail, _ = http_get_json(f"{base}/bundles/{bundle_id}.json", timeout=8)
                if not isinstance(detail, dict):
                    detail = fallback_bundle_detail(bundle)
            except Exception as exc:  # noqa: BLE001
                print(f"WARN 线上组合包详情获取失败 {bundle_id}: {exc}", file=sys.stderr)
                detail = fallback_bundle_detail(bundle)
            return bundle_id, detail

        bundle_futures = [
            bundle_executor.submit(fetch_bundle_detail, bundle) for bundle in valid_bundles
        ]
        index_changed = False
        try:
            for future in as_completed(bundle_futures, timeout=15):
                bundle_id, detail = future.result()
                (bundles_dir / f"{bundle_id}.json").write_text(
                    _dumps_pretty(detail), encoding="utf-8", newline="\n"
                )
                summary = next(
                    (bundle for bundle in valid_bundles if bundle["bundle_id"] == bundle_id),
                    None,
                )
                if (
                    summary is not None
                    and not summary.get("maintainers")
                    and isinstance(detail.get("maintainers"), list)
                ):
                    summary["maintainers"] = detail["maintainers"]
                    index_changed = True
        except FuturesTimeoutError:
            print("WARN 线上组合包详情快照拉取超时，使用兜底数据", file=sys.stderr)
        finally:
            bundle_executor.shutdown(wait=False, cancel_futures=True)
        if index_changed:
            index_text = _dumps_pretty(index)
            (feed_dir / "index.html").write_text(index_text, encoding="utf-8", newline="\n")
            (dist_dir / "api" / "v1" / "index.html").write_text(
                index_text, encoding="utf-8", newline="\n"
            )

    mirrors_src = root / "config" / "mirrors.json"
    if mirrors_src.is_file():
        shutil.copyfile(mirrors_src, feed_dir / "mirrors.json")

    schemas_src = root / "schemas"
    if schemas_src.is_dir():
        schemas_dst = feed_dir / "schemas"
        schemas_dst.mkdir(parents=True, exist_ok=True)
        for schema_file in sorted(schemas_src.glob("*.schema.json")):
            shutil.copyfile(schema_file, schemas_dst / schema_file.name)


def build_frontend(root: Path) -> None:
    """执行 site/ 下的 Vite + React 生产构建（npm run build）。"""
    site_dir = root / "site"
    if not (site_dir / "package.json").is_file():
        raise RuntimeError(f"缺少前端项目: {site_dir / 'package.json'}")
    if not (site_dir / "node_modules").is_dir():
        raise RuntimeError("未找到 site/node_modules，请先在 site/ 目录执行 npm install")
    npm = shutil.which("npm")
    if not npm:
        raise RuntimeError("未找到 npm，请先安装 Node.js")
    result = subprocess.run([npm, "run", "build"], cwd=str(site_dir))
    if result.returncode != 0:
        raise RuntimeError("前端构建失败（npm run build）")


def _copy_frontend_dist(frontend_dist: Path, dist_dir: Path) -> None:
    if not (frontend_dist / "index.html").is_file():
        raise RuntimeError(
            f"缺少前端构建产物: {frontend_dist / 'index.html'}，请先在 site/ 运行 npm install && npm run build"
        )
    for src in sorted(frontend_dist.rglob("*")):
        rel = src.relative_to(frontend_dist)
        target = dist_dir / rel
        if src.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, target)


def build_preview_dist(
    root: Path,
    dist_dir: Path,
    data_mode: str = "demo",
    frontend_dist: Path | None = None,
) -> Path:
    """生成预览用静态目录（复用正式构建布局），返回 dist 目录。"""
    root = root.resolve()
    dist_dir = dist_dir.resolve()
    if dist_dir.exists():
        shutil.rmtree(dist_dir)
    dist_dir.mkdir(parents=True, exist_ok=True)

    if data_mode == "real":
        from build_index import build_index

        build_index(root=root, dist_dir=dist_dir)
        return dist_dir

    frontend_dir = Path(frontend_dist).resolve() if frontend_dist else root / "site" / "dist"
    _copy_frontend_dist(frontend_dir, dist_dir)
    if data_mode == "live":
        _write_live_feed(root, dist_dir)
    else:
        _write_demo_feed(root, dist_dir)
    return dist_dir


class PreviewHandler(http.server.SimpleHTTPRequestHandler):
    def guess_type(self, path: str) -> str:
        content_type = super().guess_type(path)
        if content_type.startswith("text/") or content_type == "application/json":
            return f"{content_type}; charset=utf-8"
        return content_type

    def end_headers(self) -> None:  # noqa: D401
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        sys.stdout.write("[preview] %s - %s\n" % (self.address_string(), format % args))
        sys.stdout.flush()


def create_server(dist_dir: Path, host: str = "127.0.0.1", port: int = 8000) -> http.server.ThreadingHTTPServer:
    handler = partial(PreviewHandler, directory=str(dist_dir))
    return http.server.ThreadingHTTPServer((host, port), handler)


def serve(dist_dir: Path, host: str = "127.0.0.1", port: int = 8000) -> None:
    server = create_server(dist_dir, host=host, port=port)
    actual_port = server.server_address[1]
    print(f"预览站点已启动： http://{host}:{actual_port}/")
    print(f"静态目录： {dist_dir}")
    print("按 Ctrl+C 停止预览。")
    sys.stdout.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n正在停止预览服务…")
    finally:
        server.server_close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="本地预览 OlivOS 插件市场 SPA")
    parser.add_argument("--root", default=str(ROOT), help="市场仓库根目录")
    parser.add_argument("--data", choices=["live", "demo", "real"], default="live", help="预览数据来源")
    parser.add_argument("--dist-dir", default=None, help="预览构建目录（默认 <root>/.preview/dist）")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--frontend-dist", default=None, help="前端构建产物目录（默认 <root>/site/dist）")
    parser.add_argument(
        "--skip-frontend-build",
        action="store_true",
        help="不自动执行 npm run build，直接使用已有 site/dist",
    )
    parser.add_argument("--build-only", action="store_true", help="只生成预览目录，不启动 HTTP 服务")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    dist_dir = Path(args.dist_dir).resolve() if args.dist_dir else root / ".preview" / "dist"
    try:
        if not args.skip_frontend_build and not args.frontend_dist:
            build_frontend(root)
        build_preview_dist(
            root,
            dist_dir,
            data_mode=args.data,
            frontend_dist=args.frontend_dist,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR 生成预览站点失败: {exc}", file=sys.stderr)
        return 1
    if args.build_only:
        print(f"预览目录已生成: {dist_dir}")
        return 0
    try:
        serve(dist_dir, host=args.host, port=args.port)
    except OSError as exc:
        print(f"ERROR 启动预览服务失败（端口 {args.port} 可能被占用）: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
