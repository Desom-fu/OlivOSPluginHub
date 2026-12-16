"""轻量 JSON Schema (draft 2020-12 常用子集) 校验器与严格 JSON 加载工具。

仅使用 Python 标准库，使市场仓库脚本可以在本地与 CI 中零依赖离线运行。
支持的关键字：type / const / enum / required / properties / additionalProperties /
items / minItems / maxItems / uniqueItems / minLength / maxLength / pattern /
minimum / maximum / $ref / allOf / anyOf / oneOf / if-then-else / format(date-time)。
"""

from __future__ import annotations

import json
import math
import re
from datetime import datetime
from pathlib import Path
from typing import Any


class JsonLoadError(ValueError):
    """JSON 文件编码、BOM 或语法错误。"""


def _reject_constant(value: str) -> Any:
    raise ValueError(f"不允许非标准 JSON 常量: {value}")


def loads_strict(text: str) -> Any:
    """严格解析 JSON：拒绝 NaN / Infinity 等非标准常量。"""
    return json.loads(text, parse_constant=_reject_constant)


def load_json_file(path: str | Path, *, allow_bom: bool = False) -> Any:
    """读取 JSON 文件，默认强制 UTF-8 无 BOM，并拒绝非标准常量。"""
    p = Path(path)
    raw = p.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        if not allow_bom:
            raise JsonLoadError(f"{p}: 不允许 UTF-8 BOM")
        raw = raw[3:]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise JsonLoadError(f"{p}: 不是合法 UTF-8 编码: {exc}") from exc
    try:
        return loads_strict(text)
    except ValueError as exc:
        raise JsonLoadError(f"{p}: JSON 解析失败: {exc}") from exc


def _type_ok(instance: Any, type_name: str) -> bool:
    if type_name == "object":
        return isinstance(instance, dict)
    if type_name == "array":
        return isinstance(instance, list)
    if type_name == "string":
        return isinstance(instance, str)
    if type_name == "boolean":
        return isinstance(instance, bool)
    if type_name == "integer":
        return isinstance(instance, int) and not isinstance(instance, bool)
    if type_name == "number":
        return isinstance(instance, (int, float)) and not isinstance(instance, bool)
    if type_name == "null":
        return instance is None
    return False


def _json_equal(a: Any, b: Any) -> bool:
    """JSON 语义相等（区分 bool 与数字）。"""
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if isinstance(a, float) and math.isnan(a):
            return False
        if isinstance(b, float) and math.isnan(b):
            return False
        return a == b
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        if set(a.keys()) != set(b.keys()):
            return False
        return all(_json_equal(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(_json_equal(x, y) for x, y in zip(a, b))
    return a == b


def _resolve_ref(ref: str, root_schema: dict[str, Any]) -> dict[str, Any]:
    if not ref.startswith("#/"):
        raise ValueError(f"仅支持本地 $ref，收到: {ref}")
    node: Any = root_schema
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if not isinstance(node, dict) or part not in node:
            raise ValueError(f"无法解析 $ref: {ref}")
        node = node[part]
    if not isinstance(node, dict):
        raise ValueError(f"$ref 指向的不是对象: {ref}")
    return node


def _is_datetime(value: str) -> bool:
    if not isinstance(value, str) or "T" not in value:
        return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def validate(instance: Any, schema: dict[str, Any], root_schema: dict[str, Any] | None = None, path: str = "$") -> list[str]:
    """按给定 schema 校验实例，返回错误消息列表（空列表表示通过）。"""
    if root_schema is None:
        root_schema = schema
    errors: list[str] = []

    if "$ref" in schema:
        target = _resolve_ref(schema["$ref"], root_schema)
        errors.extend(validate(instance, target, root_schema, path))

    if "type" in schema:
        allowed = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_type_ok(instance, t) for t in allowed):
            errors.append(f"{path}: 类型应为 {'/'.join(map(str, allowed))}，实际为 {type(instance).__name__}")
            return errors

    if "const" in schema:
        if not _json_equal(instance, schema["const"]):
            errors.append(f"{path}: 必须等于 {schema['const']!r}")

    if "enum" in schema:
        if not any(_json_equal(instance, item) for item in schema["enum"]):
            errors.append(f"{path}: 不在允许枚举 {schema['enum']!r} 中")

    if isinstance(instance, dict):
        for key in schema.get("required", []):
            if key not in instance:
                errors.append(f"{path}: 缺少必填字段 '{key}'")
        properties = schema.get("properties", {})
        additional = schema.get("additionalProperties", True)
        for key, value in instance.items():
            child_path = f"{path}.{key}"
            if key in properties:
                errors.extend(validate(value, properties[key], root_schema, child_path))
            elif additional is False:
                errors.append(f"{path}: 不允许的额外字段 '{key}'")
            elif isinstance(additional, dict):
                errors.extend(validate(value, additional, root_schema, child_path))

    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append(f"{path}: 至少需要 {schema['minItems']} 项")
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            errors.append(f"{path}: 最多允许 {schema['maxItems']} 项")
        if schema.get("uniqueItems"):
            seen: list[Any] = []
            for idx, item in enumerate(instance):
                if any(_json_equal(item, prev) for prev in seen):
                    errors.append(f"{path}[{idx}]: 存在重复项")
                seen.append(item)
        if "items" in schema:
            item_schema = schema["items"]
            for idx, item in enumerate(instance):
                errors.extend(validate(item, item_schema, root_schema, f"{path}[{idx}]"))

    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errors.append(f"{path}: 长度不能小于 {schema['minLength']}")
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            errors.append(f"{path}: 长度不能大于 {schema['maxLength']}")
        if "pattern" in schema:
            try:
                if re.search(schema["pattern"], instance) is None:
                    errors.append(f"{path}: 不匹配正则 {schema['pattern']!r}")
            except re.error as exc:
                errors.append(f"{path}: schema 正则无效: {exc}")
        if schema.get("format") == "date-time" and not _is_datetime(instance):
            errors.append(f"{path}: 不是合法 RFC 3339 日期时间")

    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append(f"{path}: 不能小于 {schema['minimum']}")
        if "maximum" in schema and instance > schema["maximum"]:
            errors.append(f"{path}: 不能大于 {schema['maximum']}")

    if "allOf" in schema:
        for sub in schema["allOf"]:
            errors.extend(validate(instance, sub, root_schema, path))

    if "anyOf" in schema:
        if not any(not validate(instance, sub, root_schema, path) for sub in schema["anyOf"]):
            errors.append(f"{path}: 未满足 anyOf 中任一分支")

    if "oneOf" in schema:
        matched = sum(1 for sub in schema["oneOf"] if not validate(instance, sub, root_schema, path))
        if matched != 1:
            errors.append(f"{path}: 必须且只能满足 oneOf 中一个分支（实际 {matched} 个）")

    if "if" in schema:
        condition_ok = not validate(instance, schema["if"], root_schema, path)
        if condition_ok and "then" in schema:
            errors.extend(validate(instance, schema["then"], root_schema, path))
        if not condition_ok and "else" in schema:
            errors.extend(validate(instance, schema["else"], root_schema, path))

    return errors


def validate_file(instance_path: str | Path, schema_path: str | Path) -> list[str]:
    try:
        instance = load_json_file(instance_path)
    except JsonLoadError as exc:
        return [str(exc)]
    try:
        schema = load_json_file(schema_path)
    except JsonLoadError as exc:
        return [f"无法加载 schema: {exc}"]
    return validate(instance, schema)
