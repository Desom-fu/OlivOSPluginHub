#!/usr/bin/env python3
"""市场条目校验脚本（PR 准入与本地自检入口）。

用法示例：
    python scripts/validate_entry.py --all
    python scripts/validate_entry.py plugins/ExamplePlugin/entry.json
    python scripts/validate_entry.py --all --offline --manifest-dir fixtures/manifests --asset-fixture-dir fixtures/assets
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from http_util import (  # noqa: E402
    HttpError,
    download_to_path,
    validate_https_url,
)
from market_registry import (  # noqa: E402
    ROOT,
    check_dependency_graph,
    discover_entries,
    fetch_manifest,
    load_runtime_whitelist,
    load_schema,
    validate_config_files,
)
from opk_scan import MAX_OPK_BYTES, inspect_opk  # noqa: E402
from schema_validation import validate as validate_schema  # noqa: E402

MANIFEST_TIMEOUT = 20.0
ASSET_TIMEOUT = 120.0


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(131072), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _resolve_fixture_asset(fixture_dir: Path, ns: str, release: dict[str, Any]) -> Path | None:
    tag = str(release.get("tag", "")).replace("/", "_").replace("\\", "_")
    asset_name = release.get("asset_name") or f"{ns}.opk"
    candidates = [
        fixture_dir / f"{ns}-{tag}.opk",
        fixture_dir / asset_name,
        fixture_dir / f"{ns}.opk",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def check_python_imports(
    inspection: dict[str, Any],
    manifest: dict[str, Any],
    runtime: dict[str, Any],
    errors: list[str],
    warnings: list[str],
) -> None:
    """校验 AST 导入结果与 dependencies.python 声明、OlivOS 内置白名单的一致性。"""
    declared_raw = (manifest.get("dependencies") or {}).get("python") or []
    declared: list[dict[str, Any]] = [d for d in declared_raw if isinstance(d, dict)]

    def declared_import_name(item: dict[str, Any]) -> str:
        value = item.get("import_name") or item.get("package")
        return str(value)

    def find_declared(module: str) -> dict[str, Any] | None:
        for item in declared:
            name = declared_import_name(item)
            if module == name or module.startswith(name + ".") or name.startswith(module + "."):
                return item
        return None

    match_import = runtime["match_import"]
    match_pending = runtime["match_pending"]

    # 1. 声明自身的准入政策检查
    for item in declared:
        imp = declared_import_name(item)
        if item.get("optional") is True:
            if match_import(imp) is None:
                warnings.append(
                    f"dependencies.python 可选库 {item.get('package')} 当前不在 OlivOS 内置白名单（一期仅提示）"
                )
            continue
        if match_import(imp) is None:
            hint = ""
            pending = match_pending(imp)
            if pending:
                hint = f"；该库在 runtime-packages.json 的 pending_confirmation 中待实测确认"
            errors.append(
                f"dependencies.python 必需库 {item.get('package')} 不在 OlivOS 内置白名单内"
                f"（一期市场暂只准入使用 Python 标准库 + OlivOS 内置库的插件）{hint}"
            )

    # 2. 实际源码导入检查
    required_imports = inspection.get("imports", {}).get("required", {})
    optional_imports = inspection.get("imports", {}).get("optional", {})

    for module in sorted(required_imports):
        locations = required_imports[module]
        match = match_import(module)
        decl = find_declared(module)
        if match is None:
            hint = ""
            pending = match_pending(module)
            if pending:
                hint = "；该库在 runtime-packages.json 的 pending_confirmation 中待实测确认"
            errors.append(
                f"存在未列入内置白名单的必需三方库导入: {module}（{locations[0]}）{hint}"
            )
        elif decl is None:
            warnings.append(
                f"第三方库导入 {module} 未在 dependencies.python 中声明（对应内置包: {match.get('package')}）"
            )
        elif decl.get("optional") is True:
            warnings.append(
                f"模块 {module} 以必需方式导入，但 dependencies.python 声明为 optional（{locations[0]}）"
            )

    for module in sorted(optional_imports):
        locations = optional_imports[module]
        match = match_import(module)
        decl = find_declared(module)
        if decl is None:
            warnings.append(
                f"try 保护的可选导入 {module} 未在 dependencies.python 中声明（{locations[0]}）"
            )
        elif match is None and decl.get("optional") is not True:
            errors.append(
                f"可选导入 {module} 被声明为必需且不在内置白名单内（{locations[0]}）"
            )
        elif match is None:
            warnings.append(
                f"可选第三方库导入 {module} 当前不在 OlivOS 内置白名单（{locations[0]}）"
            )


def validate_entry_record(
    record: dict[str, Any],
    *,
    root: Path,
    schemas: dict[str, Any],
    runtime: dict[str, Any],
    offline: bool,
    manifest_dir: str | None,
    asset_fixture_dir: str | None,
    skip_asset: bool,
    all_releases: bool,
    timeout_manifest: float,
    timeout_asset: float,
) -> dict[str, Any]:
    errors: list[str] = list(record["errors"])
    warnings: list[str] = []
    ns = record["dir_namespace"]
    data = record["data"]
    result: dict[str, Any] = {
        "namespace": ns,
        "path": record["relative"],
        "errors": errors,
        "warnings": warnings,
        "manifest": None,
        "inspection": None,
    }
    if data is None:
        return result

    for err in validate_schema(data, schemas["registry-entry"]):
        errors.append(f"schema: {err}")
    if data.get("namespace") != ns:
        errors.append(
            f"entry.json 的 namespace ({data.get('namespace')!r}) 与所在目录名 ({ns!r}) 不一致"
        )

    repository = data.get("repository")
    try:
        validate_https_url(repository)
    except HttpError as exc:
        errors.append(f"repository 非法: {exc}")

    override = data.get("override")
    if isinstance(override, dict):
        direct_mirrors = override.get("direct_mirrors") or []
        if isinstance(direct_mirrors, list):
            for idx, url in enumerate(direct_mirrors):
                try:
                    validate_https_url(url)
                except HttpError as exc:
                    errors.append(f"override.direct_mirrors[{idx}] 非法: {exc}")

    # ---- 获取并校验 manifest ----
    manifest: dict[str, Any] | None = None
    if isinstance(repository, str) and repository.startswith("https://"):
        manifest, manifest_errors = fetch_manifest(
            data, offline=offline, manifest_dir=manifest_dir, timeout=timeout_manifest
        )  # type: ignore[arg-type]
        if manifest_errors:
            if offline and manifest is None and manifest_dir is None:
                warnings.extend(manifest_errors)
            else:
                errors.extend(manifest_errors)
    if manifest is not None:
        result["manifest"] = manifest
        for err in validate_schema(manifest, schemas["plugin-manifest"]):
            errors.append(f"manifest schema: {err}")
        if manifest.get("namespace") != ns:
            errors.append(
                f"manifest 的 namespace ({manifest.get('namespace')!r}) 与 entry 不一致 ({ns!r})"
            )
        manifest_release = manifest.get("release")
        if isinstance(manifest_release, dict):
            expected_asset = f"{ns}.opk"
            if manifest_release.get("asset_name") != expected_asset:
                errors.append(
                    f"manifest release.asset_name 必须为 {expected_asset}，实际为 {manifest_release.get('asset_name')!r}"
                )

    dep_namespaces: set[str] = set()
    if isinstance(manifest, dict):
        deps = manifest.get("dependencies") or {}
        if isinstance(deps, dict):
            for key in ("plugins", "optional_plugins"):
                for item in deps.get(key) or []:
                    if isinstance(item, dict) and isinstance(item.get("namespace"), str):
                        dep_namespaces.add(item["namespace"])

    # ---- pinned 模式：校验 releases 并下载最新 OPK ----
    sync_policy = data.get("sync_policy")
    if sync_policy == "pinned":
        releases = data.get("releases")
        if isinstance(releases, list) and releases:
            seen_tags: set[str] = set()
            prev_svn: int | None = None
            for idx, rel in enumerate(releases):
                if not isinstance(rel, dict):
                    continue
                tag = rel.get("tag")
                if isinstance(tag, str):
                    if tag in seen_tags:
                        errors.append(f"releases[{idx}].tag 重复: {tag}")
                    seen_tags.add(tag)
                asset_name = rel.get("asset_name")
                if asset_name != f"{ns}.opk":
                    errors.append(
                        f"releases[{idx}].asset_name 必须为 {ns}.opk，实际为 {asset_name!r}"
                    )
                if isinstance(manifest, dict):
                    mr = manifest.get("release")
                    if isinstance(mr, dict) and isinstance(asset_name, str) and mr.get("asset_name") != asset_name:
                        errors.append(f"releases[{idx}].asset_name 与 manifest release.asset_name 不一致")
                try:
                    validate_https_url(rel.get("download_url"))
                except HttpError as exc:
                    errors.append(f"releases[{idx}].download_url 非法: {exc}")
                svn = rel.get("svn")
                if isinstance(svn, int) and prev_svn is not None and svn > prev_svn:
                    warnings.append("releases 建议按发布倒序排列（当前 SVN 出现递增）")
                if isinstance(svn, int):
                    prev_svn = svn

            targets = releases if all_releases else releases[:1]
            for rel in targets:
                if not isinstance(rel, dict):
                    continue
                if skip_asset:
                    warnings.append("已跳过 OPK 资产下载校验（--skip-asset）")
                    continue
                asset_name = rel.get("asset_name") or f"{ns}.opk"
                tag = str(rel.get("tag", "unknown"))
                local_path: Path | None = None
                temp_ctx = None
                try:
                    if asset_fixture_dir:
                        fixture = _resolve_fixture_asset(Path(asset_fixture_dir), ns, rel)
                        if fixture is None:
                            errors.append(f"缺少本地资产 fixture（{ns} @ {tag}）")
                            continue
                        local_path = fixture
                    elif offline:
                        warnings.append(f"离线模式下跳过 {tag} 资产下载校验")
                        continue
                    else:
                        temp_ctx = tempfile.TemporaryDirectory(prefix="opk-validate-")
                        local_path = Path(temp_ctx.name) / asset_name
                        try:
                            info = download_to_path(
                                rel["download_url"],
                                local_path,
                                max_bytes=MAX_OPK_BYTES,
                                timeout=timeout_asset,
                            )
                        except HttpError as exc:
                            errors.append(f"下载 OPK 失败（{tag}）: {exc}")
                            continue
                        if rel.get("size") is not None and info["size"] != rel["size"]:
                            errors.append(
                                f"OPK 体积与声明不一致（{tag}）: 声明 {rel['size']}，实际 {info['size']}"
                            )
                        if info["sha256"] != rel.get("sha256"):
                            errors.append(
                                f"OPK SHA-256 与声明不一致（{tag}）: 声明 {rel.get('sha256')}，实际 {info['sha256']}"
                            )

                    actual_sha = _sha256_file(local_path)
                    actual_size = local_path.stat().st_size
                    if rel.get("size") is not None and actual_size != rel["size"]:
                        errors.append(
                            f"OPK 体积与声明不一致（{tag}）: 声明 {rel['size']}，实际 {actual_size}"
                        )
                    if actual_sha != rel.get("sha256"):
                        errors.append(
                            f"OPK SHA-256 与声明不一致（{tag}）: 声明 {rel.get('sha256')}，实际 {actual_sha}"
                        )

                    inspection = inspect_opk(
                        local_path,
                        filename=asset_name,
                        expected_namespace=ns,
                        require_exact_filename=True,
                        dependency_namespaces=dep_namespaces,
                    )
                    for err in inspection["errors"]:
                        errors.append(f"OPK（{tag}）: {err}")
                    for warn in inspection["warnings"]:
                        warnings.append(f"OPK（{tag}）: {warn}")

                    app = inspection.get("app")
                    if isinstance(app, dict):
                        if app.get("version") != rel.get("version"):
                            errors.append(
                                f"app.json version ({app.get('version')}) 与 release 声明 ({rel.get('version')}) 不一致"
                            )
                        if app.get("svn") != rel.get("svn"):
                            errors.append(
                                f"app.json svn ({app.get('svn')}) 与 release 声明 ({rel.get('svn')}) 不一致"
                            )

                    if manifest is not None:
                        check_python_imports(inspection, manifest, runtime, errors, warnings)

                    result["inspection"] = inspection
                finally:
                    if temp_ctx is not None:
                        temp_ctx.cleanup()
        elif isinstance(releases, list):
            errors.append("pinned 模式至少需要一条 releases 记录")

    return result


def resolve_targets(
    root: Path,
    entries: list[dict[str, Any]],
    paths: list[str],
) -> list[dict[str, Any]]:
    if not paths:
        return entries
    root_resolved = root.resolve()
    wanted: set[str] = set()
    for raw in paths:
        p = Path(raw)
        if not p.is_absolute():
            p = (root / p)
        try:
            rel = p.resolve().relative_to(root_resolved).as_posix()
        except ValueError:
            raise SystemExit(f"校验路径不在仓库根目录内: {raw}")
        wanted.add(rel)
    selected: list[dict[str, Any]] = []
    for entry in entries:
        entry_rel = entry["relative"]
        parent = Path(entry_rel).parent.as_posix()
        if entry_rel in wanted or parent in wanted:
            selected.append(entry)
    return selected


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="校验 OlivOS 插件市场条目与配置")
    parser.add_argument("paths", nargs="*", help="仅校验指定的 entry.json 或 plugins/<namespace> 目录（默认全量）")
    parser.add_argument("--root", default=str(ROOT), help="市场仓库根目录")
    parser.add_argument("--all", action="store_true", help="校验全部条目（默认行为）")
    parser.add_argument("--offline", action="store_true", help="离线模式，不发起网络请求")
    parser.add_argument("--manifest-dir", help="本地 manifest fixture 目录（<namespace>.json）")
    parser.add_argument("--asset-fixture-dir", help="本地 OPK fixture 目录")
    parser.add_argument("--skip-asset", action="store_true", help="跳过 OPK 下载与扫描")
    parser.add_argument("--all-releases", action="store_true", help="下载并扫描全部 release（默认仅最新一条）")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出完整报告")
    parser.add_argument("--manifest-timeout", type=float, default=MANIFEST_TIMEOUT)
    parser.add_argument("--asset-timeout", type=float, default=ASSET_TIMEOUT)
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    schemas = {
        "plugin-manifest": load_schema(root, "plugin-manifest.schema.json"),
        "registry-entry": load_schema(root, "registry-entry.schema.json"),
    }
    runtime = load_runtime_whitelist(root)

    config_errors = validate_config_files(root)
    all_entries = discover_entries(root)
    targets = resolve_targets(root, all_entries, args.paths)

    # 命名空间大小写唯一性（针对全量条目）
    casefold_map: dict[str, str] = {}
    namespace_errors: list[str] = []
    for rec in all_entries:
        key = rec["dir_namespace"].casefold()
        if key in casefold_map:
            namespace_errors.append(
                f"namespace 大小写冲突: {casefold_map[key]} vs {rec['dir_namespace']}"
            )
        else:
            casefold_map[key] = rec["dir_namespace"]

    results: list[dict[str, Any]] = []
    manifests_by_ns: dict[str, dict[str, Any]] = {}
    for record in targets:
        res = validate_entry_record(
            record,
            root=root,
            schemas=schemas,
            runtime=runtime,
            offline=args.offline,
            manifest_dir=args.manifest_dir,
            asset_fixture_dir=args.asset_fixture_dir,
            skip_asset=args.skip_asset,
            all_releases=args.all_releases,
            timeout_manifest=args.manifest_timeout,
            timeout_asset=args.asset_timeout,
        )
        results.append(res)
        if isinstance(res.get("manifest"), dict) and isinstance(record["data"], dict):
            manifests_by_ns[record["dir_namespace"]] = res["manifest"]

    known_namespaces = {
        rec["dir_namespace"] for rec in all_entries if isinstance(rec.get("data"), dict)
    }
    latest_svn_by_ns: dict[str, int] = {}
    for rec in all_entries:
        data = rec.get("data")
        if isinstance(data, dict) and data.get("sync_policy") == "pinned":
            releases = data.get("releases")
            if isinstance(releases, list) and releases and isinstance(releases[0], dict):
                svn = releases[0].get("svn")
                if isinstance(svn, int) and not isinstance(svn, bool):
                    latest_svn_by_ns[rec["dir_namespace"]] = svn

    graph_errors, graph_warnings = check_dependency_graph(
        manifests_by_ns, known_namespaces, latest_svn_by_ns
    )

    all_errors: list[str] = []
    for err in config_errors:
        all_errors.append(f"[config] {err}")
    for err in namespace_errors:
        all_errors.append(f"[namespace] {err}")
    for err in graph_errors:
        all_errors.append(f"[dependency] {err}")
    for res in results:
        for err in res["errors"]:
            all_errors.append(f"[{res['namespace']}] {err}")

    if args.json:
        report = {
            "ok": not all_errors,
            "config_errors": config_errors,
            "namespace_errors": namespace_errors,
            "graph_errors": graph_errors,
            "graph_warnings": graph_warnings,
            "entries": [
                {
                    "namespace": res["namespace"],
                    "path": res["path"],
                    "errors": res["errors"],
                    "warnings": res["warnings"],
                    "audit": (res.get("inspection") or {}).get("audit"),
                    "clues": (res.get("inspection") or {}).get("clues"),
                    "app": (res.get("inspection") or {}).get("app"),
                    "imports": (res.get("inspection") or {}).get("imports"),
                }
                for res in results
            ],
        }
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for err in config_errors:
            print(f"ERROR [config] {err}")
        for err in namespace_errors:
            print(f"ERROR [namespace] {err}")
        for err in graph_errors:
            print(f"ERROR [dependency] {err}")
        for warn in graph_warnings:
            print(f"WARN  [dependency] {warn}")
        if not results and not args.paths:
            print("INFO  未发现任何 plugins/<namespace>/entry.json 条目")
        for res in results:
            marks = "FAIL" if res["errors"] else "OK"
            print(f"{marks} [{res['namespace']}] {res['path']}")
            for err in res["errors"]:
                print(f"  ERROR: {err}")
            for warn in res["warnings"]:
                print(f"  WARN:  {warn}")
            inspection = res.get("inspection")
            if inspection:
                audit = inspection["audit"]
                print(
                    f"  AUDIT: sha256={inspection['sha256']} size={inspection['size']} "
                    f"binaries={len(audit['binary_files'])} clues={len(inspection['clues']['dangerous_calls'])}"
                )
        print(f"共校验 {len(results)} 个条目，错误 {len(all_errors)} 个")
    return 0 if not all_errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
