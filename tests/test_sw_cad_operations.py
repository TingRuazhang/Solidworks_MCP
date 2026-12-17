"""跨文档工具的内存回归，不连接桌面。"""

import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from scripts import sw_api_catalog as api
from scripts import sw_api_dispatch as native
from scripts import sw_cad_operations as cad
from scripts import sw_drawing_ops as drawing
from scripts import sw_sheet_metal_ops as metal
from scripts.sw_sketch_inputs import Options

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mcp-server"))


def _index():
    return api.Catalog(
        [
            {
                "module": "sldworks",
                "version": "32.5",
                "errors": [],
                "rows": [
                    [
                        "IPartDoc",
                        "GetBodies2",
                        "method",
                        "Object",
                        [["BodyType", "Int32", False, False], ["BVisibleOnly", "Boolean", False, False]],
                        "i",
                        1,
                        True,
                    ],
                    ["IBody2", "Name", "get", "String", [], "i", 2, True],
                    ["IBody2", "GetFaceCount", "method", "Int32", [], "i", 3, True],
                    ["IFeature", "Select2", "method", "Boolean", [], "i", 4, True],
                ],
            }
        ]
    )


def _mapping():
    return native.Map(
        source=[
            {
                "key": "sldworks.IPartDoc.method:GetBodies2",
                "named_args": {"BVisibleOnly": False, "BodyType": 0},
            }
        ],
        fields={"name": "sldworks.IBody2.get:Name", "count": "sldworks.IBody2.method:GetFaceCount"},
        offset=1,
        limit=1,
    )


def test_api_map_through_fastmcp(monkeypatch):
    import server

    index = _index()
    monkeypatch.setattr(api, "installed", lambda: index)
    doc = NS(GetPathName="test.sldprt")
    sw = NS(ActiveDoc=doc, RevisionNumber="32.5.0")
    monkeypatch.setattr(server, "_active_model_required", lambda: (sw, doc))
    monkeypatch.setattr(server, "_load_automation_modules", lambda: None)
    monkeypatch.setattr(server, "_coinitialize", lambda: None)
    invoke = Mock(side_effect=[([object(), object(), object()], {}), ("body-2", {}), (8, {})])
    monkeypatch.setattr(native, "_invoke", invoke)
    spec = _mapping().model_dump(exclude_unset=True)
    data = asyncio.run(server._gate.call_tool("solidworks_api_map", {"params": spec}))
    result = json.loads(data)
    assert result["rows"] == [{"index": 1, "values": {"name": "body-2", "count": 8}}]
    assert result["total"] == 3 and result["next_offset"] == 2
    assert invoke.call_args_list[0].args[2] == [0, False]
    assert invoke.call_count == 3


def test_read_profile_never_runs_edit_operations(monkeypatch):
    catalog = _index()
    assert catalog.coverage()["read_only"] == 3
    assert catalog.search(api.Query(read_only=True, profile="solid"))["matches"] == 3
    assert not api.READ_KEYS & api.EDIT_KEYS
    key = "sldworks.IFeature.method:Select2"
    monkeypatch.setenv("SW_MCP_API_ALLOW", key)
    token = api.review_context.set(True)
    try:
        assert native.prepare(catalog, [native.Call(key=key)])
        spec = _mapping()
        spec.fields["edit"] = key
        with pytest.raises(ValueError, match="只读"):
            native.prepare_map(catalog, spec)
        with pytest.raises(ValueError, match="只读"):
            native.prepare(catalog, [native.Call(key=key)], read_only=True)
    finally:
        api.review_context.reset(token)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"args": [0, False], "named_args": {}},
        {"named_args": {"BodyType": 0, "Typo": False}},
        {"named_args": {"BVisibleOnly": False}},
        {"named_args": {"BodyType": "0", "BVisibleOnly": False}},
    ],
)
def test_bad_argument_name_or_value(kwargs):
    with pytest.raises(ValueError):
        native.prepare(_index(), [native.Call(key="sldworks.IPartDoc.method:GetBodies2", **kwargs)])


def test_map_retains_failed_column(monkeypatch):
    _, fields = native.prepare_map(_index(), _mapping())
    monkeypatch.setattr(native, "_invoke", Mock(side_effect=[("A", {}), RuntimeError("no geometry")]))
    result = native.project([object()], fields, 0, 5, lambda: None)
    assert result["status"] == "partial" and result["errors"][0]["field"] == "count"
    assert result["rows"][0]["values"] == {"name": "A"}


def test_feature_mismatch_rebuild_and_suppression(monkeypatch):
    doc = NS(GetType=1, EditRebuild3=True)
    obj = NS(Name="Boss", SetSuppression2=Mock(return_value=True), IsSuppressed2=lambda *_: [True])
    monkeypatch.setattr(cad, "features", lambda _: [(obj, {"name": obj.Name, "feature_id": 11})])
    with pytest.raises(ValueError):
        cad.execute(doc, "rename_feature", cad.Rename(name="Boss", feature_id=14, new_name="Cut"))
    assert obj.Name == "Boss"
    out = cad.execute(doc, "rename_feature", cad.Rename(name="Boss", feature_id=11, new_name="Base"))
    assert out["name"] == "Base"
    spec = cad.Suppress(name="Base", feature_id=11, suppressed=True)
    assert cad.execute(doc, "set_feature_suppression", spec)["suppressed"]
    obj.SetSuppression2.assert_called_once_with(0, 1, None)
    doc.EditRebuild3 = False
    with pytest.raises(RuntimeError, match="重建"):
        cad.execute(doc, "set_feature_suppression", spec)


def test_property_preview_binds_scope_values_and_path(monkeypatch):
    managers = {}
    for config in ("", "A", "B"):
        data = {"Code": "original", "Keep": "retained"}
        managers[config] = NS(
            data=data, GetNames=lambda d=data: list(d), Delete2=lambda name, d=data: 0 if d.pop(name) else 1
        )
    doc = NS(
        GetType=1,
        GetTitle="Sample",
        GetPathName="part.sldprt",
        GetConfigurationNames=["A", "B"],
        Extension=NS(CustomPropertyManager=managers.__getitem__),
    )
    monkeypatch.setattr(
        cad, "_read_property", lambda mgr, name: {"name": name, "raw": mgr.data[name], "linked": False}
    )
    spec = cad.PropertyScope(scope="all", names=["Code"])
    preview = cad.execute(doc, "list_custom_properties", spec)
    assert preview["total"] == 3
    delete = cad.DeleteProperties(snapshot=preview["snapshot"], **spec.model_dump())
    doc.GetPathName = "another.sldprt"
    with pytest.raises(ValueError, match="预览"):
        cad.execute(doc, "delete_custom_properties", delete)
    doc.GetPathName = "part.sldprt"
    managers["B"].data["Code"] = "new"
    with pytest.raises(ValueError, match="预览"):
        cad.execute(doc, "delete_custom_properties", delete)
    assert all(len(mgr.data) == 2 for mgr in managers.values())
    managers["B"].data["Code"] = "original"
    result = cad.execute(doc, "delete_custom_properties", delete)
    assert result["deleted"] == 3 and all(set(mgr.data) == {"Keep"} for mgr in managers.values())


def test_assembly_visibility_and_mates(monkeypatch):
    part = NS(Name2="A-1/B-2", Visible=1, IsSuppressed=False)
    doc = NS(GetType=2, GetComponents=lambda top: [part], GraphicsRedraw2=Mock())
    spec = cad.Visibility(component=part.Name2, visible=False)
    assert cad.execute(doc, "set_component_visibility", spec)["visible"] is False
    assert part.Visible == 0
    with pytest.raises(ValueError):
        cad.execute(doc, "set_component_visibility", cad.Visibility(component="B-2", visible=True))
    mate = NS(Type=1, Alignment=0, GetMateEntityCount=1, MateEntity=lambda n: NS(ReferenceComponent=part))
    monkeypatch.setattr(
        cad, "features", lambda _: [(NS(GetSpecificFeature2=mate), {"type": "MateConcentric"})]
    )
    assert cad.execute(doc, "list_mates", cad.Page())["items"][0]["components"] == ["A-1/B-2"]


@pytest.fixture
def metal_scene(monkeypatch):
    allowance = NS(Type=2, KFactor=0.45)
    data = NS(
        Thickness=0.001,
        BendRadius=0.001,
        UseMaterialSheetMetalParameters=False,
        GetCustomBendAllowance=allowance,
        AccessSelections=Mock(return_value=True),
        SetCustomBendAllowance=Mock(),
        ReleaseSelectionAccess=Mock(),
    )
    feature = NS(Name="SheetMetal1", GetDefinition=data, ModifyDefinition=Mock(return_value=True))
    tree = [(feature, {"type": "SheetMetal", "feature_id": 9, "name": "SheetMetal1"})]
    monkeypatch.setattr(cad, "features", lambda _: tree)
    monkeypatch.setattr(metal, "_uses_gauge_table", lambda _: False)
    doc = NS(GetType=1, EditRebuild3=True)
    spec = metal.Metal(
        name="SheetMetal1", feature_id=9, thickness_mm=2, inner_radius_mm=2, bend_deduction_mm=3.2
    )
    return doc, feature, data, spec


def test_sheet_metal_units_and_rebuild(metal_scene):
    doc, feature, data, spec = metal_scene
    info = metal.execute(doc, "inspect_sheet_metal", Options())
    assert info["features"][0]["k_factor"] == 0.45
    result = metal.execute(doc, "set_sheet_metal_parameters", spec)
    assert data.Thickness == data.BendRadius == 0.002
    assert data.GetCustomBendAllowance.BendDeduction == 0.0032 and data.GetCustomBendAllowance.Type == 4
    assert result["after"]["bend_deduction_mm"] == pytest.approx(3.2)
    feature.ModifyDefinition.assert_called_once_with(data, doc, None)
    data.ReleaseSelectionAccess.assert_not_called()


def test_sheet_metal_failures_leave_no_selection(metal_scene):
    doc, feature, data, spec = metal_scene
    data.UseMaterialSheetMetalParameters = True
    with pytest.raises(ValueError):
        metal.execute(doc, "set_sheet_metal_parameters", spec)
    data.AccessSelections.assert_not_called()
    data.UseMaterialSheetMetalParameters = False
    feature.ModifyDefinition.return_value = False
    with pytest.raises(RuntimeError):
        metal.execute(doc, "set_sheet_metal_parameters", spec)
    data.ReleaseSelectionAccess.assert_called_once()
    with pytest.raises(ValidationError):
        metal.Metal(**{**spec.model_dump(), "k_factor": 0.4})


def test_flat_export_checks_dxf_and_existing_file(tmp_path, monkeypatch):
    import ezdxf

    def export(doc, path, spec):
        drawing_file = ezdxf.new()
        drawing_file.modelspace().add_circle((0, 0), 5)
        drawing_file.saveas(path)
        return True

    dest = tmp_path / "test.dxf"
    spec = metal.Flat(output_path=str(dest))
    assert not spec.include_bend_lines
    doc = NS(
        GetType=1,
        GetPathName="fixture.sldprt",
        SelectionManager=NS(GetSelectedObjectCount2=lambda _: 0),
        GetBodies2=lambda *_: [NS(IsSheetMetal=True)],
    )
    monkeypatch.setattr(metal, "_export", export)
    result = metal.execute(doc, "export_flat_pattern", spec)
    assert result["checked"] == "dxf_modelspace" and dest.is_file()
    with pytest.raises(FileExistsError):
        metal.execute(doc, "export_flat_pattern", spec)
    doc.GetBodies2 = lambda *_: [NS(IsSheetMetal=True)] * 2
    with pytest.raises(ValueError):
        metal.execute(doc, "export_flat_pattern", metal.Flat(output_path=str(tmp_path / "other.dxf")))
    assert list(tmp_path.iterdir()) == [dest]


@pytest.fixture
def drawing_scene():
    sheet_a = NS(GetName="A", GetProperties2=[0, 0, 1, 2, 0, 0.42, 0.297, 1])
    sheet_b = NS(GetName="B", GetProperties2=[0, 0, 1, 1, 0, 0.297, 0.210, 1])
    table = NS(Type=2, TotalRowCount=4, TotalColumnCount=3, DisplayedText2=lambda r, c, hidden: f"{r}-{c}")
    note = NS(GetName="note", GetText="hello", GetAnnotation=NS(GetPosition=[0.01, 0.02, 0]))
    annot = NS(GetName="dim", GetType=7, IsDangling=True)
    root_a = NS(
        Sheet=sheet_a, GetName2="A", GetTableAnnotations=[table], GetNotes=[note], GetAnnotations=[annot]
    )
    root_b = NS(Sheet=sheet_b, GetName2="B", GetTableAnnotations=[], GetNotes=[], GetAnnotations=[])
    view = NS(
        Sheet=sheet_a,
        GetName2="front",
        GetTableAnnotations=[],
        GetNotes=[],
        GetAnnotations=[],
        Position=[0.1, 0.12],
        ScaleDecimal=0.5,
        UseSheetScale=True,
        PositionLocked=False,
        GetOutline=[0, 0.03, 0.2, 0.3],
        GetReferencedModelName="part",
        ReferencedConfiguration="Default",
    )
    doc = NS(
        GetType=3,
        GetSheetNames=["A", "B"],
        GetCurrentSheet=sheet_a,
        Sheet={"A": sheet_a, "B": sheet_b}.__getitem__,
        GetViews=[[root_b], [root_a, view]],
        EditRebuild3=True,
    )
    return doc, view


def test_drawing_unordered_views_and_sheet_annotations(drawing_scene):
    doc, _ = drawing_scene
    spec = drawing.SheetFilter(sheet="A")
    assert drawing.execute(doc, "list_drawing_sheets", Options())["items"][0]["width_mm"] == 420
    assert drawing.execute(doc, "list_drawing_views", spec)["items"][0]["model"] == "part"
    assert drawing.execute(doc, "list_drawing_notes", spec)["items"][0]["position_mm"] == [10, 20, 0]
    assert drawing.execute(doc, "inspect_dangling_annotations", spec)["items"][0]["name"] == "dim"
    assert drawing.execute(doc, "list_drawing_tables", spec)["items"][0]["view"] == "A"
    data = drawing.execute(
        doc,
        "read_drawing_table",
        drawing.Table(sheet="A", view="A", table_index=0, first_row=1, rows=1, columns=2),
    )
    assert data["cells"] == [["1-0", "1-1"]] and data["next_row"] == 2
    doc.GetViews = doc.GetViews[:1]
    with pytest.raises(RuntimeError):
        drawing.execute(doc, "list_drawing_views", spec)


def test_drawing_scale_and_locked_position(drawing_scene, monkeypatch):
    doc, view = drawing_scene
    scale = drawing.ViewScale(sheet="A", view="front", scale=0.75)
    data = drawing.execute(doc, "set_drawing_view_scale", scale)
    assert not data["use_sheet_scale"] and data["scale"] == 0.75
    monkeypatch.setattr(drawing, "_point", lambda xy: [n / 1000 for n in xy])
    move = drawing.MoveView(sheet="A", view="front", position_mm=[20, 40])
    assert drawing.execute(doc, "move_drawing_view", move)["position_mm"] == [20, 40]
    view.PositionLocked = True
    with pytest.raises(ValueError):
        drawing.execute(doc, "move_drawing_view", move)


def test_new_writes_need_document_binding():
    import cad_tools
    import policy
    import server

    names = set(cad_tools._CAD) | {"api_map", "api_read"}
    assert len(names) == 26
    for action in names:
        name = "solidworks_" + action
        effect = policy.classify(name)[0]
        if effect != policy.Effect.READ:
            assert policy.supports_document_identity(name)
        assert server._gate.describe(name)["annotations"]["readOnlyHint"] == (effect == policy.Effect.READ)
