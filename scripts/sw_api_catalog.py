"""按已安装的 SOLIDWORKS Interop 程序集建立离线目录，不要求打开 CAD。"""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections import Counter
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field

from .sw_api_profiles import EDIT_KEYS, PROFILES, READ_KEYS
from .sw_sketch_inputs import Options


class Query(Options):
    query: str = Field(
        default="", max_length=160, description="中英文关键词、接口名、成员名或完整 key，空字符串浏览"
    )
    module: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_]{1,64}$")
    interface: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_]{1,128}$")
    kind: Literal["method", "get", "set", "enum"] | None = None
    enabled_only: bool = False
    read_only: bool = Field(default=False, description="只返回允许通过 api_read 或 api_map 读取的成员")
    profile: Literal["model", "solid", "sketch", "sheet_metal", "assembly", "drawing"] | None = None
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=10, ge=1, le=50)


# 可组合的常用原生操作。仅使用精确的程序集、IID 对应接口、访问方式和成员。
_DEFAULTS = {
    "ISldWorks": "GetMathUtility RevisionNumber GetProcessID",
    "IModelDoc2": "GetTitle GetType GetPathName GetSaveFlag FirstFeature GetUnits InsertFeatureShell "
    "Parameter get:Extension get:SketchManager get:FeatureManager get:SelectionManager "
    "get:ConfigurationManager GetConfigurationNames GetConfigurationByName EditRebuild3 "
    "ForceRebuild3 GraphicsRedraw2 ViewZoomtofit2 ClearSelection2",
    "IModelDocExtension": "CreateMassProperty get:CustomPropertyManager",
    "IConfigurationManager": "get:ActiveConfiguration",
    "IConfiguration": "get:Name get:Description GetRootComponent3",
    "ICustomPropertyManager": "GetNames Get6 GetAll3 get:Count",
    "ISelectionMgr": "GetSelectedObjectCount2 GetSelectedObject6 GetSelectedObjectType3",
    "IFeature": "get:Name GetID GetTypeName2 GetNextFeature GetFirstSubFeature GetNextSubFeature "
    "GetSpecificFeature2 GetDefinition GetChildren GetParents Select2",
    "IPartDoc": "FeatureByName GetBodies2 GetPartBox GetMaterialPropertyName2",
    "IAssemblyDoc": "FeatureByName GetComponentCount GetComponents GetComponentByName GetBox",
    "IComponent2": "get:Name2 GetPathName GetBox GetChildren GetSuppression get:Transform2 IsFixed",
    "IDrawingDoc": "FeatureByName GetSheetNames GetCurrentSheet GetFirstView GetViews",
    "ISheet": "GetName GetProperties2 GetViews",
    "IView": "GetName2 GetOutline GetNextView get:ScaleDecimal get:Position",
    "IBody2": "get:Name GetBodyBox GetFaces GetEdges GetFaceCount GetMassProperties",
    "IFace2": "GetArea GetSurface GetBox GetEdges",
    "IEdge": "GetStartVertex GetEndVertex GetCurve",
    "IVertex": "GetPoint",
    "ISurface": "IsPlane IsCylinder get:CylinderParams get:PlaneParams",
    "IMassProperty": "get:Mass get:Volume get:SurfaceArea get:CenterOfMass",
    "ISketchManager": "get:ActiveSketch GetSketchBlockDefinitions GetSketchBlockDefinitionCount",
    "ISketch": "GetSketchSegments GetSketchPoints2 GetSketchBlockInstances GetConstrainedStatus Is3D",
    "ISketchPoint": "get:X get:Y get:Z GetID",
    "ISketchSegment": "GetType GetID GetLength GetName get:ConstructionGeometry",
    "ISketchBlockInstance": "get:Definition get:InstancePosition get:Angle get:Scale2 get:Name",
    "ISketchBlockDefinition": "GetFeature GetInstances GetInstanceCount",
    "IMathUtility": "CreatePoint CreateVector CreateTransform",
    "IMathPoint": "get:ArrayData MultiplyTransform",
    "IMathTransform": "get:ArrayData Inverse",
    "IDimension": "get:SystemValue get:FullName get:DrivenState GetType",
    "IFeatureManager": "FeatureExtrusion3 FeatureCut4 FeatureRevolve2 InsertFeatureChamfer "
    "InsertSheetMetalBaseFlange2 InsertSheetMetalEdgeFlange2 InsertSheetMetalHem2 "
    "InsertRefPlane FeatureFillet3 InsertMirrorFeature2 FeatureLinearPattern5",
}
DEFAULT_KEYS = (
    READ_KEYS
    | EDIT_KEYS
    | frozenset(
        f"sldworks.{iface}.{token if ':' in token else 'method:' + token}"
        for iface, members in _DEFAULTS.items()
        for token in members.split()
    )
)

_TERMS = {
    "草图块": "SketchBlock",
    "草图": "Sketch",
    "装配": "Assembly",
    "自定义属性": "CustomProperty",
    "方程式": "Equation",
    "展开": "FlatPattern",
    "折弯扣除": "BendDeduction",
    "厚度": "Thickness",
    "半径": "Radius",
    "图纸页": "Sheet",
    "注释": "Note",
    "表格": "Table",
    "配合": "Mate",
    "零件": "Part",
    "钣金": "SheetMetal",
    "折弯": "Bend",
    "工程图": "Drawing",
    "视图": "View",
    "组件": "Component",
    "拉伸": "Extrusion",
    "切除": "Cut",
    "旋转": "Revolve",
    "倒角": "Chamfer",
    "圆角": "Fillet",
    "阵列": "Pattern",
    "镜像": "Mirror",
    "选择": "Select",
    "尺寸": "Dimension",
    "标注": "Annotation",
    "孔": "Hole",
    "属性": "Property",
    "配置": "Configuration",
    "材料": "Material",
    "质量": "Mass",
    "特征": "Feature",
    "实体": "Body",
    "焊件": "Weldment",
    "运动": "Motion",
    "仿真": "Simulation",
}


def _redist():
    folder = os.environ.get("SW_MCP_INTEROP_DIR")
    if folder:
        path = Path(folder)
    else:
        from .cad_installation import discover_installation

        def local_file(path):
            try:
                return not str(path).startswith("\\\\") and path.is_file()
            except OSError:
                return False

        exe = discover_installation("solidworks", exists=local_file).get("executable")
        if not exe:
            raise RuntimeError(
                "未找到 SOLIDWORKS，请在服务端配置 SW_MCP_INTEROP_DIR 指向安装目录下 api/redist"
            )
        path = Path(exe).parent / "api" / "redist"
    if not path.is_absolute() or not path.is_dir() or str(path.resolve()).startswith("\\\\"):
        raise ValueError("Interop 目录必须为本机安装目录")
    return path.resolve()


@lru_cache(maxsize=2)
def _load(folder, fingerprint):
    helper = Path(__file__).with_name("sw_interop_catalog.ps1")
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    run = subprocess.run(
        [str(powershell), "-NoProfile", "-NonInteractive", "-Command", helper.read_text(encoding="utf-8")],
        env={**os.environ, "SW_MCP_INTEROP_DIR": str(folder)},
        capture_output=True,
        timeout=120,
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if run.returncode:
        raise RuntimeError("接口目录生成失败 " + run.stderr.decode("utf-8", "replace")[:500])
    records = [json.loads(line) for line in run.stdout.decode("utf-8-sig").splitlines() if line.strip()]
    if {r["module"] for r in records} != {name.split(".")[2].lower() for name, *_ in fingerprint}:
        raise RuntimeError("扫描结果与程序集清单不一致")
    return Catalog(records)


def installed():
    """读取本机目录。DLL 版本、大小或路径变化后重新生成内存索引。"""
    folder = _redist()
    fingerprint = tuple(
        sorted(
            (p.name, p.stat().st_size, p.stat().st_mtime_ns) for p in folder.glob("SolidWorks.Interop.*.dll")
        )
    )
    if not fingerprint:
        raise ValueError("目录中没有 SOLIDWORKS Interop 程序集")
    return _load(folder, fingerprint)


def _restriction(row):
    iface, name, kind = row[:3]
    if kind == "enum":
        return "constant"
    if not row[7] or row[6] is None or not re.fullmatch(r"I[A-Z]\w*", iface):
        return "no_dispatch_or_callback"
    if name.startswith("I") and name[1:2].isupper():
        return "in_process"
    if re.search(
        r"macro|addin|runcommand|runscript|runprogram|exitapp|sendmsg|shellopen", name, re.IGNORECASE
    ):
        return "external_execution"
    if any("*" in t or "Ptr" in t for t in (row[3], *(p[1] for p in row[4]))):
        return "native_pointer"
    if row[3].endswith("&") or any(p[1].endswith("&") and not p[2] for p in row[4]):
        return "native_reference"
    return None


# 仅在严格服务端审批模式下由 ToolGate 在调用期间设定，不接收客户端配置。
review_context = ContextVar("sw_api_review", default=False)


def _allowed():
    return DEFAULT_KEYS | frozenset(
        s.strip() for s in os.getenv("SW_MCP_API_ALLOW", "").split(",") if s.strip()
    )


class Catalog:
    """隔离各安装模块，保留枚举值、属性访问方向、签名与可执行性。"""

    def __init__(self, records):
        self.modules = {}
        self.rows = []
        self.by_key = {}
        self.ambiguous = set()
        for rec in records:
            module = rec["module"]
            rows = rec["rows"]
            self.modules[module] = {
                "version": rec["version"],
                "errors": rec["errors"],
                "entries": len(rows),
                "kinds": dict(Counter(r[2] for r in rows)),
            }
            for row in rows:
                key = f"{module}.{row[0]}.{row[2]}:{row[1]}"
                if key in self.by_key:
                    self.ambiguous.add(key)
                self.by_key[key] = row
                self.rows.append((key, module, row, _restriction(row)))

    def reason(self, key, restriction, allowed):
        """返回不可调用原因，空值表示可进入 COM 运行时核验。"""
        if key in self.ambiguous:
            return "ambiguous"
        if restriction:
            return restriction
        if key not in allowed and not review_context.get():
            return "not_enabled"
        return None

    def coverage(self):
        """统计本机扫描结果及策略允许的成员数，不把元数据计作成功调用。"""
        allowed = _allowed()
        totals = Counter(self.reason(k, reason, allowed) or "enabled" for k, _, _, reason in self.rows)
        readable = {
            k for k, _, _, reason in self.rows if k in READ_KEYS and not self.reason(k, reason, allowed)
        }
        return {
            "status": "partial" if any(m["errors"] for m in self.modules.values()) else "ok",
            "entries": len(self.rows),
            "access": dict(totals),
            "read_only": len(readable),
            "read_profiles": {name: len(members & readable) for name, members in PROFILES.items()},
            "modules": self.modules,
        }

    def search(self, spec):
        """按模块、类型、访问方向和中英文关键词排序分页。"""
        allowed = _allowed()
        text = spec.query
        for term, replacement in _TERMS.items():
            text = text.replace(term, " " + replacement + " ")
        # 兼容 API Help 的 ISketchManager::CreateLine 和常见的点号写法。
        tokens = text.casefold().replace("::", " ").replace(".", " ").split()
        results = []
        for key, module, row, restriction in self.rows:
            if spec.profile and key not in PROFILES[spec.profile]:
                continue
            if spec.read_only and key not in READ_KEYS:
                continue
            if (
                spec.module
                and spec.module.lower() != module
                or spec.interface
                and spec.interface.casefold() != row[0].casefold()
                or spec.kind
                and spec.kind != row[2]
            ):
                continue
            folded = key.casefold()
            if not all(token in folded for token in tokens):
                continue
            reason = self.reason(key, restriction, allowed)
            if (spec.enabled_only or spec.read_only) and reason:
                continue
            score = (
                folded == text.casefold(),
                row[1].casefold() in tokens,
                reason is None,
                module == "sldworks",
                row[0].startswith("I"),
            )
            results.append((score, key, row, reason))
        results.sort(key=lambda hit: hit[0], reverse=True)
        page = []
        for _, key, row, reason in results[spec.offset : spec.offset + spec.limit]:
            entry = {"key": key, "access": reason or "enabled", "read_only": not reason and key in READ_KEYS}
            if row[2] == "enum":
                entry["value"] = row[3]
            else:
                entry.update(
                    returns=row[3],
                    parameters=[
                        {"name": name, "type": typ, "out": out, "optional": opt}
                        for name, typ, out, opt in row[4]
                    ],
                )
            page.append(entry)
        end = spec.offset + len(page)
        return {
            "status": "ok",
            "matches": len(results),
            "items": page,
            "next_offset": end if end < len(results) else None,
        }
