"""经目录、文档绑定和服务端许可核验的原生 API 调用，不接收脚本或 ProgID。"""

from __future__ import annotations

import math
from typing import Annotated, Literal

from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr

from .sw_api_catalog import _allowed, _restriction
from .sw_api_profiles import READ_KEYS
from .sw_sketch_inputs import Input, Options

Label = Annotated[str, Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_]{0,47}$")]
Scalar = StrictBool | StrictInt | StrictFloat | Annotated[StrictStr, Field(max_length=4096)] | None


class Reference(Input):
    ref: Label
    index: int | None = Field(default=None, ge=0, le=99999)


class Array(Input):
    array: Literal["Double", "Int32", "String", "Boolean", "Object"]
    values: list[Scalar | Reference] = Field(max_length=4096)


class Call(Input):
    key: str = Field(pattern=r"^[a-z0-9_]+\.\w+\.(get|set|method):\w+$", max_length=256)
    target: Label = Field(default="doc", description="doc、sw 或之前步骤的别名")
    index: int | None = Field(default=None, ge=0, le=99999)
    args: list[Scalar | Reference | Array] = Field(default_factory=list, max_length=128)
    named_args: dict[str, Scalar | Reference | Array] | None = Field(
        default=None,
        max_length=128,
        description="按 api_catalog 返回的原始参数名传值，省略输出参数，与 args 二选一",
    )
    alias: Label | None = None
    expect: Literal["non_null", "true", "zero"] | None = None


class Invoke(Options):
    call: Call


class Batch(Options):
    calls: list[Call] = Field(min_length=1, max_length=100)


class Map(Options):
    source: list[Call] = Field(min_length=1, max_length=20, description="只读调用链，最后一步返回对象数组")
    fields: dict[Label, str] = Field(min_length=1, max_length=16, description="列名到无参只读成员 key 的映射")
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=50, ge=1, le=200)


_TYPES = {
    "Double": "R8",
    "Single": "R4",
    "Int32": "I4",
    "Int16": "I2",
    "Int64": "I8",
    "UInt16": "UI2",
    "UInt32": "UI4",
    "UInt64": "UI8",
    "Byte": "UI1",
    "Boolean": "BOOL",
    "String": "BSTR",
    "Object": "VARIANT",
}


def _validate(value, typ, names):
    if isinstance(value, Reference):
        if value.ref not in names:
            raise ValueError(f"未定义或向前引用 {value.ref}")
    elif isinstance(value, Array):
        if typ not in ("Object", value.array + "[]"):
            raise ValueError(f"数组参数与 {typ} 不符")
        for item in value.values:
            _validate(item, value.array, names)
    elif value is None:
        if typ in _TYPES and typ not in ("Object", "String"):
            raise ValueError(f"{typ} 不能为 null")
    elif isinstance(value, float) and not math.isfinite(value):
        raise ValueError("不接受非有限数字")
    elif (
        typ == "Object"
        or typ == "Boolean"
        and type(value) is bool
        or typ == "String"
        and isinstance(value, str)
        or typ in ("Single", "Double")
        and type(value) in (float, int)
    ):
        return
    elif typ in _TYPES and _TYPES[typ][0] in "IU" and type(value) is int:
        signed = _TYPES[typ][0] == "I"
        limit = 1 << (8 * int(_TYPES[typ][1:]) - int(signed))
        if not (-limit if signed else 0) <= value < limit:
            raise ValueError(f"{typ} 数值越界")
    else:
        raise ValueError(f"需要 {typ} 参数，COM 对象用 ref 提供")


def prepare(catalog, calls, *, read_only=False):
    """全批次静态校验，返回每一步已解析的签名，不连接桌面。"""
    names = {"doc", "sw"}
    allowed = _allowed()
    plan = []
    for i, step in enumerate(calls, 1):
        try:
            row = catalog.by_key.get(step.key)
            if row is None:
                raise ValueError("当前安装目录中不存在")
            if read_only and step.key not in READ_KEYS:
                raise ValueError("只读工具不允许该接口")
            reason = catalog.reason(step.key, _restriction(row), allowed)
            if reason:
                raise ValueError(reason)
            if step.target not in names or step.alias in names:
                raise ValueError("目标不存在或别名重复")
            if step.target in ("doc", "sw") and step.index is not None:
                raise ValueError("根对象没有数组索引")
            args = [p for p in row[4] if not p[2]]
            if step.named_args is not None:
                if "args" in step.model_fields_set:
                    raise ValueError("args 与 named_args 不能同时出现")
                ordered = [p[0] for p in args]
                supplied = step.named_args
                if set(supplied) != set(ordered[: len(supplied)]) or len(supplied) > len(ordered):
                    raise ValueError(f"参数名不符，仅可省略末尾可选参数，需要 {ordered}")
                step = step.model_copy(update={"args": [supplied[k] for k in ordered if k in supplied]})
            if len(step.args) > len(args) or any(not p[3] for p in args[len(step.args) :]):
                raise ValueError(f"输入参数数目不符，需要 {[p[0] for p in args]}")
            for value, (_, typ, *_) in zip(step.args, args):
                _validate(value, typ, names)
            if step.alias:
                names.add(step.alias)
            plan.append((step, row))
        except ValueError as exc:
            raise ValueError(f"第 {i} 步 {step.key} 预检未通过 {exc}") from exc
    return plan


def _resolve(objects, name, index):
    obj = objects[name]
    if index is not None:
        if not isinstance(obj, (tuple, list)):
            raise ValueError("只能索引返回数组")
        obj = obj[index]
    return obj


def _ole(obj):
    return getattr(obj, "_oleobj_", obj)


def _argument(value, typ, objects, com, variant):
    if isinstance(value, Reference):
        value = _resolve(objects, value.ref, value.index)
    if isinstance(value, Array):
        members = [_argument(v, value.array, objects, com, variant) for v in value.values]
        return variant(com.VT_ARRAY | getattr(com, "VT_" + _TYPES[value.array]), members)
    if value is not None and typ in ("Double", "Single"):
        return float(value)
    return _ole(value)


def _invoke(target, row, values, objects):
    import pythoncom as com
    import pywintypes
    from win32com.client import VARIANT

    _, name, kind, _, parameters, iid, dispid, _ = row
    # 不在 Python 对象上按用户字符串 getattr。先验证 IID，再比对运行时名称和 DISPID。
    dispatch = _ole(target).QueryInterface(pywintypes.IID("{" + iid + "}"), com.IID_IDispatch)
    if dispatch.GetIDsOfNames(name) != dispid:
        raise RuntimeError(f"运行实例的 {name} 调度标识与索引不同")
    args = []
    output = {}
    inputs = iter(values)
    for param, typ, out, _ in parameters:
        if out:
            base = typ.rstrip("&")
            vt = getattr(com, "VT_" + _TYPES.get(base, "DISPATCH"))
            initial = None if base in ("String", "Object") or base not in _TYPES else 0
            obj = VARIANT(com.VT_BYREF | vt, initial)
            output[param] = obj
        else:
            value = next(inputs, com.Missing)
            obj = _argument(value, typ, objects, com, VARIANT) if value is not com.Missing else value
        args.append(obj)
    flags = {"method": com.DISPATCH_METHOD, "get": com.DISPATCH_PROPERTYGET, "set": com.DISPATCH_PROPERTYPUT}
    result = dispatch.Invoke(dispid, 0, flags[kind], True, *args)
    return result, {key: obj.value for key, obj in output.items()}


def _summary(value, depth=0):
    if isinstance(value, str):
        return value if len(value) <= 1024 else {"prefix": value[:1024], "length": len(value)}
    if value is None or isinstance(value, (bool, float, int)):
        return value
    if isinstance(value, (tuple, list)):
        return {
            "count": len(value),
            "items": [_summary(v, depth + 1) for v in value[:16]] if depth < 2 else [],
        }
    return {"object": True}


def run(plan, sw, doc, verify_target, *, collect=None):
    """在调用内复用对象。每步检查活动文档，失败即停止并返回已完成步数。"""
    objects = {"sw": sw, "doc": doc}
    results = []
    for i, (step, row) in enumerate(plan, 1):
        try:
            verify_target()
            target = _resolve(objects, step.target, step.index)
            value, out = _invoke(target, row, step.args, objects)
            if step.alias:
                objects[step.alias] = value
            results.append(
                {"step": i, "value": _summary(value), "out": {k: _summary(v) for k, v in out.items()}}
            )
            if (
                step.expect == "non_null"
                and value is None
                or step.expect == "true"
                and value is not True
                or step.expect == "zero"
                and (type(value) is not int or value != 0)
            ):
                raise RuntimeError(f"返回值与期望 {step.expect} 不符")
        except Exception as exc:  # noqa: BLE001 - 向调用方报告触发 COM 错误的具体步骤
            return {
                "status": "error",
                "failed_step": i,
                "completed": i - 1,
                "results": results,
                "message": f"{step.key} {exc}。后续步骤已停止，可能有部分修改，未自动撤消。",
            }
    if collect is not None:
        return collect(value)
    return {"status": "ok", "completed": len(plan), "results": results}


def prepare_map(index, params):
    """预先验证数据源及全部列。服务端扩展审批权限不改变只读范围。"""
    source = prepare(index, params.source, read_only=True)
    fields = prepare(index, [Call(key=key) for key in params.fields.values()], read_only=True)
    if any(row[4] for _, row in fields):
        raise ValueError("结果列仅允许无参数成员")
    return source, dict(zip(params.fields, fields, strict=True))


def project(values, fields, offset, limit, verify_target):
    """只为当前页解析属性，每行复核文档。列失败时保留同页其他结果。"""
    if values is None:
        values = ()
    if not isinstance(values, (tuple, list)):
        raise TypeError("数据源末步必须返回一维对象数组")
    rows = []
    errors = []
    for i, item in enumerate(values[offset : offset + limit], offset):
        verify_target()
        if isinstance(item, (list, tuple)):
            raise TypeError("嵌套数组请先通过 index 定位到具体对象集合")
        record = {}
        for label, (_, member) in fields.items():
            try:
                value, _ = _invoke(item, member, [], {})
                record[label] = _summary(value)
            except Exception as exc:  # noqa: BLE001 - 保留 COM 失败的列与索引
                errors.append({"index": i, "field": label, "message": str(exc)[:180]})
        rows.append({"index": i, "values": record})
    end = offset + len(rows)
    return {
        "status": "partial" if errors else "ok",
        "rows": rows,
        "total": len(values),
        "errors": errors,
        "next_offset": end if end < len(values) else None,
    }
