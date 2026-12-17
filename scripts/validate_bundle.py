#!/usr/bin/env python3
"""校验插件市场组合包条目（bundles/<bundle_id>/entry.json）。

用法：
    python scripts/validate_bundle.py --all
    python scripts/validate_bundle.py --all --offline
    python scripts/validate_bundle.py bundles/<bundle_id>/entry.json

在线模式下会抓取成员插件 manifest，校验必需前置插件是否完整包含在组合包内，
以及成员之间是否存在冲突声明（全部按阻断错误处理）。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from market_registry import (  # noqa: E402
    ROOT,
    check_bundle_manifest_compatibility,
    discover_bundles,
    discover_entries,
    fetch_manifest,
    load_schema,
    normalize_bundle_plugin_refs,
    validate_config_files,
)
from schema_validation import validate as validate_schema  # noqa: E402

MANIFEST_TIMEOUT = 20.0


def resolve_targets(
    bundles: list[dict[str, Any]],
    paths: list[str],
    root: Path,
) -> list[dict[str, Any]]:
    if not paths:
        return bundles
    root_resolved = root.resolve()
    wanted: set[str] = set()
    for raw in paths:
        p = Path(raw)
        if not p.is_absolute():
            p = root / p
        try:
            rel = p.resolve().relative_to(root_resolved).as_posix()
        except ValueError:
            raise SystemExit(f"校验路径不在仓库根目录内: {raw}")
        wanted.add(rel)
    selected: list[dict[str, Any]] = []
    for bundle in bundles:
        entry_rel = bundle["relative"]
        parent = Path(entry_rel).parent.as_posix()
        if entry_rel in wanted or parent in wanted:
            selected.append(bundle)
    return selected


def validate_bundle_record(
    record: dict[str, Any],
    *,
    root: Path,
    schemas: dict[str, Any],
    plugin_entries: dict[str, dict[str, Any]],
    offline: bool,
    manifest_dir: str | None,
    timeout_manifest: float,
    manifest_cache: dict[str, tuple[dict[str, Any] | None, list[str]]],
) -> dict[str, Any]:
    errors: list[str] = list(record["errors"])
    warnings: list[str] = []
    bundle_id = record["dir_bundle_id"]
    data = record["data"]
    result: dict[str, Any] = {
        "bundle_id": bundle_id,
        "path": record["relative"],
        "errors": errors,
        "warnings": warnings,
        "data": data,
    }
    if data is None:
        return result

    for err in validate_schema(data, schemas["bundle-entry"]):
        errors.append(f"schema: {err}")
    if data.get("bundle_id") != bundle_id:
        errors.append(
            f"entry.json 的 bundle_id ({data.get('bundle_id')!r}) 与所在目录名 ({bundle_id!r}) 不一致"
        )

    refs = normalize_bundle_plugin_refs(data.get("plugins"))
    seen_members: dict[str, str] = {}
    member_names: set[str] = set()
    for ref in refs:
        ns = ref["namespace"]
        folded = ns.casefold()
        if folded in seen_members:
            errors.append(f"plugins 中存在重复成员: {ns}（与 {seen_members[folded]} 重复）")
        else:
            seen_members[folded] = ns
        member_names.add(ns)

    for ref in refs:
        ns = ref["namespace"]
        plugin_record = plugin_entries.get(ns)
        if plugin_record is None:
            errors.append(f"成员插件 {ns} 未在市场仓库中登记")
            continue
        entry_data = plugin_record.get("data")
        status = entry_data.get("status") if isinstance(entry_data, dict) else None
        if status in ("blocked", "unlisted"):
            errors.append(f"成员插件 {ns} 当前状态为 {status}，不能加入组合包")
        elif status == "deprecated":
            warnings.append(f"成员插件 {ns} 当前状态为 deprecated")

    if offline and not manifest_dir:
        warnings.append("离线模式未提供 --manifest-dir，跳过成员依赖/冲突校验")
        return result

    manifests: dict[str, dict[str, Any]] = {}
    for ns in sorted(member_names):
        plugin_record = plugin_entries.get(ns)
        if plugin_record is None:
            continue
        if ns in manifest_cache:
            manifest, manifest_errors = manifest_cache[ns]
        else:
            manifest, manifest_errors = fetch_manifest(
                plugin_record["data"],
                offline=offline,
                manifest_dir=manifest_dir,
                timeout=timeout_manifest,
            )
            manifest_cache[ns] = (manifest, manifest_errors)
        if manifest_errors:
            errors.extend(f"成员 {ns} manifest: {err}" for err in manifest_errors)
        if isinstance(manifest, dict):
            manifests[ns] = manifest

    if len(manifests) == len(member_names):
        errors.extend(
            check_bundle_manifest_compatibility(bundle_id, member_names, manifests)
        )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="校验 OlivOS 插件市场组合包条目")
    parser.add_argument("paths", nargs="*", help="仅校验指定的 bundles/<bundle_id> 目录或 entry.json")
    parser.add_argument("--root", default=str(ROOT), help="市场仓库根目录")
    parser.add_argument("--all", action="store_true", help="校验全部组合包（默认行为）")
    parser.add_argument("--offline", action="store_true", help="离线模式，不发起网络请求")
    parser.add_argument("--manifest-dir", help="本地 manifest fixture 目录（<namespace>.json）")
    parser.add_argument("--manifest-timeout", type=float, default=MANIFEST_TIMEOUT)
    parser.add_argument("--json", action="store_true", help="以 JSON 输出完整报告")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    schemas = {
        "bundle-entry": load_schema(root, "bundle-entry.schema.json"),
    }
    config_errors = validate_config_files(root)
    all_bundles = discover_bundles(root)

    # resolve paths relative to the given root
    targets = resolve_targets(all_bundles, args.paths, root)

    plugin_entries = {
        record["dir_namespace"]: record
        for record in discover_entries(root)
        if isinstance(record.get("data"), dict)
    }

    manifest_cache: dict[str, tuple[dict[str, Any] | None, list[str]]] = {}
    results: list[dict[str, Any]] = []
    for record in targets:
        results.append(
            validate_bundle_record(
                record,
                root=root,
                schemas=schemas,
                plugin_entries=plugin_entries,
                offline=args.offline,
                manifest_dir=args.manifest_dir,
                timeout_manifest=args.manifest_timeout,
                manifest_cache=manifest_cache,
            )
        )

    # 组合包 bundle_id 大小写不敏感唯一性（基于全量组合包）
    casefold_map: dict[str, str] = {}
    bundle_id_errors: list[str] = []
    for bundle in all_bundles:
        bid = bundle["dir_bundle_id"]
        key = bid.casefold()
        if key in casefold_map:
            bundle_id_errors.append(f"组合包 bundle_id 大小写冲突: {casefold_map[key]} vs {bid}")
        else:
            casefold_map[key] = bid

    all_errors: list[str] = [f"[config] {err}" for err in config_errors]
    all_errors.extend(f"[bundle_id] {err}" for err in bundle_id_errors)
    for result in results:
        all_errors.extend(f"[{result['bundle_id']}] {err}" for err in result["errors"])

    if args.json:
        print(
            json.dumps(
                {
                    "ok": not all_errors,
                    "config_errors": config_errors,
                    "bundle_id_errors": bundle_id_errors,
                    "bundles": [
                        {
                            "bundle_id": result["bundle_id"],
                            "path": result["path"],
                            "errors": result["errors"],
                            "warnings": result["warnings"],
                        }
                        for result in results
                    ],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        for err in config_errors:
            print(f"ERROR [config] {err}")
        for err in bundle_id_errors:
            print(f"ERROR [bundle_id] {err}")
        if not results and not args.paths:
            print("INFO  未发现任何 bundles/<bundle_id>/entry.json 条目")
        for result in results:
            marks = "FAIL" if result["errors"] else "OK"
            print(f"{marks} [{result['bundle_id']}] {result['path']}")
            for err in result["errors"]:
                print(f"  ERROR: {err}")
            for warn in result["warnings"]:
                print(f"  WARN:  {warn}")
        print(f"共校验 {len(results)} 个组合包，错误 {len(all_errors)} 个")
    return 0 if not all_errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
