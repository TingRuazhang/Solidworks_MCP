"""用实际输入类型生成独立 MCP Schema，在网关初始化前注册。"""

import policy

from scripts import sw_api_catalog as catalog
from scripts import sw_api_dispatch as dispatch
from scripts import sw_cad_operations as cad
from scripts import sw_drawing_ops as drawing
from scripts import sw_sheet_metal_ops as metal
from scripts import sw_sketch_inputs as inputs
from scripts import sw_sketch_tools as sketches

_API = {
    "api_read": (dispatch.Batch, "原生 API 只读批量查询，可复用对象，不允许任何写入成员。"),
    "api_map": (dispatch.Map, "批量读取对象数组属性，将实体、面、组件或视图投影为分页表格。"),
    "api_catalog": (catalog.Query, "检索本机 SOLIDWORKS API 目录、参数签名、枚举和调用权限，无需联网。"),
    "api_coverage": (inputs.Options, "统计本机 API 覆盖范围、程序集、可调度性和扫描错误。"),
    "api_plan": (dispatch.Batch, "预检原生 API 调用计划、参数、引用和许可，不连接或修改文档。"),
    "api_invoke": (dispatch.Invoke, "按目录 key 执行一个获准的 SOLIDWORKS 原生 API，单位为米、弧度。"),
    "api_batch": (dispatch.Batch, "批量调用原生 API，按别名传递 COM 对象，失败即停，单位为米、弧度。"),
}


_CAD = {
    "list_features": (cad.Page, "列出特征树，按层级读取特征名称、类型和 ID。", cad),
    "rename_feature": (cad.Rename, "重命名特征，按 ID 和完整名称核验。", cad),
    "set_feature_suppression": (cad.Suppress, "压缩特征或解除压缩，仅当前配置。", cad),
    "list_bodies": (cad.Page, "列出零件实体、面数、边数、包围盒和钣金标记。", cad),
    "list_equations": (cad.Page, "列出方程式和全局变量，保留原始系统值。", cad),
    "list_custom_properties": (cad.PropertyScope, "查看自定义属性及配置特定属性，生成删除前核验摘要。", cad),
    "delete_custom_properties": (
        cad.DeleteProperties,
        "删除自定义属性，核对属性预览摘要和指定配置，不保存。",
        cad,
    ),
    "list_components": (cad.Components, "列出装配组件、引用配置、固定、隐藏和压缩状态。", cad),
    "set_component_visibility": (cad.Visibility, "显示或隐藏装配组件，按组件完整名称核验。", cad),
    "list_mates": (cad.Page, "列出装配配合、类型、方向和关联组件。", cad),
    "inspect_sheet_metal": (inputs.Options, "检查钣金参数、板厚、折弯内半径、折弯扣除和展开特征。", metal),
    "set_sheet_metal_parameters": (metal.Metal, "修改钣金厚度、内半径和折弯扣除，重建后回读。", metal),
    "export_flat_pattern": (metal.Flat, "导出钣金展开图 DXF 或 DWG，可包含折弯线，禁止覆盖。", metal),
    "list_drawing_sheets": (inputs.Options, "列出图纸页、幅面、比例与当前图纸。", drawing),
    "activate_drawing_sheet": (drawing.Sheet, "切换图纸页，核对活动图纸。", drawing),
    "rename_drawing_sheet": (drawing.RenameSheet, "重命名图纸页并回读。", drawing),
    "set_drawing_sheet_scale": (drawing.SheetScale, "设置图纸比例，可选缩放标注位置和文字高度。", drawing),
    "list_drawing_views": (drawing.SheetFilter, "列出工程图视图、引用模型、比例和边界。", drawing),
    "move_drawing_view": (drawing.MoveView, "移动工程图视图，在当前页按毫米定位。", drawing),
    "set_drawing_view_scale": (drawing.ViewScale, "修改工程图视图比例，核验独立比例。", drawing),
    "list_drawing_notes": (drawing.SheetFilter, "读取工程图注释文字和位置，包含图纸页上的注释。", drawing),
    "list_drawing_tables": (drawing.SheetFilter, "列出工程图表格、明细表和行列数。", drawing),
    "read_drawing_table": (drawing.Table, "读取工程图表格单元格，含隐藏行列，分页返回。", drawing),
    "inspect_dangling_annotations": (drawing.SheetFilter, "查找工程图悬空标注和丢失引用的注释。", drawing),
}


def _api(action, params, active):
    index = catalog.installed()
    if action == "api_coverage":
        return index.coverage()
    if action == "api_catalog":
        return index.search(params)
    if action == "api_map":
        plan, fields = dispatch.prepare_map(index, params)
    else:
        plan = dispatch.prepare(
            index, [params.call] if action == "api_invoke" else params.calls, read_only=action == "api_read"
        )
    if action == "api_plan":
        return {"status": "ok", "dry_run": True, "steps": len(plan), "runtime_verified": False}
    sw, doc = active()
    major = index.modules["sldworks"]["version"].split(".")[0]
    if str(sketches.get(sw, "RevisionNumber")).split(".")[0] != major:
        raise RuntimeError("活动 SOLIDWORKS 主版本与扫描目录不符，请检查 SW_MCP_INTEROP_DIR")
    original_path = sketches.get(doc, "GetPathName")

    def verify():
        current = sw.ActiveDoc
        if current is None or current != doc or sketches.get(current, "GetPathName") != original_path:
            raise RuntimeError("活动文档已切换或路径已变化")

    if action == "api_map":
        return dispatch.run(
            plan,
            sw,
            doc,
            verify,
            collect=lambda values: dispatch.project(values, fields, params.offset, params.limit, verify),
        )
    return dispatch.run(plan, sw, doc, verify)


def register_tools(mcp, part, active, run_locked, response_enum):
    """为每个操作生成明确的参数类型与副作用注解，实际调用沿用服务端锁。"""

    def register(action, schema, description):
        name = "solidworks_" + action
        effect, _ = policy.classify(name)
        read = effect == policy.Effect.READ

        def tool(params):
            def operation():
                if action in _API:
                    return _api(action, params, active)
                if action in _CAD:
                    _, doc = active()
                    module = _CAD[action][2]
                    if not read and doc.SketchManager.ActiveSketch is not None:
                        raise ValueError("用户正在编辑草图，请先退出编辑")
                    try:
                        result = module.execute(doc, action, params)
                    except Exception as exc:
                        if read:
                            raise
                        raise RuntimeError(f"{exc}。文档未自动保存，可能留有部分修改，请检查。") from exc
                    return {"status": "ok", **result}
                return sketches.execute(*part(), action, params)

            return run_locked(
                operation,
                response_enum(params.response_format),
                load_automation=action not in {"api_catalog", "api_coverage", "api_plan"},
            )

        tool.__name__ = name
        tool.__annotations__ = {"params": schema, "return": str}
        mcp.tool(
            name=name,
            description=description,
            annotations={
                "readOnlyHint": read,
                "destructiveHint": effect == policy.Effect.DESTRUCTIVE,
                "idempotentHint": read,
                "openWorldHint": False,
            },
        )(tool)

    for action, (schema, description) in {**sketches.TOOLS, **_API}.items():
        register(action, schema, description)
    for action, (schema, description, _) in _CAD.items():
        register(action, schema, description)
