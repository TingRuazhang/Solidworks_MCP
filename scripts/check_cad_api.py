"""安装后接口自检。默认只读元数据，可选仅附着已打开的零件，不启动或保存 CAD。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import sw_api_catalog as api
from scripts import sw_api_dispatch as native
from scripts import sw_sketch_inputs, sw_sketch_tools


def read_active(index):
    """仅读取用户已打开的零件和草图计数，不打印文件名或模型几何。"""
    from win32com.client import GetActiveObject

    sw = GetActiveObject("SldWorks.Application")
    doc = sw.ActiveDoc
    if doc is None or sw_sketch_tools.get(doc, "GetType") != 1:
        raise RuntimeError("请先在当前桌面打开用于验证的零件")
    if doc.SketchManager.ActiveSketch is not None:
        raise RuntimeError("草图正在编辑，保留原状态，跳过本次验证")
    version = str(sw_sketch_tools.get(sw, "RevisionNumber"))
    if version.split(".")[0] != index.modules["sldworks"]["version"].split(".")[0]:
        raise RuntimeError("接口库主版本与桌面 SOLIDWORKS 不一致")

    def verify():
        if sw.ActiveDoc != doc:
            raise RuntimeError("活动文档已变化")

    calls = [
        native.Call(key="sldworks.IModelDoc2.method:GetType"),
        native.Call(key="sldworks.IModelDoc2.get:SketchManager", alias="manager", expect="non_null"),
        native.Call(key="sldworks.ISketchManager.method:GetSketchBlockDefinitionCount", target="manager"),
    ]
    report = native.run(native.prepare(index, calls), sw, doc, verify)
    if report["status"] != "ok" or report["results"][0]["value"] != 1:
        raise RuntimeError(report.get("message", "原生调度未返回零件类型"))
    verify()
    result = sw_sketch_tools.execute(sw, doc, "list_sketches", sw_sketch_inputs.Options())
    return {
        "revision": version,
        "sketches": len(result["sketches"]),
        "block_definitions": report["results"][2]["value"],
        "native_steps": report["completed"],
    }


def main():
    """输出本机元数据统计，缺失核心成员或程序集扫描不完整时返回非零退出码。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--active-part", action="store_true", help="附着已经打开的 SOLIDWORKS 零件进行只读检查"
    )
    options = parser.parse_args()
    index = api.installed()
    report = index.coverage()
    report["missing_default_members"] = sorted(api.DEFAULT_KEYS - index.by_key.keys())
    report["restricted_default_members"] = sorted(
        key
        for key in api.DEFAULT_KEYS & index.by_key.keys()
        if index.reason(key, api._restriction(index.by_key[key]), api.DEFAULT_KEYS)
    )
    if options.active_part:
        report["active_part"] = read_active(index)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(
        report["status"] != "ok"
        or bool(report["missing_default_members"] or report["restricted_default_members"])
    )


if __name__ == "__main__":
    raise SystemExit(main())
