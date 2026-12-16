#!/usr/bin/env python3
"""可选：将 dist/ 下的市场索引与官方/指定插件 OPK 同步到腾讯云 COS。

依赖：pip install cos-python-sdk-v5
环境变量：
    COS_SECRET_ID / COS_SECRET_KEY / COS_REGION / COS_BUCKET
    COS_PREFIX（可选，对象键前缀）
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from http_util import HttpError, download_to_path, dumps_pretty  # noqa: E402
from market_registry import ROOT  # noqa: E402
from opk_scan import MAX_OPK_BYTES  # noqa: E402


class CosSyncError(RuntimeError):
    pass


def _load_cos_sdk():
    try:
        from qcloud_cos import CosConfig, CosS3Client  # type: ignore
    except ImportError as exc:  # pragma: no cover - 依赖可选
        raise CosSyncError(
            "缺少依赖 qcloud_cos，请先执行: pip install cos-python-sdk-v5"
        ) from exc
    return CosConfig, CosS3Client


def _cos_settings() -> dict[str, str]:
    values = {
        "secret_id": os.environ.get("COS_SECRET_ID", ""),
        "secret_key": os.environ.get("COS_SECRET_KEY", ""),
        "region": os.environ.get("COS_REGION", ""),
        "bucket": os.environ.get("COS_BUCKET", ""),
        "prefix": os.environ.get("COS_PREFIX", "").strip("/"),
    }
    missing = [k for k in ("secret_id", "secret_key", "region", "bucket") if not values[k]]
    if missing:
        env_names = {
            "secret_id": "COS_SECRET_ID",
            "secret_key": "COS_SECRET_KEY",
            "region": "COS_REGION",
            "bucket": "COS_BUCKET",
        }
        raise CosSyncError("缺少环境变量: " + ", ".join(env_names[m] for m in missing))
    return values


def _object_key(prefix: str, rel: str) -> str:
    rel = rel.lstrip("/")
    return f"{prefix}/{rel}" if prefix else rel


def _direct_url(bucket: str, region: str, key: str) -> str:
    return f"https://{bucket}.cos.{region}.myqcloud.com/{key}"


def sync_dist(
    *,
    root: Path,
    dist_dir: Path,
    with_assets: bool = False,
    extra_namespaces: list[str] | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    settings = _cos_settings()
    bucket = settings["bucket"]
    region = settings["region"]
    prefix = settings["prefix"]
    extra_namespaces = extra_namespaces or []

    feed_dir = dist_dir / "api" / "v1" / "feed"
    if not feed_dir.is_dir():
        # 兼容旧版 dist 根目录布局
        feed_dir = dist_dir
    index_path = feed_dir / "index.html"
    if not index_path.is_file():
        raise CosSyncError(f"缺少构建产物: {index_path}")
    index = json.loads(index_path.read_text(encoding="utf-8"))
    if not isinstance(index, dict) or not isinstance(index.get("plugins"), list):
        raise CosSyncError("聚合索引格式异常")

    uploaded: list[str] = []
    asset_urls: dict[str, str] = {}

    client = None
    if not dry_run:
        CosConfig, CosS3Client = _load_cos_sdk()
        config = CosConfig(Region=region, SecretId=settings["secret_id"], SecretKey=settings["secret_key"], Scheme="https")
        client = CosS3Client(config)

    def upload(local: Path, key: str) -> None:
        uploaded.append(key)
        if dry_run or client is None:
            return
        client.upload_file(Bucket=bucket, LocalFilePath=str(local), Key=key)

    def key_for(path: Path) -> str:
        """按 dist 内相对路径生成 COS 对象键，保持与 Pages 相同的目录布局。"""
        try:
            rel = path.relative_to(dist_dir).as_posix()
        except ValueError:
            rel = path.name
        return _object_key(prefix, rel)

    details_by_ns: dict[str, dict[str, Any]] = {}
    details_dir = feed_dir / "details"
    if details_dir.is_dir():
        for path in sorted(details_dir.glob("*.json")):
            try:
                details_by_ns[path.stem] = json.loads(path.read_text(encoding="utf-8"))
            except ValueError:
                continue

    if with_assets:
        targets: list[dict[str, Any]] = []
        for plugin in index["plugins"]:
            if not isinstance(plugin, dict):
                continue
            ns = plugin.get("namespace")
            if ns in extra_namespaces or plugin.get("trust_tier") == "official":
                targets.append(plugin)

        with tempfile.TemporaryDirectory(prefix="opk-cos-") as tmp:
            for plugin in targets:
                ns = plugin.get("namespace")
                latest = plugin.get("latest") or {}
                asset = latest.get("asset") or {}
                tag = str(latest.get("tag") or "")
                filename = str(asset.get("filename") or f"{ns}.opk")
                origin_url = asset.get("origin_url")
                if not isinstance(origin_url, str) or not origin_url:
                    raise CosSyncError(f"{ns}: 缺少 origin_url，无法同步资产")
                key = _object_key(prefix, f"plugins/{ns}/{tag}/{filename}")
                dest = Path(tmp) / f"{ns}-{filename}"
                try:
                    download_to_path(origin_url, dest, max_bytes=MAX_OPK_BYTES, timeout=180.0)
                except HttpError as exc:
                    raise CosSyncError(f"{ns}: 下载资产失败: {exc}") from exc
                upload(dest, key)
                url = _direct_url(bucket, region, key)
                asset_urls[ns] = url
                direct = asset.setdefault("direct_urls", [])
                if url not in direct:
                    direct.insert(0, url)
                for ver in plugin.get("versions") or []:
                    if isinstance(ver, dict) and ver.get("tag") == tag:
                        v_asset = ver.get("asset")
                        if isinstance(v_asset, dict):
                            v_direct = v_asset.setdefault("direct_urls", [])
                            if url not in v_direct:
                                v_direct.insert(0, url)
                detail = details_by_ns.get(ns)
                if isinstance(detail, dict):
                    d_asset = (detail.get("latest") or {}).get("asset")
                    if isinstance(d_asset, dict):
                        d_direct = d_asset.setdefault("direct_urls", [])
                        if url not in d_direct:
                            d_direct.insert(0, url)
                    for ver in detail.get("versions") or []:
                        if isinstance(ver, dict) and ver.get("tag") == tag:
                            v_asset = ver.get("asset")
                            if isinstance(v_asset, dict):
                                v_direct = v_asset.setdefault("direct_urls", [])
                                if url not in v_direct:
                                    v_direct.insert(0, url)
                    (details_dir / f"{ns}.json").write_text(
                        dumps_pretty(detail), encoding="utf-8", newline="\n"
                    )

        index_text = dumps_pretty(index)
        index_path.write_text(index_text, encoding="utf-8", newline="\n")
        # /api/v1/index.html 与 feed/index.html 保存同一份原始 JSON 数据，保持同步
        twin_index = dist_dir / "api" / "v1" / "index.html"
        if twin_index.is_file() and twin_index.resolve() != index_path.resolve():
            twin_index.write_text(index_text, encoding="utf-8", newline="\n")

    # 上传 JSON 索引类文件（保持 dist 内相对路径，如 api/v1/feed/index.html 与 details/*.json）
    upload(index_path, key_for(index_path))
    mirrors_path = feed_dir / "mirrors.json"
    if mirrors_path.is_file():
        upload(mirrors_path, key_for(mirrors_path))
    if details_dir.is_dir():
        for path in sorted(details_dir.glob("*.json")):
            upload(path, key_for(path))
    schemas_dir = feed_dir / "schemas"
    if schemas_dir.is_dir():
        for path in sorted(schemas_dir.glob("*.json")):
            upload(path, key_for(path))

    return {
        "ok": True,
        "dry_run": dry_run,
        "bucket": bucket,
        "region": region,
        "prefix": prefix,
        "uploaded": uploaded,
        "asset_urls": asset_urls,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="同步 OlivOS 插件市场产物到腾讯云 COS")
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--dist-dir", default=None)
    parser.add_argument("--with-assets", action="store_true", help="同时上传 official 与指定插件的 OPK 资产并回写 direct_urls")
    parser.add_argument("--namespaces", default="", help="额外指定需要上传资产的 namespace（英文逗号分隔）")
    parser.add_argument("--dry-run", action="store_true", help="仅打印将上传的对象，不实际访问 COS")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    dist_dir = Path(args.dist_dir).resolve() if args.dist_dir else root / "dist"
    extra = [part.strip() for part in args.namespaces.split(",") if part.strip()]
    try:
        result = sync_dist(
            root=root,
            dist_dir=dist_dir,
            with_assets=args.with_assets,
            extra_namespaces=extra,
            dry_run=args.dry_run,
        )
    except CosSyncError as exc:
        print(f"ERROR {exc}", file=sys.stderr)
        return 1
    if args.dry_run:
        print(f"[dry-run] 将上传 {len(result['uploaded'])} 个对象到 cos://{result['bucket']}/")
    else:
        print(f"已上传 {len(result['uploaded'])} 个对象到 cos://{result['bucket']}/")
    for key in result["uploaded"]:
        print(f"  - {key}")
    for ns, url in result["asset_urls"].items():
        print(f"ASSET {ns}: {url}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
