"""市场仓库公共加载函数：路径、配置、条目发现、白名单匹配与依赖图校验。"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from http_util import HttpError, github_raw_url, http_get_json, retry_transient
from schema_validation import JsonLoadError, load_json_file, validate as validate_schema

ROOT = Path(__file__).resolve().parent.parent
SCHEMAS_DIR = ROOT / "schemas"
CONFIG_DIR = ROOT / "config"
PLUGINS_DIR = ROOT / "plugins"


def load_schema(root: Path, name: str) -> dict[str, Any]:
    return load_json_file(root / "schemas" / name)


def fetch_manifest(
    entry: dict[str, Any],
    *,
    offline: bool = False,
    manifest_dir: str | None = None,
    timeout: float = 20.0,
) -> tuple[dict[str, Any] | None, list[str]]:
    """按 entry.json 声明获取作者仓库的 olivos-plugin.json（或本地 fixture）。"""
    ns = entry.get("namespace")
    if manifest_dir:
        path = Path(manifest_dir) / f"{ns}.json"
        if not path.is_file():
            return None, [f"缺少本地 manifest fixture: {path}"]
        try:
            data = load_json_file(path)
        except JsonLoadError as exc:
            return None, [f"manifest fixture 无效: {exc}"]
        if not isinstance(data, dict):
            return None, ["manifest 顶层必须是 JSON 对象"]
        return data, []
    if offline:
        return None, ["离线模式未提供 --manifest-dir，跳过 manifest 抓取与相关核对"]

    manifest_path = entry.get("manifest_path") or "olivos-plugin.json"
    manifest_ref = entry.get("manifest_ref") or "main"
    try:
        url = github_raw_url(entry["repository"], manifest_ref, manifest_path)
        data, _ = retry_transient(
            lambda: http_get_json(url, timeout=timeout)
        )
    except (HttpError, TimeoutError) as exc:
        return None, [f"无法获取 manifest（{manifest_path} @ {manifest_ref}）: {exc}"]
    if not isinstance(data, dict):
        return None, ["manifest 顶层必须是 JSON 对象"]
    return data, []


def load_runtime_whitelist(root: Path) -> dict[str, Any]:
    data = load_json_file(root / "config" / "runtime-packages.json")
    packages = data.get("packages", []) if isinstance(data, dict) else []
    pending = data.get("pending_confirmation", []) if isinstance(data, dict) else []

    def _import_names(item: dict[str, Any]) -> list[str]:
        names = item.get("import_names")
        if isinstance(names, list) and names:
            return [str(n) for n in names]
        if isinstance(item.get("import_name"), str):
            return [item["import_name"]]
        return [str(item.get("package", ""))]

    def match_import(module: str) -> dict[str, Any] | None:
        for pkg in packages:
            if not isinstance(pkg, dict):
                continue
            for name in _import_names(pkg):
                if name and (module == name or module.startswith(name + ".")):
                    return pkg
        return None

    def match_pending(module: str) -> dict[str, Any] | None:
        for pkg in pending:
            if not isinstance(pkg, dict):
                continue
            for name in _import_names(pkg):
                if name and (module == name or module.startswith(name + ".")):
                    return pkg
        return None

    return {
        "data": data,
        "packages": packages,
        "pending": pending,
        "match_import": match_import,
        "match_pending": match_pending,
    }


def discover_entries(root: Path) -> list[dict[str, Any]]:
    """发现 plugins/<namespace>/entry.json，返回原始结构（不校验 schema）。"""
    entries: list[dict[str, Any]] = []
    plugins_dir = root / "plugins"
    if not plugins_dir.is_dir():
        return entries
    for child in sorted(plugins_dir.iterdir(), key=lambda p: p.name.lower()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        entry_path = child / "entry.json"
        record: dict[str, Any] = {
            "dir_namespace": child.name,
            "path": entry_path,
            "relative": entry_path.relative_to(root).as_posix(),
            "data": None,
            "errors": [],
        }
        if not entry_path.is_file():
            record["errors"].append("缺少 entry.json")
        else:
            try:
                data = load_json_file(entry_path)
                if not isinstance(data, dict):
                    raise JsonLoadError("entry.json 顶层必须是 JSON 对象")
                record["data"] = data
            except JsonLoadError as exc:
                record["errors"].append(str(exc))
        entries.append(record)
    return entries


def discover_bundles(root: Path) -> list[dict[str, Any]]:
    """发现 bundles/<bundle_id>/entry.json，返回原始结构（不校验 schema）。"""
    bundles: list[dict[str, Any]] = []
    bundles_dir = root / "bundles"
    if not bundles_dir.is_dir():
        return bundles
    for child in sorted(bundles_dir.iterdir(), key=lambda p: p.name.lower()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        entry_path = child / "entry.json"
        record: dict[str, Any] = {
            "dir_bundle_id": child.name,
            "path": entry_path,
            "relative": entry_path.relative_to(root).as_posix(),
            "data": None,
            "errors": [],
        }
        if not entry_path.is_file():
            record["errors"].append("缺少 entry.json")
        else:
            try:
                data = load_json_file(entry_path)
                if not isinstance(data, dict):
                    raise JsonLoadError("entry.json 顶层必须是 JSON 对象")
                record["data"] = data
            except JsonLoadError as exc:
                record["errors"].append(str(exc))
        bundles.append(record)
    return bundles


def normalize_bundle_plugin_refs(items: Any) -> list[dict[str, Any]]:
    """把组合包中混用的字符串/对象成员格式统一为 {namespace, note, optional}。"""
    refs: list[dict[str, Any]] = []
    if not isinstance(items, list):
        return refs
    for item in items:
        if isinstance(item, str):
            if item:
                refs.append({"namespace": item, "note": "", "optional": False})
        elif isinstance(item, dict):
            namespace = item.get("namespace")
            if isinstance(namespace, str) and namespace:
                note = item.get("note")
                refs.append(
                    {
                        "namespace": namespace,
                        "note": note if isinstance(note, str) else "",
                        "optional": item.get("optional") is True,
                    }
                )
    return refs


def check_bundle_manifest_compatibility(
    bundle_id: str,
    member_namespaces: set[str],
    manifests_by_namespace: dict[str, dict[str, Any]],
) -> list[str]:
    """校验组合包成员的必需前置插件完整性与互相冲突声明（全部阻断）。"""
    errors: list[str] = []
    seen_conflicts: set[tuple[str, str]] = set()
    for ns in sorted(member_namespaces):
        manifest = manifests_by_namespace.get(ns)
        if not isinstance(manifest, dict):
            errors.append(
                f"组合包 {bundle_id}: 无法获取成员 {ns} 的 manifest，不能完成依赖/冲突校验"
            )
            continue
        deps = manifest.get("dependencies") or {}
        if not isinstance(deps, dict):
            continue
        for dep in deps.get("plugins") or []:
            if not isinstance(dep, dict):
                continue
            dep_ns = dep.get("namespace")
            if isinstance(dep_ns, str) and dep_ns not in member_namespaces:
                errors.append(
                    f"组合包 {bundle_id}: 成员 {ns} 的必需前置插件 {dep_ns} 未包含在组合包内"
                )
        for conflict in deps.get("conflicts") or []:
            if not isinstance(conflict, dict):
                continue
            conflict_ns = conflict.get("namespace")
            if (
                isinstance(conflict_ns, str)
                and conflict_ns in member_namespaces
                and conflict_ns != ns
            ):
                pair = tuple(sorted((ns, conflict_ns)))
                if pair not in seen_conflicts:
                    seen_conflicts.add(pair)
                    errors.append(
                        f"组合包 {bundle_id}: 成员 {pair[0]} 与 {pair[1]} 存在冲突声明"
                    )
    return errors


def validate_config_files(root: Path) -> list[str]:
    """校验 config/ 与 schemas/ 的完整性。返回错误列表。"""
    errors: list[str] = []

    schemas_dir = root / "schemas"
    if not schemas_dir.is_dir():
        errors.append("缺少 schemas/ 目录")
    else:
        for schema_file in sorted(schemas_dir.glob("*.schema.json")):
            try:
                load_json_file(schema_file)
            except JsonLoadError as exc:
                errors.append(f"schema 文件损坏: {exc}")

    source_path = root / "config" / "source.json"
    try:
        source = load_json_file(source_path)
    except JsonLoadError as exc:
        errors.append(f"config/source.json 无效: {exc}")
        source = None
    if isinstance(source, dict):
        if source.get("schema_version") != 1:
            errors.append("config/source.json: schema_version 必须为 1")
        source_id = source.get("source_id")
        if not isinstance(source_id, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", source_id):
            errors.append("config/source.json: source_id 必须为小写字母/数字/连字符")
        if not isinstance(source.get("name"), str) or not source.get("name"):
            errors.append("config/source.json: name 必须是非空字符串")
        for field in ("homepage", "site_url"):
            value = source.get(field)
            if not isinstance(value, str) or not value.startswith("https://"):
                errors.append(f"config/source.json: {field} 必须是 https:// 地址")
        ttl = source.get("ttl_seconds")
        if not isinstance(ttl, int) or isinstance(ttl, bool) or ttl <= 0:
            errors.append("config/source.json: ttl_seconds 必须是正整数")

    # mirrors.json
    mirrors_path = root / "config" / "mirrors.json"
    probe_txt_path = root / "config" / "probe.txt"
    try:
        mirrors = load_json_file(mirrors_path)
        mirrors_schema = load_schema(root, "mirrors.schema.json")
        for err in validate_schema(mirrors, mirrors_schema):
            errors.append(f"config/mirrors.json: {err}")
    except JsonLoadError as exc:
        errors.append(f"config/mirrors.json 无效: {exc}")
        mirrors = None

    if isinstance(mirrors, dict):
        mirrors_list = mirrors.get("mirrors")
        if isinstance(mirrors_list, list):
            seen_ids: set[str] = set()
            for idx, item in enumerate(mirrors_list):
                if not isinstance(item, dict):
                    continue
                mid = item.get("id")
                if isinstance(mid, str):
                    if mid in seen_ids:
                        errors.append(f"config/mirrors.json: 镜像 id 重复: {mid}")
                    seen_ids.add(mid)
                if item.get("type") == "template":
                    template = item.get("template", "")
                    if "{url}" not in template and "{url_encoded}" not in template:
                        errors.append(
                            f"config/mirrors.json: mirrors[{idx}] template 必须包含 {{url}} 或 {{url_encoded}}"
                        )
        probe = mirrors.get("probe")
        if isinstance(probe, dict):
            expected = probe.get("expected_sha256")
            if probe_txt_path.is_file():
                actual = hashlib.sha256(probe_txt_path.read_bytes()).hexdigest()
                if isinstance(expected, str) and expected != actual:
                    errors.append(
                        f"config/mirrors.json: probe.expected_sha256 与 config/probe.txt 实际哈希不一致"
                        f"（期望 {expected}，实际 {actual}）"
                    )
                max_bytes = probe.get("max_bytes")
                if isinstance(max_bytes, int) and probe_txt_path.stat().st_size > max_bytes:
                    errors.append("config/mirrors.json: probe.max_bytes 小于 config/probe.txt 体积")
            else:
                errors.append("缺少 config/probe.txt 探针文件")
            probe_bin_path = root / "config" / "probe.bin"
            if probe_bin_path.is_file() and isinstance(expected, str):
                actual_bin = hashlib.sha256(probe_bin_path.read_bytes()).hexdigest()
                if actual_bin != expected:
                    errors.append("config/mirrors.json: probe.expected_sha256 与 config/probe.bin 实际哈希不一致")

    # runtime-packages.json
    runtime_path = root / "config" / "runtime-packages.json"
    try:
        runtime = load_json_file(runtime_path)
    except JsonLoadError as exc:
        errors.append(f"config/runtime-packages.json 无效: {exc}")
        runtime = None
    if isinstance(runtime, dict):
        if runtime.get("schema_version") != 1:
            errors.append("config/runtime-packages.json: schema_version 必须为 1")
        packages = runtime.get("packages")
        if not isinstance(packages, list) or not packages:
            errors.append("config/runtime-packages.json: packages 必须是非空数组")
        else:
            seen_packages: set[str] = set()
            seen_imports: set[str] = set()
            for idx, item in enumerate(packages):
                if not isinstance(item, dict):
                    errors.append(f"config/runtime-packages.json: packages[{idx}] 必须是对象")
                    continue
                package = item.get("package")
                if not isinstance(package, str) or not package:
                    errors.append(f"config/runtime-packages.json: packages[{idx}] 缺少 package")
                    continue
                if package.lower() in seen_packages:
                    errors.append(f"config/runtime-packages.json: 包名重复: {package}")
                seen_packages.add(package.lower())
                names = item.get("import_names")
                if not isinstance(names, list) or not names or not all(isinstance(n, str) and n for n in names):
                    errors.append(f"config/runtime-packages.json: {package} 缺少合法 import_names")
                    continue
                for name in names:
                    if name in seen_imports:
                        errors.append(f"config/runtime-packages.json: 导入名重复: {name}")
                    seen_imports.add(name)

    return errors


def check_dependency_graph(
    manifests_by_namespace: dict[str, dict[str, Any]],
    known_namespaces: set[str],
    latest_svn_by_namespace: dict[str, int],
) -> tuple[list[str], list[str]]:
    """对已获取的 manifests 做依赖存在性、循环依赖与最小 svn 校验。"""
    errors: list[str] = []
    warnings: list[str] = []

    for ns, manifest in sorted(manifests_by_namespace.items()):
        if not isinstance(manifest, dict):
            continue
        deps = manifest.get("dependencies") or {}
        if not isinstance(deps, dict):
            continue
        required = deps.get("plugins") or []
        optional = deps.get("optional_plugins") or []
        conflicts = deps.get("conflicts") or []

        for dep in required:
            if not isinstance(dep, dict):
                continue
            dep_ns = dep.get("namespace")
            if not isinstance(dep_ns, str):
                continue
            if dep_ns == ns:
                errors.append(f"{ns}: 不能依赖自身")
                continue
            if dep_ns not in known_namespaces:
                errors.append(f"{ns}: 必需前置插件 {dep_ns} 未在市场仓库中登记")
            else:
                min_svn = dep.get("min_svn")
                latest_svn = latest_svn_by_namespace.get(dep_ns)
                if isinstance(min_svn, int) and isinstance(latest_svn, int) and latest_svn < min_svn:
                    warnings.append(
                        f"{ns}: 要求前置插件 {dep_ns} 最低 SVN {min_svn}，但市场当前已知最新 SVN 为 {latest_svn}"
                    )

        for dep in optional:
            if not isinstance(dep, dict):
                continue
            dep_ns = dep.get("namespace")
            if isinstance(dep_ns, str) and dep_ns not in known_namespaces:
                warnings.append(f"{ns}: 可选联动插件 {dep_ns} 未在市场仓库中登记")

        for conflict in conflicts:
            if not isinstance(conflict, dict):
                continue
            conflict_ns = conflict.get("namespace")
            if conflict_ns == ns:
                errors.append(f"{ns}: 冲突列表不能包含自身")

    # 循环依赖检测（仅基于当前已加载 manifests 的必需依赖边）
    WHITE, GRAY, BLACK = 0, 1, 2
    color: dict[str, int] = {}

    def dfs(node: str, stack: list[str]) -> None:
        color[node] = GRAY
        stack.append(node)
        manifest = manifests_by_namespace.get(node)
        deps = []
        if isinstance(manifest, dict):
            deps_val = (manifest.get("dependencies") or {}).get("plugins") or []
            if isinstance(deps_val, list):
                deps = [
                    d.get("namespace")
                    for d in deps_val
                    if isinstance(d, dict) and isinstance(d.get("namespace"), str)
                ]
        for dep in deps:
            if dep not in known_namespaces or dep not in manifests_by_namespace:
                continue
            if color.get(dep, WHITE) == GRAY:
                cycle_start = stack.index(dep) if dep in stack else 0
                errors.append("检测到循环依赖: " + " -> ".join(stack[cycle_start:] + [dep]))
            elif color.get(dep, WHITE) == WHITE:
                dfs(dep, stack)
        stack.pop()
        color[node] = BLACK

    for node in sorted(manifests_by_namespace):
        if color.get(node, WHITE) == WHITE:
            dfs(node, [])

    # 去重保持顺序
    def _dedupe(items: list[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for item in items:
            if item not in seen:
                seen.add(item)
                out.append(item)
        return out

    return _dedupe(errors), _dedupe(warnings)
