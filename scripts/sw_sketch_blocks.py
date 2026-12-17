"""按完整实例名编辑草图块。始终在同一活动草图内复核实例清单。"""

from __future__ import annotations

import math
import os
import tempfile
from pathlib import Path

from . import sw_sketch_inputs as inputs
from .sw_sketch_geometry import get


def _path(raw, *, output=False):
    path = Path(raw)
    if not path.is_absolute() or path.suffix.casefold() != ".sldblk" or str(path).startswith(("\\\\", "//")):
        raise ValueError("需要本机 .SLDBLK 绝对路径")
    if ":" in str(path)[len(path.anchor) :] or ".." in path.parts or path.is_symlink():
        raise ValueError("不接受重定向路径、数据流或父目录跳转")
    parent = path.parent.resolve(strict=True)
    if not parent.is_dir() or str(parent).startswith(("\\\\", "//")):
        raise ValueError("目录必须已存在且位于本机")
    path = parent / path.name
    if output and os.path.lexists(path):
        raise FileExistsError(f"不覆盖已有草图块 {path}")
    if not output and not path.is_file():
        raise FileNotFoundError(path)
    return path


def _definition_name(definition):
    return str(get(definition, "GetFeature").Name)


def _unique(items, key):
    result = {}
    for item in items or ():
        name = key(item)
        if not name or name in result:
            raise ValueError(f"草图块名称为空或重复 {name!r}")
        result[name] = item
    return result


def definitions(manager):
    """从草图管理器返回按定义特征名索引的块，重名时拒绝操作。"""
    return _unique(get(manager, "GetSketchBlockDefinitions"), _definition_name)


def _instances(sketch):
    return _unique(get(sketch, "GetSketchBlockInstances"), lambda obj: str(obj.Name))


def _snapshot(instance):
    return {
        "definition": _definition_name(instance.Definition),
        "position_mm": [float(x) * 1000 for x in instance.InstancePosition.ArrayData],
        "angle_deg": math.degrees(instance.Angle),
        "scale": float(instance.Scale2),
    }


def inventory(sketch):
    """读取指定草图各实例的插入点、定义、角度和比例，坐标不是孔心。"""
    return {name: _snapshot(obj) for name, obj in _instances(sketch).items()}


def _position(coords):
    xyz = [*coords, 0.0] if len(coords) == 2 else list(coords)
    if xyz[2] != 0:
        raise ValueError("二维块局部 z 必须为 0")
    return xyz


def _point(sw, coords):
    import pythoncom
    from win32com.client import VARIANT

    values = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [x / 1000 for x in _position(coords)])
    return get(sw, "GetMathUtility").CreatePoint(values)


def verify_inventory(expected, found):
    """逐项比较指定清单，检测连带删除、替换、移动或多余实例。"""
    if expected.keys() != found.keys():
        raise RuntimeError(
            f"块清单不符，缺少 {sorted(expected.keys() - found.keys())}，多出 {sorted(found.keys() - expected.keys())}"
        )
    for name, want in expected.items():
        got = found[name]
        if (
            want["definition"] != got["definition"]
            or math.dist(want["position_mm"], got["position_mm"]) > 1e-5
            or abs(math.remainder(want["angle_deg"] - got["angle_deg"], 360)) > 1e-5
            or not math.isclose(want["scale"], got["scale"], abs_tol=1e-9)
        ):
            raise RuntimeError(f"草图块回读不符 {name}，预期 {want}，实际 {got}")


def _preflight(operations, items, defs):
    available = set(items)
    for step in operations:
        if (
            isinstance(step, (inputs.Insert, inputs.Replace))
            and step.definition
            and step.definition not in defs
        ):
            raise ValueError(f"定义不存在 {step.definition}")
        if isinstance(step, inputs.Insert):
            if step.file_path:
                _path(step.file_path)
        elif step.instance not in available:
            raise ValueError(f"实例不存在或已列为删除 {step.instance}")
        elif isinstance(step, inputs.Delete):
            available.remove(step.instance)
        if getattr(step, "position_mm", None) is not None:
            _position(step.position_mm)


def _insert(sw, manager, sketch, step, defs, before, loaded):
    position = _point(sw, step.position_mm)
    angle = math.radians(step.angle_deg)
    path = _path(step.file_path) if step.file_path else None
    if path and path not in loaded:
        definition = manager.MakeSketchBlockFromFile(position, str(path), False, step.scale, angle)
        if definition is None:
            raise RuntimeError("未能读取块定义")
        loaded[path] = definition
        # 从文件创建定义可能已放置第一例。只在首次导入时全量枚举。
        after = _instances(sketch)
        if after.keys() != before.keys():
            added = after.keys() - before.keys()
            if len(added) != 1 or before.keys() - after.keys():
                raise RuntimeError("导入后的实例增量不是一个")
            return added.pop(), _definition_name(definition)
    else:
        definition = loaded[path] if path else defs[step.definition]
    new = manager.InsertSketchBlockInstance(definition, position, step.scale, angle)
    if new is None or not new.Name or new.Name in before:
        raise RuntimeError("插入未返回唯一的新实例")
    return new.Name, _definition_name(definition)


def _delete(model, obj):
    model.ClearSelection2(True)
    try:
        selection = model.SelectionManager
        if (
            not obj.Select(False, get(selection, "CreateSelectData"))
            or selection.GetSelectedObjectCount2(-1) != 1
        ):
            raise RuntimeError("未唯一选中待删除的实例")
        selected = selection.GetSelectedObject6(1, -1)
        if selected is None or selected.Name != obj.Name:
            raise RuntimeError("选中的实例与目标不符")
        if not model.Extension.DeleteSelection2(0):
            raise RuntimeError("删除失败")
    finally:
        model.ClearSelection2(True)


def apply_blocks(sw, model, sketch, operations):
    """预检整个批次，逐步更新目标状态。返回期望清单及每步对应的实例名。"""
    manager = model.SketchManager
    defs = definitions(manager)
    expected = inventory(sketch)
    _preflight(operations, expected, defs)
    names = []
    loaded = {}
    objects = _instances(sketch)
    for i, step in enumerate(operations, 1):
        try:
            if isinstance(step, inputs.Insert):
                name, definition = _insert(sw, manager, sketch, step, defs, expected, loaded)
                expected[name] = {"definition": definition}
            else:
                name = step.instance
                obj = objects[name]
                if isinstance(step, inputs.Delete):
                    _delete(model, obj)
                    del expected[name]
                    objects = _instances(sketch)
                    if objects.keys() != expected.keys():
                        raise RuntimeError("删除波及其他实例")
                elif isinstance(step, inputs.Replace):
                    obj.Definition = defs[step.definition]
                    expected[name]["definition"] = step.definition
                    objects = _instances(sketch)
                else:
                    if step.position_mm is not None:
                        obj.InstancePosition = _point(sw, step.position_mm)
                    if step.scale is not None:
                        obj.Scale2 = step.scale
                    if step.angle_deg is not None:
                        obj.Angle = math.radians(step.angle_deg)
            if isinstance(step, (inputs.Insert, inputs.Move)):
                for key in ("position_mm", "scale", "angle_deg"):
                    value = getattr(step, key)
                    if value is not None:
                        expected[name][key] = _position(value) if key == "position_mm" else value
            names.append(name)
        except Exception as exc:
            raise RuntimeError(f"草图块第 {i} 步失败，已执行 {len(names)} 步，{exc}") from exc
    verify_inventory(expected, inventory(sketch))
    return expected, names


def export_block(manager, params):
    """将指定定义导出至同卷临时目录，验证后以不覆盖方式发布。"""
    destination = _path(params.output_path, output=True)
    definition = definitions(manager)[params.definition]
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        staged = Path(tmp) / destination.name
        if not definition.Save(str(staged)) or not staged.is_file() or not staged.stat().st_size:
            raise RuntimeError("无法验证导出的草图块")
        if os.name == "nt":
            os.rename(staged, destination)  # Windows 同卷重命名拒绝覆盖。
        else:
            os.link(staged, destination)
    return {"status": "ok", "output_path": str(destination), "bytes": destination.stat().st_size}
