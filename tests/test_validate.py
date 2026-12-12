from __future__ import annotations

import copy
import pathlib
import sys

import pytest


SCRIPT_DIR = pathlib.Path(__file__).parents[1] / "skills" / "food-flow-cad" / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

from validate import validate  # noqa: E402


def manifest(**overrides):
    value = {
        "version": 1,
        "title": "合成烘焙工厂",
        "drawing": "F-01",
        "revision": "A",
        "date": "2026-12-12",
        "units": "mm",
        "bounds": [0, 0, 10000, 6000],
        "classes": {
            "general": {"name": "一般作业区", "color": "#FFF1CD"},
            "clean": {"name": "清洁作业区", "color": "#D6F2E2"},
        },
        "zones": [
            {
                "id": "ZRaw",
                "name": "原料接收",
                "class": "general",
                "polygon": [[0, 0], [4000, 0], [4000, 6000], [0, 6000]],
                "label": [2000, 3000],
            },
            {
                "id": "ZClean",
                "name": "包装间",
                "class": "clean",
                "polygon": [[6000, 0], [10000, 0], [10000, 6000], [6000, 6000]],
                "label": [8000, 3000],
            },
        ],
        "fixtures": [
            {"id": "D1", "kind": "door", "at": [5000, 3000], "angle": 90, "width": 1200},
            {"id": "P1", "kind": "pass", "at": [5000, 2000], "angle": 90, "width": 800},
        ],
        "walls": [[[5000, 0], [5000, 6000]]],
        "routes": [
            {
                "id": "M1",
                "name": "原料",
                "kind": "material",
                "color": "#C6382E",
                "style": "solid",
                "points": [[2000, 3000], [5000, 3000], [8000, 3000]],
                "steps": ["接收", "包装"],
                "via": ["D1"],
            },
            {
                "id": "W1",
                "name": "废弃物",
                "kind": "waste",
                "color": "#6B4F2A",
                "style": "dashed",
                "points": [[1000, 5000], [1000, 1000]],
                "steps": ["收集", "外运"],
            },
        ],
        "scenarios": [
            {"id": "normal", "name": "生产班"},
            {"id": "wash", "name": "清场班", "routes": ["W1"], "classes": {"ZRaw": "clean"}},
        ],
        "crossing": "warn",
    }
    value.update(overrides)
    return value


def test_normalizes_default_and_scenario_overrides():
    normalized, warnings = validate(manifest())
    assert normalized["scenario"]["id"] == "normal"
    assert {item["id"] for item in normalized["routes"]} == {"M1", "W1"}
    assert normalized["zones"][0]["class"] == "general"
    assert warnings == []

    wash, warnings = validate(manifest(), "wash")
    assert wash["scenario"]["id"] == "wash"
    assert [item["id"] for item in wash["routes"]] == ["W1"]
    assert wash["zones"][0]["class"] == "clean"
    assert warnings == []


def test_empty_route_scenario_is_supported():
    spec = manifest(scenarios=[{"id": "empty", "name": "空场景", "routes": []}])
    normalized, warnings = validate(spec)
    assert normalized["routes"] == []
    assert warnings == []


@pytest.mark.parametrize(
    "mutator, text",
    [
        (lambda s: s["zones"][0].update({"id": "1bad"}), "ID"),
        (lambda s: s["zones"][0].update({"label": [9000, 3000]}), "label"),
        (lambda s: s["zones"][0].update({"polygon": [[0, 0], [4000, 6000], [4000, 0], [0, 6000]]}), "自相交"),
        (lambda s: s["routes"][0].update({"points": [[2000, 3000], [11000, 3000]]}), "超出"),
        (
            lambda s: (
                s["routes"][0].update(
                    {"points": [[2000, 2000], [5000, 2000], [5000, 3000], [8000, 3000]], "via": ["D1", "P1"]}
                ),
                None,
            )[0],
            "顺序",
        ),
        (lambda s: s["routes"][0].update({"via": ["P1"]}), "不在线路中心线上"),
    ],
)
def test_invalid_geometry_or_route_is_rejected(mutator, text):
    spec = manifest()
    mutator(spec)
    with pytest.raises(ValueError, match=text):
        validate(spec)


def test_people_route_cannot_use_transfer_window():
    spec = manifest(
        routes=[
            {
                "id": "H1",
                "name": "人员",
                "kind": "people",
                "color": "#0088CC",
                "style": "solid",
                "points": [[2000, 2000], [5000, 2000], [8000, 2000]],
                "steps": ["更衣", "包装"],
                "via": ["P1"],
            }
        ]
    )
    with pytest.raises(ValueError, match="穿过传递窗"):
        validate(spec)


def test_wall_crossing_requires_an_opening():
    spec = manifest(
        routes=[
            {
                "id": "M2",
                "name": "错误穿墙",
                "kind": "material",
                "color": "#0088CC",
                "style": "solid",
                "points": [[2000, 1000], [8000, 1000]],
                "steps": ["接收", "包装"],
            }
        ]
    )
    with pytest.raises(ValueError, match="实墙"):
        validate(spec)


def test_crossing_is_warning_or_error_and_shared_endpoints_are_allowed():
    cross = {
        "id": "M2",
        "name": "交叉",
        "kind": "material",
        "color": "#0088CC",
        "style": "solid",
        "points": [[2000, 1000], [8000, 5000]],
        "steps": ["接收", "包装"],
    }
    spec = manifest(routes=[manifest()["routes"][0], cross], walls=[])
    normalized, warnings = validate(spec)
    assert any("交叉" in warning for warning in warnings)
    spec["crossing"] = "error"
    with pytest.raises(ValueError, match="交叉"):
        validate(spec)

    shared = copy.deepcopy(manifest())
    shared["walls"] = []
    shared["routes"][1]["points"] = [[2000, 3000], [2000, 5000]]
    _, warnings = validate(shared)
    assert not any("交叉" in warning for warning in warnings)


def test_branches_participate_in_selected_route_checks_only():
    spec = manifest(
        walls=[],
        existing_labels=True,
        existing_fixtures=["door", "pass"],
        routes=[
            {
                "id": "M1",
                "name": "原料",
                "kind": "material",
                "color": "#C6382E",
                "style": "solid",
                "points": [[1000, 3000], [4000, 3000]],
                "steps": ["接收", "分配"],
                "branches": [[[1000, 3000], [1000, 1000]]],
            },
            {
                "id": "W1",
                "name": "废弃物",
                "kind": "waste",
                "color": "#6B4F2A",
                "style": "dashed",
                "points": [[500, 2000], [3500, 4000]],
                "steps": ["收集", "外运"],
            },
        ],
        scenarios=[
            {"id": "normal", "name": "生产班", "routes": ["M1"]},
            {"id": "all", "name": "全量", "routes": ["M1", "W1"]},
        ],
    )
    normalized, warnings = validate(spec, "normal")
    assert [route["id"] for route in normalized["routes"]] == ["M1"]
    assert warnings == []
    normalized, warnings = validate(spec, "all")
    assert [route["id"] for route in normalized["routes"]] == ["M1", "W1"]
    assert any("交叉" in warning for warning in warnings)


def test_existing_labels_may_omit_generated_label_anchor():
    spec = manifest(existing_labels=True)
    spec["zones"][0].pop("label")
    normalized, warnings = validate(spec)
    assert "label" not in normalized["zones"][0]
    assert warnings == []


def test_bad_top_level_and_unknown_scenario_have_object_context():
    with pytest.raises(ValueError, match="units"):
        validate(manifest(units="m"))
    with pytest.raises(ValueError, match="未找到场景"):
        validate(manifest(), "missing")


def test_offset_personnel_path_through_transfer_width_is_rejected():
    spec = manifest(walls=[])
    spec["routes"][0].update(kind="people", via=[], points=[[2000, 2100], [8000, 2100]])
    with pytest.raises(ValueError, match="P1"):
        validate(spec)


def test_zero_area_and_invalid_color_are_rejected():
    spec = manifest()
    spec["zones"][0]["polygon"] = [[0, 0], [1, 0], [2, 0]]
    with pytest.raises(ValueError, match="零面积"):
        validate(spec)
    with pytest.raises(ValueError, match="颜色"):
        validate(manifest(classes={"general": {"name": "通用", "color": "#abc"}}))
