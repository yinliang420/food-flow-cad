"""Original chilled bakery, coordinates in metres until export to CAD."""

import json
from pathlib import Path

import ezdxf
from ezdxf.enums import TextEntityAlignment as Align

ROOT = Path(__file__).resolve().parent
CLASSES = {
    "general": ("一般作业区", "#FFF0CF"),
    "prep": ("准清洁作业区", "#DCEAFB"),
    "clean": ("清洁作业区", "#DDF3DF"),
    "cold": ("冷藏与冷冻区", "#D5EFF3"),
    "support": ("辅助与仓储区", "#ECEFF1"),
    "waste": ("废弃物暂存区", "#FADFD5"),
    "wash": ("清场待复核区", "#EDE2F9"),
}
# Room bands run west to east. Two access galleries separate the production rows.
BANDS = [
    (
        44,
        54,
        [
            ("原料收货", "general", "来料验收"),
            ("面粉干仓", "support", "批次存放"),
            ("蛋液冷藏", "cold", "0～4°C"),
            ("酵母配料", "prep", "定量称配"),
            ("工器具清洗", "prep", "脏器具接收"),
            ("洁具存放", "clean", "清洗后回送"),
            ("夹馅解冻", "prep", "受控解冻"),
            ("果馅冷冻", "cold", "低温暂存"),
        ],
    ),
    (
        30,
        44,
        [
            ("拆包筛粉", "general", "异物筛分"),
            ("称量和面", "prep", "搅拌机组"),
            ("分割整形", "prep", "定量分切"),
            ("醒发间", "prep", "控温控湿"),
            ("烘烤间", "prep", "隧道炉"),
            ("冷却间", "clean", "封闭冷却"),
            ("注馅间", "clean", "定量注馅"),
            ("工艺检验", "support", "留样复核"),
        ],
    ),
    (
        12,
        26,
        [
            ("装车月台", "general", "西侧出货"),
            ("成品冷藏", "cold", "0～4°C"),
            ("冷藏缓冲", "cold", "批次待发"),
            ("外包装", "general", "贴标装箱"),
            ("金检称重", "prep", "在线复核"),
            ("内包装", "clean", "封口包装"),
            ("装盘间", "clean", "单品装托"),
            ("二更洗消", "clean", "洗手及换靴"),
        ],
    ),
    (
        0,
        12,
        [
            ("空筐回收", "support", "回收月台"),
            ("洗筐间", "prep", "清洗消毒"),
            ("净筐暂存", "prep", "待用周转筐"),
            ("纸箱库", "support", "外包材"),
            ("内包材仓", "support", "包装卷膜"),
            ("包材消毒", "prep", "内包材传递"),
            ("废弃物暂存", "waste", "南侧独立外运"),
            ("一更入口", "general", "人员进出"),
        ],
    ),
]


def mm(*point):
    return [round(v * 1000) for v in point]


def rectangle(x, y, w, h):
    return [mm(x, y), mm(x + w, y), mm(x + w, y + h), mm(x, y + h)]


def build():
    areas, openings, routes, spans = [], [], [], []
    for row, (bottom, top, rooms) in enumerate(BANDS):
        for col, (name, kind, note) in enumerate(rooms):
            center = 10 * col + 5
            if row == 1:
                center += [1, 2.55, 0.75, 0, 0.9, -0.9, -0.85, 0][col]
            if row == 2 and col == 6:
                center += 1.6
            if row == 3:
                center += [0, 0, 1.9, -0.9, 0, 1.25, 0, 0][col]
            areas.append(
                {
                    "id": f"{'ABCD'[row]}{col + 1}",
                    "name": name,
                    "class": kind,
                    "note": note,
                    "polygon": rectangle(10 * col, bottom, 10, top - bottom),
                    "label": mm(center, top - 2.25),
                }
            )
    for key, x, length, kind, name, label_x in [
        ("E1", 0, 50, "support", "一般区物流走廊", 21),
        ("E2", 50, 30, "clean", "洁净缓冲走廊", 58),
    ]:
        areas.append(
            {
                "id": key,
                "name": name,
                "class": kind,
                "label": mm(label_x, 28.42),
                "polygon": rectangle(x, 26, length, 4),
            }
        )

    def gate(x, y, kind, angle, width):
        ident = f"D{len(openings) + 1:02d}"
        openings.append({"id": ident, "kind": kind, "at": mm(x, y), "angle": angle, "width": width})
        return ident

    def flow(key, name, kind, color, points, steps, dashed=False):
        routes.append(
            {
                "id": key,
                "name": name,
                "kind": kind,
                "color": color,
                "style": "dashed" if dashed else "solid",
                "points": [mm(*p) for p in points],
                "steps": steps.split(),
            }
        )

    flow(
        "M01",
        "来料与面粉",
        "material",
        "#C24924",
        [(-1, 48), (3, 48), (3, 36), (13, 36)],
        "来料验收 拆包 过筛 称量和面",
    )
    flow("M02", "干仓投料", "material", "#A2730D", [(15, 48), (15, 37)], "面粉干仓 定量投料 和面")
    flow(
        "M03",
        "冷藏蛋液",
        "material",
        "#3159B8",
        [(27, 48), (23, 48), (23, 39), (18, 39), (18, 37)],
        "冷藏 暂存 称量 混合",
    )
    flow(
        "M04",
        "酵母配料",
        "material",
        "#834492",
        [(34, 48), (31, 48), (31, 43), (28.65, 43), (28.65, 38)],
        "称配 传递 分割整形",
    )
    flow("M05", "冷冻果馅", "material", "#137563", [(81, 48), (67, 48), (67, 37)], "收货 冷冻 解冻 注馅")
    flow(
        "F01",
        "面团与焙烤",
        "product",
        "#A3364B",
        [(16, 36), (46, 36), (54, 36)],
        "和面 分割整形 醒发 烘烤 冷却",
    )
    flow(
        "F02",
        "烘后加工",
        "product",
        "#007FAD",
        [(55, 36), (66, 36), (66, 32), (62, 32), (62, 18), (55, 18)],
        "冷却 注馅 洁净移送 装盘 内包装",
    )
    flow(
        "F03",
        "成品冷链",
        "product",
        "#153E76",
        [(54, 18), (35, 18), (15, 18), (-1, 18)],
        "封口 金检称重 外包 冷藏缓冲 成品冷藏 发货",
    )
    flow(
        "K01",
        "内包材",
        "packaging",
        "#475584",
        [(45, -1), (45, 5), (53, 5), (53, 16)],
        "卷膜入库 拆包消毒 传递 内包装",
    )
    flow("K02", "外包材", "packaging", "#52686C", [(37, -1), (37, 15)], "纸箱入库 组箱 外包装")
    flow(
        "R01",
        "器具清洗与回送",
        "return",
        "#7743B4",
        [(42, 38), (42, 48), (58, 48), (58, 38)],
        "脏件收集 清洗消毒 洁具存放 洁净回送",
        True,
    )
    flow(
        "R02",
        "周转筐回收",
        "return",
        "#705C94",
        [(-1, 5), (24, 5), (24, 15)],
        "空筐回收 洗筐消毒 净筐存放 冷藏缓冲",
        True,
    )
    flow(
        "W01",
        "废弃物外运",
        "waste",
        "#855029",
        [(68, 16), (68, 4), (64, 4), (64, -1)],
        "残料收集 密闭传出 暂存 南侧清运",
    )
    flow(
        "P01",
        "清洁区人员进入",
        "people",
        "#C02472",
        [(81, 3), (72, 3), (72, 28), (68, 28), (68, 33)],
        "入口 一更 二更 洗消 缓冲走廊 注馅间",
    )
    flow(
        "P02",
        "清洁区人员退出",
        "people",
        "#008B91",
        [(69, 31), (69, 29.2), (78, 29.2), (78, 7), (81, 7)],
        "专用退场通道 换靴 退衣 出口",
        True,
    )
    flow(
        "C01",
        "清场和保洁",
        "cleaning",
        "#087578",
        [(81, 28), (64, 28), (64, 20), (55, 20)],
        "保洁入口 洁净缓冲 装盘间 内包装",
        True,
    )
    # Each physical opening is used to split a wall in both the base and the brief.
    for y, xs in [
        (54, [4, 15, 25, 35, 45, 55, 65, 75]),
        (44, [3, 15, 23, 31, 42, 58, 67, 75]),
        (30, [6, 15, 25, 35, 45, 55, 62, 68, 69, 74]),
        (26, [6, 15, 25, 35, 45, 55, 62, 64, 72, 78]),
        (12, [5, 15, 24, 37, 45, 53, 68, 72, 78]),
        (0, [5, 15, 25, 37, 45, 55, 64, 75]),
    ]:
        for x in xs:
            kind = "door" if x in (68, 69, 72, 78) else "double"
            if y == 44 and x in (15, 23, 31, 42, 58, 67) or y == 12 and x in (53, 68):
                kind = "pass"
            if y in (30, 26) and x == 62:
                kind = "shutter"
            if y in (54, 0) and x not in (55, 75):
                kind = "shutter"
            gate(
                x,
                y,
                kind,
                180 if y == 54 else 0,
                {"door": 900, "double": 1500, "pass": 1200, "shutter": 2000}[kind],
            )
    vertical = {
        0: [(48, "shutter"), (28, "double"), (18, "shutter"), (5, "shutter")],
        80: [(48, "shutter"), (34, "panel"), (28, "door"), (7, "door"), (3, "door")],
        10: [(36, "double"), (18, "shutter"), (5, "double")],
        20: [(39, "pass"), (36, "double"), (18, "shutter"), (5, "pass")],
        30: [(43, "pass"), (36, "double"), (18, "shutter")],
        40: [(36, "double"), (18, "pass")],
        50: [(48, "pass"), (36, "pass"), (18, "pass"), (5, "double")],
        60: [(36, "swing"), (18, "swing"), (20, "door")],
        70: [(48, "double"), (34, "door")],
    }
    for x, entries in vertical.items():
        for y, kind in entries:
            gate(
                x,
                y,
                kind,
                270 if x == 0 else 90,
                {"shutter": 2300, "panel": 1700, "pass": 1100, "swing": 1400, "double": 1600, "door": 900}[
                    kind
                ],
            )

    def wall(axis, value, start, end):
        def xy(t):
            return [value, t] if axis == 0 else [t, value]

        cursor = start
        for d in sorted(openings, key=lambda d: d["at"][1 - axis]):
            a, b = d["at"][axis], d["at"][1 - axis]
            if a != value or not start < b < end or d["angle"] % 180 != (90 if axis == 0 else 0):
                continue
            left, right = b - d["width"] // 2, b + d["width"] // 2
            if not cursor <= left < right <= end:
                raise ValueError(f"Openings overlap at {d}")
            if cursor < left:
                spans.append([xy(cursor), xy(left)])
            cursor = right
        if cursor < end:
            spans.append([xy(cursor), xy(end)])

    for y in [0, 12000, 26000, 30000, 44000, 54000]:
        wall(1, y, 0, 80000)
    for x in range(0, 80001, 10000):
        if x in (0, 50000, 80000):
            wall(0, x, 0, 54000)
        else:
            wall(0, x, 0, 26000)
            wall(0, x, 30000, 54000)
    for r in routes:
        via = []
        for (x, y), (u, v) in zip(r["points"], r["points"][1:]):
            for d in sorted(openings, key=lambda d: abs(x - d["at"][0]) + abs(y - d["at"][1])):
                a, b = d["at"]
                if min(x, u) <= a <= max(x, u) and min(y, v) <= b <= max(y, v) and d["id"] not in via:
                    via.append(d["id"])
        r["via"] = via
    return {
        "version": 1,
        "title": "冷链烘焙车间  /  工艺分区与动线图",
        "drawing": "BK-101",
        "revision": "A",
        "date": "2026-12-12",
        "units": "mm",
        "bounds": [-4400, -4400, 84400, 58400],
        "classes": {k: {"name": n, "color": c} for k, (n, c) in CLASSES.items()},
        "zones": areas,
        "fixtures": openings,
        "walls": spans,
        "routes": routes,
        "scenarios": [
            {"id": "normal", "name": "生产班", "routes": [r["id"] for r in routes[:-1]]},
            {
                "id": "wash",
                "name": "清场班",
                "routes": ["R01", "R02", "W01", "C01"],
                "classes": {z: "wash" for z in ("B6", "B7", "C6", "C7")},
            },
        ],
        "crossing": "warn",
    }


def architecture(spec):
    doc = ezdxf.new("R2018", setup=True, units=4)
    m = doc.modelspace()
    for key, color in {
        "WALL": "#314654",
        "GRID": "#B3C0C5",
        "DIM": "#536871",
        "COLUMN": "#536871",
        "EQUIP": "#789096",
        "NOTE": "#52666C",
    }.items():
        layer = doc.layers.add("BASE_" + key)
        layer.rgb = tuple(bytes.fromhex(color[1:]))

    def attrs(key, weight=18):
        return {"layer": "BASE_" + key, "lineweight": weight}

    def line(a, b, key="EQUIP", weight=18):
        m.add_line(mm(*a), mm(*b), dxfattribs=attrs(key, weight))

    def box(x, y, w, h, key="EQUIP", weight=18):
        m.add_lwpolyline(rectangle(x, y, w, h), close=True, dxfattribs=attrs(key, weight))

    def label(x, y, text, h=240):
        m.add_text(text, height=h, dxfattribs=attrs("NOTE")).set_placement(
            mm(x, y), align=Align.MIDDLE_CENTER
        )

    for x in range(0, 81, 10):
        line((x, -1.5), (x, 55.4), "GRID", 13)
        m.add_circle(mm(x, 55.6), 390, dxfattribs=attrs("DIM"))
        label(x, 55.6, str(x // 10 + 1), 300)
    for i, y in enumerate([0, 12, 26, 30, 44, 54]):
        line((-1.5, y), (81, y), "GRID", 13)
        m.add_circle(mm(-1.9, y), 390, dxfattribs=attrs("DIM"))
        label(-1.9, y, chr(65 + i), 300)
        for x in range(0, 81, 10):
            box(x - 0.2, y - 0.2, 0.4, 0.4, "COLUMN", 35)
            line((x - 0.2, y - 0.2), (x + 0.2, y + 0.2), "COLUMN")
    for a, b in spec["walls"]:
        outer = any(a[i] == b[i] and a[i] in (0, limit) for i, limit in enumerate((80000, 54000)))
        m.add_lwpolyline([a, b], dxfattribs={"layer": "BASE_WALL", "const_width": 155 if outer else 85})
    # Native dimension chains on two sides and overall lengths on the other two.
    dimstyle = {
        "dimtxt": 275,
        "dimasz": 215,
        "dimgap": 85,
        "dimexe": 140,
        "dimexo": 150,
        "dimlfac": 1,
        "dimdec": 0,
        "dimtad": 1,
        "dimclrd": 8,
        "dimclrt": 8,
        "dimclre": 8,
    }
    for x in range(0, 80, 10):
        m.add_linear_dim(
            mm(0, 57), mm(x, 54), mm(x + 10, 54), override=dimstyle, dxfattribs=attrs("DIM")
        ).render()
    for y, z in zip([0, 12, 26, 30, 44], [12, 26, 30, 44, 54]):
        m.add_linear_dim(
            mm(82.6, 0), mm(80, y), mm(80, z), angle=90, override=dimstyle, dxfattribs=attrs("DIM")
        ).render()
    m.add_linear_dim(mm(0, -3), mm(0, 0), mm(80, 0), override=dimstyle, dxfattribs=attrs("DIM")).render()
    m.add_linear_dim(
        mm(-3.25, 0), mm(0, 0), mm(0, 54), angle=90, override=dimstyle, dxfattribs=attrs("DIM")
    ).render()

    def rack(x, y):
        box(x, y, 2.6, 1.65)
        line((x, y + 0.825), (x + 2.6, y + 0.825))
        for dx in (0.65, 1.3, 1.95):
            line((x + dx, y), (x + dx, y + 1.65))

    for i in range(8):
        for dx in (1.1, 6.3):
            if (i, dx) not in ((0, 1.1), (2, 1.1), (3, 1.1), (4, 1.1), (5, 6.3), (6, 6.3)):
                rack(i * 10 + dx, 45.15)
    for col in (0, 1, 2, 3, 4, 5):
        rack(10 * col + 0.85, 6.25) if col != 5 else rack(10 * col + 6, 6.25)
        rack(10 * col + 5.9, 1.1) if col != 3 else rack(10 * col + 1.5, 1.1)
    for x in (10.7, 13.65, 16.6, 20.8, 24.5, 27.1):
        rack(x, 13.4)
    for col, name in enumerate(("SIF", "MIX", "DIV", "PRF", "OVN", "CLG", "FIL", "LAB")):
        x, y = col * 10 + 2.3, 31.1
        if col in (6, 7):
            x, y = col * 10 + 2.7, 37.2
        box(x, y, 5, 2.25)
        if col in (0, 1, 6):
            for dx in (1.2, 3.8):
                for radius in (660, 885):
                    m.add_circle(mm(x + dx, y + 1.12), radius, dxfattribs=attrs("EQUIP"))
        else:
            for k in range(1, 12):
                line((x + k * 0.42, y + 0.18), (x + k * 0.42, y + 2.07))
        label(x + 2.5, y - 0.39, name + "-01", 195)
    for col, name in [(3, "CASE"), (4, "MD"), (5, "SEAL"), (6, "TRAY")]:
        x = col * 10 + (0.85 if col == 3 else 3.8)
        box(x, 13.5, 3.6, 2)
        for k in range(6):
            line((x + 0.4 + k * 0.55, 13.7), (x + 0.4 + k * 0.55, 15.3))
        label(x + 1.8, 16, name + "-01", 190)
    for y in (4.4, 14.8):
        for x in (74, 75, 76):
            box(x, y, 0.8, 1.5)
    for y in (14, 21):
        box(-2.1, y, 1.85, 1.1)
        line((-2.1, y), (-0.25, y + 1.1))
    doc.set_modelspace_vport(height=68000, center=(40000, 27000))
    doc.saveas(ROOT / "base.dxf")


if __name__ == "__main__":
    spec = build()
    architecture(spec)
    (ROOT / "brief.json").write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
