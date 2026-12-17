"""钣金参数修改及单实体展开导出，保留原始模型与现有输出。"""

from __future__ import annotations

import math
import os
import tempfile
from pathlib import Path

from pydantic import Field, model_validator

from . import sw_cad_operations as cad
from .sw_sketch_geometry import get
from .sw_sketch_inputs import Options, Positive


class Metal(cad.Feature):
    thickness_mm: Positive | None = None
    inner_radius_mm: float | None = Field(default=None, ge=0)
    bend_deduction_mm: Positive | None = None
    k_factor: float | None = Field(default=None, gt=0, le=1)

    @model_validator(mode="after")
    def check_fields(self):
        """至少修改一项，K 因子和折弯扣除不能同时驱动。"""
        if self.bend_deduction_mm is not None and self.k_factor is not None:
            raise ValueError("折弯扣除与 K 因子只能指定一种")
        if not self.changes():
            raise ValueError("没有指定修改项")
        return self

    def changes(self):
        """取出需回读核对的已指定值。"""
        return self.model_dump(exclude_none=True, exclude={"feature_id", "name", "response_format"})


class Flat(Options):
    output_path: str = Field(min_length=1, max_length=1024)
    include_bend_lines: bool = False
    include_sketches: bool = False
    include_hidden_edges: bool = False
    include_bounding_box: bool = False
    merge_coplanar_faces: bool = False


def _parameters(data):
    allowance = get(data, "GetCustomBendAllowance")
    mode = int(allowance.Type)
    result = {
        "thickness_mm": data.Thickness * 1000,
        "inner_radius_mm": data.BendRadius * 1000,
        "allowance_type": mode,
        "material_driven": bool(data.UseMaterialSheetMetalParameters),
    }
    if mode == 4:
        result["bend_deduction_mm"] = allowance.BendDeduction * 1000
    elif mode == 2:
        result["k_factor"] = allowance.KFactor
    elif mode == 3:
        result["bend_allowance_mm"] = allowance.BendAllowance * 1000
    return result


def _uses_gauge_table(data):
    import pythoncom
    from win32com.client import VARIANT

    enabled = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_BOOL, False)
    path = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_BSTR, "")
    if data.GetUseGaugeTable(enabled, path) != 0:
        raise RuntimeError("无法核验规格表状态")
    return bool(enabled.value)


def _modify(doc, feature, spec):
    data = get(feature, "GetDefinition")
    before = _parameters(data)
    if before["material_driven"] or _uses_gauge_table(data):
        raise ValueError("参数由材料或规格表驱动，不自动解除链接")
    if not data.AccessSelections(doc, None):
        raise RuntimeError("未取得钣金特征编辑权限")
    submitted = False
    try:
        if spec.thickness_mm is not None:
            data.Thickness = spec.thickness_mm / 1000
        if spec.inner_radius_mm is not None:
            data.BendRadius = spec.inner_radius_mm / 1000
        if spec.bend_deduction_mm is not None or spec.k_factor is not None:
            allowance = get(data, "GetCustomBendAllowance")
            if spec.k_factor is not None:
                allowance.Type = 2
                allowance.KFactor = spec.k_factor
            else:
                allowance.Type = 4
                allowance.BendDeduction = spec.bend_deduction_mm / 1000
            data.SetCustomBendAllowance(allowance)
        submitted = bool(feature.ModifyDefinition(data, doc, None))
        if not submitted:
            raise RuntimeError("SOLIDWORKS 拒绝更新钣金参数")
    finally:
        if not submitted:
            get(data, "ReleaseSelectionAccess")
    cad.rebuild(doc)
    updated = cad.target(cad.features(doc), spec)
    after = _parameters(get(updated, "GetDefinition"))
    for name, value in spec.changes().items():
        if name not in after or not math.isclose(after[name], value, rel_tol=1e-8, abs_tol=1e-6):
            raise RuntimeError(f"重建后 {name} 回读不符，期望 {value}，实际 {after.get(name)}")
    return {"name": spec.name, "before": before, "after": after}


def _export(doc, path, spec):
    from .sw_export import export_flat_pattern_dxf

    return export_flat_pattern_dxf(
        doc, str(path), **spec.model_dump(exclude={"response_format", "output_path"})
    )


def _flat(doc, spec):
    dest = Path(spec.output_path)
    if (
        not dest.is_absolute()
        or dest.suffix.lower() not in (".dxf", ".dwg")
        or str(dest).startswith(("\\\\", "//"))
        or ".." in dest.parts
        or "%" in str(dest)
        or ":" in str(dest)[len(dest.anchor) :]
    ):
        raise ValueError("需要本机 DXF 或 DWG 绝对路径")
    parent = dest.parent.resolve(strict=True)
    if not parent.is_dir() or str(parent).startswith(("\\\\", "//")) or "%" in str(parent):
        raise ValueError("输出目录必须位于本机")
    dest = parent / dest.name
    if os.path.lexists(dest):
        raise FileExistsError("拒绝覆盖已有展开图")
    bodies = doc.GetBodies2(0, False) or ()
    if len(bodies) != 1 or not get(bodies[0], "IsSheetMetal"):
        raise ValueError("仅支持一个钣金实体，防止导错多实体的展开图")
    if not get(doc, "GetPathName") or doc.SelectionManager.GetSelectedObjectCount2(-1):
        raise ValueError("需要已保存的零件路径和空选择集")
    with tempfile.TemporaryDirectory(dir=parent) as tmp:
        staged = Path(tmp) / ("flat" + dest.suffix)
        if not _export(doc, staged, spec) or not staged.is_file() or not staged.stat().st_size:
            raise RuntimeError("未生成展开文件")
        if dest.suffix.lower() == ".dxf":
            import ezdxf

            drawing = ezdxf.readfile(staged)
            if not drawing.modelspace().query("LINE ARC CIRCLE ELLIPSE SPLINE LWPOLYLINE POLYLINE INSERT"):
                raise RuntimeError("DXF 模型空间未读到可用几何")
            validation = "dxf_modelspace"
        else:
            with staged.open("rb") as stream:
                if not stream.read(6).startswith(b"AC10"):
                    raise RuntimeError("DWG 头部异常")
            validation = "dwg_header_only"
        if os.name == "nt":
            os.rename(staged, dest)
        else:
            os.link(staged, dest)
    return {"output_path": str(dest), "bytes": dest.stat().st_size, "checked": validation}


def execute(doc, action, spec):
    """检查钣金主特征与展开特征，按精确目标修改或导出。"""
    if get(doc, "GetType") != 1:
        raise ValueError("钣金操作需要零件文档")
    if action == "export_flat_pattern":
        return _flat(doc, spec)
    tree = cad.features(doc)
    metal = [(f, row) for f, row in tree if row["type"] == "SheetMetal"]
    if action == "inspect_sheet_metal":
        return {
            "features": [{**row, **_parameters(get(f, "GetDefinition"))} for f, row in metal],
            "flat_patterns": [row for _, row in tree if row["type"] == "FlatPattern"],
        }
    if action != "set_sheet_metal_parameters":
        raise ValueError("未知钣金操作")
    return _modify(doc, cad.target(metal, spec), spec)
