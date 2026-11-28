"""MCP 工具參數的呼叫前驗證（AC-10）。

功能位置：
- kind_of           : Python 值 → JSON Schema 型別名，供「實際是什麼」訊息（AC-10.2）
- field_names       : 工具實際可用的欄位名，供修正提示（AC-10.5）
- required_names    : 必填欄位名（AC-10.1）
- validate_arguments: 一次回報所有問題；未知規則放行、已知違規擋下（AC-10.6 ~ 10.8）

只支援 JSON Schema 常用子集（type / required / enum / properties / items），
巢狀最多檢查一層（_MAX_DEPTH），避免為了驗證而重寫一套 schema 引擎。
"""

from __future__ import annotations

from typing import Any

_JOIN = "、"
_MAX_DEPTH = 1
_MATCH = {
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, (list, tuple)),
    "null": lambda v: v is None,
}


def kind_of(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, (list, tuple)):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def _props(schema: Any) -> dict[str, Any]:
    props = schema.get("properties") if isinstance(schema, dict) else None
    return props if isinstance(props, dict) else {}


def field_names(schema: Any) -> tuple[str, ...]:
    return tuple(name for name in _props(schema) if isinstance(name, str))


def required_names(schema: Any) -> tuple[str, ...]:
    raw = schema.get("required") if isinstance(schema, dict) else None
    if not isinstance(raw, list):
        return ()
    return tuple(item for item in raw if isinstance(item, str))


def _type_error(label: str, value: Any, spec: dict[str, Any]) -> str | None:
    raw = spec.get("type")
    names = [raw] if isinstance(raw, str) else raw if isinstance(raw, list) else []
    known = [name for name in names if isinstance(name, str) and name in _MATCH]
    if not known or any(_MATCH[name](value) for name in known):
        return None
    return f"欄位 {label!r} 需要 {_JOIN.join(known)}，實際是 {kind_of(value)}"


def _enum_error(label: str, value: Any, spec: dict[str, Any]) -> str | None:
    allowed = spec.get("enum")
    if not isinstance(allowed, list) or not allowed or value in allowed:
        return None
    options = _JOIN.join(str(item) for item in allowed)
    return f"欄位 {label!r} 只能是 {options}，實際是 {value!r}"


def _check(label: str, value: Any, spec: Any, depth: int) -> list[str]:
    if not isinstance(spec, dict):
        return []
    bad_type = _type_error(label, value, spec)
    if bad_type:
        return [bad_type]
    out = [msg for msg in (_enum_error(label, value, spec),) if msg]
    if depth >= _MAX_DEPTH:
        return out
    if isinstance(value, dict):
        for name, sub in _props(spec).items():
            if name in value:
                out.extend(_check(f"{label}.{name}", value[name], sub, depth + 1))
    elif isinstance(value, (list, tuple)):
        items = spec.get("items")
        if isinstance(items, dict):
            for index, item in enumerate(value, start=1):
                out.extend(_check(f"{label} 第 {index} 個元素", item, items, depth + 1))
    return out


def validate_arguments(schema: Any, arguments: Any) -> list[str]:
    props = _props(schema)
    if not props:
        return []
    if not isinstance(arguments, dict):
        return [f"參數必須是物件（JSON object），實際是 {kind_of(arguments)}"]
    out = [
        f"缺少必填欄位 {name!r}"
        for name in required_names(schema)
        if name not in arguments
    ]
    for name, spec in props.items():
        if isinstance(name, str) and name in arguments:
            out.extend(_check(name, arguments[name], spec, 0))
    return out
