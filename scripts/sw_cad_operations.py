"""跨文档的特征、属性与装配工具。操作始终使用网关已核对的文档。"""

from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import Field

from .sw_sketch_geometry import get
from .sw_sketch_inputs import Name, Options


class Page(Options):
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=100, ge=1, le=500)


class Feature(Options):
    name: Name
    feature_id: int = Field(description="list_features 返回的 ID")


class Rename(Feature):
    new_name: Name


class Suppress(Feature):
    suppressed: bool


class PropertyScope(Options):
    scope: Literal["document", "configuration", "all"] = "document"
    configuration: Name | None = None
    names: list[Name] | None = Field(default=None, min_length=1, max_length=500)


class DeleteProperties(PropertyScope):
    snapshot: str = Field(
        pattern=r"^[a-f0-9]{64}$", description="同一目标和范围的 list_custom_properties 返回值"
    )


class Components(Page):
    top_level_only: bool = False


class Visibility(Options):
    component: Name
    visible: bool


def exact(items, name, key):
    """按完整名称唯一定位，避免错误地修改第一个同名对象。"""
    found = [o for o in items if key(o) == name]
    if len(found) != 1:
        raise ValueError(f"{name!r} 匹配到 {len(found)} 个对象，需要唯一目标")
    return found[0]


def page(items, spec, convert):
    """仅为目标页读取对象属性，并返回剩余页的起点。"""
    end = spec.offset + spec.limit
    return {
        "total": len(items),
        "next_offset": end if end < len(items) else None,
        "items": [convert(o) for o in items[spec.offset : end]],
    }


def rebuild(doc):
    """检查模型重建结果。"""
    if not get(doc, "EditRebuild3"):
        raise RuntimeError("文档重建失败")


def features(doc):
    """遍历吸收的子特征，相同特征只出现一次。"""
    from .sw_assembly import iter_feature_tree

    result = []
    seen = set()
    for feature, depth in iter_feature_tree(doc):
        key = (int(get(feature, "GetID")), str(feature.Name), str(get(feature, "GetTypeName2")))
        if key not in seen:
            result.append((feature, {"feature_id": key[0], "name": key[1], "type": key[2], "depth": depth}))
            seen.add(key)
    return result


def target(tree, spec):
    """同时校验 ID 和名称，避免旧名称命中另一个特征。"""
    return exact([f for f, row in tree if row["feature_id"] == spec.feature_id], spec.name, lambda f: f.Name)


def _feature_action(doc, action, spec):
    tree = features(doc)
    if action == "list_features":
        return page(tree, spec, lambda item: item[1])
    feature = target(tree, spec)
    if action == "rename_feature":
        if any(row["name"].casefold() == spec.new_name.casefold() for _, row in tree):
            raise ValueError("特征名称已占用")
        feature.Name = spec.new_name
        rebuild(doc)
        result = target(features(doc), spec.model_copy(update={"name": spec.new_name}))
        return {"name": result.Name, "feature_id": spec.feature_id}
    # swThisConfiguration=1，禁止向依赖特征传播解除压缩请求。
    if not feature.SetSuppression2(0 if spec.suppressed else 1, 1, None):
        raise RuntimeError("特征压缩状态修改失败")
    rebuild(doc)
    states = target(features(doc), spec).IsSuppressed2(1, None)
    if not states or len(states) != 1 or bool(states[0]) != spec.suppressed:
        raise RuntimeError("当前配置中的压缩状态与目标不符")
    return {"name": spec.name, "suppressed": spec.suppressed}


def _body(body):
    return {
        "name": body.Name,
        "sheet_metal": bool(get(body, "IsSheetMetal")),
        "face_count": get(body, "GetFaceCount"),
        "edge_count": get(body, "GetEdgeCount"),
        "approx_box_mm": [x * 1000 for x in get(body, "GetBodyBox")],
    }


def _read_property(manager, name):
    import pythoncom
    from win32com.client import VARIANT

    raw, resolved = (VARIANT(pythoncom.VT_BYREF | pythoncom.VT_BSTR, "") for _ in range(2))
    valid, linked = (VARIANT(pythoncom.VT_BYREF | pythoncom.VT_BOOL, False) for _ in range(2))
    code = manager.Get6(name, True, raw, resolved, valid, linked)
    if code not in (0, 2):
        raise RuntimeError(f"属性读取失败 {name}，返回 {code}")
    return {
        "name": name,
        "raw": raw.value,
        "resolved": resolved.value,
        "was_resolved": bool(valid.value),
        "linked": bool(linked.value),
        "type": manager.GetType2(name),
    }


def _scope_names(doc, spec):
    if (spec.scope == "configuration") != bool(spec.configuration):
        raise ValueError("仅 configuration 模式需要指定 configuration")
    if spec.scope == "document":
        return [""]
    configs = [] if get(doc, "GetType") == 3 else sorted(get(doc, "GetConfigurationNames") or ())
    if spec.scope == "all":
        return ["", *configs]
    if spec.configuration not in configs:
        raise ValueError("配置不存在")
    return [spec.configuration]


def _snapshot(doc, spec):
    rows = []
    managers = {}
    for config in _scope_names(doc, spec):
        mgr = doc.Extension.CustomPropertyManager(config)
        if mgr is None:
            raise RuntimeError(f"无法取得属性管理器 {config}")
        managers[config] = mgr
        for name in sorted(get(mgr, "GetNames") or ()):
            if spec.names is None or name in spec.names:
                rows.append({"configuration": config, **_read_property(mgr, name)})
    binding = [get(doc, "GetPathName"), get(doc, "GetTitle"), list(managers), spec.scope, spec.names, rows]
    digest = hashlib.sha256(json.dumps(binding, sort_keys=True).encode()).hexdigest()
    return rows, managers, digest


def _properties(doc, spec):
    rows, managers, digest = _snapshot(doc, spec)
    if not isinstance(spec, DeleteProperties):
        return {"items": rows, "snapshot": digest, "total": len(rows)}
    if spec.snapshot != digest:
        raise ValueError("属性范围、目标文件或属性值变化，请重新预览")
    if any(row["linked"] for row in rows):
        raise ValueError("含链接属性，未开始删除，请仅选择可独立删除的属性")
    for i, row in enumerate(rows):
        manager = managers[row["configuration"]]
        code = manager.Delete2(row["name"])
        if code != 0:
            raise RuntimeError(f"第 {i + 1} 项删除失败，返回 {code}，已处理 {i} 项")
    remaining, _, _ = _snapshot(doc, spec)
    if remaining:
        raise RuntimeError("删除后回读仍有选定属性")
    return {"deleted": len(rows), "remaining_selected": 0}


def _component(obj):
    return {
        "component": obj.Name2,
        "path": get(obj, "GetPathName"),
        "configuration": obj.ReferencedConfiguration,
        "fixed": bool(get(obj, "IsFixed")),
        "suppression": int(get(obj, "GetSuppression2")),
        "visibility": int(obj.Visible),
    }


def _mate(pair):
    feature, row = pair
    mate = get(feature, "GetSpecificFeature2")
    if mate is None:
        return {**row, "unavailable": True}
    components = []
    for i in range(get(mate, "GetMateEntityCount")):
        entity = mate.MateEntity(i)
        obj = entity.ReferenceComponent if entity is not None else None
        components.append(obj.Name2 if obj is not None else None)
    return {**row, "mate_type": mate.Type, "alignment": mate.Alignment, "components": components}


def _assembly(doc, action, spec):
    if action == "list_mates":
        pairs = [
            (f, row)
            for f, row in features(doc)
            if row["type"].startswith("Mate")
            and row["type"] not in {"MateGroup", "MateReference", "MateFolder", "MateController"}
        ]
        return page(pairs, spec, _mate)
    items = sorted(doc.GetComponents(getattr(spec, "top_level_only", False)) or (), key=lambda o: o.Name2)
    if action == "list_components":
        return page(items, spec, _component)
    obj = exact(items, spec.component, lambda o: o.Name2)
    if get(obj, "IsSuppressed"):
        raise ValueError("组件已压缩，不自动解除压缩")
    obj.Visible = int(spec.visible)
    get(doc, "GraphicsRedraw2")
    if int(obj.Visible) != int(spec.visible):
        raise RuntimeError("组件可见性回读不符")
    return {"component": obj.Name2, "visible": spec.visible}


def execute(doc, action, spec):
    """根据工具类型选择文档接口，文档类型不符时在写入前拒绝。"""
    kind = get(doc, "GetType")
    if action in ("list_custom_properties", "delete_custom_properties"):
        return _properties(doc, spec)
    if action in ("list_features", "rename_feature", "set_feature_suppression") and kind in (1, 2):
        return _feature_action(doc, action, spec)
    if action == "list_equations" and kind in (1, 2):
        mgr = get(doc, "GetEquationMgr")
        return page(
            range(get(mgr, "GetCount")),
            spec,
            lambda i: {
                "index": i,
                "expression": mgr.Equation(i),
                "system_value": mgr.Value(i),
                "global": bool(mgr.GlobalVariable(i)),
                "disabled": bool(mgr.Disabled(i)),
            },
        )
    if action == "list_bodies" and kind == 1:
        return page(doc.GetBodies2(0, False) or (), spec, _body)
    if action in ("list_components", "set_component_visibility", "list_mates") and kind == 2:
        return _assembly(doc, action, spec)
    raise ValueError(f"当前文档类型 {kind} 不支持 {action}")
