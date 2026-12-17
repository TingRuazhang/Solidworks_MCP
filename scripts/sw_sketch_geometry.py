"""局部坐标与草图实体操作。无 COM 环境也可加载输入与校验逻辑。"""

from __future__ import annotations

import math
from inspect import getattr_static

from . import sw_sketch_inputs as inputs


def get(obj, name, *args):
    """读取方法或属性，避免将 pywin32 的可调用 COM 对象当作无参方法。"""
    value = getattr(obj, name)
    if args or (callable(value) and getattr_static(value, "_oleobj_", None) is None):
        return value(*args)
    return value


def xyz(point):
    """把二、三维毫米坐标转成 COM 所需的米。"""
    return tuple(x / 1000 for x in point) + ((0.0,) if len(point) == 2 else ())


def _mm(point):
    return [float(getattr(point, axis)) * 1000 for axis in "XYZ"]


def _index(sketch, points=False):
    items = get(sketch, "GetSketchPoints2" if points else "GetSketchSegments")
    result = {}
    for item in items or ():
        # GetID 仅在相同草图、相同图元类型内唯一。
        ids = list(get(item, "GetID"))
        if not points:
            ids.insert(0, get(item, "GetType"))
        ref = ("p:" if points else "s:") + ".".join(str(int(num)) for num in ids)
        if ref in result:
            raise RuntimeError(f"草图引用不唯一 {ref}")
        result[ref] = item
    return result


def _resolve(sketch, refs, only_segments=False):
    if len(set(refs)) != len(refs):
        raise ValueError("不能重复选择同一引用")
    values = {}
    for points in {ref.startswith("p:") for ref in refs}:
        if points and only_segments:
            raise ValueError("本操作要求段引用")
        values.update(_index(sketch, points))
    missing = set(refs) - values.keys()
    if missing:
        raise ValueError(f"找不到 {sorted(missing)}，请重新 inspect_sketch")
    return [values[ref] for ref in refs]


def _select(model, objects, marks=None):
    model.ClearSelection2(True)
    for i, obj in enumerate(objects):
        if not obj.Select2(i > 0, marks[i] if marks else 0):
            raise RuntimeError(f"选择第 {i + 1} 个实体失败")
    if model.SelectionManager.GetSelectedObjectCount2(-1) != len(objects):
        raise RuntimeError("选中数量不符")


def inspect_geometry(sketch):
    """读取段、点、几何关系与尺寸，保留缺少属性时的逐项诊断。"""
    from .sw_sketch_quality import inspect_sketch

    result = {
        "quality": inspect_sketch(sketch),
        "points": [],
        "segments": [],
        "relations": [],
        "dimensions": [],
        "warnings": [],
    }
    for ref, obj in _index(sketch, True).items():
        result["points"].append({"ref": ref, "position_mm": _mm(obj)})
    for ref, obj in _index(sketch).items():
        typ = int(get(obj, "GetType"))
        row = {"ref": ref, "type": typ, "construction": bool(obj.ConstructionGeometry)}
        result["segments"].append(row)
        try:
            row["length_mm"] = float(get(obj, "GetLength")) * 1000
            if typ == 1:
                row["center_mm"] = _mm(get(obj, "GetCenterPoint2"))
                row["radius_mm"] = float(get(obj, "GetRadius")) * 1000
                row["circle"] = bool(get(obj, "IsCircle"))
            if typ in (0, 1) and not row.get("circle"):
                row["start_mm"] = _mm(get(obj, "GetStartPoint2"))
                row["end_mm"] = _mm(get(obj, "GetEndPoint2"))
        except Exception as exc:  # noqa: BLE001 - 保留 COM 读取失败的逐项诊断
            result["warnings"].append(f"{ref} {exc}")
    try:
        for relation in sketch.RelationManager.GetRelations(0) or ():
            result["relations"].append(int(get(relation, "GetRelationType")))
            display = get(relation, "GetDisplayDimension")
            if display is not None:
                dim = display.GetDimension2(0)
                result["dimensions"].append(
                    {
                        "name": get(display, "GetNameForSelection"),
                        "system_value": float(dim.SystemValue),
                        "driven_state": int(dim.DrivenState),
                        "type": int(get(dim, "GetType")),
                    }
                )
    except Exception as exc:  # noqa: BLE001 - 可选关系在不同 CAD 版本上可能不可读
        result["warnings"].append(str(exc))
    return result


def validate_entities(entities, is3d):
    """预先拒绝不可确定平面或会丢失 Z 的输入。"""
    for entity in entities:
        if is3d and entity.kind not in ("line", "point", "spline"):
            raise ValueError("三维草图支持线、点、样条")
        if not is3d and any(xyz(p)[2] for p in entity.points):
            raise ValueError("二维图元 z 必须为 0")


def _draw(manager, entity):
    points = [xyz(p) for p in entity.points]
    args = [v for point in points for v in point]
    kind = entity.kind
    if kind == "circle":
        return manager.CreateCircleByRadius(*args, entity.radius_mm / 1000)
    if kind == "arc":
        return manager.CreateArc(*args, entity.direction)
    if kind == "polygon":
        return manager.CreatePolygon(*args, entity.sides, True)
    if kind == "slot":
        return manager.CreateSketchSlot(0, 0, entity.width_mm / 1000, *args, 0.0, 0.0, 0.0, 1, False)
    if kind == "spline":
        import pythoncom
        from win32com.client import VARIANT

        return manager.CreateSpline2(VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, args), False)
    method = {
        "line": "CreateLine",
        "point": "CreatePoint",
        "ellipse": "CreateEllipse",
        "rectangle": "CreateCornerRectangle",
        "center_rectangle": "CreateCenterRectangle",
    }[kind]
    return getattr(manager, method)(*args)


def draw(manager, entities):
    """顺序创建已验证图元，出错时报告确切序号。"""
    for i, entity in enumerate(entities, 1):
        try:
            created = _draw(manager, entity)
            items = created if isinstance(created, (tuple, list)) else (created,)
            if not items or any(obj is None or obj is False for obj in items):
                raise RuntimeError("未返回图元")
            if entity.construction:
                for obj in items:
                    obj.ConstructionGeometry = True
                    if not obj.ConstructionGeometry:
                        raise RuntimeError("未能设为构造几何")
        except Exception as exc:
            raise RuntimeError(f"绘制第 {i} 项 {entity.kind} 失败，{exc}") from exc


def _edit(sketch, params, verify=False):
    (obj,) = _resolve(sketch, [params.entity])
    if params.position_mm is not None:
        coords = xyz(params.position_mm)
        if coords[2] and not get(sketch, "Is3D"):
            raise ValueError("二维点 z 必须为 0")
        if not verify and not obj.SetCoords(*coords):
            raise RuntimeError("点移动失败")
        if math.dist(_mm(obj), [x * 1000 for x in coords]) > 1e-5:
            raise RuntimeError("点坐标回读不符")
    if params.radius_mm is not None:
        if get(obj, "GetType") != 1:
            raise ValueError("半径需要圆或弧")
        if not verify and not obj.SetRadius(params.radius_mm / 1000):
            raise RuntimeError("设置半径失败")
        if not math.isclose(get(obj, "GetRadius") * 1000, params.radius_mm, abs_tol=1e-5):
            raise RuntimeError("半径回读不符")
    if params.construction is not None:
        if not verify:
            obj.ConstructionGeometry = params.construction
        if bool(obj.ConstructionGeometry) != params.construction:
            raise RuntimeError("构造几何状态不符")


def _pattern(manager, spec):
    rad = math.radians
    if isinstance(spec, inputs.Linear):
        ok = manager.CreateLinearSketchStepAndRepeat(
            spec.columns,
            spec.rows,
            spec.dx_mm / 1000,
            (spec.dy_mm or spec.dx_mm) / 1000,
            rad(spec.x_deg),
            rad(spec.y_deg),
            "",
            False,
            False,
            False,
            False,
            False,
        )
    else:
        ok = manager.CreateCircularSketchStepAndRepeat(
            spec.radius_mm / 1000,
            rad(spec.start_deg),
            spec.count,
            rad(spec.spacing_deg),
            spec.rotate,
            "",
            False,
            False,
            False,
        )
    if not ok:
        raise RuntimeError("SOLIDWORKS 拒绝创建草图阵列")


def _relation(sketch, params):
    if params.relation in ("horizontal", "vertical"):
        points = len(params.entities) == 2
        if any(ref.startswith("p:") != points for ref in params.entities):
            raise ValueError("水平或竖直关系需要一条线或两个点")
        if get(sketch, "Is3D"):
            return ("sgALONGX" if params.relation == "horizontal" else "sgALONGY") + (
                "POINTS3D" if points else "3D"
            )
        if params.relation == "horizontal":
            return "sgHORIZONTALPOINTS2D" if points else "sgHORIZONTAL2D"
        return "sgVERTPOINTS2D" if points else "sgVERTICAL2D"
    return {"collinear": "sgCOLINEAR", "equal": "sgSAMELENGTH", "midpoint": "sgATMIDDLE"}.get(
        params.relation, "sg" + params.relation.upper()
    )


def _dimension(sw, model, params):
    if not sw.Visible or not model.Visible:
        raise RuntimeError("标注要求活动文档可见")
    method = {
        "horizontal": "AddHorizontalDimension2",
        "vertical": "AddVerticalDimension2",
        "diameter": "AddDiameterDimension2",
        "radius": "AddRadialDimension2",
    }.get(params.kind, "AddDimension2")
    toggle = 10  # swInputDimValOnCreate
    old = sw.GetUserPreferenceToggle(toggle)
    try:
        sw.SetUserPreferenceToggle(toggle, False)
        if sw.GetUserPreferenceToggle(toggle):
            raise RuntimeError("无法禁止标注值输入弹窗")
        display = getattr(model, method)(*xyz(params.label_mm))
    finally:
        sw.SetUserPreferenceToggle(toggle, old)
        if sw.GetUserPreferenceToggle(toggle) != old:
            raise RuntimeError("请检查 SOLIDWORKS 的输入尺寸值首选项，恢复失败")
    if display is None:
        raise RuntimeError("无法创建尺寸")
    dim = display.GetDimension2(0)
    if int(dim.DrivenState) != 2 or int(get(dim, "GetType")) != int(params.kind == "angle"):
        raise RuntimeError("生成的尺寸类型不符或不为驱动尺寸")
    value = math.radians(params.value) if params.kind == "angle" else params.value / 1000
    if dim.SetSystemValue3(value, 1, None) != 0 or not math.isclose(dim.SystemValue, value, abs_tol=1e-8):
        raise RuntimeError("驱动尺寸未通过回读")
    return {"dimension": get(display, "GetNameForSelection"), "system_value": value}


def change(sw, model, sketch, params):
    """仅在已确认的编辑状态内操作，返回重建后需要的回读信息。"""
    if isinstance(params, (inputs.Create, inputs.Draw)):
        validate_entities(params.entities, bool(get(sketch, "Is3D")))
        draw(model.SketchManager, params.entities)
        return {"drawn": len(params.entities)}
    if isinstance(params, inputs.Edit):
        _edit(sketch, params)
        return {"entity": params.entity}
    if isinstance(params, inputs.Mirror):
        objects = _resolve(sketch, [*params.entities, params.centerline], True)
        if get(objects[-1], "GetType") != 0 or not objects[-1].ConstructionGeometry:
            raise ValueError("镜像轴必须为直构造线")
        _select(model, objects, [1] * len(params.entities) + [2])
        get(model, "SketchMirror")
    elif isinstance(params, inputs.Pattern):
        _select(model, _resolve(sketch, params.entities, True))
        _pattern(model.SketchManager, params.pattern)
    elif isinstance(params, inputs.Relation):
        _select(model, _resolve(sketch, params.entities))
        code = _relation(sketch, params)
        before = len(sketch.RelationManager.GetRelations(0) or ())
        model.SketchAddConstraints(code)
        if len(sketch.RelationManager.GetRelations(0) or ()) <= before:
            raise RuntimeError(f"未读到新增关系 {code}")
        return {"relation": code, "relations_before": before}
    elif isinstance(params, inputs.Dimension):
        _select(model, _resolve(sketch, params.entities))
        return _dimension(sw, model, params)
    elif type(params) is inputs.Target:
        from .sw_sketch_quality import fully_define_sketch

        return {"quality": fully_define_sketch(model)}
    else:
        raise TypeError("未注册的草图操作")
    return {}


def counts(sketch):
    """返回草图段数和点数。"""
    return {
        "segments": len(get(sketch, "GetSketchSegments") or ()),
        "points": len(get(sketch, "GetSketchPoints2") or ()),
    }


def verify(sketch, params, before, result):
    """退出编辑及重建后再次检查操作结果，失败时拒绝报告通过。"""
    after = counts(sketch)
    status = int(get(sketch, "GetConstrainedStatus"))
    if status in (4, 5, 6):
        raise RuntimeError(f"重建后过定义或求解失败 {status}")
    if isinstance(params, inputs.Edit):
        _edit(sketch, params, verify=True)
    if isinstance(params, (inputs.Create, inputs.Draw, inputs.Pattern, inputs.Mirror)):
        if isinstance(params, (inputs.Create, inputs.Draw)):
            minimum = sum(
                {"point": 0, "rectangle": 4, "center_rectangle": 4, "slot": 4, "polygon": e.sides}.get(
                    e.kind, 1
                )
                for e in params.entities
            )
            if after["points"] - before["points"] < sum(e.kind == "point" for e in params.entities):
                raise RuntimeError("新增草图点数不足，请检查合并或重合")
        elif isinstance(params, inputs.Pattern):
            spec = params.pattern
            copies = spec.columns * spec.rows if isinstance(spec, inputs.Linear) else spec.count
            minimum = (copies - 1) * len(params.entities)
        else:
            minimum = len(params.entities)
        if after["segments"] - before["segments"] < minimum:
            raise RuntimeError(f"新增段数不足，预期至少 {minimum}，重建前后 {before} / {after}")
    if (
        isinstance(params, inputs.Relation)
        and len(sketch.RelationManager.GetRelations(0) or ()) <= result["relations_before"]
    ):
        raise RuntimeError("重建后未找到新增几何关系")
    if isinstance(params, inputs.Dimension):
        for relation in sketch.RelationManager.GetRelations(0) or ():
            display = get(relation, "GetDisplayDimension")
            if display is not None and get(display, "GetNameForSelection") == result["dimension"]:
                dim = display.GetDimension2(0)
                if dim.DrivenState == 2 and math.isclose(
                    dim.SystemValue, result["system_value"], abs_tol=1e-8
                ):
                    break
        else:
            raise RuntimeError("重建后未找到匹配的驱动尺寸")
    if type(params) is inputs.Target and status != 3:
        raise RuntimeError("重建后草图未完全定义")
    return {**after, "constrained_status": status}
