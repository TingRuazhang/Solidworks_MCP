"""用实际输入类型生成独立 MCP Schema，在网关初始化前注册。"""

import policy

from scripts import sw_api_catalog as catalog
from scripts import sw_api_dispatch as dispatch
from scripts import sw_sketch_inputs as inputs
from scripts import sw_sketch_tools as sketches

_API = {
    "api_catalog": (catalog.Query, "检索本机 SOLIDWORKS API 目录、参数签名、枚举和调用权限，无需联网。"),
    "api_coverage": (inputs.Options, "统计本机 API 覆盖范围、程序集、可调度性和扫描错误。"),
    "api_plan": (dispatch.Batch, "预检原生 API 调用计划、参数、引用和许可，不连接或修改文档。"),
    "api_invoke": (dispatch.Invoke, "按目录 key 执行一个获准的 SOLIDWORKS 原生 API，单位为米、弧度。"),
    "api_batch": (dispatch.Batch, "批量调用原生 API，按别名传递 COM 对象，失败即停，单位为米、弧度。"),
}


def _api(action, params, active):
    index = catalog.installed()
    if action == "api_coverage":
        return index.coverage()
    if action == "api_catalog":
        return index.search(params)
    plan = dispatch.prepare(index, [params.call] if action == "api_invoke" else params.calls)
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
                return sketches.execute(*part(), action, params)

            return run_locked(
                operation,
                response_enum(params.response_format),
                load_automation=not (read and action in _API),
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
