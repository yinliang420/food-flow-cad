from __future__ import annotations

import copy
import pathlib
import sys

import pytest

SCRIPT_DIR = pathlib.Path(__file__).parents[1] / "skills" / "food-flow-cad" / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))
from floor import infer_floor  # noqa: E402


def inventory():
    return {
        "format": "AC1032",
        "insunits": 4,
        "bounds": [0, 0, 20000, 10000],
        "closed": [
            {
                "layer": "ROOM_GENERAL",
                "handle": "A1",
                "polygon": [[0, 0], [10000, 0], [10000, 10000], [0, 10000]],
            },
            {
                "layer": "ROOM_CLEAN",
                "handle": "A2",
                "polygon": [[10000, 0], [20000, 0], [20000, 10000], [10000, 10000]],
            },
            {
                "layer": "EQUIP",
                "handle": "B1",
                "polygon": [[12000, 3000], [14000, 3000], [14000, 5000], [12000, 5000]],
            },
        ],
        "texts": [
            {
                "layer": "ROOM_NAME",
                "handle": "T1",
                "text": "原料接收",
                "at": [5000, 5000],
            },
            {
                "layer": "ROOM_LABEL",
                "handle": "T2",
                "text": "内包装\\P间",
                "at": [15000, 7000],
            },
        ],
        "lines": [
            {"layer": "WALL", "handle": "W1", "points": [[10000, 0], [10000, 4000]]},
            {
                "layer": "WALL",
                "handle": "W2",
                "points": [[10000, 6000], [10000, 10000]],
            },
        ],
        "inserts": [
            {
                "layer": "OPEN",
                "handle": "D1",
                "name": "PASS_WINDOW",
                "at": [10000, 5000],
                "rotation": 90,
                "xscale": 1.2,
                "yscale": 1.2,
            }
        ],
    }


def test_infers_explicit_rooms_walls_obstacles_and_openings():
    result = infer_floor(inventory())
    assert result["classes"] == {
        "general": {"name": "一般作业区", "color": "#FFF0CC"},
        "clean": {"name": "清洁作业区", "color": "#CEF2CE"},
    }
    assert [zone["id"] for zone in result["zones"]] == ["Z_A1", "Z_A2"]
    assert result["zones"][1]["name"] == "内包装 间"
    assert result["fixtures"] == [
        {
            "id": "F_D1",
            "kind": "pass",
            "at": [10000.0, 5000.0],
            "angle": 90.0,
            "width": 1200.0,
            "existing": True,
        }
    ]
    assert result["walls"] == [
        [[10000.0, 0.0], [10000.0, 4000.0]],
        [[10000.0, 6000.0], [10000.0, 10000.0]],
    ]
    assert result["obstacles"] == [
        [[12000.0, 3000.0], [14000.0, 3000.0], [14000.0, 5000.0], [12000.0, 5000.0]]
    ]


def test_transit_is_explicit_and_does_not_create_a_new_class():
    source = inventory()
    source["closed"][0]["layer"] = "ROOM_TRANSIT"
    source["texts"][0]["text"] = "物流走廊"
    result = infer_floor(source)
    assert result["zones"][0]["class"] == "support"
    assert result["zones"][0]["transit"] is True
    assert set(result["classes"]) == {"support", "clean"}


@pytest.mark.parametrize(
    "change, message",
    [
        (
            lambda value: value["closed"].__setitem__(0, {**value["closed"][0], "layer": "ROOM_UNKNOWN"}),
            "类别未在明确映射",
        ),
        (lambda value: value["texts"].pop(), "唯一房名"),
        (lambda value: value["lines"].clear(), "WALL"),
        (lambda value: value["inserts"][0].pop("rotation"), "rotation"),
        (lambda value: value["inserts"][0].update(name="WINDOW"), "OPEN 图层"),
        (
            lambda value: value["closed"][2].update(polygon=[[12000, 3000], [12000, 3000], [14000, 5000]]),
            "重复点",
        ),
    ],
)
def test_missing_or_ambiguous_annotations_fail(change, message):
    source = inventory()
    change(source)
    with pytest.raises(ValueError, match=message):
        infer_floor(source)


def test_does_not_mutate_inventory():
    source = inventory()
    original = copy.deepcopy(source)
    infer_floor(source)
    assert source == original


def test_missing_units_and_opening_transform_fail():
    source = inventory()
    source.pop("insunits")
    with pytest.raises(ValueError, match="毫米"):
        infer_floor(source)
    source = inventory()
    source["inserts"][0]["xscale"] = 0
    with pytest.raises(ValueError, match="零宽"):
        infer_floor(source)


def test_non_uniform_opening_scale_is_rejected():
    source = inventory()
    source["inserts"][0]["yscale"] = 1.0
    with pytest.raises(ValueError, match="非等比例"):
        infer_floor(source)


def test_duplicate_room_labels_are_never_guessed():
    source = inventory()
    source["texts"].append({"layer": "ROOM_LABEL", "handle": "T3", "text": "同名", "at": [4000, 4000]})
    with pytest.raises(ValueError, match="唯一房名"):
        infer_floor(source)
