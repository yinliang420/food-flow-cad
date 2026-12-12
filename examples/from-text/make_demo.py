#!/usr/bin/env python3
"""Create an original, route-ready cooked-food plant base drawing.

The drawing intentionally contains room geometry, labels, openings, walls and
equipment only.  It contains no generated route polylines, arrows or route
colours.  A text-understanding and routing pass can therefore use the supplied
contract and conversation as its only process input.
"""

from __future__ import annotations

from tempfile import TemporaryDirectory
import sys
from pathlib import Path

import ezdxf
from ezdxf.enums import TextEntityAlignment as Align


ROOT = Path(__file__).resolve().parent
SKILL = ROOT.parents[1] / "skills" / "food-flow-cad"
sys.path.insert(0, str(SKILL / "scripts"))
from cad import write_dwg  # noqa: E402


WIDTH, HEIGHT = 72_000, 28_000
X_GRID = [0, 12_000, 24_000, 36_000, 48_000, 60_000, 72_000]
Y_GRID = [0, 6_000, 12_000, 18_000, 24_000, 28_000]

CLASSES = {
    "general": ("一般作业区", 2),
    "prep": ("准清洁作业区", 4),
    "clean": ("清洁作业区", 3),
    "cold": ("冷藏/冷冻区", 5),
    "support": ("辅助/仓储/走廊", 8),
    "waste": ("废弃物暂存区", 1),
}

# The room names below are the canonical names used in contract.txt and
# chat.txt.  They form a deliberately legible production sequence with a
# public corridor above the process rooms.
ROOMS = [
    ("R_RECEIVE", "原料接收间", "general", 0, 12_000, 12_000, 18_000),
    ("R_RAW_COLD", "原料冷藏库", "cold", 12_000, 12_000, 24_000, 18_000),
    ("R_WASH", "粗洗间", "prep", 24_000, 12_000, 36_000, 18_000),
    ("R_CUT", "切配间", "prep", 36_000, 12_000, 48_000, 18_000),
    ("R_CHANGE", "人员更衣入口", "support", 60_000, 12_000, 72_000, 18_000),
    ("R_TOOLS", "清洁器具间", "clean", 0, 6_000, 12_000, 12_000),
    ("R_WASH_TOOLS", "器具清洗间", "prep", 12_000, 6_000, 24_000, 12_000),
    ("R_COOK", "熟食加工间", "prep", 36_000, 6_000, 48_000, 12_000),
    ("R_COOL", "冷却间", "clean", 24_000, 6_000, 36_000, 12_000),
    ("R_BIN", "废弃物外运间", "waste", 60_000, 6_000, 72_000, 12_000),
    ("R_HALL", "收发缓冲区", "support", 0, 24_000, 72_000, 28_000),
    ("R_WASTE", "废弃物暂存间", "waste", 48_000, 6_000, 60_000, 12_000),
    ("R_PACK_MAT", "包材仓", "support", 0, 0, 12_000, 6_000),
    ("R_SANITIZE", "包材消毒间", "prep", 12_000, 0, 24_000, 6_000),
    ("R_INNER", "内包装间", "clean", 24_000, 0, 36_000, 6_000),
    ("R_OUTER", "外包装间", "general", 36_000, 0, 48_000, 6_000),
    ("R_FINISHED", "成品冷库", "cold", 48_000, 0, 60_000, 6_000),
    ("R_DISPATCH", "发货暂存", "support", 60_000, 0, 72_000, 6_000),
    ("R_CORRIDOR", "人员与物流走廊", "support", 0, 18_000, 72_000, 24_000),
    ("R_QA", "质量检验间", "support", 48_000, 12_000, 60_000, 18_000),
]


def add_layer(doc: ezdxf.document.Drawing, name: str, color: int, ltype: str = "CONTINUOUS"):
    if name not in doc.layers:
        doc.layers.add(name, color=color, linetype=ltype)


def rectangle(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def block(doc, name: str):
    if name in doc.blocks:
        return
    b = doc.blocks.new(name)
    attrs = {"layer": "OPEN", "color": 4, "lineweight": 25}
    if name == "PASS":
        b.add_lwpolyline([(-500, -220), (500, -220), (500, 220), (-500, 220)], close=True, dxfattribs=attrs)
        b.add_line((-500, -220), (500, 220), dxfattribs=attrs)
        b.add_line((-500, 220), (500, -220), dxfattribs=attrs)
        return
    if name == "PANEL":
        b.add_line((-500, -180), (500, 180), dxfattribs=attrs)
        b.add_line((-500, 180), (500, -180), dxfattribs=attrs)
        return
    if name == "SHUTTER":
        for y in (-150, 0, 150):
            b.add_line((-500, y), (500, y), dxfattribs=attrs)
        return
    if name == "DOUBLE":
        b.add_line((-500, 0), (-500, 500), dxfattribs=attrs)
        b.add_line((500, 0), (500, -500), dxfattribs=attrs)
        b.add_arc((-500, 0), 500, 0, 90, dxfattribs=attrs)
        b.add_arc((500, 0), 500, 90, 180, dxfattribs=attrs)
        return
    if name == "SWING":
        b.add_line((-500, 0), (-500, 500), dxfattribs=attrs)
        b.add_arc((-500, 0), 500, 0, 90, dxfattribs=attrs)
        return
    b.add_line((-500, 0), (-500, 500), dxfattribs=attrs)
    b.add_arc((-500, 0), 500, 0, 90, dxfattribs=attrs)


def add_opening(doc, kind, x, y, angle=0, width=1_200):
    block(doc, kind.upper())
    doc.modelspace().add_blockref(
        kind.upper(),
        (x, y),
        dxfattribs={
            "layer": "OPEN",
            "rotation": angle,
            "xscale": width / 1_000,
            "yscale": width / 1_000,
            "zscale": width / 1_000,
        },
    )


def segments_with_gaps(start, end, gaps):
    cursor = start
    for center, width in sorted(gaps):
        left, right = center - width / 2, center + width / 2
        if left > cursor:
            yield (cursor, left)
        cursor = max(cursor, right)
    if cursor < end:
        yield (cursor, end)


def build():
    doc = ezdxf.new("R2018", setup=True, units=4)
    doc.header["$INSUNITS"] = 4
    doc.header["$LTSCALE"] = 25
    doc.styles.add("TXT_CJK", font="STHeiti Medium.ttc")
    for key, color in (
        ("WALL", 7),
        ("ROOM_LABEL", 7),
        ("OPEN", 4),
        ("EQUIP", 8),
        ("GRID", 9),
        ("NOTE", 8),
    ):
        add_layer(doc, key, color)
    for key, (_, color) in CLASSES.items():
        add_layer(doc, f"ROOM_{key}", color)
    msp = doc.modelspace()

    # Architectural grid and room polygons.  The polygons remain semantic
    # room boundaries for the floor interpreter and are free of route objects.
    for rid, name, cls, x0, y0, x1, y1 in ROOMS:
        layer = f"ROOM_{cls}"
        msp.add_lwpolyline(
            rectangle(x0, y0, x1, y1), close=True, dxfattribs={"layer": layer, "lineweight": 18}
        )
        label = msp.add_text(name, height=460, dxfattribs={"layer": "ROOM_LABEL", "style": "TXT_CJK"})
        label_x = (x0 + x1) / 2 + (3000 if rid in ("R_INNER", "R_COOL") else 0)
        label.set_placement((label_x, y0 + (y1 - y0) * 0.76), align=Align.MIDDLE_CENTER)

    for x in X_GRID:
        msp.add_line((x, -1_500), (x, HEIGHT + 1_500), dxfattribs={"layer": "GRID", "linetype": "CENTER"})
    for y in Y_GRID:
        msp.add_line((-1_500, y), (WIDTH + 1_500, y), dxfattribs={"layer": "GRID", "linetype": "CENTER"})

    # Openings are deliberately recorded at true shared-room boundaries.  The
    # future router can use block name, insertion point, rotation and scale.
    horizontal = {
        6_000: [
            (6_000, "DOUBLE", 1_500),
            (18_000, "PASS", 1_200),
            (30_000, "PASS", 1_200),
            (42_000, "DOUBLE", 1_500),
        ],
        12_000: [(6_000, "DOUBLE", 1_500), (18_000, "PASS", 1_200), (45_000, "DOUBLE", 1_500)],
        18_000: [
            (6_000, "DOUBLE", 1_500),
            (18_000, "DOUBLE", 1_500),
            (30_000, "DOUBLE", 1_500),
            (45_000, "DOUBLE", 1_500),
            (54_000, "DOUBLE", 1_500),
            (69_000, "DOOR", 1_000),
        ],
        24_000: [
            (6_000, "DOOR", 1_000),
            (18_000, "DOOR", 1_000),
            (30_000, "DOOR", 1_000),
            (42_000, "DOOR", 1_000),
            (54_000, "DOOR", 1_000),
            (66_000, "DOOR", 1_000),
        ],
    }
    vertical = {
        12_000: [(3_000, "DOUBLE", 1_500), (9_000, "DOUBLE", 1_500), (15_000, "DOUBLE", 1_500)],
        24_000: [(3_000, "PASS", 1_200), (9_000, "DOUBLE", 1_500), (15_000, "DOUBLE", 1_500)],
        36_000: [(3_000, "DOUBLE", 1_500), (9_000, "DOUBLE", 1_500), (15_000, "DOUBLE", 1_500)],
        48_000: [(3_000, "DOUBLE", 1_500), (7_300, "PASS", 1_200), (15_000, "PASS", 1_200)],
        60_000: [(3_000, "DOUBLE", 1_500), (9_000, "DOUBLE", 1_500), (15_000, "DOUBLE", 1_500)],
    }
    for y, entries in horizontal.items():
        for x, kind, width in entries:
            add_opening(doc, kind, x, y, 0, width)
        for a, b in segments_with_gaps(0, WIDTH, [(x, width) for x, _, width in entries]):
            msp.add_line((a, y), (b, y), dxfattribs={"layer": "WALL", "lineweight": 35})
    for x, entries in vertical.items():
        for y, kind, width in entries:
            add_opening(doc, kind, x, y, 90, width)
        for a, b in segments_with_gaps(0, 18_000, [(y, width) for y, _, width in entries]):
            msp.add_line((x, a), (x, b), dxfattribs={"layer": "WALL", "lineweight": 35})
    # Outer wall and two dedicated exterior entrances.  These make the text
    # example useful for people entry and dispatch routes.  The corridor's
    # upper edge stays open to the apron so it is not cut into small pockets.
    msp.add_line((0, 0), (0, 28_000), dxfattribs={"layer": "WALL", "lineweight": 50})
    for a, b in segments_with_gaps(0, 28_000, [(3_000, 2_400), (9_000, 1_500)]):
        msp.add_line((72_000, a), (72_000, b), dxfattribs={"layer": "WALL", "lineweight": 50})
    for a, b in segments_with_gaps(0, 72_000, [(66_000, 1_000)]):
        msp.add_line((a, 28_000), (b, 28_000), dxfattribs={"layer": "WALL", "lineweight": 50})
    add_opening(doc, "DOOR", 66_000, 28_000, 0, 1_000)
    add_opening(doc, "SHUTTER", 72_000, 3_000, 90, 2_400)

    add_opening(doc, "DOUBLE", 72_000, 9_000, 90, 1_500)
    msp.add_line((0, 0), (72_000, 0), dxfattribs={"layer": "WALL", "lineweight": 50})
    # Equipment is sparse and deliberately offset from room labels and future
    # corridor centre lines, so it can serve as a real obstacle test.
    equipment = [
        ("E_COOK", 37_500, 6_800, 40_000, 8_200),
        ("E_WASH", 26_000, 13_500, 28_000, 15_600),
        ("E_PACK", 27_000, 1_000, 33_000, 2_800),
        ("E_COLD", 51_000, 1_000, 56_000, 2_800),
        ("E_SINK", 3_000, 7_000, 7_000, 8_500),
    ]
    for _, x0, y0, x1, y1 in equipment:
        msp.add_lwpolyline(
            rectangle(x0, y0, x1, y1), close=True, dxfattribs={"layer": "EQUIP", "lineweight": 18}
        )
    dim = {"dimlfac": 1, "dimtxt": 300, "dimasz": 200, "dimdec": 0, "dimgap": 100, "dimexe": 120}
    for x in X_GRID[:-1]:
        msp.add_linear_dim(
            (0, 30_000), (x, HEIGHT), (x + 12_000, HEIGHT), override=dim, dxfattribs={"layer": "NOTE"}
        ).render()
    for a, b in zip(Y_GRID, Y_GRID[1:]):
        msp.add_linear_dim(
            (-2_000, 0), (0, a), (0, b), angle=90, override=dim, dxfattribs={"layer": "NOTE"}
        ).render()
    msp.add_linear_dim((0, -2_000), (0, 0), (WIDTH, 0), override=dim, dxfattribs={"layer": "NOTE"}).render()
    doc.set_modelspace_vport(height=32_000, center=(36_000, 14_000))
    with TemporaryDirectory(dir=ROOT) as tmp:
        out = Path(tmp) / "base.dwg"
        write_dwg(doc, out)
        out.replace(ROOT / "base.dwg")


if __name__ == "__main__":
    build()
