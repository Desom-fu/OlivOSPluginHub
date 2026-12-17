#!/usr/bin/env python3
"""聚合构建插件市场站点与索引。

产物（写入 dist/）：
- index.html                        Vite + React 前端构建产物（从 site/dist/ 复制）
- assets/*                          前端静态资源（从 site/dist/ 复制）
- CNAME                             自定义域名文件（site/public/CNAME 经 Vite 复制到 site/dist/）
- api/v1/index.html                 构建期生成，聚合索引原始 JSON 数据（与 api/v1/feed/index.html 相同，服务 /api/v1/ 直连）
- api/v1/feed/index.html            构建期生成，聚合索引原始 JSON 数据（供 /api/v1/feed/ 直接提供）
- api/v1/feed/plugins/<ns>.json     按需加载的插件详情
- api/v1/feed/mirrors.json          公共镜像与探针配置
- api/v1/feed/schemas/*.json        JSON Schema（供 $schema 引用可访问）

说明：GitHub Pages 为静态托管，不支持服务端 HTTP 重定向，因此 /api/v1/ 与 /api/v1/feed/
直接返回相同的原始 JSON 数据，避免依赖仅浏览器生效的前端跳转。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from http_util import (  # noqa: E402
    HttpError,
    download_to_path,
    dumps_pretty,
    github_api_url,
    github_headers,
    github_raw_url,
    http_get_json,
    retry_transient,
    validate_https_url,
)
from market_registry import (  # noqa: E402
    ROOT,
    check_bundle_manifest_compatibility,
    check_dependency_graph,
    discover_bundles,
    discover_entries,
    fetch_manifest,
    load_runtime_whitelist,
    load_schema,
    normalize_bundle_plugin_refs,
    validate_config_files,
)
from opk_scan import MAX_OPK_BYTES, inspect_opk  # noqa: E402
from schema_validation import JsonLoadError, load_json_file, validate as validate_schema  # noqa: E402
from validate_entry import check_python_imports  # noqa: E402

MANIFEST_TIMEOUT = 20.0
ASSET_TIMEOUT = 120.0
TAG_PATTERN_TIMEOUT_SEC = 2.0
_TAG_PATTERN_HELPER = r"""
import json
import re
import sys

payload = json.load(sys.stdin)
try:
    regex = re.compile(payload["pattern"])
except re.error as exc:
    print(json.dumps({"error": f"正则非法: {exc}"}))
    raise SystemExit(0)
print(json.dumps({"matches": [regex.search(tag) is not None for tag in payload["tags"]]}))
"""


def _bounded_tag_matches(pattern: str, tags: list[str],
                         timeout: float = TAG_PATTERN_TIMEOUT_SEC) -> tuple[list[str] | None, str | None]:
    """在子进程中匹配 manifest 的 tag_pattern，超时即终止，避免病态正则拖死定时构建。"""
    if not tags:
        return [], None
    payload = json.dumps({"pattern": pattern, "tags": tags})
    try:
        # 固定 argv 且无 shell；外部输入只通过 stdin 传入子进程，不进入命令行。
        # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
        proc = subprocess.run(
            [sys.executable, "-c", _TAG_PATTERN_HELPER],
            input=payload,
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None, f"release.tag_pattern 在 {timeout:g}s 内未完成匹配（已按超时拒绝）"
    if proc.returncode != 0:
        return None, f"release.tag_pattern 匹配器异常退出 {proc.returncode}: {proc.stderr.strip()[:200]}"
    try:
        result = json.loads(proc.stdout)
    except ValueError:
        return None, "release.tag_pattern 匹配器输出不是 JSON"
    if isinstance(result, dict) and result.get("error"):
        return None, str(result["error"])
    matches = result.get("matches") if isinstance(result, dict) else None
    if not isinstance(matches, list) or len(matches) != len(tags):
        return None, "release.tag_pattern 匹配器输出长度不一致"
    return [tag for tag, ok in zip(tags, matches) if ok], None


class BuildError(RuntimeError):
    def __init__(self, errors: list[str]):
        super().__init__("\n".join(errors))
        self.errors = errors


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(131072), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _resolve_fixture_asset(fixture_dir: Path, ns: str, release: dict[str, Any]) -> Path | None:
    tag = str(release.get("tag", "")).replace("/", "_").replace("\\", "_")
    asset_name = release.get("asset_name") or f"{ns}.opk"
    for candidate in (
        fixture_dir / f"{ns}-{tag}.opk",
        fixture_dir / asset_name,
        fixture_dir / f"{ns}.opk",
    ):
        if candidate.is_file():
            return candidate
    return None


def _raw_file_url(repository: str, manifest_ref: str, rel_path: str) -> str:
    try:
        url = github_raw_url(repository, manifest_ref, rel_path)
        validate_https_url(url)
        return url
    except HttpError:
        return ""


def _is_github_url(url: str) -> bool:
    try:
        host = urlsplit(url).hostname
    except ValueError:
        return False
    return host in ("github.com", "www.github.com")


def _normalize_dependencies(manifest: dict[str, Any], runtime: dict[str, Any]) -> dict[str, Any]:
    deps = manifest.get("dependencies") or {}
    if not isinstance(deps, dict):
        deps = {}

    def _plugin_list(items: Any) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        if not isinstance(items, list):
            return out
        for item in items:
            if not isinstance(item, dict):
                continue
            entry: dict[str, Any] = {"namespace": item["namespace"]}
            for key in ("min_svn", "min_version", "max_svn", "reason"):
                if key in item and item[key] is not None:
                    entry[key] = item[key]
            out.append(entry)
        return out

    conflicts: list[dict[str, Any]] = []
    for item in deps.get("conflicts") or []:
        if isinstance(item, dict) and isinstance(item.get("namespace"), str):
            conflicts.append(
                {"namespace": item["namespace"], "reason": str(item.get("reason") or "")}
            )

    python_deps: list[dict[str, Any]] = []
    for item in deps.get("python") or []:
        if not isinstance(item, dict):
            continue
        package = str(item["package"])
        import_name = str(item.get("import_name") or package)
        whitelisted = runtime["match_import"](import_name) is not None
        python_deps.append(
            {
                "package": package,
                "import_name": import_name,
                "specifier": str(item.get("specifier") or ""),
                "optional": bool(item.get("optional", False)),
                "builtin_expected": bool(item.get("builtin_expected", whitelisted)),
                "reason": str(item.get("reason") or ""),
            }
        )

    return {
        "plugins": _plugin_list(deps.get("plugins")),
        "optional_plugins": _plugin_list(deps.get("optional_plugins")),
        "conflicts": conflicts,
        "python": python_deps,
    }


def _min_olivos_svn(manifest: dict[str, Any], app: dict[str, Any]) -> int:
    compat = manifest.get("compatibility") or {}
    if isinstance(compat, dict) and isinstance(compat.get("min_olivos_svn"), int):
        return int(compat["min_olivos_svn"])
    svn = app.get("compatible_svn")
    return int(svn) if isinstance(svn, int) and not isinstance(svn, bool) else 0


def _max_olivos_svn(manifest: dict[str, Any]) -> int | None:
    compat = manifest.get("compatibility") or {}
    if isinstance(compat, dict) and isinstance(compat.get("max_olivos_svn"), int):
        return int(compat["max_olivos_svn"])
    return None


def _render_direct_urls(entry: dict[str, Any], tag: str, errors: list[str]) -> list[str]:
    override = entry.get("override") or {}
    templates = override.get("direct_mirrors") if isinstance(override, dict) else None
    urls: list[str] = []
    if not isinstance(templates, list):
        return urls
    for template in templates:
        if not isinstance(template, str):
            continue
        url = template.replace("{tag}", tag)
        try:
            validate_https_url(url)
        except HttpError as exc:
            errors.append(f"override.direct_mirrors 模板渲染后非法（{template}）: {exc}")
            continue
        urls.append(url)
    return urls


def _build_asset(
    release: dict[str, Any],
    processed: dict[str, Any],
    entry: dict[str, Any],
    errors: list[str],
) -> dict[str, Any]:
    asset_name = str(release.get("asset_name"))
    tag = str(release.get("tag"))
    allow_proxy = _is_github_url(str(entry.get("repository", ""))) and _is_github_url(
        str(release.get("download_url", ""))
    )
    return {
        "filename": asset_name,
        "size": processed["size"],
        "sha256": processed["sha256"],
        "origin_url": release["download_url"],
        "direct_urls": _render_direct_urls(entry, tag, errors),
        "allow_proxy_rewrite": allow_proxy,
    }


def _process_release(
    rel: dict[str, Any],
    *,
    ns: str,
    manifest: dict[str, Any],
    runtime: dict[str, Any],
    dep_namespaces: set[str],
    asset_fixture_dir: str | None,
    offline: bool,
    work_dir: Path,
    index: int,
    timeout: float,
    errors: list[str],
    warnings: list[str],
) -> dict[str, Any] | None:
    asset_name = rel.get("asset_name") or f"{ns}.opk"
    tag = str(rel.get("tag", "unknown"))
    local_path: Path | None = None
    if asset_fixture_dir:
        fixture = _resolve_fixture_asset(Path(asset_fixture_dir), ns, rel)
        if fixture is None:
            errors.append(f"{ns}: 缺少本地资产 fixture（{tag}）")
            return None
        local_path = fixture
    elif offline:
        errors.append(f"{ns}: 离线构建需要提供 --asset-fixture-dir（缺少 {tag} 资产）")
        return None
    else:
        local_path = work_dir / f"{index}-{asset_name}"
        try:
            retry_transient(lambda: download_to_path(
                rel["download_url"],
                local_path,
                max_bytes=MAX_OPK_BYTES,
                timeout=timeout,
            ))
        except (HttpError, TimeoutError) as exc:
            errors.append(f"{ns}: 下载 OPK 失败（{tag}）: {exc}")
            return None

    actual_sha = _sha256_file(local_path)
    actual_size = local_path.stat().st_size
    declared_sha = rel.get("sha256")
    if declared_sha and actual_sha != declared_sha:
        errors.append(
            f"{ns}: OPK SHA-256 与声明不一致（{tag}）: 声明 {declared_sha}，实际 {actual_sha}"
        )
    declared_size = rel.get("size")
    if isinstance(declared_size, int) and not isinstance(declared_size, bool) and actual_size != declared_size:
        errors.append(
            f"{ns}: OPK 体积与声明不一致（{tag}）: 声明 {declared_size}，实际 {actual_size}"
        )
    digest = rel.get("_github_digest")
    if isinstance(digest, str) and digest.startswith("sha256:"):
        if digest[len("sha256:") :] != actual_sha:
            errors.append(f"{ns}: OPK SHA-256 与 GitHub Release digest 不一致（{tag}）")

    inspection = inspect_opk(
        local_path,
        filename=asset_name,
        expected_namespace=ns,
        require_exact_filename=True,
        dependency_namespaces=dep_namespaces,
    )
    for err in inspection["errors"]:
        errors.append(f"{ns}: OPK（{tag}）: {err}")
    for warn in inspection["warnings"]:
        warnings.append(f"{ns}: OPK（{tag}）: {warn}")
    if manifest is not None and isinstance(manifest, dict):
        check_python_imports(inspection, manifest, runtime, errors, warnings)

    app = inspection.get("app") or {}
    version = rel.get("version")
    svn = rel.get("svn")
    if app:
        if version is not None and app.get("version") != version:
            errors.append(
                f"{ns}: app.json version ({app.get('version')}) 与 release 声明 ({version}) 不一致"
            )
        if svn is not None and app.get("svn") != svn:
            errors.append(
                f"{ns}: app.json svn ({app.get('svn')}) 与 release 声明 ({svn}) 不一致"
            )
        if version is None:
            version = app.get("version")
        if svn is None:
            svn = app.get("svn")

    if not isinstance(version, str) or not version:
        errors.append(f"{ns}: 无法确定 {tag} 的 version")
        version = version if isinstance(version, str) else tag
    if not isinstance(svn, int) or isinstance(svn, bool):
        errors.append(f"{ns}: 无法确定 {tag} 的 svn")
        svn = 0

    return {
        "rel": rel,
        "sha256": actual_sha,
        "size": actual_size,
        "inspection": inspection,
        "app": app,
        "version": version,
        "svn": svn,
    }


def _fetch_auto_releases(
    entry: dict[str, Any],
    manifest: dict[str, Any],
    *,
    offline: bool,
    timeout: float,
    errors: list[str],
    warnings: list[str],
) -> list[dict[str, Any]]:
    ns = entry.get("namespace")
    auto = entry.get("auto_release") or {}
    asset_name = auto.get("asset_name") or f"{ns}.opk"
    include_pre = bool(auto.get("include_prerelease", False))
    keep_history = auto.get("keep_history", 3)
    if not isinstance(keep_history, int) or isinstance(keep_history, bool) or keep_history < 1:
        keep_history = 3

    tag_pattern = (manifest.get("release") or {}).get("tag_pattern")
    if offline:
        errors.append(f"{ns}: auto_release 模式需要访问 GitHub API，离线构建不支持")
        return []

    try:
        url = github_api_url(entry["repository"], "releases?per_page=50")
        data, _ = retry_transient(
            lambda: http_get_json(url, headers=github_headers(), timeout=timeout)
        )
    except (HttpError, TimeoutError) as exc:
        errors.append(f"{ns}: 获取 GitHub Releases 失败: {exc}")
        return []
    if not isinstance(data, list):
        errors.append(f"{ns}: GitHub Releases API 返回格式异常")
        return []

    matched_tags: set[str] | None = None
    if isinstance(tag_pattern, str) and tag_pattern:
        candidate_tags: list[str] = []
        for rel in data:
            if not isinstance(rel, dict):
                continue
            candidate_tag = rel.get("tag_name")
            if isinstance(candidate_tag, str) and candidate_tag:
                candidate_tags.append(candidate_tag)
        matched, match_error = _bounded_tag_matches(tag_pattern, candidate_tags)
        if match_error:
            # 只跳过该 auto_release 插件，不阻断整个市场索引的发布。
            warnings.append(f"{ns}: manifest {match_error}；跳过该插件的 auto_release 同步")
            return []
        matched_tags = set(matched or [])

    releases: list[dict[str, Any]] = []
    for rel in data:
        if not isinstance(rel, dict):
            continue
        if rel.get("draft"):
            continue
        is_pre = bool(rel.get("prerelease"))
        if is_pre and not include_pre:
            continue
        tag = rel.get("tag_name")
        if not isinstance(tag, str) or not tag:
            continue
        if matched_tags is not None and tag not in matched_tags:
            continue
        assets = rel.get("assets") or []
        asset = None
        for candidate in assets:
            if isinstance(candidate, dict) and candidate.get("name") == asset_name:
                asset = candidate
                break
        if asset is None:
            continue
        download_url = asset.get("browser_download_url")
        try:
            validate_https_url(download_url)
        except HttpError as exc:
            errors.append(f"{ns}: Release {tag} 资产地址非法: {exc}")
            continue
        record: dict[str, Any] = {
            "channel": "beta" if is_pre else "stable",
            "tag": tag,
            "version": None,
            "svn": None,
            "asset_name": asset_name,
            "download_url": download_url,
            "sha256": None,
            "size": asset.get("size") if isinstance(asset.get("size"), int) else None,
            "changelog": (rel.get("body") or "")[:4000] if isinstance(rel.get("body"), str) else "",
        }
        published_at = rel.get("published_at")
        if isinstance(published_at, str) and "T" in published_at:
            record["published_at"] = published_at
        digest = asset.get("digest")
        if isinstance(digest, str):
            record["_github_digest"] = digest
        releases.append(record)
        if len(releases) >= keep_history:
            break

    if not releases:
        errors.append(f"{ns}: 未找到可用于 {asset_name} 的 Release 资产")
    return releases


def _build_plugin(
    entry: dict[str, Any],
    manifest: dict[str, Any],
    *,
    entry_record: dict[str, Any],
    runtime: dict[str, Any],
    source: dict[str, Any],
    schemas: dict[str, Any],
    public_base_url: str,
    offline: bool,
    manifest_dir: str | None,
    asset_fixture_dir: str | None,
    work_dir: Path,
    timeout_manifest: float,
    timeout_asset: float,
    now_iso: str,
    errors: list[str],
    warnings: list[str],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]] | None:
    ns = entry_record["dir_namespace"]

    sync_policy = entry.get("sync_policy")
    if sync_policy == "pinned":
        raw_releases = entry.get("releases") or []
        if not isinstance(raw_releases, list) or not raw_releases:
            errors.append(f"{ns}: pinned 模式至少需要一条 releases 记录")
            return None
        releases: list[dict[str, Any]] = [r for r in raw_releases if isinstance(r, dict)]
    elif sync_policy == "auto_release":
        releases = _fetch_auto_releases(
            entry, manifest, offline=offline, timeout=timeout_manifest,
            errors=errors, warnings=warnings,
        )
        if not releases:
            return None
    else:
        errors.append(f"{ns}: 不支持的 sync_policy: {sync_policy!r}")
        return None

    dep_namespaces: set[str] = set()
    d = manifest.get("dependencies") or {}
    if isinstance(d, dict):
        for key in ("plugins", "optional_plugins"):
            for item in d.get(key) or []:
                if isinstance(item, dict) and isinstance(item.get("namespace"), str):
                    dep_namespaces.add(item["namespace"])

    processed_list: list[dict[str, Any]] = []
    for idx, rel in enumerate(releases):
        processed = _process_release(
            rel,
            ns=ns,
            manifest=manifest,
            runtime=runtime,
            dep_namespaces=dep_namespaces,
            asset_fixture_dir=asset_fixture_dir,
            offline=offline,
            work_dir=work_dir,
            index=idx,
            timeout=timeout_asset,
            errors=errors,
            warnings=warnings,
        )
        if processed is not None:
            processed_list.append(processed)

    if not processed_list:
        return None

    default_channel = entry.get("default_channel") or "stable"
    latest_processed = next(
        (p for p in processed_list if p["rel"].get("channel") == default_channel),
        processed_list[0],
    )

    repository = str(manifest.get("repository") or entry.get("repository"))
    manifest_ref = str(entry.get("manifest_ref") or "main")
    links = {
        "homepage": str(manifest.get("homepage") or repository),
        "repository": repository,
        "docs": str(manifest.get("docs") or ""),
        "issues": str(manifest.get("issues") or ""),
        "forum": str(manifest.get("forum_url") or ""),
    }
    icon_rel = manifest.get("icon")
    icon_url = _raw_file_url(repository, manifest_ref, icon_rel) if isinstance(icon_rel, str) else ""
    screenshots: list[str] = []
    raw_screens = manifest.get("screenshots") or []
    if isinstance(raw_screens, list):
        for item in raw_screens:
            if isinstance(item, str):
                url = _raw_file_url(repository, manifest_ref, item)
                if url:
                    screenshots.append(url)

    def _version_info(processed: dict[str, Any]) -> dict[str, Any]:
        rel = processed["rel"]
        app = processed["app"] or {}
        item: dict[str, Any] = {
            "channel": rel.get("channel") or "stable",
            "version": processed["version"],
            "svn": processed["svn"],
            "tag": str(rel.get("tag")),
            "min_olivos_svn": _min_olivos_svn(manifest, app),
            "asset": _build_asset(rel, processed, entry, errors),
        }
        published_at = rel.get("published_at")
        if isinstance(published_at, str) and "T" in published_at:
            item["published_at"] = published_at
        if isinstance(app.get("compatible_svn"), int):
            item["compatible_svn"] = app["compatible_svn"]
        max_svn = _max_olivos_svn(manifest)
        if max_svn is not None:
            item["max_olivos_svn"] = max_svn
        changelog = rel.get("changelog")
        if isinstance(changelog, str) and changelog:
            item["changelog"] = changelog
        return item

    versions = [_version_info(p) for p in processed_list]

    latest_rel = latest_processed["rel"]
    latest_app = latest_processed["app"] or {}
    latest_inspection = latest_processed["inspection"]
    compat = manifest.get("compatibility") or {}
    if not isinstance(compat, dict):
        compat = {}
    audit = {
        "has_binaries": bool(latest_inspection.get("binary_files")),
        "binary_files": list(latest_inspection.get("binary_files") or []),
        "checked_at": latest_inspection["audit"]["checked_at"],
        "ci_passed": bool(latest_inspection["ok"]),
    }
    latest: dict[str, Any] = {
        "channel": latest_rel.get("channel") or "stable",
        "version": latest_processed["version"],
        "svn": latest_processed["svn"],
        "tag": str(latest_rel.get("tag")),
        "min_olivos_svn": _min_olivos_svn(manifest, latest_app),
        "asset": _build_asset(latest_rel, latest_processed, entry, errors),
        "dependencies": _normalize_dependencies(manifest, runtime),
        "audit": audit,
        "min_olivos_version": str(compat.get("min_olivos_version") or ""),
        "max_olivos_svn": _max_olivos_svn(manifest),
        "priority": int(latest_app.get("priority") or 0),
        "message_mode": str(latest_app.get("message_mode") or ""),
        "support": list(latest_app.get("support") or []),
        "features": latest_app.get("features")
        or {"has_webui": False, "has_menu": False, "has_schedule": False},
    }
    published_at = latest_rel.get("published_at")
    if isinstance(published_at, str) and "T" in published_at:
        latest["published_at"] = published_at
    if isinstance(latest_app.get("compatible_svn"), int):
        latest["compatible_svn"] = latest_app["compatible_svn"]

    summary = str(manifest.get("summary") or latest_app.get("info") or ns)
    author = str(latest_app.get("author") or ns)
    name = str(latest_app.get("name") or ns)
    description = str(manifest.get("description") or latest_app.get("info") or summary)

    detail_url = f"{public_base_url.rstrip('/')}/plugins/{ns}.json"
    plugin_summary: dict[str, Any] = {
        "namespace": ns,
        "name": name,
        "author": author,
        "summary": summary,
        "category": str(manifest.get("category") or "other"),
        "tags": list(manifest.get("tags") or []),
        "license": str(manifest.get("license") or "Proprietary"),
        "trust_tier": entry.get("trust_tier"),
        "status": entry.get("status"),
        "status_reason": str(entry.get("status_reason") or ""),
        "icon_url": icon_url,
        "links": links,
        "detail_url": detail_url,
        "latest": latest,
        "versions": versions,
    }

    maintainers = manifest.get("maintainers")
    if not isinstance(maintainers, list) or not maintainers:
        maintainers = [{"name": author}]
    detail: dict[str, Any] = {
        "schema_version": 1,
        "namespace": ns,
        "name": name,
        "author": author,
        "summary": summary,
        "description": description,
        "category": plugin_summary["category"],
        "tags": plugin_summary["tags"],
        "license": plugin_summary["license"],
        "trust_tier": plugin_summary["trust_tier"],
        "status": plugin_summary["status"],
        "status_reason": plugin_summary["status_reason"],
        "icon_url": icon_url,
        "links": links,
        "maintainers": maintainers,
        "screenshots": screenshots,
        "generated_at": now_iso,
        "latest": latest,
        "versions": versions,
    }

    # 最终按 schema 二次确认（含 latest/versions 结构）
    for err in validate_schema(plugin_summary, schemas["market-index"]["$defs"]["pluginSummary"], schemas["market-index"]):
        errors.append(f"{ns}: index 条目不符合 schema: {err}")
    return plugin_summary, detail, latest_inspection


def _build_bundle(
    record: dict[str, Any],
    *,
    bundle_id: str,
    schemas: dict[str, Any],
    plugin_entries: dict[str, dict[str, Any]],
    manifests_by_namespace: dict[str, dict[str, Any]],
    public_base_url: str,
    now_iso: str,
    errors: list[str],
    warnings: list[str],
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    if record["errors"]:
        errors.extend(f"组合包 {bundle_id}: {err}" for err in record["errors"])
        return None
    entry = record["data"]
    if not isinstance(entry, dict):
        errors.append(f"组合包 {bundle_id}: entry.json 顶层必须是对象")
        return None

    for err in validate_schema(entry, schemas["bundle-entry"]):
        errors.append(f"组合包 {bundle_id}: entry schema: {err}")
    if entry.get("bundle_id") != bundle_id:
        errors.append(
            f"组合包 {bundle_id}: entry.json bundle_id ({entry.get('bundle_id')!r}) 与目录名不一致"
        )

    refs = normalize_bundle_plugin_refs(entry.get("plugins"))
    seen_members: dict[str, str] = {}
    member_names: set[str] = set()
    for ref in refs:
        ns = ref["namespace"]
        folded = ns.casefold()
        if folded in seen_members:
            errors.append(
                f"组合包 {bundle_id}: 成员 {ns} 重复（与 {seen_members[folded]} 重复）"
            )
        else:
            seen_members[folded] = ns
        member_names.add(ns)

    for ref in refs:
        ns = ref["namespace"]
        plugin_record = plugin_entries.get(ns)
        if plugin_record is None:
            errors.append(f"组合包 {bundle_id}: 成员插件 {ns} 未在市场仓库中登记")
            continue
        entry_data = plugin_record.get("data")
        status = entry_data.get("status") if isinstance(entry_data, dict) else None
        if status in ("blocked", "unlisted"):
            errors.append(f"组合包 {bundle_id}: 成员插件 {ns} 当前状态为 {status}，不能加入组合包")
        elif status == "deprecated":
            warnings.append(f"组合包 {bundle_id}: 成员插件 {ns} 当前状态为 deprecated")

    manifest_members = {ns for ns in member_names if ns in plugin_entries}
    if manifest_members:
        errors.extend(
            check_bundle_manifest_compatibility(
                bundle_id, manifest_members, manifests_by_namespace
            )
        )

    entry_tags = entry.get("tags")
    tags = [str(tag) for tag in entry_tags] if isinstance(entry_tags, list) else []
    links_raw = entry.get("links") if isinstance(entry.get("links"), dict) else {}
    links = {
        key: str(links_raw.get(key) or "")
        for key in ("homepage", "repository", "docs")
    }
    maintainers = (
        entry.get("maintainers") if isinstance(entry.get("maintainers"), list) else []
    )
    name = str(entry.get("name") or bundle_id)
    summary_text = str(entry.get("summary") or "")
    detail_url = f"{public_base_url.rstrip('/')}/bundles/{bundle_id}.json"
    bundle_summary = {
        "bundle_id": bundle_id,
        "name": name,
        "summary": summary_text,
        "tags": tags,
        "maintainers": maintainers,
        "plugins": refs,
        "detail_url": detail_url,
    }
    bundle_detail = {
        "schema_version": 1,
        "bundle_id": bundle_id,
        "name": name,
        "summary": summary_text,
        "description": str(entry.get("description") or ""),
        "tags": tags,
        "maintainers": maintainers,
        "links": links,
        "plugins": refs,
        "generated_at": now_iso,
    }
    for err in validate_schema(
        bundle_summary,
        schemas["market-index"]["$defs"]["bundleSummary"],
        schemas["market-index"],
    ):
        errors.append(f"组合包 {bundle_id}: index 条目不符合 schema: {err}")
    for err in validate_schema(
        bundle_detail,
        schemas["market-index"]["$defs"]["bundleDetail"],
        schemas["market-index"],
    ):
        errors.append(f"组合包 {bundle_id}: 详情不符合 schema: {err}")
    return bundle_summary, bundle_detail


def build_index(
    *,
    root: Path,
    dist_dir: Path,
    public_base_url: str | None = None,
    offline: bool = False,
    manifest_dir: str | None = None,
    asset_fixture_dir: str | None = None,
    now_iso: str | None = None,
    timeout_manifest: float = MANIFEST_TIMEOUT,
    timeout_asset: float = ASSET_TIMEOUT,
) -> dict[str, Any]:
    errors: list[str] = list(validate_config_files(root))
    warnings: list[str] = []

    source = load_json_file(root / "config" / "source.json")
    public_base = (public_base_url or source.get("site_url") or "").rstrip("/")
    if not public_base.startswith("https://"):
        errors.append("public_base_url / config/source.json site_url 必须是 https:// 地址")

    schemas = {
        "plugin-manifest": load_schema(root, "plugin-manifest.schema.json"),
        "registry-entry": load_schema(root, "registry-entry.schema.json"),
        "bundle-entry": load_schema(root, "bundle-entry.schema.json"),
        "market-index": load_schema(root, "market-index.schema.json"),
        "mirrors": load_schema(root, "mirrors.schema.json"),
    }
    runtime = load_runtime_whitelist(root)
    entries = discover_entries(root)
    now = now_iso or _utc_now_iso()

    plugins: list[dict[str, Any]] = []
    details: list[dict[str, Any]] = []
    manifests_by_ns: dict[str, dict[str, Any]] = {}
    known_namespaces: set[str] = set()
    latest_svn_by_ns: dict[str, int] = {}
    seen_ns: set[str] = set()

    with tempfile.TemporaryDirectory(prefix="opk-build-") as tmp:
        work_dir = Path(tmp)
        for record in entries:
            ns = record["dir_namespace"]
            if record["errors"]:
                errors.extend(f"{ns}: {e}" for e in record["errors"])
                continue
            entry = record["data"]
            if not isinstance(entry, dict):
                errors.append(f"{ns}: entry.json 顶层必须是对象")
                continue
            known_namespaces.add(ns)
            if ns.casefold() in seen_ns:
                errors.append(f"{ns}: namespace 大小写冲突")
            seen_ns.add(ns.casefold())

            for err in validate_schema(entry, schemas["registry-entry"]):
                errors.append(f"{ns}: entry schema: {err}")
            if entry.get("namespace") != ns:
                errors.append(f"{ns}: entry.json namespace 与目录名不一致")

            if entry.get("sync_policy") == "pinned":
                rels = entry.get("releases") or []
                if isinstance(rels, list) and rels and isinstance(rels[0], dict):
                    svn = rels[0].get("svn")
                    if isinstance(svn, int) and not isinstance(svn, bool):
                        latest_svn_by_ns[ns] = svn

            manifest, m_errors = fetch_manifest(
                entry,
                offline=offline,
                manifest_dir=manifest_dir,
                timeout=timeout_manifest,
            )
            if m_errors:
                errors.extend(f"{ns}: {e}" for e in m_errors)
                continue
            assert manifest is not None
            for err in validate_schema(manifest, schemas["plugin-manifest"]):
                errors.append(f"{ns}: manifest schema: {err}")
            if manifest.get("namespace") != ns:
                errors.append(f"{ns}: manifest namespace 与目录名不一致")
            manifests_by_ns[ns] = manifest

            built = _build_plugin(
                entry,
                manifest,
                entry_record=record,
                runtime=runtime,
                source=source,
                schemas=schemas,
                public_base_url=public_base,
                offline=offline,
                manifest_dir=manifest_dir,
                asset_fixture_dir=asset_fixture_dir,
                work_dir=work_dir,
                timeout_manifest=timeout_manifest,
                timeout_asset=timeout_asset,
                now_iso=now,
                errors=errors,
                warnings=warnings,
            )
            if built is None:
                continue
            summary, detail, _inspection = built
            plugins.append(summary)
            details.append(detail)

    graph_errors, graph_warnings = check_dependency_graph(
        manifests_by_ns, known_namespaces, latest_svn_by_ns
    )
    errors.extend(graph_errors)
    warnings.extend(graph_warnings)

    plugins.sort(key=lambda p: p["namespace"].lower())
    details.sort(key=lambda d: d["namespace"].lower())

    plugin_entries_by_ns = {
        record["dir_namespace"]: record
        for record in entries
        if isinstance(record.get("data"), dict)
    }
    bundle_summaries: list[dict[str, Any]] = []
    bundle_details: list[dict[str, Any]] = []
    seen_bundles: set[str] = set()
    for record in discover_bundles(root):
        bundle_id = record["dir_bundle_id"]
        if bundle_id.casefold() in seen_bundles:
            errors.append(f"组合包 {bundle_id}: bundle_id 大小写冲突")
            continue
        seen_bundles.add(bundle_id.casefold())
        built_bundle = _build_bundle(
            record,
            bundle_id=bundle_id,
            schemas=schemas,
            plugin_entries=plugin_entries_by_ns,
            manifests_by_namespace=manifests_by_ns,
            public_base_url=public_base,
            now_iso=now,
            errors=errors,
            warnings=warnings,
        )
        if built_bundle is not None:
            bundle_summary, bundle_detail = built_bundle
            bundle_summaries.append(bundle_summary)
            bundle_details.append(bundle_detail)
    bundle_summaries.sort(key=lambda item: item["bundle_id"])
    bundle_details.sort(key=lambda item: item["bundle_id"])

    mirrors = load_json_file(root / "config" / "mirrors.json")
    index: dict[str, Any] = {
        "schema_version": 1,
        "source_id": str(source.get("source_id")),
        "name": str(source.get("name")),
        "description": str(source.get("description") or ""),
        "maintainer": str(source.get("maintainer") or ""),
        "homepage": str(source.get("homepage") or ""),
        "generated_at": now,
        "ttl_seconds": int(source.get("ttl_seconds") or 3600),
        "mirrors_url": f"{public_base}/mirrors.json",
        "plugins": plugins,
        "bundles": bundle_summaries,
    }
    for err in validate_schema(index, schemas["market-index"]):
        errors.append(f"聚合索引 schema: {err}")

    if errors:
        raise BuildError(errors)

    # ---- 写出产物 ----
    # dist/ 为生成产物（已被 .gitignore 忽略），每次构建前清空以保证布局确定
    if dist_dir.exists():
        shutil.rmtree(dist_dir)
    dist_dir.mkdir(parents=True, exist_ok=True)

    # 1) 前端静态产物：Vite + React 构建输出 site/dist（含 index.html、assets/、public/CNAME 等）
    frontend_dist = root / "site" / "dist"
    if (frontend_dist / "index.html").is_file():
        for src in sorted(frontend_dist.rglob("*")):
            rel = src.relative_to(frontend_dist)
            target = dist_dir / rel
            if src.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, target)
    else:
        warnings.append(
            "缺少前端构建产物 site/dist/index.html，请先在 site/ 运行 npm install && npm run build"
        )

    # 2) 插件市场 API Feed 数据：/api/v1/feed/
    api_v1_dir = dist_dir / "api" / "v1"
    api_v1_dir.mkdir(parents=True, exist_ok=True)
    feed_dir = api_v1_dir / "feed"
    feed_dir.mkdir(parents=True, exist_ok=True)
    plugin_details_dir = feed_dir / "plugins"
    plugin_details_dir.mkdir(parents=True, exist_ok=True)

    # 聚合索引以原始 JSON 文本直接写入 index.html，由 Pages 作为目录默认文件提供。
    # /api/v1/ 与 /api/v1/feed/ 返回同一份原始数据：Pages 不支持服务端重定向，
    # 这样后端程序请求任一地址都能直接获得 JSON。
    index_text = dumps_pretty(index)
    (feed_dir / "index.html").write_text(index_text, encoding="utf-8", newline="\n")
    (api_v1_dir / "index.html").write_text(index_text, encoding="utf-8", newline="\n")
    for detail in details:
        (plugin_details_dir / f"{detail['namespace']}.json").write_text(
            dumps_pretty(detail), encoding="utf-8", newline="\n"
        )
    bundles_dir = feed_dir / "bundles"
    bundles_dir.mkdir(parents=True, exist_ok=True)
    for bundle_detail in bundle_details:
        (bundles_dir / f"{bundle_detail['bundle_id']}.json").write_text(
            dumps_pretty(bundle_detail), encoding="utf-8", newline="\n"
        )
    (feed_dir / "mirrors.json").write_text(dumps_pretty(mirrors), encoding="utf-8", newline="\n")

    schemas_out = feed_dir / "schemas"
    schemas_out.mkdir(parents=True, exist_ok=True)
    for schema_file in sorted((root / "schemas").glob("*.schema.json")):
        shutil.copyfile(schema_file, schemas_out / schema_file.name)

    return {
        "ok": True,
        "plugins": len(plugins),
        "bundles": len(bundle_summaries),
        "generated_at": now,
        "dist_dir": str(dist_dir),
        "warnings": warnings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="构建 OlivOS 插件市场聚合索引")
    parser.add_argument("--root", default=str(ROOT), help="市场仓库根目录")
    parser.add_argument("--dist-dir", default=None, help="输出目录（默认 <root>/dist）")
    parser.add_argument("--public-base-url", default=None, help="对外访问基地址（默认 config/source.json 的 site_url）")
    parser.add_argument("--offline", action="store_true", help="离线构建（不发起网络请求，需 fixture）")
    parser.add_argument("--manifest-dir", help="本地 manifest fixture 目录（<namespace>.json）")
    parser.add_argument("--asset-fixture-dir", help="本地 OPK fixture 目录")
    parser.add_argument("--now", dest="now_iso", default=None, help="覆盖 generated_at（RFC 3339，用于测试）")
    parser.add_argument("--manifest-timeout", type=float, default=MANIFEST_TIMEOUT)
    parser.add_argument("--asset-timeout", type=float, default=ASSET_TIMEOUT)
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    dist_dir = Path(args.dist_dir).resolve() if args.dist_dir else root / "dist"
    try:
        result = build_index(
            root=root,
            dist_dir=dist_dir,
            public_base_url=args.public_base_url,
            offline=args.offline,
            manifest_dir=args.manifest_dir,
            asset_fixture_dir=args.asset_fixture_dir,
            now_iso=args.now_iso,
            timeout_manifest=args.manifest_timeout,
            timeout_asset=args.asset_timeout,
        )
    except BuildError as exc:
        for err in exc.errors:
            print(f"ERROR {err}", file=sys.stderr)
        print(f"构建失败，共 {len(exc.errors)} 个错误", file=sys.stderr)
        return 1
    for warn in result["warnings"]:
        print(f"WARN  {warn}")
    print(
        f"已生成 {result['plugins']} 个插件索引、"
        f"{result.get('bundles', 0)} 个组合包 -> {result['dist_dir']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
