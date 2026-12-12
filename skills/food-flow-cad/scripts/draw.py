"""Draw a food-flow sheet directly in millimetre model space."""

import math
from collections import Counter
from itertools import pairwise

from ezdxf import reorder
from ezdxf.enums import TextEntityAlignment as Align
from ezdxf.fonts import fonts

INK = "#183447"
MUTED = "#445E70"
RULE = "#A8BBC2"
TEAL = "#006D6D"
FIXTURES = {
    "door": "单开门",
    "double": "双开门",
    "swing": "双向自由门",
    "pass": "传递窗",
    "shutter": "快速卷帘门",
    "panel": "可拆卸盲板",
}


def rgb(value):
    return int(value[1:], 16)


def area(zone):
    p = zone["polygon"]
    return abs(sum(a[0] * b[1] - a[1] * b[0] for a, b in pairwise(p + p[:1]))) / 2e6


def choose_font(text):
    required = {ord(c) for c in text if ord(c) >= 32}
    for name in (
        "msyh.ttc",
        "STHeiti Medium.ttc",
        "NotoSansCJK-Regular.ttc",
        "simhei.ttf",
        "Arial Unicode.ttf",
        "SourceHanSansSC-Regular.otf",
    ):
        if fonts.font_manager.has_font(name):
            cmap = fonts.font_manager.get_ttf_font(name).getBestCmap()
            if required.issubset(cmap):
                return name
    raise ValueError("未找到覆盖图纸文字的字体，请配置中文字体并重建 ezdxf 字体缓存。")


def frame(bounds):
    x0, y0, x1, y1 = bounds
    scale = max(1, math.ceil(max((x1 - x0) / 556, (y1 - y0) / 474)))
    left = (x0 + x1) / 2 - 298 * scale
    bottom = (y0 + y1) / 2 - 295 * scale
    return scale, (left, bottom, left + 841 * scale, bottom + 594 * scale)


def add_fixture_block(doc, kind):
    """The insertion point is the centre of the clear opening along local X."""
    name = "FF_OPEN_" + kind.upper()
    if name in doc.blocks:
        return name
    block = doc.blocks.new(name)
    attrs = {"color": 0, "lineweight": 30}

    def line(x, y, u, v):
        block.add_line((x, y), (u, v), dxfattribs=attrs)

    def arc(cx, r, a0, a1):
        block.add_arc((cx, 0), r, a0, a1, dxfattribs=attrs)

    for x in (-500, 500):
        line(x, -85, x, 85)
    if kind == "door":
        line(-500, 0, -500, 1000)
        arc(-500, 1000, 0, 90)
    elif kind in ("double", "swing"):
        sign = -1 if kind == "swing" else 1
        line(-500, 0, -500, 500)
        line(500, 0, 500, sign * 500)
        arc(-500, 500, 0, 90)
        arc(500, 500, *((180, 270) if sign < 0 else (90, 180)))
    elif kind == "pass":
        block.add_lwpolyline(
            [(-500, -230), (500, -230), (500, 230), (-500, 230)], close=True, dxfattribs=attrs
        )
        line(-500, -230, 500, 230)
        line(-500, 230, 500, -230)
    else:
        for y in (-70, 70):
            line(-500, y, 500, y)
        if kind == "shutter":
            for x in range(-400, 500, 100):
                line(x, -70, x, 70)
        else:
            line(-440, -70, -300, 70)
            line(300, -70, 440, 70)
    return name


class Sheet:
    def __init__(self, doc, spec):
        self.doc = doc
        self.model = doc.modelspace()
        self.spec = spec
        self.scale, self.window = frame(spec["bounds"])
        self.font = choose_font("食品工厂物料动线图分区图例门窗㎡²→" + str(spec))
        self.metrics = fonts.make_font(self.font, cap_height=1)
        doc.styles.add("FF_CJK", font=self.font)
        doc.linetypes.add("FF_DASH", pattern=[6 * self.scale, 4 * self.scale, -2 * self.scale])
        self.layer("FF_SHEET", INK)
        self.layer("FF_LABEL", INK)
        self.layer("FF_LEGEND", INK)
        self.layer("FF_OPEN", TEAL)
        self.fills = []

    def layer(self, name, color):
        obj = self.doc.layers.add(name)
        obj.rgb = tuple(bytes.fromhex(color[1:]))
        return name

    def pt(self, x, y):
        return (self.window[0] + self.scale * x, self.window[1] + self.scale * y)

    def text(self, value, p, height, color=INK, layer="FF_LABEL", align=Align.MIDDLE_CENTER, max_width=None):
        width = self.metrics.text_width(value) * height
        factor = min(1, max_width / width) if max_width and width else 1
        if factor < 0.52:
            raise ValueError(f"文字超出可排版宽度，请缩短或拆分：{value}")
        self.model.add_text(
            value,
            height=height,
            dxfattribs={"layer": layer, "true_color": rgb(color), "style": "FF_CJK", "width": factor},
        ).set_placement(p, align=align)

    def caption(self, msg, x, y, height, color=INK, width=None, right=False):
        self.text(
            msg,
            self.pt(x, y),
            height * self.scale,
            color,
            "FF_LEGEND",
            Align.MIDDLE_RIGHT if right else Align.MIDDLE_LEFT,
            None if width is None else width * self.scale,
        )

    def line(self, x, y, u, v, width=0.27, color=RULE):
        self.model.add_lwpolyline(
            [self.pt(x, y), self.pt(u, v)],
            dxfattribs={"layer": "FF_SHEET", "const_width": width * self.scale, "true_color": rgb(color)},
        )

    def fill(self, points, layer, color):
        h = self.model.add_hatch(dxfattribs={"layer": layer})
        h.set_solid_fill(rgb=tuple(bytes.fromhex(color[1:])))
        h.paths.add_polyline_path(points, is_closed=True)
        return h

    def zones(self):
        for z in self.spec["zones"]:
            color = self.spec["classes"][z["class"]]["color"]
            layer = self.layer("FF_ZONE_" + z["id"], color)
            self.fills.append(self.fill(z["polygon"], layer, color))
            self.model.add_lwpolyline(
                z["polygon"],
                close=True,
                dxfattribs={"layer": layer, "lineweight": 13, "true_color": rgb(RULE)},
            )
            if self.spec.get("existing_labels"):
                continue
            x, y = z["label"]
            h = 3 * self.scale
            xs = [p[0] for p in z["polygon"]]
            available = 1.88 * min(x - min(xs), max(xs) - x)
            self.text(z["name"], (x, y), h, max_width=available)
            detail = f"{area(z):.1f} m²"
            if z.get("note"):
                detail += "  /  " + z["note"]
            self.text(detail, (x, y - 1.58 * h), 0.685 * h, MUTED, max_width=available)
        # Keep opaque fills behind structural entities in model space.
        space = self.model.entity_space.entities
        ids = {id(e) for e in self.fills}
        space[:] = self.fills + [e for e in space if id(e) not in ids]

    def insert(self, kind, pt, width, angle, layer="FF_OPEN"):
        self.model.add_blockref(
            add_fixture_block(self.doc, kind),
            pt,
            dxfattribs={
                "layer": layer,
                "true_color": rgb(TEAL),
                "rotation": angle,
                "xscale": width / 1000,
                "yscale": width / 1000,
                "zscale": width / 1000,
            },
        )

    def route(self, route, points, layer, legend=False):
        attrs = {"layer": layer, "true_color": rgb(route["color"])}
        style = "FF_DASH" if route["style"] == "dashed" else "Continuous"
        pen = (
            {"const_width": 0.72 * self.scale}
            if style == "Continuous"
            else {"lineweight": 70, "ltscale": 1.0 / self.doc.header.get("$LTSCALE", 1)}
        )
        self.model.add_lwpolyline(points, dxfattribs={**attrs, **pen, "linetype": style, "flags": 128})
        for i, ((x, y), (u, v)) in enumerate(pairwise(points)):
            length = math.hypot(u - x, v - y)
            dx, dy = (u - x) / length, (v - y) / length
            final = i == len(points) - 2
            if not final and length < 14 * self.scale:
                continue
            size = min(3.8 * self.scale, length * 0.55)
            n = 1 if legend else max(1, math.ceil(length / (65 * self.scale)))
            for j in range(n):
                d = length * (j + 1) / n if final else length * (j + 0.64) / n
                a, b = x + dx * d, y + dy * d
                c, e = a - dx * size, b - dy * size
                w = 0.43 * size
                self.model.add_solid(
                    [(a, b), (c - dy * w, e + dx * w), (c + dy * w, e - dx * w)], dxfattribs=attrs
                )

    def border(self):
        s = self.spec
        for a, b, c, d in [
            (10, 11, 831, 11),
            (831, 11, 831, 583),
            (831, 583, 10, 583),
            (10, 583, 10, 11),
            (10, 545, 831, 545),
            (10, 44, 831, 44),
            (586, 44, 586, 545),
        ]:
            self.line(a, b, c, d, 0.46, INK)
        self.line(10, 583, 180, 583, 1.55, TEAL)
        self.caption(s["title"], 21, 564, 7.2, width=526)
        self.caption(s["scenario"]["name"], 600, 564, 5.2, TEAL, 106)
        self.caption(s["drawing"], 820, 564, 4.5, INK, 98, True)
        self.caption("工艺方案示意图  /  供审查", 21, 27, 3.4, TEAL, 127)
        self.caption("单位 mm   ·   面积按分区边界估算", 164, 27, 2.9, MUTED, 155)
        self.caption("A1   /   1:" + str(self.scale), 563, 27, 3.1, INK, 58, True)
        self.caption("版本  " + s["revision"], 600, 27, 3.3, width=92)
        self.caption(s["date"], 820, 27, 3.3, INK, 110, True)
        length = max(
            v * 10**k for k in range(-4, 6) for v in (1, 2, 5) if v * 10**k * 1000 / self.scale <= 105
        )
        dx = length * 1000 / self.scale / 4
        for i in range(4):
            self.line(360 + i * dx, 25, 360 + (i + 1) * dx, 25, 2.15, INK if i % 2 == 0 else RULE)
        self.caption("0", 359, 32, 2.4)
        self.caption(f"{length:g} m", 360 + dx * 4, 32, 2.4, right=True)

    def legend(self):
        def section(label, y):
            self.caption(label, 599, y, 4.2, TEAL)
            self.line(650, y, 819, y, 0.3)

        s = self.spec
        used = Counter(z["class"] for z in s["zones"])
        section("分区图例", 528)
        y = 511
        for key, cls in s["classes"].items():
            if not used[key]:
                continue
            self.fill(
                [self.pt(600, y - 3.7), self.pt(618, y - 3.7), self.pt(618, y + 3.7), self.pt(600, y + 3.7)],
                "FF_LEGEND",
                cls["color"],
            )
            self.caption(cls["name"], 624, y, 3.25, width=134)
            self.caption(str(used[key]) + " 区", 818, y, 2.85, MUTED, 46, True)
            y -= 12
        section("工艺动线", y - 7)
        y -= 24
        kinds = [
            k
            for k in FIXTURES
            if k in s.get("existing_fixtures", []) or any(f["kind"] == k for f in s["fixtures"])
        ]
        bottom = 73 + 16 * math.ceil(len(kinds) / 2)
        pitch = min(25, (y - bottom) / max(1, len(s["routes"])))
        if pitch < 13 or y < bottom:
            raise ValueError("图例排版空间不足，请按场景分图。")
        for r in s["routes"]:
            self.route(r, [self.pt(600, y), self.pt(622, y)], "FF_LEGEND", True)
            self.caption(r["id"], 628, y, 2.85, r["color"], 38)
            self.caption(r["name"], 670, y, 3.25, width=147)
            self.caption(" → ".join(r["steps"]), 600, y - 7.2, 2.55, MUTED, 217)
            y -= pitch
        if not s["routes"]:
            self.caption("本场景仅显示分区与设施", 600, y, 3, MUTED)
        if kinds:
            section("通行设施", bottom - 5)
        for i, kind in enumerate(kinds):
            x, y = 601 + (i % 2) * 112, bottom - 24 - (i // 2) * 16
            self.insert(kind, self.pt(x + 6, y - 2), 9 * self.scale, 0, "FF_LEGEND")
            self.caption(FIXTURES[kind], x + 19, y, 3, width=81)

    def draw(self):
        order = list(self.model.get_redraw_order())
        base = list(reorder.ascending(self.model, order)) if order else list(self.model)
        self.zones()
        for f in self.spec["fixtures"]:
            if not f.get("existing"):
                self.insert(f["kind"], f["at"], f["width"], f["angle"])
        for r in self.spec["routes"]:
            layer = self.layer("FF_ROUTE_" + r["id"], r["color"])
            for points in [r["points"], *r.get("branches", [])]:
                self.route(r, points, layer)
        self.border()
        self.legend()
        # Give opaque zone fills the lowest sort keys, including on DWGs which
        # already carry a SORTENTSTABLE overriding physical entity order.
        first = self.fills + base
        placed = {e.dxf.handle for e in first}
        ordered = first + [e for e in self.model if e.dxf.handle not in placed]
        handles = [e.dxf.handle for e in ordered]
        self.model.set_redraw_order(zip(handles, sorted(handles, key=lambda h: int(h, 16))))
        x0, y0, x1, y1 = self.window
        self.doc.set_modelspace_vport(height=(y1 - y0) * 1.05, center=((x0 + x1) / 2, (y0 + y1) / 2))
        return self.window
