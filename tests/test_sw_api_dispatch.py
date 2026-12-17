"""目录、原生调用、文档核验与一次性审批。Windows 额外测试内存字典的真实 IDispatch。"""

import asyncio
import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import ValidationError

from scripts import sw_api_catalog as api
from scripts import sw_api_dispatch as native

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mcp-server"))
import policy
from approval import ApprovalLedger
from gate import ToolGate

TITLE = "sldworks.IModelDoc2.method:GetTitle"
EXTENSION = "sldworks.IModelDoc2.get:Extension"
OTHER = "sldworks.IModelDoc2.method:NewOperation"


@pytest.fixture
def catalog(monkeypatch):
    monkeypatch.delenv("SW_MCP_API_ALLOW", raising=False)
    rows = [
        ["IModelDoc2", "GetTitle", "method", "String", [], "iid", 1, True],
        ["IModelDoc2", "Extension", "get", "ModelDocExtension", [], "iid", 2, True],
        ["IModelDoc2", "NewOperation", "method", "Boolean", [["id", "Int32", False, False]], "iid", 3, True],
        ["IModelDoc2", "IGetBody", "method", "Object", [], "iid", 4, True],
        ["IModelDoc2", "RunMacro", "method", "Boolean", [], "iid", 5, True],
        ["ISketch", "SomeNewMember", "get", "Object", [], "iid", 6, False],
        ["swToggle", "option", "enum", 10],
    ]
    return api.Catalog([{"module": "sldworks", "version": "32.5", "rows": rows, "errors": []}])


def test_catalog_access_and_pages(catalog):
    counts = catalog.coverage()
    assert counts["entries"] == 7 and counts["access"]["enabled"] == 2
    assert sum(counts["access"].values()) == 7
    assert catalog.search(api.Query(query="草图"))["items"][0]["access"] == "no_dispatch_or_callback"
    assert catalog.search(api.Query(query=TITLE))["items"][0]["returns"] == "String"
    assert catalog.search(api.Query(query="IModelDoc2::GetTitle"))["items"][0]["key"] == TITLE
    assert catalog.search(api.Query(kind="enum"))["items"][0]["value"] == 10
    assert catalog.search(api.Query(interface="IModelDoc2", enabled_only=True))["matches"] == 2
    first = catalog.search(api.Query(limit=2))
    second = catalog.search(api.Query(offset=first["next_offset"], limit=2))
    assert not {x["key"] for x in first["items"]}.intersection(x["key"] for x in second["items"])


def test_no_arbitrary_code_or_server_options():
    for value in ("__class__", "sw.GetTitle", "sldworks.IModelDoc2.method:Save()", "powershell"):
        with pytest.raises(ValidationError):
            native.Call(key=value)
    with pytest.raises(ValidationError):
        native.Batch(calls=[{"key": TITLE}], allow_all=True)


def test_exact_allow_and_preflight_never_widen(catalog, monkeypatch):
    op = native.Call(key=OTHER, args=[3])
    with pytest.raises(ValueError, match="not_enabled"):
        native.prepare(catalog, [op])
    monkeypatch.setenv("SW_MCP_API_ALLOW", "*")
    with pytest.raises(ValueError, match="not_enabled"):
        native.prepare(catalog, [op])
    monkeypatch.setenv("SW_MCP_API_ALLOW", OTHER)
    assert len(native.prepare(catalog, [op])) == 1
    for args in ([], [3, 5], [True], [2**31], ["3"], [{"ref": "later"}]):
        with pytest.raises(ValueError, match="第 2 步"):
            native.prepare(catalog, [native.Call(key=TITLE), native.Call(key=OTHER, args=args)])
    with pytest.raises(ValueError):
        native.prepare(catalog, [native.Call(key=TITLE, alias="doc")])


def test_review_does_not_override_non_automation_members(catalog):
    token = api.review_context.set(True)
    try:
        assert len(native.prepare(catalog, [native.Call(key=OTHER, args=[9])])) == 1
        for key in ("IModelDoc2.method:RunMacro", "IModelDoc2.method:IGetBody", "ISketch.get:SomeNewMember"):
            with pytest.raises(ValueError):
                native.prepare(catalog, [native.Call(key="sldworks." + key)])
    finally:
        api.review_context.reset(token)


def test_batch_uses_previous_object_and_stops_on_failed_expectation(catalog, monkeypatch):
    child = object()
    invoke = Mock(side_effect=[([child], {}), (False, {})])
    monkeypatch.setattr(native, "_invoke", invoke)
    plan = native.prepare(
        catalog,
        [
            native.Call(key=EXTENSION, alias="ext"),
            native.Call(key=TITLE, target="ext", index=0, expect="true"),
            native.Call(key=TITLE),
        ],
    )
    result = native.run(plan, object(), object(), lambda: None)
    assert result["status"] == "error" and result["failed_step"] == 2
    assert invoke.call_count == 2 and invoke.call_args.args[0] is child
    json.dumps(result)


def test_document_switch_interrupts_before_second_call(catalog, monkeypatch):
    invoke = Mock(return_value=("fixture", {}))
    monkeypatch.setattr(native, "_invoke", invoke)
    plan = native.prepare(catalog, [native.Call(key=TITLE)] * 2)
    result = native.run(plan, object(), object(), Mock(side_effect=[None, RuntimeError("changed")]))
    assert result["completed"] == 1 and "changed" in result["message"]
    invoke.assert_called_once()


def test_review_mode_requires_exact_approval_and_bound_doc(tmp_path, monkeypatch):
    manager = FastMCP("review-test")
    monkeypatch.setenv("SW_MCP_API_REVIEW", "1")

    @manager.tool(name="solidworks_api_batch")
    def check(params: dict) -> str:
        return str(api.review_context.get())

    name = "solidworks_api_batch"
    args = {"params": {"calls": [{"key": TITLE}]}}
    doc = {"process_id": 41, "path": str(tmp_path / "part.SLDPRT")}
    gate = ToolGate(manager._tool_manager, approval_mode="server", ledger=ApprovalLedger(tmp_path / "ledger"))

    def call():
        return asyncio.run(gate.call_tool(name, args, document_target=doc))

    with pytest.raises(ToolError, match="document_target"):
        asyncio.run(gate.call_tool(name, args))
    with pytest.raises(ToolError):
        call()
    gate.ledger.approve(gate.ledger.pending()[0]["id"])
    assert call() == "True"
    assert api.review_context.get() is False
    with pytest.raises(ToolError):
        call()
    for mode in ("task", "off"):
        other = ToolGate(manager._tool_manager, approval_mode=mode, ledger=gate.ledger)
        assert asyncio.run(other.call_tool(name, args)) == "False"


def test_new_tools_guard_and_discovery(monkeypatch, catalog):
    import server

    from scripts.sw_sketch_tools import TOOLS

    monkeypatch.setattr(api, "installed", lambda: catalog)
    gate = server._gate
    assert len(TOOLS) == 17
    for action in [*TOOLS, "api_catalog", "api_coverage", "api_plan", "api_invoke", "api_batch"]:
        name = "solidworks_" + action
        description = gate.describe(name)
        assert description and "params" in description["inputSchema"]["properties"]
        effect = policy.classify(name)[0]
        if effect != policy.Effect.READ:
            assert policy.supports_document_identity(name)
        assert description["annotations"]["readOnlyHint"] == (effect == policy.Effect.READ)
    for query, want in (
        ("将选中的草图块按角度移动草图块", "move_sketch_block"),
        ("自动排孔", "batch_sketch_blocks"),
        ("预检原生调用", "api_plan"),
    ):
        assert gate.search(query, 1)[0]["name"] == "solidworks_" + want
    data = asyncio.run(gate.call_tool("solidworks_api_catalog", {"params": {"query": TITLE}}))
    assert json.loads(data)["items"][0]["key"] == TITLE
    plan = asyncio.run(gate.call_tool("solidworks_api_plan", {"params": {"calls": [{"key": TITLE}]}}))
    assert json.loads(plan)["runtime_verified"] is False


@pytest.mark.skipif(sys.platform != "win32", reason="Windows COM")
def test_real_dispatch_in_memory_without_cad():
    from win32com.client import Dispatch

    obj = Dispatch("Scripting.Dictionary")
    ole = obj._oleobj_
    iid = str(ole.GetTypeInfo().GetTypeAttr().iid).strip("{}")

    def invoke(name, kind, args, declared):
        row = ["IDictionary", name, kind, "Object", declared, iid, ole.GetIDsOfNames(name), True]
        return native._invoke(obj, row, args, {})[0]

    assert invoke("Count", "get", [], []) == 0
    arg = ["item", "Object", False, False]
    invoke("Add", "method", ["key", 7], [arg, arg])
    assert invoke("Count", "get", [], []) == 1
    assert invoke("Item", "get", ["key"], [arg]) == 7
    invoke("Item", "set", ["key", 11], [arg, arg])
    assert invoke("Item", "get", ["key"], [arg]) == 11
    with pytest.raises(RuntimeError, match="调度标识"):
        native._invoke(obj, ["IDictionary", "Count", "get", "Int32", [], iid, 999, True], [], {})


@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell 和 .NET Framework")
def test_offline_scan_and_invalidation(tmp_path, monkeypatch):
    import os
    import subprocess

    compiler = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    if not compiler.is_file():
        pytest.skip("缺少本机测试用 C# 编译器")
    source = tmp_path / "example.cs"
    dll = tmp_path / "SolidWorks.Interop.fixture.dll"
    source.write_text(
        """
        using System.Runtime.InteropServices;
        public enum TestValue { Sample = 12 }
        [Guid("12345678-9abc-4def-8123-456789abcdef"), TypeLibType(TypeLibTypeFlags.FDispatchable)]
        public interface IExample {
            [DispId(1)] string GetTitle(int id, out double result);
            int Value { [DispId(2)] get; [DispId(2)] set; }
        }
    """,
        encoding="utf-8",
    )
    subprocess.run([str(compiler), "/nologo", "/target:library", "/out:" + str(dll), str(source)], check=True)
    monkeypatch.setenv("SW_MCP_INTEROP_DIR", str(tmp_path))
    index = api.installed()
    assert index is api.installed()
    assert index.coverage()["entries"] == 4
    method = index.search(api.Query(query="IExample.GetTitle"))["items"][0]
    assert method["access"] == "not_enabled" and method["parameters"][1]["out"]
    assert index.search(api.Query(kind="enum"))["items"][0]["value"] == 12
    dll.touch()
    assert api.installed() is not index
