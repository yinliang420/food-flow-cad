from __future__ import annotations

import pathlib
import sys

import pytest


SCRIPT_DIR = pathlib.Path(__file__).parents[1] / "skills" / "food-flow-cad" / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

from processes import TEMPLATES, templates_for  # noqa: E402


def keys(text: str) -> list[str]:
    return [item["key"] for item in templates_for(text)]


def test_catalog_uses_validate_route_kinds_and_stable_shape():
    assert len(TEMPLATES) >= 18
    assert [item["key"] for item in TEMPLATES] == list(dict.fromkeys(item["key"] for item in TEMPLATES))
    for item in TEMPLATES:
        assert set(item) == {"key", "name", "kind", "terms", "steps"}
        assert item["key"].replace("_", "").isalnum()
        assert item["terms"] and len(item["steps"]) >= 2
        assert item["kind"] in {
            "material",
            "product",
            "packaging",
            "people",
            "waste",
            "return",
            "cleaning",
            "other",
        }


def test_sushi_and_salad_conversation_finds_explicit_routes():
    found = keys(
        "三文鱼需要冷藏解冻，果蔬和土豆进入沙拉工段，大米制作寿司饭，熟虾走热加工。"
        "成品冷藏后发货，包材需要拆包消毒，清洁区人员进入和退出，垃圾独立外运，脏工器具回收。"
    )
    assert found == [
        "sushi_salmon",
        "sushi_produce",
        "sushi_potato",
        "sushi_rice",
        "sushi_shrimp",
        "finished_product",
        "packaging_material",
        "clean_personnel_in",
        "clean_personnel_out",
        "waste_outbound",
        "utensil_return",
    ]


def test_historical_requirement_phrasing_and_route_change_are_understood():
    assert keys(
        "主要原料是三文鱼、蔬菜、土豆和大米。三文鱼需要低温解冻，"
        "土豆需要蒸煮冷却，成品包装后冷藏发货。员工需要二次更衣，垃圾需要独立外运。"
    ) == [
        "sushi_salmon",
        "sushi_produce",
        "sushi_potato",
        "sushi_rice",
        "finished_product",
        "clean_personnel_in",
        "waste_outbound",
    ]
    assert keys("增加一条熟虾生产线，原来的米饭生产线保留") == ["sushi_rice", "sushi_shrimp"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("生乳进厂，经巴氏杀菌和均质，再做酸奶灌装", ["dairy_raw_milk", "dairy_process", "dairy_filling"]),
        ("面粉筛分、和面、醒发、隧道炉烘烤，面包冷却后包装", ["bakery_dough", "bakery_bake"]),
        ("速冻水饺经过制皮制馅、成型、速冻和冷冻成品库", ["frozen_pastry"]),
        ("纯化水处理后进入糖浆配制、调配罐和饮料灌装线", ["beverage_water", "beverage_blending"]),
    ],
)
def test_other_food_categories_are_suggested(text, expected):
    assert keys(text) == expected


def test_negated_or_excluded_routes_are_not_suggested():
    assert keys("本项目不需要废弃物外运，也不要画清洁区人员退出线") == []
    assert keys("取消熟虾线路，删除包材路线") == []
    assert keys("排除乳品灌装方案，但保留原奶接收") == ["dairy_raw_milk"]


def test_product_name_alone_does_not_invent_all_ingredient_routes():
    assert keys("项目只确认生产寿司和沙拉，具体原料路线待合同确认") == []
    assert keys("食品公司扩建车间") == []


def test_result_is_a_deep_copy_and_empty_input_is_safe():
    result = templates_for("三文鱼")
    assert result[0]["key"] == "sushi_salmon"
    result[0]["steps"].append("审查备注")
    assert "审查备注" not in templates_for("三文鱼")[0]["steps"]
    assert templates_for("  ，。") == []
    with pytest.raises(TypeError, match="字符串"):
        templates_for(None)  # type: ignore[arg-type]
