"""Small, reviewable food-process route suggestion library.

This module deliberately contains suggestions rather than a compliance engine.
``templates_for`` only reports templates whose explicit terms occur in the
provided text.  A caller must confirm the resulting route against the contract,
conversation evidence, the floor plan, and the process owner before drawing it.
"""

from __future__ import annotations

from copy import deepcopy
import unicodedata
from typing import Any


_VALID_KINDS = {"material", "product", "packaging", "people", "waste", "return", "cleaning", "other"}


def _template(
    key: str, name: str, kind: str, terms: tuple[str, ...], steps: tuple[str, ...]
) -> dict[str, Any]:
    if kind not in _VALID_KINDS:
        raise ValueError(f"不支持的线路类型：{kind}")
    return {
        "key": key,
        "name": name,
        "kind": kind,
        "terms": list(terms),
        "steps": list(steps),
    }


# Keep terms specific enough that a generic word such as “包装” does not
# silently create a packaging-material route.  The order is part of the stable
# suggestion order shown to reviewers.
TEMPLATES: list[dict[str, Any]] = [
    _template(
        "sushi_salmon",
        "生鱼（三文鱼）",
        "material",
        ("三文鱼", "生鱼", "水产原料", "鱼类原料"),
        ("水产收货", "冷藏暂存", "受控解冻", "水产初加工", "水产精加工", "内包装"),
    ),
    _template(
        "sushi_produce",
        "果蔬",
        "material",
        ("果蔬", "蔬菜", "蔬菜原料", "水果原料", "叶菜", "根茎类"),
        ("果蔬收货", "拆包", "粗洗挑拣", "消毒切配", "内包装或沙拉间"),
    ),
    _template(
        "sushi_potato",
        "土豆支线",
        "material",
        ("土豆", "马铃薯", "土豆泥", "薯类原料"),
        ("果蔬初加工", "传递", "蒸煮或热加工", "熟食冷却", "沙拉或内包装"),
    ),
    _template(
        "sushi_rice",
        "米饭",
        "material",
        ("米饭", "大米", "大米原料", "炊饭", "寿司饭", "米类原料"),
        ("大米暂存", "洗米浸米", "炊饭", "米饭冷却", "寿司或内包装"),
    ),
    _template(
        "sushi_shrimp",
        "熟虾或热加工海产",
        "material",
        ("熟虾", "虾仁原料", "天妇罗", "热加工海产"),
        ("原料拆包", "热加工", "熟食冷却", "内包装或沙拉间"),
    ),
    _template(
        "finished_product",
        "成品冷链与发货",
        "product",
        ("成品冷藏", "成品冷冻", "成品出库", "出库发货", "冷藏发货", "成品发货"),
        ("内包装", "外包装", "冷藏或冷冻缓冲", "成品库", "周转区发货"),
    ),
    _template(
        "packaging_material",
        "内外包装材料",
        "packaging",
        ("包装材料", "包材", "内包材", "外包材", "包装卷膜", "纸箱包材"),
        ("包材仓库", "拆包", "外包装消毒或清洁", "内包材传递", "内包装或外包装"),
    ),
    _template(
        "clean_personnel_in",
        "清洁区人员进入",
        "people",
        ("清洁区人员进入", "员工进入生产区", "人员进车间", "人员入车间", "二次更衣进入", "二次更衣"),
        ("入口", "私鞋区", "一更", "二更", "换靴洗消", "风淋", "洁净缓冲走廊"),
    ),
    _template(
        "clean_personnel_out",
        "清洁区人员退出",
        "people",
        ("清洁区人员退出", "人员退出", "进入和退出", "人员出车间", "员工离开生产区", "人员离场", "人员退场"),
        ("洁净缓冲走廊", "出车间通道", "换靴", "脏衣回收", "室外出口"),
    ),
    _template(
        "waste_outbound",
        "废弃物独立外运",
        "waste",
        ("废弃物外运", "废弃物出口", "垃圾", "垃圾外运", "生产垃圾", "残料外运", "废料暂存"),
        ("各区域收集", "密闭转运", "废弃物暂存", "独立出口", "室外清运"),
    ),
    _template(
        "utensil_return",
        "脏工器具与周转容器回收",
        "return",
        ("工器具回收", "脏工器具", "器具清洗", "器具回送", "周转盒回收", "周转筐回收", "空周转盒"),
        ("使用点收集", "脏器具或空容器回收", "清洗消毒", "洁具存放", "洁净回送"),
    ),
    _template(
        "dairy_raw_milk",
        "乳品原奶",
        "material",
        ("生乳", "原奶", "鲜奶原料", "牛奶原料", "乳品原料"),
        ("原奶接收", "冷藏暂存", "过滤", "乳品加工"),
    ),
    _template(
        "dairy_process",
        "乳品杀菌与均质",
        "material",
        ("巴氏杀菌", "乳品杀菌", "均质", "杀菌乳", "乳品热处理"),
        ("乳品暂存", "均质", "杀菌", "冷却", "灌装前缓冲"),
    ),
    _template(
        "dairy_filling",
        "乳品灌装与冷藏",
        "product",
        ("乳品灌装", "乳品灌装线", "牛奶灌装", "酸奶灌装"),
        ("灌装", "封口", "成品冷藏", "成品发货"),
    ),
    _template(
        "bakery_dough",
        "烘焙面团",
        "material",
        ("面粉", "面粉干料", "烘焙原料", "和面", "面团", "醒发"),
        ("面粉仓", "筛分称量", "和面", "分割整形", "醒发"),
    ),
    _template(
        "bakery_bake",
        "焙烤与冷却",
        "product",
        ("烘烤", "焙烤", "隧道炉", "烘后冷却", "面包冷却"),
        ("醒发", "烘烤", "冷却", "工艺检验", "内包装"),
    ),
    _template(
        "frozen_pastry",
        "速冻面点",
        "product",
        ("速冻面点", "速冻水饺", "速冻包子", "速冻馄饨", "冷冻面点", "冻饺"),
        ("和面", "制皮制馅", "成型", "速冻", "内外包装", "冷冻成品库"),
    ),
    _template(
        "beverage_water",
        "饮料水处理",
        "material",
        ("饮料水处理", "纯化水", "净水处理", "饮用水处理", "水处理间"),
        ("原水接收", "过滤", "净化", "储水", "配料"),
    ),
    _template(
        "beverage_blending",
        "饮料配料与灌装",
        "product",
        ("饮料配料", "糖浆配制", "调配罐", "饮料灌装", "饮料生产线"),
        ("配料", "调配", "过滤", "灌装封口", "成品暂存", "发货"),
    ),
]


# Phrases that change the request from “please plan this route” to “do not
# plan this route”.  They are checked near the matching term, so a negation in
# an unrelated sentence does not suppress a valid route elsewhere.
_NEGATION_TERMS = (
    "不需要",
    "无需",
    "不要",
    "不做",
    "不画",
    "不包含",
    "不考虑",
    "不再",
    "不用",
    "取消",
    "删除",
    "移除",
    "排除",
    "去掉",
    "去除",
    "删掉",
)


def _compact(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    # Keep Chinese and ASCII letters/numbers, while removing punctuation and
    # whitespace that commonly separates a term in contracts or chat logs.
    return "".join(char for char in normalized if char.isalnum() or "\u3400" <= char <= "\u9fff")


def _is_negated(text: str, start: int, end: int) -> bool:
    before = text[max(0, start - 10) : start]
    after = text[end : min(len(text), end + 10)]
    return any(marker in before or marker in after for marker in _NEGATION_TERMS)


def _matched(template: dict[str, Any], text: str) -> bool:
    for term in template["terms"]:
        needle = _compact(term)
        if not needle:
            continue
        start = 0
        while True:
            index = text.find(needle, start)
            if index < 0:
                break
            if not _is_negated(text, index, index + len(needle)):
                return True
            start = index + len(needle)
    return False


def templates_for(text: str) -> list[dict[str, Any]]:
    """Return explicit process-route suggestions found in *text*.

    Results follow the stable order in :data:`TEMPLATES`.  Each result is a
    fresh deep copy so a caller can attach evidence or review notes without
    mutating the shared template catalogue.  An empty text returns no routes.
    ``TypeError`` is raised for non-text input because silently stringifying a
    document or JSON object can create unsupported route suggestions.
    """

    if not isinstance(text, str):
        raise TypeError("工艺需求文本必须是字符串")
    compact = _compact(text)
    if not compact:
        return []
    return [deepcopy(template) for template in TEMPLATES if _matched(template, compact)]


__all__ = ["TEMPLATES", "templates_for"]
