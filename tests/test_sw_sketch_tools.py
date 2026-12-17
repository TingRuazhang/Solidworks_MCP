"""用内存对象验证草图工具，不会启动 SOLIDWORKS 或保存模型。"""

import math
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from scripts import sw_sketch_blocks as blocks
from scripts import sw_sketch_geometry as geo
from scripts import sw_sketch_inputs as inp
from scripts import sw_sketch_tools as tools


@pytest.mark.parametrize(
    "data",
    [
        {"kind": "arc", "points": [[0, 0], [1, 0], [0, 2]]},
        {"kind": "circle", "points": [[0, 0]], "radius_mm": -2},
        {"kind": "circle", "points": [[0, 0]], "radius_mm": float("inf")},
        {"kind": "line", "points": [[0, 0], [0, 0, 0]]},
        {"kind": "slot", "points": [[0, 0], [1, 1]]},
        {"kind": "rectangle", "points": [[0, 0], [0, 5]]},
        {"kind": "line", "points": [[0, 0], [1, 0]], "radius_mm": 1},
    ],
)
def test_bad_entity_rejected(data):
    with pytest.raises(ValidationError):
        inp.Entity(**data)


def test_geometry_units_and_3d_limits():
    manager = Mock()
    entities = [
        inp.Entity(kind="circle", points=[[45, 80]], radius_mm=5, construction=True),
        inp.Entity(kind="slot", points=[[0, 0], [10, 0]], width_mm=4),
        inp.Entity(kind="arc", points=[[0, 0], [5, 0], [0, 5]], direction=-1),
    ]
    geo.draw(manager, entities)
    manager.CreateCircleByRadius.assert_called_once_with(0.045, 0.08, 0, 0.005)
    assert manager.CreateCircleByRadius.return_value.ConstructionGeometry is True
    assert manager.CreateSketchSlot.call_args.args == (0, 0, 0.004, 0, 0, 0, 0.01, 0, 0, 0, 0, 0, 1, False)
    assert manager.CreateArc.call_args.args == (0, 0, 0, 0.005, 0, 0, 0, 0.005, 0, -1)
    with pytest.raises(ValueError):
        geo.validate_entities(entities, True)
    line = inp.Entity(kind="line", points=[[0, 0], [5, 6, 8]])
    with pytest.raises(ValueError):
        geo.validate_entities([line], False)
    geo.draw(manager, [line])
    manager.CreateLine.assert_called_once_with(0, 0, 0, 0.005, 0.006, 0.008)


def test_pattern_conversions():
    manager = Mock()
    geo._pattern(manager, inp.Linear(kind="linear", columns=3, rows=2, dx_mm=25, dy_mm=10))
    assert manager.CreateLinearSketchStepAndRepeat.call_args.args[:6] == (3, 2, 0.025, 0.01, 0, math.pi / 2)
    geo._pattern(manager, inp.Circular(kind="circular", count=6, radius_mm=60, start_deg=90, spacing_deg=60))
    assert manager.CreateCircularSketchStepAndRepeat.call_args.args[:5] == (
        0.06,
        math.pi / 2,
        6,
        math.pi / 3,
        True,
    )
    with pytest.raises(ValidationError):
        inp.Linear(kind="linear", columns=250, rows=10, dx_mm=10, dy_mm=1)


def test_partial_geometry_not_accepted():
    sketch = _sketch()
    sketch.GetSketchSegments = [object()] * 3
    requested = inp.Create(entities=[{"kind": "rectangle", "points": [(0, 0), (12, 24)]}])
    with pytest.raises(RuntimeError, match="段数不足"):
        geo.verify(sketch, requested, {"segments": 0, "points": 0}, {})


def _sketch():
    return NS(GetSketchSegments=list, GetSketchPoints2=list, Is3D=False, GetConstrainedStatus=2)


def test_mirror_marks_and_refs_are_type_specific():
    sketch = _sketch()
    axis = NS(GetID=(1, 2), GetType=0, Select2=Mock(return_value=True), ConstructionGeometry=True)
    circle = NS(GetID=(1, 2), GetType=1, Select2=Mock(return_value=True))
    sketch.GetSketchSegments = [axis, circle]
    model = NS(
        SelectionManager=NS(GetSelectedObjectCount2=lambda mark: 2),
        SketchMirror=Mock(),
        ClearSelection2=Mock(),
    )
    params = inp.Mirror(sketch="test", entities=["s:1.1.2"], centerline="s:0.1.2")
    geo.change(None, model, sketch, params)
    model.SketchMirror.assert_called_once()
    circle.Select2.assert_called_once_with(False, 1)
    axis.Select2.assert_called_once_with(True, 2)
    axis.ConstructionGeometry = False
    with pytest.raises(ValueError):
        geo.change(None, model, sketch, params)
    with pytest.raises(ValueError):
        geo._resolve(sketch, ["s:1.1.2", "s:1.1.2"])


def test_point_edit_and_rebuild_readback():
    point = NS(GetID=(1, 2), X=0.0, Y=0.0, Z=0.0)

    def coords(x, y, z):
        point.X, point.Y, point.Z = x, y, z
        return True

    point.SetCoords = coords
    sketch = _sketch()
    sketch.GetSketchPoints2 = [point]
    edit = inp.Edit(sketch="S", entity="p:1.2", position_mm=(1, 3))
    geo._edit(sketch, edit)
    assert point.Y == 0.003
    point.Y = 0.0
    with pytest.raises(RuntimeError, match="坐标"):
        geo.verify(sketch, edit, {}, {})


def test_dimension_preference_restored_even_on_com_error():
    sw = NS(Visible=True, preference=True)
    sw.GetUserPreferenceToggle = lambda _: sw.preference
    sw.SetUserPreferenceToggle = lambda _, value: setattr(sw, "preference", value)
    model = NS(Visible=True, AddDimension2=Mock(side_effect=RuntimeError("busy")))
    spec = inp.Dimension(
        sketch="test", kind="angle", entities=["s:0.1.1", "s:0.2.1"], label_mm=(4, 5), value=45
    )
    with pytest.raises(RuntimeError, match="busy"):
        geo._dimension(sw, model, spec)
    assert sw.preference
    dim = NS(DrivenState=2, GetType=1, SystemValue=math.pi / 4, SetSystemValue3=Mock(return_value=0))
    model.AddDimension2 = lambda *args: NS(GetDimension2=lambda i: dim, GetNameForSelection="D1@S")
    assert geo._dimension(sw, model, spec)["dimension"] == "D1@S"
    dim.SetSystemValue3.assert_called_once_with(math.pi / 4, 1, None)
    assert sw.preference


def test_edit_failure_closes_only_own_sketch(monkeypatch):
    active = _sketch()
    feature = NS(Select2=lambda *a: True, GetSpecificFeature2=active)
    monkeypatch.setattr(tools, "_features", lambda _: {"S": (feature, False, 0)})
    mgr = NS(ActiveSketch=None, CreateLine=Mock(return_value=None))
    mgr.InsertSketch = Mock(side_effect=lambda _: setattr(mgr, "ActiveSketch", None))
    model = NS(
        SketchManager=mgr,
        EditSketch=lambda: setattr(mgr, "ActiveSketch", active),
        ClearSelection2=Mock(),
        SelectionManager=NS(GetSelectedObjectCount2=lambda _: 1),
    )
    params = inp.Draw(sketch="S", entities=[{"kind": "line", "points": [[1, 1], [1, 2]]}])
    with pytest.raises(RuntimeError, match="第 1 项"):
        tools.execute(None, model, "draw_entities", params)
    assert mgr.ActiveSketch is None
    mgr.ActiveSketch = active
    with pytest.raises(RuntimeError, match="已有草图"):
        tools.execute(None, model, "draw_entities", params)
    assert mgr.ActiveSketch is active
    mgr.InsertSketch.assert_called_once()


def test_create_3d_and_rebuild(monkeypatch):
    active = _sketch()
    active.Is3D = True
    active.GetSketchSegments = []
    mgr = NS(ActiveSketch=None)
    mgr.Insert3DSketch = lambda _: setattr(mgr, "ActiveSketch", active if mgr.ActiveSketch is None else None)
    mgr.CreateLine = lambda *a: active.GetSketchSegments.append(a) or NS()
    model = NS(SketchManager=mgr, ClearSelection2=Mock(), EditRebuild3=lambda: True)
    feature = NS(GetSpecificFeature2=active)
    monkeypatch.setattr(
        tools, "_features", lambda _: {"3D": (feature, True, 0)} if active.GetSketchSegments else {}
    )
    params = inp.Create(plane=None, entities=[{"kind": "line", "points": [[0, 0], [0, 0, 5]]}])
    result = tools.execute(None, model, "create_sketch", params)
    assert result["sketch"] == "3D" and result["segments"] == 1 and not result["auto_saved"]
    assert mgr.ActiveSketch is None


@pytest.fixture
def block_scene(monkeypatch):
    defs = [NS(GetFeature=NS(Name=n)) for n in ("A", "B")]
    items = []

    def insert(definition, point, scale, angle):
        instance = NS(
            Name=f"item-{len(items)}",
            Definition=definition,
            InstancePosition=point,
            Scale2=scale,
            Angle=angle,
            Select=Mock(return_value=True),
        )
        items.append(instance)
        return instance

    def point(sw, coords):
        return NS(ArrayData=geo.xyz(coords))

    monkeypatch.setattr(blocks, "_point", point)
    insert(defs[0], point(None, (1, 2)), 1, 0)
    manager = NS(GetSketchBlockDefinitions=defs, InsertSketchBlockInstance=Mock(side_effect=insert))
    sketch = NS(GetSketchBlockInstances=Mock(side_effect=lambda: items))
    model = NS(
        SketchManager=manager,
        ClearSelection2=Mock(),
        Extension=NS(),
        SelectionManager=NS(
            CreateSelectData=NS(), GetSelectedObjectCount2=lambda _: 1, GetSelectedObject6=lambda *a: items[0]
        ),
    )
    return items, model, sketch


def test_batch_preflight_all_before_first_change(block_scene):
    items, model, sketch = block_scene
    steps = [inp.Move(instance="item-0", scale=2), inp.Delete(instance="missing")]
    with pytest.raises(ValueError):
        blocks.apply_blocks(None, model, sketch, steps)
    assert items[0].Scale2 == 1
    with pytest.raises(ValueError):
        blocks.apply_blocks(None, model, sketch, [inp.Delete(instance="item-0"), steps[0]])


def test_batch_105_inserts_do_not_reenumerate_for_each_instance(block_scene):
    items, model, sketch = block_scene
    steps = [inp.Insert(definition="A", position_mm=(i, 30)) for i in range(105)]
    expected, names = blocks.apply_blocks(None, model, sketch, steps)
    assert len(names) == 105 and len(expected) == len(items) == 106
    assert sketch.GetSketchBlockInstances.call_count <= 4
    assert expected[names[-1]]["position_mm"] == [104, 30, 0]


@pytest.mark.parametrize("implicit", [True, False])
def test_import_may_already_insert_first_block(block_scene, tmp_path, implicit):
    items, model, sketch = block_scene
    manager = model.SketchManager
    source = tmp_path / "test.sldblk"
    source.write_bytes(b"fixture")

    def load(position, path, linked, scale, angle):
        assert not linked
        definition = manager.GetSketchBlockDefinitions[0]
        if implicit:
            manager.InsertSketchBlockInstance(definition, position, scale, angle)
        return definition

    manager.MakeSketchBlockFromFile = Mock(side_effect=load)
    expected, names = blocks.apply_blocks(
        None,
        model,
        sketch,
        [
            inp.Insert(file_path=str(source), position_mm=(20, 40), scale=2, angle_deg=90),
            inp.Insert(file_path=str(source), position_mm=(30, 50)),
        ],
    )
    manager.MakeSketchBlockFromFile.assert_called_once()
    assert len(items) == len(expected) == 3 and len(names) == 2
    assert items[1].Angle == math.pi / 2


def test_move_replace_and_cascade_detection(block_scene):
    items, model, sketch = block_scene
    batch = inp.Batch(
        sketch="S",
        operations=[
            {"op": "move", "instance": "item-0", "angle_deg": 90, "scale": 2, "position_mm": (8, 10)},
            {"op": "replace", "instance": "item-0", "definition": "B"},
            {"op": "insert", "definition": "B", "position_mm": (0, 0)},
        ],
    )
    expected, _ = blocks.apply_blocks(None, model, sketch, batch.operations)
    assert expected["item-0"]["definition"] == "B" and items[0].Scale2 == 2
    model.Extension.DeleteSelection2 = lambda mode: items.clear() or True
    with pytest.raises(RuntimeError, match="波及其他实例"):
        blocks.apply_blocks(None, model, sketch, [inp.Delete(instance="item-0")])


def test_export_refuses_overwrite_and_invalid_extension(block_scene, tmp_path):
    _, model, _ = block_scene
    target = tmp_path / "part.SLDBLK"
    model.SketchManager.GetSketchBlockDefinitions[0].Save = lambda p: type(target)(p).write_bytes(b"block")
    params = inp.ExportBlock(definition="A", output_path=str(target))
    assert blocks.export_block(model.SketchManager, params)["bytes"] == 5
    with pytest.raises(FileExistsError):
        blocks.export_block(model.SketchManager, params)
    with pytest.raises(ValueError):
        blocks._path(str(tmp_path / "part.exe"), output=True)
    assert target.read_bytes() == b"block"
