"""草图 MCP 的输入契约。坐标均为草图局部毫米，角度为度。"""

from __future__ import annotations

import math
from itertools import pairwise
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Name = Annotated[str, Field(min_length=1, max_length=256)]
Positive = Annotated[float, Field(gt=0)]
Point = tuple[float, float] | tuple[float, float, float]
Ref = Annotated[str, Field(pattern=r"^(s|p):-?\d+(\.-?\d+)*$", max_length=60)]
Segments = Annotated[list[Ref], Field(min_length=1, max_length=128)]


class Input(BaseModel):
    """拒绝未知属性、非有限值与空名称。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class Options(Input):
    response_format: Literal["json", "markdown"] = "json"


class Target(Options):
    sketch: Name = Field(description="list_sketches 返回的完整特征名称，精确匹配")


class Entity(Input):
    kind: Literal[
        "line",
        "circle",
        "arc",
        "rectangle",
        "center_rectangle",
        "polygon",
        "point",
        "spline",
        "slot",
        "ellipse",
    ]
    points: list[Point] = Field(
        min_length=1, max_length=512, description="局部 mm，圆弧为圆心/起点/终点，槽为两个端圆圆心"
    )
    construction: bool = False
    radius_mm: Positive | None = None
    width_mm: Positive | None = None
    sides: int | None = Field(default=None, ge=3, le=128)
    direction: Literal[-1, 1] = 1

    @model_validator(mode="after")
    def check_geometry(self):
        """在打开编辑状态前检查必需参数与退化图元。"""
        n = {"point": 1, "circle": 1, "arc": 3, "ellipse": 3}.get(self.kind, 2)
        pts = [(x, y, *z) if z else (x, y, 0.0) for x, y, *z in self.points]
        if len(pts) < n or (self.kind != "spline" and len(pts) != n):
            raise ValueError(f"{self.kind} 需要 {n} 个点（样条为至少 2 个）")
        if any(a == b for a, b in pairwise(pts)):
            raise ValueError("相邻点不能重合")
        for field, kind in (("radius_mm", "circle"), ("width_mm", "slot"), ("sides", "polygon")):
            if (getattr(self, field) is not None) != (self.kind == kind):
                raise ValueError(f"{field} 仅在 {kind} 时必填")
        if self.kind == "arc" and not math.isclose(
            math.dist(*pts[:2]), math.dist(pts[0], pts[2]), abs_tol=1e-6
        ):
            raise ValueError("圆弧两端必须等半径")
        if "rectangle" in self.kind and any(pts[0][i] == pts[1][i] for i in (0, 1)):
            raise ValueError("矩形长宽不能为零")
        if self.construction and self.kind in ("point", "slot"):
            raise ValueError("点和槽不支持 construction")
        if self.direction == -1 and self.kind != "arc":
            raise ValueError("direction 仅适用于圆弧")
        return self


Entities = Annotated[list[Entity], Field(min_length=1, max_length=500)]


class Create(Options):
    name: Name | None = None
    plane: Name | None = Field(default="Front Plane", description="基准面名称，null 代表三维草图")
    entities: Entities


class Draw(Target):
    entities: Entities


class Edit(Target):
    entity: Ref
    position_mm: Point | None = None
    radius_mm: Positive | None = None
    construction: bool | None = None

    @model_validator(mode="after")
    def check_edit(self):
        """区分点和段，防止一次写入混合目标。"""
        if self.entity.startswith("p:") != (self.position_mm is not None):
            raise ValueError("移动点需 p: 引用和 position_mm")
        if (self.radius_mm is not None or self.construction is not None) == (self.position_mm is not None):
            raise ValueError("点只能设置位置，段需要 radius_mm 或 construction")
        return self


class Linear(Input):
    kind: Literal["linear"]
    columns: int = Field(ge=2, le=500)
    rows: int = Field(default=1, ge=1, le=500)
    dx_mm: Positive
    dy_mm: Positive | None = None
    x_deg: float = 0
    y_deg: float = 90

    @model_validator(mode="after")
    def check_rows(self):
        """限制总实例数并检查第二方向。"""
        if self.columns * self.rows > 1000 or (self.rows > 1 and self.dy_mm is None):
            raise ValueError("阵列最多 1000 例，多行需要 dy_mm")
        return self


class Circular(Input):
    kind: Literal["circular"]
    count: int = Field(ge=2, le=500)
    radius_mm: Positive
    start_deg: float
    spacing_deg: float = Field(gt=0, le=360)
    rotate: bool = True


class Pattern(Target):
    entities: Segments
    pattern: Linear | Circular = Field(discriminator="kind")


class Mirror(Target):
    entities: Segments
    centerline: Ref


class Relation(Target):
    relation: Literal[
        "horizontal",
        "vertical",
        "parallel",
        "perpendicular",
        "tangent",
        "concentric",
        "coincident",
        "collinear",
        "equal",
        "midpoint",
        "symmetric",
    ]
    entities: list[Ref] = Field(min_length=1, max_length=3)

    @model_validator(mode="after")
    def check_count(self):
        """比对关系所需的选中实体数量。"""
        allowed = (
            (1, 2)
            if self.relation in ("horizontal", "vertical")
            else (3,)
            if self.relation == "symmetric"
            else (2,)
        )
        if len(self.entities) not in allowed:
            raise ValueError("几何关系的选择数量不符")
        return self


class Dimension(Target):
    kind: Literal["linear", "horizontal", "vertical", "diameter", "radius", "angle"]
    entities: list[Ref] = Field(min_length=1, max_length=2)
    label_mm: Point = Field(description="标注文字位置，模型坐标 mm")
    value: Positive = Field(description="驱动尺寸 mm，角度为度")

    @model_validator(mode="after")
    def check_dimension(self):
        """拒绝模糊的半径、直径和角度选择。"""
        if (self.kind == "angle" and len(self.entities) != 2) or (
            self.kind in ("radius", "diameter") and len(self.entities) != 1
        ):
            raise ValueError("角度选两条线，直径或半径选一个圆或弧")
        return self


class Blocks(Options):
    sketch: Name | None = None


class Insert(Input):
    definition: Name | None = None
    file_path: str | None = Field(default=None, min_length=1, max_length=1024)
    position_mm: Point
    scale: Positive = 1.0
    angle_deg: float = 0.0

    @model_validator(mode="after")
    def check_source(self):
        """插入必须指定恰好一个来源。"""
        if bool(self.definition) == bool(self.file_path):
            raise ValueError("仅提供已有 definition 或本机 .SLDBLK file_path 之一")
        return self


class Replace(Input):
    instance: Name
    definition: Name


class Move(Input):
    instance: Name
    position_mm: Point | None = None
    scale: Positive | None = None
    angle_deg: float | None = None

    @model_validator(mode="after")
    def check_move(self):
        """至少提供一种变换。"""
        if self.position_mm is self.scale is self.angle_deg is None:
            raise ValueError("需要位置、比例或角度")
        return self


class Delete(Input):
    instance: Name


class InsertBlock(Target, Insert):
    pass


class ReplaceBlock(Target, Replace):
    pass


class MoveBlock(Target, Move):
    pass


class DeleteBlock(Target, Delete):
    pass


class ExportBlock(Options):
    definition: Name
    output_path: str = Field(min_length=1, max_length=1024)


class InsertStep(Insert):
    op: Literal["insert"]


class MoveStep(Move):
    op: Literal["move"]


class ReplaceStep(Replace):
    op: Literal["replace"]


class DeleteStep(Delete):
    op: Literal["delete"]


Step = Annotated[InsertStep | MoveStep | ReplaceStep | DeleteStep, Field(discriminator="op")]


class Batch(Target):
    operations: list[Step] = Field(min_length=1, max_length=500)
