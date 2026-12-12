from __future__ import annotations

import pathlib
import sys

import pytest


SCRIPT_DIR = pathlib.Path(__file__).parents[1] / "skills" / "food-flow-cad" / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

from routing import plan_path  # noqa: E402


def zone(zone_id, x1, y1, x2, y2, *, transit=False, anchor=None):
    value = {
        "id": zone_id,
        "name": zone_id,
        "polygon": [[x1, y1], [x2, y1], [x2, y2], [x1, y2]],
    }
    if transit:
        value["transit"] = True
    if anchor is not None:
        value["anchor"] = anchor
    return value


def fixture(fid, kind, at, **extra):
    return {"id": fid, "kind": kind, "at": list(at), "width": 1000, **extra}


def corridor_geometry():
    return {
        "bounds": [0, 0, 10000, 4000],
        "zones": [
            zone("RAW", 0, 0, 4000, 4000, anchor=[1000, 2000]),
            zone("HALL", 4000, 0, 6000, 4000, transit=True),
            zone("PACK", 6000, 0, 10000, 4000, anchor=[9000, 2000]),
        ],
        "fixtures": [
            fixture("D_RAW_HALL", "double", [4000, 2000]),
            fixture("D_HALL_PACK", "double", [6000, 2000]),
        ],
        "walls": [],
    }


def test_routes_through_explicit_transit_corridor_and_returns_openings():
    result = plan_path(corridor_geometry(), ["RAW", "PACK"], "material")
    assert result["via"] == ["D_RAW_HALL", "D_HALL_PACK"]
    assert result["visited"] == ["RAW", "HALL", "PACK"]
    assert result["points"][0] == [1000.0, 2000.0]
    assert result["points"][-1] == [9000.0, 2000.0]
    assert all(len(point) == 2 for point in result["points"])


def test_people_cannot_cross_transfer_window():
    geometry = corridor_geometry()
    geometry["fixtures"][0] = fixture("P_RAW_HALL", "pass", [4000, 2000])
    with pytest.raises(ValueError, match="没有符合线路类型|开口路径"):
        plan_path(geometry, ["RAW", "PACK"], "people")


def test_only_from_and_allowed_kinds_control_direction_and_usage():
    geometry = corridor_geometry()
    geometry["fixtures"][0].update({"allowed_kinds": ["material"], "only_from": "RAW"})
    assert plan_path(geometry, ["RAW", "PACK"], "material")["via"] == ["D_RAW_HALL", "D_HALL_PACK"]
    with pytest.raises(ValueError, match="没有符合线路类型|开口路径"):
        plan_path(geometry, ["PACK", "RAW"], "material")
    with pytest.raises(ValueError, match="没有符合线路类型|开口路径"):
        plan_path(geometry, ["RAW", "PACK"], "people")


def test_outside_doors_cannot_shortcut_between_rooms():
    geometry = {
        "bounds": [0, 0, 10000, 4000],
        "zones": [zone("A", 0, 0, 4000, 4000), zone("B", 6000, 0, 10000, 4000)],
        "fixtures": [fixture("D_A_OUT", "double", [0, 2000]), fixture("D_B_OUT", "double", [10000, 2000])],
    }
    with pytest.raises(ValueError, match="没有符合线路类型|开口路径"):
        plan_path(geometry, ["A", "B"], "material")


def test_forbidden_transit_room_is_respected():
    with pytest.raises(ValueError, match="没有符合线路类型|开口路径"):
        plan_path(corridor_geometry(), ["RAW", "PACK"], "material", forbidden=["HALL"])


def test_obstacle_causes_orthogonal_detour():
    geometry = {
        "bounds": [0, 0, 10000, 10000],
        "zones": [
            zone("ROOM", 0, 0, 8000, 10000, anchor=[1000, 5000]),
            zone("PACK", 8000, 0, 10000, 10000, anchor=[9000, 5000]),
        ],
        "fixtures": [fixture("D1", "double", [8000, 5000])],
        "obstacles": [[[4000, 4000], [6000, 4000], [6000, 6000], [4000, 6000]]],
    }
    result = plan_path(geometry, ["ROOM", "PACK"], "material")
    assert result["visited"] == ["ROOM", "PACK"]
    assert len(result["points"]) > 1
    assert any(0 < p[1] < 4000 or 6000 < p[1] < 10000 for p in result["points"])


def test_invalid_anchor_and_missing_zone_are_explained():
    geometry = corridor_geometry()
    geometry["zones"][0]["anchor"] = [9000, 9000]
    with pytest.raises(ValueError, match="anchor"):
        plan_path(geometry, ["RAW"], "material")
    geometry["zones"][0].pop("anchor")
    with pytest.raises(ValueError, match="不存在"):
        plan_path(geometry, ["RAW", "MISSING"], "material")


def test_occupied_route_is_a_soft_penalty_and_shared_endpoint_is_allowed():
    geometry = {
        "bounds": [0, 0, 10000, 4000],
        "zones": [
            zone("A", 0, 0, 5000, 4000, anchor=[1000, 2000]),
            zone("B", 5000, 0, 10000, 4000, anchor=[9000, 2000]),
        ],
        "fixtures": [fixture("D", "double", [5000, 2000])],
    }
    result = plan_path(geometry, ["A", "B"], "material", occupied=[[[1000, 2000], [9000, 2000]]])
    assert len(result["points"]) > 3
    assert result["points"][0] == [1000.0, 2000.0]


def test_anchor_inside_hard_obstacle_is_rejected():
    geometry = {
        "bounds": [0, 0, 10000, 4000],
        "zones": [
            zone("A", 0, 0, 5000, 4000, anchor=[2000, 2000]),
            zone("B", 5000, 0, 10000, 4000, anchor=[9000, 2000]),
        ],
        "fixtures": [fixture("D", "double", [5000, 2000])],
        "obstacles": [[[1000, 1000], [3000, 1000], [3000, 3000], [1000, 3000]]],
    }
    with pytest.raises(ValueError, match="障碍物"):
        plan_path(geometry, ["A", "B"], "material")


def test_automatic_anchor_can_move_off_equipment():
    g = corridor_geometry()
    g["zones"][0].pop("anchor")
    g["obstacles"] = [[[1000, 1200], [2900, 1200], [2900, 2800], [1000, 2800]]]
    path = plan_path(g, ["RAW", "PACK"], "product")
    x, y = path["points"][0]
    assert not (1000 <= x <= 2900 and 1200 <= y <= 2800)


def test_solid_internal_wall_cannot_be_crossed():
    g = corridor_geometry()
    g["walls"] = [[[3000, 0], [3000, 4000]]]
    with pytest.raises(ValueError):
        plan_path(g, ["RAW", "PACK"], "material")


def test_panel_cannot_be_used_as_open_door():
    g = corridor_geometry()
    g["fixtures"][0]["kind"] = "panel"
    with pytest.raises(ValueError):
        plan_path(g, ["RAW", "PACK"], "material")


def test_choose_accessible_door_when_first_one_is_blocked():
    g = corridor_geometry()
    g["obstacles"] = [[[3200, 1500], [4050, 1500], [4050, 2500], [3200, 2500]]]
    g["fixtures"].append(fixture("ALTERNATE", "double", [4000, 3200]))
    assert plan_path(g, ["RAW", "PACK"], "material")["via"] == ["ALTERNATE", "D_HALL_PACK"]


def test_nonconvex_room_does_not_allow_a_shortcut_through_the_notch():
    g = corridor_geometry()
    g["zones"][0]["polygon"] = [
        [0, 0],
        [4000, 0],
        [4000, 4000],
        [2600, 4000],
        [2600, 1100],
        [1600, 1100],
        [1600, 4000],
        [0, 4000],
    ]
    path = plan_path(g, ["RAW", "PACK"], "product")
    assert any(0 < y < 1100 for x, y in path["points"])


def test_confirmed_transfer_in_continuous_wall_allows_material_only():
    g = corridor_geometry()
    g["fixtures"][0].update(kind="pass", existing=True)
    g["walls"] = [[[4000, 0], [4000, 4000]]]
    assert plan_path(g, ["RAW", "PACK"], "material")["via"] == ["D_RAW_HALL", "D_HALL_PACK"]
    with pytest.raises(ValueError):
        plan_path(g, ["RAW", "PACK"], "people")
    g["fixtures"][0]["existing"] = False
    with pytest.raises(ValueError):
        plan_path(g, ["RAW", "PACK"], "material")


def test_continuous_wall_at_ordinary_door_identifies_the_block():
    g = corridor_geometry()
    g["walls"] = [[[4000, 0], [4000, 4000]]]
    with pytest.raises(ValueError, match="D_RAW_HALL.*连续实墙"):
        plan_path(g, ["RAW", "HALL"], "material")
