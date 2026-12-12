"""Validation and scenario normalisation for food-flow-cad manifests.

The validator deliberately operates on plain Python data.  A caller that resolves
CAD handles must replace them with ``polygon`` coordinates before calling
``validate``.  This keeps geometry checks deterministic and independent from a
particular DWG reader.
"""

from __future__ import annotations

from copy import deepcopy
import math
import re
from typing import Any, NoReturn, Sequence


_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,23}$")
_FIXTURE_KINDS = {"door", "double", "swing", "shutter", "pass", "panel"}
_ROUTE_KINDS = {"material", "product", "packaging", "people", "waste", "return", "cleaning", "other"}
_ROUTE_STYLES = {"solid", "dashed"}

Point = tuple[float, float]


def _fail(message: str) -> NoReturn:
    raise ValueError(message)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _point(value: Any, object_id: str, field: str) -> Point:
    if not isinstance(value, (list, tuple)) or len(value) != 2 or not all(_is_number(v) for v in value):
        _fail(f"对象 {object_id} 的 {field} 必须是两个有限数值的点")
    return float(value[0]), float(value[1])


def _points(value: Any, object_id: str, field: str, minimum: int = 2) -> list[Point]:
    if not isinstance(value, (list, tuple)) or len(value) < minimum:
        _fail(f"对象 {object_id} 的 {field} 至少需要 {minimum} 个点")
    points = [_point(item, object_id, field) for item in value]
    for index in range(1, len(points)):
        if points[index] == points[index - 1]:
            _fail(f"对象 {object_id} 的 {field} 含有连续重复点")
    return points


def _check_id(value: Any, collection: str) -> str:
    if not isinstance(value, str) or not _ID_RE.fullmatch(value):
        _fail(
            f"{collection} 中的对象 ID {value!r} 必须以英文字母开头，长度不超过 24，且只含字母、数字、下划线或连字符"
        )
    return value


def _check_unique_ids(items: Sequence[dict[str, Any]], collection: str) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict):
            _fail(f"{collection} 中的每一项必须是对象")
        object_id = _check_id(item.get("id"), collection)
        key = object_id.casefold()
        if key in result:
            _fail(f"{collection} 中存在重复对象 ID {object_id}")
        result[key] = item
    return result


def _require_text(item: dict[str, Any], field: str, object_id: str, *, max_length: int | None = None) -> str:
    value = item.get(field)
    if not isinstance(value, str) or not value.strip():
        _fail(f"对象 {object_id} 的 {field} 必须是非空文本")
    if max_length is not None and len(value) > max_length:
        _fail(f"对象 {object_id} 的 {field} 长度不能超过 {max_length} 个字符")
    return value


def _check_hex_color(value: Any, object_id: str, field: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
        _fail(f"对象 {object_id} 的 {field} 必须是 #RRGGBB 颜色")


def _cross(a: Point, b: Point, c: Point) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_segment(a: Point, b: Point, p: Point, eps: float) -> bool:
    return (
        abs(_cross(a, b, p)) <= eps
        and min(a[0], b[0]) - eps <= p[0] <= max(a[0], b[0]) + eps
        and min(a[1], b[1]) - eps <= p[1] <= max(a[1], b[1]) + eps
    )


def _orient(a: Point, b: Point, c: Point, eps: float) -> int:
    value = _cross(a, b, c)
    return 1 if value > eps else -1 if value < -eps else 0


def _segment_intersection(a: Point, b: Point, c: Point, d: Point, eps: float) -> tuple[str, Point | None]:
    """Return ``none``, ``touch``, ``proper`` or ``overlap`` with one point."""
    oa, ob = _orient(a, b, c, eps), _orient(a, b, d, eps)
    oc, od = _orient(c, d, a, eps), _orient(c, d, b, eps)
    if oa * ob < 0 and oc * od < 0:
        denominator = (a[0] - b[0]) * (c[1] - d[1]) - (a[1] - b[1]) * (c[0] - d[0])
        if abs(denominator) <= eps:
            return "overlap", None
        numerator_x = (a[0] * b[1] - a[1] * b[0]) * (c[0] - d[0]) - (a[0] - b[0]) * (
            c[0] * d[1] - c[1] * d[0]
        )
        numerator_y = (a[0] * b[1] - a[1] * b[0]) * (c[1] - d[1]) - (a[1] - b[1]) * (
            c[0] * d[1] - c[1] * d[0]
        )
        return "proper", (numerator_x / denominator, numerator_y / denominator)
    # Evaluate collinear overlap before endpoint touches.  Otherwise a long
    # shared segment would be reduced to a single ``touch`` at its first point.
    if oa == ob == oc == od == 0:
        x_overlap = min(max(a[0], b[0]), max(c[0], d[0])) - max(min(a[0], b[0]), min(c[0], d[0]))
        y_overlap = min(max(a[1], b[1]), max(c[1], d[1])) - max(min(a[1], b[1]), min(c[1], d[1]))
        if max(x_overlap, y_overlap) > eps:
            return "overlap", None
    touches = []
    for point, x, y in (
        (c, oa, _on_segment(a, b, c, eps)),
        (d, ob, _on_segment(a, b, d, eps)),
        (a, oc, _on_segment(c, d, a, eps)),
        (b, od, _on_segment(c, d, b, eps)),
    ):
        if x == 0 and y and point not in touches:
            touches.append(point)
    if touches:
        return "touch", touches[0]
    return "none", None


def _point_on_polyline(point: Point, line: Sequence[Point], eps: float) -> tuple[bool, float]:
    distance = 0.0
    for start, end in zip(line, line[1:]):
        length = math.dist(start, end)
        if _on_segment(start, end, point, eps):
            along = math.dist(start, point) if length else 0.0
            return True, distance + min(max(along, 0.0), length)
        distance += length
    return False, distance


def _point_in_polygon(point: Point, polygon: Sequence[Point], eps: float) -> bool:
    edges = list(zip(polygon, list(polygon[1:]) + [polygon[0]]))
    if any(_on_segment(a, b, point, eps) for a, b in edges):
        return True
    inside = False
    px, py = point
    for (ax, ay), (bx, by) in edges:
        if (ay > py) != (by > py):
            x_at_y = (bx - ax) * (py - ay) / (by - ay) + ax
            if px < x_at_y:
                inside = not inside
    return inside


def _polygon_self_intersects(polygon: Sequence[Point], eps: float) -> bool:
    edges = list(zip(polygon, list(polygon[1:]) + [polygon[0]]))
    for index, (a, b) in enumerate(edges):
        for other, (c, d) in enumerate(edges[index + 1 :], start=index + 1):
            if other in {index - 1, index + 1} or (index == 0 and other == len(edges) - 1):
                continue
            relation, _ = _segment_intersection(a, b, c, d, eps)
            if relation in {"proper", "overlap", "touch"}:
                return True
    return False


def _route_intersection_is_shared_endpoint(
    route_a: Sequence[Point], route_b: Sequence[Point], point: Point | None, eps: float
) -> bool:
    if point is None:
        return False
    return any(math.dist(point, endpoint) <= eps for endpoint in (route_a[0], route_a[-1])) and any(
        math.dist(point, endpoint) <= eps for endpoint in (route_b[0], route_b[-1])
    )


def _inside_bounds(point: Point, bounds: Sequence[float], eps: float) -> bool:
    return bounds[0] - eps <= point[0] <= bounds[2] + eps and bounds[1] - eps <= point[1] <= bounds[3] + eps


def _ensure_list(spec: dict[str, Any], field: str, *, default: list[Any] | None = None) -> list[Any]:
    value = spec.get(field, default)
    if not isinstance(value, list):
        _fail(f"顶层字段 {field} 必须是数组")
    return value


def validate(spec: dict[str, Any], scenario: str | None = None) -> tuple[dict[str, Any], list[str]]:
    """Validate a manifest and return a scenario-specific deep copy plus warnings.

    ``ValueError`` is used for all invalid user input.  Warnings are human-facing
    Chinese messages and are retained in generated run reports by the caller.
    """
    if not isinstance(spec, dict):
        _fail("清单根节点必须是对象")
    required = (
        "version",
        "title",
        "drawing",
        "revision",
        "date",
        "units",
        "bounds",
        "classes",
        "zones",
        "fixtures",
        "routes",
    )
    missing = [field for field in required if field not in spec]
    if missing:
        _fail(f"缺少顶层字段 {', '.join(missing)}")
    if type(spec.get("version")) is not int or spec["version"] != 1:
        _fail("顶层字段 version 必须为 1")
    for field in ("title", "drawing", "revision", "date"):
        if not isinstance(spec[field], str) or not spec[field].strip():
            _fail(f"顶层字段 {field} 必须是非空文本")
    if spec.get("units") != "mm":
        _fail("顶层字段 units 必须为 mm")
    bounds_value = spec.get("bounds")
    if (
        not isinstance(bounds_value, list)
        or len(bounds_value) != 4
        or not all(_is_number(v) for v in bounds_value)
    ):
        _fail("顶层字段 bounds 必须为 [min_x, min_y, max_x, max_y]")
    bounds = tuple(float(v) for v in bounds_value)
    if not bounds[0] < bounds[2] or not bounds[1] < bounds[3]:
        _fail("顶层字段 bounds 的最小值必须小于最大值")
    span = max(bounds[2] - bounds[0], bounds[3] - bounds[1])
    eps = max(1e-7, span * 1e-7)

    existing_labels = spec.get("existing_labels", False)
    if not isinstance(existing_labels, bool):
        _fail("顶层字段 existing_labels 必须为布尔值")

    classes_value = spec.get("classes")
    if not isinstance(classes_value, dict) or not classes_value:
        _fail("顶层字段 classes 必须是非空对象")
    classes: dict[str, dict[str, Any]] = {}
    for class_id, class_data in classes_value.items():
        checked_id = _check_id(class_id, "classes")
        if not isinstance(class_data, dict):
            _fail(f"分区类别 {checked_id} 必须是对象")
        _require_text(class_data, "name", checked_id)
        _check_hex_color(class_data.get("color"), checked_id, "color")
        if checked_id.casefold() in classes:
            _fail(f"classes 中存在忽略大小写后的重复 ID {checked_id}")
        classes[checked_id.casefold()] = class_data

    zones = _ensure_list(spec, "zones")
    if not zones:
        _fail("清单至少需要一个分区")
    zone_map = _check_unique_ids(zones, "zones")
    normalized_zones: list[dict[str, Any]] = []
    for zone in zones:
        zone_id = zone["id"]
        _require_text(zone, "name", zone_id)
        if "note" in zone and not isinstance(zone["note"], str):
            _fail(f"区域 {zone_id} 的 note 必须是文本")
        class_id = zone.get("class")
        if not isinstance(class_id, str) or class_id not in classes_value:
            _fail(f"区域 {zone_id} 的 class {class_id!r} 不存在")
        polygon = _points(zone.get("polygon"), zone_id, "polygon", minimum=3)
        if polygon[-1] == polygon[0]:
            _fail(f"区域 {zone_id} 的 polygon 不应重复闭合首点")
        if _polygon_self_intersects(polygon, eps):
            _fail(f"区域 {zone_id} 的 polygon 自相交")
        if abs(sum(a[0] * b[1] - a[1] * b[0] for a, b in zip(polygon, polygon[1:] + polygon[:1]))) <= eps:
            _fail(f"区域 {zone_id} 退化为零面积")
        for vertex in polygon:
            if not _inside_bounds(vertex, bounds, eps):
                _fail(f"区域 {zone_id} 的 polygon 点超出 bounds")
        normalized_zone = deepcopy(zone)
        normalized_zone["polygon"] = [[x, y] for x, y in polygon]
        if "label" not in zone or zone.get("label") is None:
            if not existing_labels:
                _fail(f"区域 {zone_id} 缺少 label")
        else:
            label = _point(zone.get("label"), zone_id, "label")
            if not _point_in_polygon(label, polygon, eps):
                _fail(f"区域 {zone_id} 的 label 不在 polygon 内")
            normalized_zone["label"] = [label[0], label[1]]
        normalized_zones.append(normalized_zone)

    fixtures = _ensure_list(spec, "fixtures")
    fixture_map = _check_unique_ids(fixtures, "fixtures")
    for fixture in fixtures:
        fixture_id = fixture["id"]
        if not isinstance(fixture.get("existing", False), bool):
            _fail(f"设施 {fixture_id} 的 existing 必须为布尔值")
        kind = fixture.get("kind")
        if not isinstance(kind, str) or kind not in _FIXTURE_KINDS:
            _fail(f"设施 {fixture_id} 的 kind {kind!r} 不受支持")
        at = _point(fixture.get("at"), fixture_id, "at")
        if not _inside_bounds(at, bounds, eps):
            _fail(f"设施 {fixture_id} 的 at 超出 bounds")
        if not _is_number(fixture.get("angle")):
            _fail(f"设施 {fixture_id} 的 angle 必须是有限数值")
        if not _is_number(fixture.get("width")) or float(fixture["width"]) <= 0:
            _fail(f"设施 {fixture_id} 的 width 必须为正数")

    existing_fixture_kinds = spec.get("existing_fixtures", [])
    if not isinstance(existing_fixture_kinds, list) or len(
        {str(item) for item in existing_fixture_kinds}
    ) != len(existing_fixture_kinds):
        _fail("顶层字段 existing_fixtures 必须是不重复的设施类型数组")
    unknown_existing = [
        kind for kind in existing_fixture_kinds if not isinstance(kind, str) or kind not in _FIXTURE_KINDS
    ]
    if unknown_existing:
        _fail(f"顶层字段 existing_fixtures 含有不支持的设施类型 {unknown_existing[0]}")

    walls_value = spec.get("walls", [])
    if not isinstance(walls_value, list):
        _fail("顶层字段 walls 必须是数组")
    walls: list[list[Point]] = []
    for index, wall in enumerate(walls_value):
        wall_id = f"W{index + 1}"
        points = _points(wall, wall_id, "wall", minimum=2)
        if len(points) != 2:
            _fail(f"墙体 {wall_id} 必须由两个端点组成")
        if not all(_inside_bounds(point, bounds, eps) for point in points):
            _fail(f"墙体 {wall_id} 的端点超出 bounds")
        walls.append(points)

    routes = _ensure_list(spec, "routes")
    route_map = _check_unique_ids(routes, "routes")
    route_paths: dict[str, list[list[Point]]] = {}
    for route in routes:
        route_id = route["id"]
        _require_text(route, "name", route_id)
        kind = route.get("kind")
        if not isinstance(kind, str) or kind not in _ROUTE_KINDS:
            _fail(f"线路 {route_id} 的 kind {kind!r} 不受支持")
        style = route.get("style")
        if not isinstance(style, str) or style not in _ROUTE_STYLES:
            _fail(f"线路 {route_id} 的 style {style!r} 不受支持")
        _check_hex_color(route.get("color"), route_id, "color")
        points = _points(route.get("points"), route_id, "points", minimum=2)
        if not all(_inside_bounds(point, bounds, eps) for point in points):
            _fail(f"线路 {route_id} 的 points 超出 bounds")
        steps = route.get("steps")
        if (
            not isinstance(steps, list)
            or len(steps) < 2
            or not all(isinstance(step, str) and step.strip() for step in steps)
        ):
            _fail(f"线路 {route_id} 的 steps 至少需要两个非空文本")
        via = route.get("via", [])
        if not isinstance(via, list):
            _fail(f"线路 {route_id} 的 via 必须是数组")
        seen_via: set[str] = set()
        via_positions: list[float] = []
        for fixture_id in via:
            if not isinstance(fixture_id, str) or fixture_id.casefold() not in fixture_map:
                _fail(f"线路 {route_id} 的 via 引用了不存在的设施 {fixture_id!r}")
            fixture_key = fixture_id.casefold()
            if fixture_key in seen_via:
                _fail(f"线路 {route_id} 的 via 重复引用设施 {fixture_id}")
            seen_via.add(fixture_key)
            fixture = fixture_map[fixture_key]
            at = _point(fixture["at"], fixture_id, "at")
            on_route, distance = _point_on_polyline(at, points, eps)
            if not on_route:
                _fail(f"线路 {route_id} 的 via 设施 {fixture_id} 不在线路中心线上")
            if via_positions and distance <= via_positions[-1] + eps:
                _fail(f"线路 {route_id} 的 via 顺序错误，设施 {fixture_id} 未按线路方向排列")
            via_positions.append(distance)
        for field, endpoint_index in (("source_zone", 0), ("target_zone", -1)):
            if field in route:
                zone_id = route[field]
                if not isinstance(zone_id, str) or zone_id.casefold() not in zone_map:
                    _fail(f"线路 {route_id} 的 {field} 引用了不存在的区域 {zone_id!r}")
                zone_polygon = _points(
                    zone_map[zone_id.casefold()].get("polygon"), zone_id, "polygon", minimum=3
                )
                if not _point_in_polygon(points[endpoint_index], zone_polygon, eps):
                    _fail(f"线路 {route_id} 的 {field} 端点不在区域 {zone_id} 内")
        paths = [points]
        branches = route.get("branches", [])
        if not isinstance(branches, list):
            _fail(f"线路 {route_id} 的 branches 必须是支线数组")
        for branch_index, branch in enumerate(branches, start=1):
            branch_points = _points(branch, f"{route_id}.B{branch_index}", "points", minimum=2)
            if not all(_inside_bounds(point, bounds, eps) for point in branch_points):
                _fail(f"线路 {route_id} 的支线 B{branch_index} 的 points 超出 bounds")
            paths.append(branch_points)
        route_paths[route_id.casefold()] = paths

    crossing = spec.get("crossing", "warn")
    if not isinstance(crossing, str) or crossing not in {"warn", "error"}:
        _fail("顶层字段 crossing 必须为 warn 或 error")

    # Resolve the active scenario before spatial checks.  A scenario may hide
    # routes, and hidden routes must not create warnings or block generation.
    scenario_items = spec.get("scenarios", [])
    if not isinstance(scenario_items, list):
        _fail("顶层字段 scenarios 必须是数组")
    scenario_map = _check_unique_ids(scenario_items, "scenarios")
    selected: dict[str, Any]
    if scenario is not None:
        if not isinstance(scenario, str) or scenario.casefold() not in scenario_map:
            _fail(f"未找到场景 {scenario!r}")
        selected = scenario_map[scenario.casefold()]
    elif scenario_items:
        selected = scenario_items[0]
    else:
        selected = {"id": "default", "name": "默认"}
    if not isinstance(selected, dict):
        _fail("场景必须是对象")
    if "id" not in selected:
        _fail("场景缺少 id")
    selected_id = _check_id(selected["id"], "scenarios")
    _require_text(selected, "name", selected_id)
    selected_routes = selected.get("routes", None)
    if selected_routes is not None:
        if not isinstance(selected_routes, list) or not all(
            isinstance(route_id, str) for route_id in selected_routes
        ):
            _fail(f"场景 {selected_id} 的 routes 必须是线路 ID 数组")
        selected_route_keys = [route_id.casefold() for route_id in selected_routes]
        if len(set(selected_route_keys)) != len(selected_route_keys):
            _fail(f"场景 {selected_id} 的 routes 含有重复线路")
        missing_routes = [route_id for route_id in selected_routes if route_id.casefold() not in route_map]
        if missing_routes:
            _fail(f"场景 {selected_id} 引用了不存在的线路 {missing_routes[0]}")
        selected_set = set(selected_route_keys)
    else:
        selected_set = set(route_map)
    class_overrides = selected.get("classes", {})
    if not isinstance(class_overrides, dict):
        _fail(f"场景 {selected_id} 的 classes 必须是区域到类别的对象")
    for zone_id, class_id in class_overrides.items():
        if zone_id.casefold() not in zone_map:
            _fail(f"场景 {selected_id} 覆盖了不存在的区域 {zone_id}")
        if not isinstance(class_id, str) or class_id not in classes_value:
            _fail(f"场景 {selected_id} 为区域 {zone_id} 指定了不存在的类别 {class_id}")

    selected_route_items = [route for route in routes if route["id"].casefold() in selected_set]
    path_records: list[tuple[str, dict[str, Any], list[Point]]] = []
    for route in selected_route_items:
        for points in route_paths[route["id"].casefold()]:
            path_records.append((route["id"], route, points))

    warnings: list[str] = []
    # A pass/panel is a transfer opening. A people route through one is always
    # an input error, including when the branch is listed only for a scenario.
    for route_id, route, points in path_records:
        if route.get("kind") != "people":
            continue
        for fixture in fixtures:
            if fixture.get("kind") not in {"pass", "panel"}:
                continue
            at = _point(fixture["at"], fixture["id"], "at")
            angle = math.radians(fixture["angle"])
            dx = math.cos(angle) * fixture["width"] / 2
            dy = math.sin(angle) * fixture["width"] / 2
            left = (at[0] - dx, at[1] - dy)
            right = (at[0] + dx, at[1] + dy)
            if any(
                _segment_intersection(a, b, left, right, eps)[0] != "none" for a, b in zip(points, points[1:])
            ):
                _fail(f"人员线路 {route_id} 穿过传递窗或盲板 {fixture['id']}")

    # A route may cross a wall only at an explicitly modelled opening.  A route
    # vertex in the middle of a path is not treated as an endpoint, preventing a
    # wall from being bypassed by splitting a crossing at a wall vertex.
    opening_points = [
        _point(fixture["at"], fixture["id"], "at")
        for fixture in fixtures
        if fixture.get("kind") in _FIXTURE_KINDS
    ]
    for route_id, _route, points in path_records:
        for start, end in zip(points, points[1:]):
            for wall_index, (wall_start, wall_end) in enumerate(walls, start=1):
                relation, point = _segment_intersection(start, end, wall_start, wall_end, eps)
                if relation == "none":
                    continue
                if relation == "overlap":
                    # Walking along a wall is not a wall crossing.
                    continue
                if (
                    relation == "touch"
                    and point is not None
                    and (math.dist(point, points[0]) <= eps or math.dist(point, points[-1]) <= eps)
                ):
                    continue
                if point is not None and any(math.dist(point, opening) <= eps for opening in opening_points):
                    continue
                _fail(f"线路 {route_id} 穿过实墙 W{wall_index}，请配置门或传递设施")

    # Check every main path and branch against other selected routes. Branches
    # belonging to one route intentionally do not warn when they join that route.
    emitted: set[tuple[str, str, str]] = set()
    for index, (route_id_a, _route_a, points_a) in enumerate(path_records):
        for route_id_b, _route_b, points_b in path_records[index + 1 :]:
            if route_id_a.casefold() == route_id_b.casefold():
                continue
            first, second = sorted((route_id_a, route_id_b))
            pair = (first, second)
            for segment_a in zip(points_a, points_a[1:]):
                for segment_b in zip(points_b, points_b[1:]):
                    relation, point = _segment_intersection(*segment_a, *segment_b, eps)
                    if relation == "none":
                        continue
                    if relation == "overlap":
                        key = (*pair, "overlap")
                        if key not in emitted:
                            warnings.append(
                                f"线路 {pair[0]} 与 {pair[1]} 存在线路重叠，请确认是否有意共用通道"
                            )
                            emitted.add(key)
                        continue
                    if relation == "touch" and _route_intersection_is_shared_endpoint(
                        points_a, points_b, point, eps
                    ):
                        continue
                    key = (*pair, "crossing")
                    if key in emitted:
                        continue
                    message = f"线路 {pair[0]} 与 {pair[1]} 存在交叉"
                    if point is not None:
                        message += f"（WCS {point[0]:g}, {point[1]:g} mm）"
                    if crossing == "error":
                        _fail(message)
                    warnings.append(message)
                    emitted.add(key)

    normalized = deepcopy(spec)
    normalized["bounds"] = list(bounds)
    normalized["zones"] = normalized_zones
    normalized["routes"] = [deepcopy(route) for route in selected_route_items]
    normalized["fixtures"] = deepcopy(fixtures)
    normalized["walls"] = deepcopy(walls_value)
    for zone in normalized["zones"]:
        override = next(
            (
                class_id
                for zone_id, class_id in class_overrides.items()
                if zone_id.casefold() == zone["id"].casefold()
            ),
            None,
        )
        if override is not None:
            zone["class"] = override
    normalized["scenario"] = deepcopy(selected)
    return normalized, warnings


__all__ = ["validate"]
