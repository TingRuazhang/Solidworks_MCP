"""零件草图入口。一次持锁调用完成定位、编辑、退出和重建，不自动保存。"""

from __future__ import annotations

from . import sw_sketch_blocks as blocks
from . import sw_sketch_geometry as geo
from . import sw_sketch_inputs as inp
from .sw_sketch_geometry import get

TOOLS = {
    "list_sketches": (inp.Options, "列出零件所有二维及三维草图，含已被特征吸收的草图。"),
    "inspect_sketch": (inp.Target, "检查草图几何、点与段引用、尺寸、约束及完全定义状态。"),
    "create_sketch": (inp.Create, "新建独立草图并批量画几何，plane 为 null 时创建三维草图。"),
    "edit_sketch": (inp.Edit, "编辑草图点位置、圆弧半径或构造线状态，使用 inspect_sketch 返回的引用。"),
    "draw_entities": (inp.Draw, "在已有草图批量画线、点、圆、圆弧、矩形、多边形、椭圆、槽和样条。"),
    "sketch_pattern": (inp.Pattern, "草图阵列，支持线性阵列和圆周阵列。"),
    "sketch_mirror": (inp.Mirror, "草图镜像，选定直构造线为对称轴。"),
    "add_sketch_relation": (inp.Relation, "添加草图几何关系与约束，如水平、相切、同心、重合。"),
    "add_sketch_dimension": (inp.Dimension, "添加草图驱动尺寸标注，长度为毫米，角度为度。"),
    "fully_define_sketch": (inp.Target, "完全定义草图，用原点和驱动尺寸，检查固定关系。"),
    "list_sketch_blocks": (inp.Blocks, "列出草图块定义和实例，返回插入点、角度与比例。"),
    "insert_sketch_block": (inp.InsertBlock, "插入草图块，来源为已有定义或本地 SLDBLK 文件。"),
    "replace_sketch_block": (inp.ReplaceBlock, "替换草图块实例的定义并检查变换。"),
    "move_sketch_block": (inp.MoveBlock, "移动草图块、旋转或缩放指定实例。"),
    "delete_sketch_block": (inp.DeleteBlock, "删除草图块，按实例全名选择并复核其余实例。"),
    "export_sketch_block": (inp.ExportBlock, "导出草图块到新 SLDBLK 文件，拒绝覆盖。"),
    "batch_sketch_blocks": (inp.Batch, "批量草图块操作，支持排孔、插入、移动、替换和删除。"),
}


def _features(model):
    from .sw_assembly import iter_feature_tree

    result = {}
    for feature, depth in iter_feature_tree(model):
        kind = get(feature, "GetTypeName2")
        if kind in ("ProfileFeature", "3DProfileFeature"):
            name = str(feature.Name)
            if name in result and get(result[name][0], "GetID") != get(feature, "GetID"):
                raise ValueError(f"草图名称不唯一 {name}")
            result[name] = feature, kind == "3DProfileFeature", depth
    return result


def _find(features, name):
    if name not in features:
        raise ValueError(f"未找到精确草图名 {name!r}，请先 list_sketches")
    feature, is3d, _ = features[name]
    sketch = get(feature, "GetSpecificFeature2")
    if sketch is None:
        raise RuntimeError(f"无法读取草图 {name}")
    return feature, sketch, is3d


def _mutate(sw, model, action, params, features):
    manager = model.SketchManager
    if manager.ActiveSketch is not None:
        raise ValueError("已有草图正在编辑，保留用户编辑状态")
    create = action == "create_sketch"
    if create:
        is3d = params.plane is None
        geo.validate_entities(params.entities, is3d)
        if params.name:
            from .sw_assembly import iter_feature_tree

            if any(str(f.Name).casefold() == params.name.casefold() for f, _ in iter_feature_tree(model)):
                raise ValueError("已存在同名特征")
    else:
        feature, sketch, is3d = _find(features, params.sketch)
        if isinstance(params, inp.Draw):
            geo.validate_entities(params.entities, is3d)
        if is3d and action not in ("draw_entities", "edit_sketch", "add_sketch_relation"):
            raise ValueError("此操作仅用于二维草图")
    expected = None
    model.ClearSelection2(True)
    try:
        if create:
            if is3d:
                manager.Insert3DSketch(True)
            else:
                from .sw_part import start_sketch

                start_sketch(model, params.plane)
        else:
            if not feature.Select2(False, 0) or model.SelectionManager.GetSelectedObjectCount2(-1) != 1:
                raise RuntimeError("未能唯一选中草图")
            get(model, "EditSketch")
        active = manager.ActiveSketch
        if active is None or bool(get(active, "Is3D")) != is3d:
            raise RuntimeError("未能进入正确的草图编辑模式")
        if not create and active != sketch and sw.IsSame(active, sketch) != 1:
            raise RuntimeError("编辑中的草图与目标不一致")
        model.ClearSelection2(True)
        before = geo.counts(active)
        if "sketch_block" in action:
            operations = params.operations if isinstance(params, inp.Batch) else [params]
            expected, names = blocks.apply_blocks(sw, model, active, operations)
            result = {"instances": names, "completed": len(names)}
        else:
            result = geo.change(sw, model, active, params)
    finally:
        try:
            if manager.ActiveSketch is not None:
                close = manager.Insert3DSketch if get(manager.ActiveSketch, "Is3D") else manager.InsertSketch
                close(True)
                if manager.ActiveSketch is not None:
                    raise RuntimeError("未能退出草图，请检查桌面状态")
        finally:
            model.ClearSelection2(True)
    if not get(model, "EditRebuild3"):
        raise RuntimeError("模型重建失败")
    after = _features(model)
    if create:
        added = after.keys() - features.keys()
        if len(added) != 1:
            raise RuntimeError("无法定位唯一新草图")
        name = added.pop()
        if params.name and name != params.name:
            after[name][0].Name = params.name
            name = params.name
            after = _features(model)
    else:
        name = params.sketch
    _, saved, _ = _find(after, name)
    if expected is not None:
        blocks.verify_inventory(expected, blocks.inventory(saved))
    checked = geo.verify(saved, params, before, result)
    return {"status": "ok", "sketch": name, "auto_saved": False, **result, **checked}


def execute(sw, model, action, params):
    """接收已锁定的零件文档及类型化输入，返回回读数据或明确的失败信息。"""
    if action == "export_sketch_block":
        return blocks.export_block(model.SketchManager, params)
    features = _features(model)
    if action == "list_sketches":
        return {
            "status": "ok",
            "sketches": [
                {"name": name, "is_3d": item[1], "depth": item[2]} for name, item in features.items()
            ],
        }
    if action == "inspect_sketch":
        _, sketch, is3d = _find(features, params.sketch)
        return {"status": "ok", "sketch": params.sketch, "is_3d": is3d, **geo.inspect_geometry(sketch)}
    if action == "list_sketch_blocks":
        names = [params.sketch] if params.sketch else list(features)
        return {
            "status": "ok",
            "definitions": sorted(blocks.definitions(model.SketchManager)),
            "sketches": {name: blocks.inventory(_find(features, name)[1]) for name in names},
        }
    try:
        return _mutate(sw, model, action, params, features)
    except Exception as exc:
        # 未知的撤消栈可能含用户先前的操作，严禁盲目自动 Undo。
        raise RuntimeError(f"{exc}。未保存，内存中可能有部分修改，请复核后再试。") from exc
