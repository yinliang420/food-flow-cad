"""Infer an explicit floor model from semantic DWG inventory layers.

The inventory is produced by flow.inspect_drawing. Only deliberately annotated
ROOM_*, WALL, EQUIP, and OPEN layers are accepted. Arbitrary architectural
geometry is never guessed into a room or route.
"""

from __future__ import annotations

import math
import re
from copy import deepcopy
from typing import Any, NoReturn, Sequence, cast

from validate import (
    _inside_bounds,
    _is_number,
    _point,
    _point_in_polygon,
    _points,
    _polygon_self_intersects,
)

CATEGORY_STYLE = {
    "general": {"name": "一般作业区", "color": "#FFF0CC"},
    "prep": {"name": "准清洁作业区", "color": "#CDE4FF"},
    "clean": {"name": "清洁作业区", "color": "#CEF2CE"},
    "cold": {"name": "冷库/冷藏", "color": "#D6ECF3"},
    "support": {"name": "辅助/仓储/走廊", "color": "#ECECEC"},
    "waste": {"name": "废弃物暂存区", "color": "#FADFD5"},
    "wash": {"name": "清场待复核区", "color": "#EDE2F9"},
}
_ROOM_LAYER = re.compile(r"^ROOM_([A-Z][A-Z0-9_-]*)$", re.IGNORECASE)
_ROOM_LABEL_LAYERS = {"ROOM_NAME", "ROOM_LABEL"}
_OPEN_KINDS = {"DOOR", "DOUBLE", "SWING", "PASS", "SHUTTER", "PANEL"}
_EPS = 1e-7


Point = tuple[float, float]


def _fail(message: str) -> NoReturn:
    raise ValueError(message)


def _bounds(inventory: dict[str, Any]) -> tuple[float, float, float, float]:
    raw = inventory.get("bounds")
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        _fail("底图 inventory 缺少有效 bounds，无法确定模型范围")
    raw_values = cast(Sequence[Any], raw)
    if not all(_is_number(value) for value in raw_values):
        _fail("bounds 必须是有限数值")
    values = tuple(float(value) for value in raw_values)
    if values[0] >= values[2] or values[1] >= values[3]:
        _fail("bounds 必须按 [左, 下, 右, 上] 且范围为正")
    return (values[0], values[1], values[2], values[3])


def _polygon(points: Any, object_id: str) -> list[list[float]]:
    result = _points(points, object_id, "polygon", minimum=3)
    if result[-1] == result[0] or len(set(result)) < 3:
        _fail(f"对象 {object_id} 的 polygon 顶点重复")
    area = sum(a[0] * b[1] - a[1] * b[0] for a, b in zip(result, result[1:] + result[:1]))
    if abs(area) <= _EPS:
        _fail(f"对象 {object_id} 的 polygon 面积为零")
    if _polygon_self_intersects(result, _EPS):
        _fail(f"对象 {object_id} 的 polygon 自相交")
    return [[x, y] for x, y in result]


def _handle(record: dict[str, Any], kind: str) -> str:
    value = record.get("handle")
    if not isinstance(value, str) or not value.strip():
        _fail(f"{kind} 对象缺少稳定 handle")
    return value.upper()


def _records(inventory: dict[str, Any], key: str) -> list[dict[str, Any]]:
    value = inventory.get(key, [])
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        _fail(f"inventory 的 {key} 必须是对象数组")
    return value


def _room_category(layer: str) -> tuple[str, bool]:
    match = _ROOM_LAYER.fullmatch(layer)
    if match is None:
        _fail(f"无法解析房间图层 {layer!r}，请使用 ROOM_<类别>")
    category = match.group(1).lower()
    transit = category == "transit"
    category = "support" if transit else category
    if category not in CATEGORY_STYLE:
        _fail(f"房间图层 {layer!r} 的类别未在明确映射中，请补充类别映射")
    return category, transit


def infer_floor(inventory: dict[str, Any]) -> dict[str, Any]:
    """Infer an explicit floor model from an annotated inventory."""
    if not isinstance(inventory, dict):
        _fail("inventory 必须是对象")
    if inventory.get("insunits") != 4:
        _fail("底图必须明确使用毫米单位 insunits=4")
    bounds = _bounds(inventory)
    closed = _records(inventory, "closed")
    labels = _records(inventory, "texts")
    lines = _records(inventory, "lines")
    inserts = _records(inventory, "inserts")
    room_records = [record for record in closed if _ROOM_LAYER.fullmatch(str(record.get("layer", "")))]
    if not room_records:
        _fail("底图没有 ROOM_<类别> 闭合房间边界，无法自动识别空间")
    room_labels = [record for record in labels if str(record.get("layer", "")).upper() in _ROOM_LABEL_LAYERS]
    if not room_labels:
        _fail("底图没有 ROOM_NAME 或 ROOM_LABEL 房名文字，无法自动识别空间")

    classes: dict[str, dict[str, str]] = {}
    zones: list[dict[str, Any]] = []
    used_labels: set[str] = set()
    seen_handles: set[str] = set()
    for record in room_records:
        handle = _handle(record, "房间")
        if handle in seen_handles:
            _fail(f"房间 handle {handle} 重复")
        seen_handles.add(handle)
        category, transit_by_layer = _room_category(str(record.get("layer", "")))
        polygon = _polygon(record.get("polygon"), f"Z_{handle}")
        if not all(_inside_bounds((point[0], point[1]), bounds, _EPS) for point in polygon):
            _fail(f"房间 Z_{handle} 的边界超出底图 bounds")
        candidates = []
        for label in room_labels:
            label_handle = _handle(label, "房名")
            point = _point(label.get("at"), f"房名 {label_handle}", "at")
            room_polygon: list[Point] = [(vertex[0], vertex[1]) for vertex in polygon]
            if _point_in_polygon(point, room_polygon, _EPS):
                candidates.append((label_handle, label, point))
        if len(candidates) != 1:
            _fail(f"房间 Z_{handle} 应有唯一房名，实际找到 {len(candidates)} 个")
        label_handle, label, label_point = candidates[0]
        if label_handle in used_labels:
            _fail(f"房名 {label_handle} 被多个房间边界重复使用")
        used_labels.add(label_handle)
        text = label.get("text")
        if not isinstance(text, str) or not text.strip():
            _fail(f"房间 Z_{handle} 的房名为空")
        name = " ".join(text.replace("\\P", " ").split())
        transit = transit_by_layer or "走廊" in name or "通道" in name
        zone: dict[str, Any] = {
            "id": f"Z_{handle}",
            "name": name,
            "class": category,
            "polygon": polygon,
            "label": list(label_point),
        }
        if transit:
            zone["transit"] = True
        zones.append(zone)
        classes[category] = deepcopy(CATEGORY_STYLE[category])
    orphan = [_handle(label, "房名") for label in room_labels if _handle(label, "房名") not in used_labels]
    if orphan:
        _fail(f"房名 {orphan[0]} 不在任何 ROOM_ 房间边界内")

    walls = []
    for record in lines:
        if str(record.get("layer", "")).upper() != "WALL":
            continue
        handle = _handle(record, "墙体")
        points = _points(record.get("points"), handle, "points", minimum=2)
        if len(points) != 2:
            _fail(f"墙体 {handle} 必须是两个端点的线段")
        first = _point(points[0], f"墙体 {handle}", "起点")
        second = _point(points[1], f"墙体 {handle}", "终点")
        if first == second:
            _fail(f"墙体 {handle} 长度为零")
        if not _inside_bounds(first, bounds, _EPS) or not _inside_bounds(second, bounds, _EPS):
            _fail(f"墙体 {handle} 超出底图 bounds")
        walls.append([list(first), list(second)])
    if not walls:
        _fail("底图没有 WALL 实墙线段，无法自动规划穿墙和开口")

    obstacles = []
    for record in closed:
        if str(record.get("layer", "")).upper() != "EQUIP":
            continue
        handle = _handle(record, "设备障碍")
        polygon = _polygon(record.get("polygon"), f"O_{handle}")
        if not all(_inside_bounds((point[0], point[1]), bounds, _EPS) for point in polygon):
            _fail(f"设备障碍 O_{handle} 超出底图 bounds")
        obstacles.append(polygon)

    fixtures = []
    used_fixture_handles: set[str] = set()
    for record in inserts:
        if str(record.get("layer", "")).upper() != "OPEN":
            continue
        handle = _handle(record, "通行设施")
        if handle in used_fixture_handles:
            _fail(f"通行设施 handle {handle} 重复")
        used_fixture_handles.add(handle)
        raw_name = str(record.get("name", "")).upper()
        token = re.split(r"[^A-Z]+", raw_name, maxsplit=1)[0]
        if token not in _OPEN_KINDS:
            _fail(f"OPEN 图层的块 {raw_name!r} 未映射到门窗类型")
        at = _point(record.get("at"), f"通行设施 F_{handle}", "at")
        if not _inside_bounds(at, bounds, _EPS):
            _fail(f"通行设施 F_{handle} 超出底图 bounds")
        if "rotation" not in record or "xscale" not in record:
            _fail(f"通行设施 F_{handle} 缺少 rotation 或 xscale，无法确定方向和净宽")
        raw_rotation = record.get("rotation")
        raw_xscale = record.get("xscale")
        if not _is_number(raw_rotation):
            _fail(f"通行设施 F_{handle} rotation 必须是有限数值")
        if not _is_number(raw_xscale):
            _fail(f"通行设施 F_{handle} xscale 必须是有限数值")
        angle = float(cast(float, raw_rotation))
        xscale = float(cast(float, raw_xscale))
        raw_yscale = record.get("yscale", xscale)
        if not _is_number(raw_yscale):
            _fail(f"通行设施 F_{handle} yscale 必须是有限数值")
        yscale = float(cast(float, raw_yscale))
        if xscale <= _EPS or yscale <= _EPS:
            _fail(f"通行设施 F_{handle} 的缩放必须为正，不能生成零宽开口")
        if not math.isclose(xscale, yscale, rel_tol=1e-6, abs_tol=1e-6):
            _fail(f"通行设施 F_{handle} 存在非等比例缩放 xscale={xscale:g}, yscale={yscale:g}")
        fixtures.append(
            {
                "id": f"F_{handle}",
                "kind": token.lower(),
                "at": list(at),
                "angle": angle,
                "width": 1000.0 * xscale,
                "existing": True,
            }
        )
    if not fixtures:
        _fail("底图没有 OPEN 图层通行设施，无法识别房间之间的合法开口")
    return {
        "units": "mm",
        "bounds": list(bounds),
        "classes": classes,
        "zones": zones,
        "fixtures": fixtures,
        "walls": walls,
        "obstacles": obstacles,
        "existing_labels": True,
    }


__all__ = ["CATEGORY_STYLE", "infer_floor"]
