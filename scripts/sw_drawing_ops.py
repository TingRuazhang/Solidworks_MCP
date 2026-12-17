"""按页定位工程图视图、标注和表格。不依赖 GetViews 返回的页序。"""

from __future__ import annotations

import math

from pydantic import Field

from . import sw_cad_operations as cad
from .sw_sketch_geometry import get
from .sw_sketch_inputs import Name, Options, Positive


class SheetFilter(cad.Page):
    sheet: Name | None = None


class Sheet(Options):
    sheet: Name


class RenameSheet(Sheet):
    new_name: Name


class SheetScale(Sheet):
    numerator: Positive
    denominator: Positive
    scale_annotation_positions: bool = False
    scale_annotation_text: bool = False


class View(Sheet):
    view: Name


class MoveView(View):
    position_mm: tuple[float, float]


class ViewScale(View):
    scale: Positive = Field(description="独立比例，例如 1:2 填 0.5")


class Table(View):
    table_index: int = Field(ge=0)
    first_row: int = Field(default=0, ge=0)
    first_column: int = Field(default=0, ge=0)
    rows: int = Field(default=30, ge=1, le=100)
    columns: int = Field(default=20, ge=1, le=50)


def _sheet_name(sheet):
    return str(get(sheet, "GetName"))


def _current(doc):
    return _sheet_name(get(doc, "GetCurrentSheet"))


def _sheet_info(sheet):
    properties = get(sheet, "GetProperties2")
    if len(properties) < 7 or not properties[3]:
        raise RuntimeError("图纸比例不可读，请检查是否以仅查看方式打开")
    return {
        "sheet": _sheet_name(sheet),
        "width_mm": properties[5] * 1000,
        "height_mm": properties[6] * 1000,
        "numerator": properties[2],
        "denominator": properties[3],
    }


def _sheets(doc, action, spec):
    names = list(get(doc, "GetSheetNames") or ())
    if action == "list_drawing_sheets":
        return {"active": _current(doc), "items": [_sheet_info(doc.Sheet(name)) for name in names]}
    if spec.sheet not in names:
        raise ValueError("未找到指定图纸页")
    if action == "activate_drawing_sheet":
        if not doc.ActivateSheet(spec.sheet) or _current(doc) != spec.sheet:
            raise RuntimeError("未能切换到指定图纸页")
        return {"active": spec.sheet}
    sheet = doc.Sheet(spec.sheet)
    if action == "rename_drawing_sheet":
        if spec.new_name.casefold() in {s.casefold() for s in names}:
            raise ValueError("新图纸名称已占用")
        sheet.SetName(spec.new_name)
        current = list(get(doc, "GetSheetNames"))
        if _sheet_name(sheet) != spec.new_name or set(current) != (set(names) - {spec.sheet}) | {
            spec.new_name
        }:
            raise RuntimeError("图纸页名称回读不符")
        return {"sheet": spec.new_name}
    if _current(doc) != spec.sheet:
        raise ValueError("设置比例前请先激活目标页")
    if not sheet.SetScale(
        spec.numerator, spec.denominator, spec.scale_annotation_positions, spec.scale_annotation_text
    ):
        raise RuntimeError("无法修改图纸比例")
    cad.rebuild(doc)
    result = _sheet_info(doc.Sheet(spec.sheet))
    if not math.isclose(result["numerator"] / result["denominator"], spec.numerator / spec.denominator):
        raise RuntimeError("图纸比例回读不符")
    return result


def _view_groups(doc, sheet):
    names = set(get(doc, "GetSheetNames") or ())
    if sheet is not None and sheet not in names:
        raise ValueError("不存在指定图纸页")
    groups = {}
    for group in get(doc, "GetViews") or ():
        if not group:
            raise RuntimeError("出现空图纸视图组")
        # 每组第一个视图属于图纸自身，包含表格与整页注释。
        owner = group[0].Sheet
        name = _sheet_name(owner) if owner is not None else str(get(group[0], "GetName2"))
        if name in groups or name not in names:
            raise RuntimeError("图纸页与视图之间的对应关系不明确")
        groups[name] = group
    if groups.keys() != names:
        raise RuntimeError("存在未读出的图纸页，不能确认完整性")
    return groups if sheet is None else {sheet: groups[sheet]}


def _view(doc, spec, *, allow_sheet=False):
    group = _view_groups(doc, spec.sheet)[spec.sheet]
    return cad.exact(group if allow_sheet else group[1:], spec.view, lambda obj: get(obj, "GetName2"))


def _view_info(view):
    return {
        "position_mm": [n * 1000 for n in view.Position],
        "scale": view.ScaleDecimal,
        "use_sheet_scale": bool(view.UseSheetScale),
        "position_locked": bool(view.PositionLocked),
        "outline_mm": [n * 1000 for n in get(view, "GetOutline")],
        "model": get(view, "GetReferencedModelName"),
        "configuration": view.ReferencedConfiguration,
    }


def _point(values):
    import pythoncom
    from win32com.client import VARIANT

    return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [v / 1000 for v in values])


def _change_view(doc, spec):
    if _current(doc) != spec.sheet:
        raise ValueError("请先激活目标页")
    view = _view(doc, spec)
    move = isinstance(spec, MoveView)
    if move:
        if view.PositionLocked:
            raise ValueError("视图位置已锁定")
        view.Position = _point(spec.position_mm)
    else:
        view.UseSheetScale = False
        view.ScaleDecimal = spec.scale
    cad.rebuild(doc)
    result = _view_info(_view(doc, spec))
    if move:
        if math.dist(result["position_mm"], spec.position_mm) > 1e-4:
            raise RuntimeError("视图位置回读不符，请检查视图对齐约束")
    elif result["use_sheet_scale"] or not math.isclose(result["scale"], spec.scale):
        raise RuntimeError("独立视图比例回读不符")
    return result


def _table_info(table):
    return {"type": int(table.Type), "rows": int(table.TotalRowCount), "columns": int(table.TotalColumnCount)}


def _table(doc, spec):
    view = _view(doc, spec, allow_sheet=True)
    tables = get(view, "GetTableAnnotations") or ()
    if spec.table_index >= len(tables):
        raise ValueError("表格索引超出范围")
    table = tables[spec.table_index]
    info = _table_info(table)
    end_row = min(info["rows"], spec.first_row + spec.rows)
    end_col = min(info["columns"], spec.first_column + spec.columns)
    if spec.first_row >= end_row or spec.first_column >= end_col:
        raise ValueError("起始单元格超出范围")
    cells = [
        [table.DisplayedText2(r, c, True) for c in range(spec.first_column, end_col)]
        for r in range(spec.first_row, end_row)
    ]
    return {
        **info,
        "cells": cells,
        "next_row": end_row if end_row < info["rows"] else None,
        "next_column": end_col if end_col < info["columns"] else None,
    }


def _list(doc, action, spec):
    rows = []
    for sheet, group in _view_groups(doc, spec.sheet).items():
        for i, view in enumerate(group):
            ref = {"sheet": sheet, "view": get(view, "GetName2")}
            if action == "list_drawing_views":
                if i:
                    rows.append((ref, view))
            elif action == "list_drawing_tables":
                for j, table in enumerate(get(view, "GetTableAnnotations") or ()):
                    rows.append(({**ref, "table_index": j}, table))
            elif action == "list_drawing_notes":
                rows.extend((ref, note) for note in get(view, "GetNotes") or ())
            elif action == "inspect_dangling_annotations":
                rows.extend((ref, ann) for ann in get(view, "GetAnnotations") or () if get(ann, "IsDangling"))
            else:
                raise ValueError("未知工程图操作")

    def convert(item):
        ref, obj = item
        if action == "list_drawing_views":
            return {**ref, **_view_info(obj)}
        if action == "list_drawing_tables":
            return {**ref, **_table_info(obj)}
        if action == "list_drawing_notes":
            ann = get(obj, "GetAnnotation")
            return {
                **ref,
                "name": get(obj, "GetName"),
                "text": get(obj, "GetText"),
                "position_mm": [x * 1000 for x in get(ann, "GetPosition")] if ann is not None else None,
            }
        return {**ref, "name": get(obj, "GetName"), "type": get(obj, "GetType"), "dangling": True}

    return cad.page(rows, spec, convert)


def execute(doc, action, spec):
    """以活动工程图为边界执行，视图写入不会隐式切换图纸页。"""
    if get(doc, "GetType") != 3:
        raise ValueError("需要活动工程图")
    if action in (
        "list_drawing_sheets",
        "activate_drawing_sheet",
        "rename_drawing_sheet",
        "set_drawing_sheet_scale",
    ):
        return _sheets(doc, action, spec)
    if action == "read_drawing_table":
        return _table(doc, spec)
    if action in ("move_drawing_view", "set_drawing_view_scale"):
        return _change_view(doc, spec)
    return _list(doc, action, spec)
