#!/usr/bin/env python3
"""每日防篡改巡检：检查已发布插件市场聚合索引中 active 插件的资产可达性与 SHA-256。

输出 JSON 报告；失败项供 GitHub Actions 创建 security-alert Issue。
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from http_util import HttpError, download_to_path, http_get_json  # noqa: E402
from market_registry import ROOT, load_json_file  # noqa: E402
from opk_scan import MAX_OPK_BYTES  # noqa: E402


def _load_index(index_path: str | None, index_url: str | None, timeout: float) -> dict[str, Any]:
    if index_path:
        data = load_json_file(index_path)
    else:
        assert index_url is not None
        data, _ = http_get_json(index_url, timeout=timeout)
    if not isinstance(data, dict):
        raise ValueError("聚合索引顶层必须是 JSON 对象")
    return data


def check_one(plugin: dict[str, Any], timeout: float) -> dict[str, Any]:
    ns = plugin.get("namespace")
    latest = plugin.get("latest") or {}
    asset = latest.get("asset") or {}
    url = asset.get("origin_url")
    expected_sha = asset.get("sha256")
    expected_size = asset.get("size")
    base: dict[str, Any] = {
        "namespace": ns,
        "version": latest.get("version"),
        "tag": latest.get("tag"),
        "url": url,
        "expected_sha256": expected_sha,
        "expected_size": expected_size,
        "ok": False,
        "reason": "",
        "actual_sha256": None,
        "actual_size": None,
    }
    if not url:
        base["reason"] = "缺少 origin_url"
        return base
    try:
        with tempfile.TemporaryDirectory(prefix="opk-health-") as tmp:
            dest = Path(tmp) / f"{ns}.opk"
            info = download_to_path(
                url,
                dest,
                max_bytes=MAX_OPK_BYTES,
                timeout=timeout,
            )
    except HttpError as exc:
        base["reason"] = f"下载失败: {exc}"
        return base
    base["actual_sha256"] = info["sha256"]
    base["actual_size"] = info["size"]
    if expected_size is not None and info["size"] != expected_size:
        base["reason"] = f"体积不一致（期望 {expected_size}，实际 {info['size']}）"
        return base
    if expected_sha and info["sha256"] != expected_sha:
        base["reason"] = f"SHA-256 不一致（期望 {expected_sha}，实际 {info['sha256']}）"
        return base
    base["ok"] = True
    return base


def run_health_check(index_data: dict[str, Any], *, timeout: float, workers: int = 4) -> dict[str, Any]:
    plugins = index_data.get("plugins")
    if not isinstance(plugins, list):
        raise ValueError("聚合索引缺少 plugins 数组")
    targets = [
        p
        for p in plugins
        if isinstance(p, dict) and p.get("status") == "active" and isinstance(p.get("latest"), dict)
    ]
    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [pool.submit(check_one, p, timeout) for p in targets]
        for future in futures:
            results.append(future.result())
    failures = [r for r in results if not r["ok"]]
    return {
        "ok": not failures,
        "generated_at": index_data.get("generated_at"),
        "checked": len(results),
        "failed": len(failures),
        "failures": failures,
        "results": results,
    }


def build_markdown(report: dict[str, Any]) -> str:
    lines = [
        "## 插件市场资产完整性巡检",
        "",
        f"- 检查时间基准索引：`{report.get('generated_at')}`",
        f"- 检查插件数：{report.get('checked')}，异常：{report.get('failed')}",
        "",
    ]
    if report["failures"]:
        lines.append("### 异常项")
        for item in report["failures"]:
            lines.append(
                f"- `{item['namespace']}` ({item.get('tag') or item.get('version')}): {item['reason']}"
                f" — {item.get('url')}"
            )
    else:
        lines.append("所有 active 插件资产均通过可达性与 SHA-256 校验。")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OlivOS 插件市场每日防篡改巡检")
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--index-path", help="本地聚合索引路径（默认 dist/api/v1/feed/index.html）")
    parser.add_argument("--index-url", help="远端聚合索引地址（与 --index-path 二选一）")
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--markdown", action="store_true")
    args = parser.parse_args(argv)

    root = Path(args.root)
    if not args.index_url and not args.index_path:
        args.index_path = str(root / "dist" / "api" / "v1" / "feed" / "index.html")
    try:
        index_data = _load_index(args.index_path, args.index_url, args.timeout)
        report = run_health_check(index_data, timeout=args.timeout, workers=args.workers)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR 巡检执行失败: {exc}", file=sys.stderr)
        return 2

    if args.markdown:
        print(build_markdown(report))
    elif args.json:
        report["markdown"] = build_markdown(report)
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(build_markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
