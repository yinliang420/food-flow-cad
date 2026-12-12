"""DWG codec, readback checks and A1 plotting for the local CAD workflow."""

from collections import Counter
from pathlib import Path
import hashlib
import json
import os
import shutil
import subprocess
import tempfile

import ezdxf
import pymupdf
from ezdxf.addons.drawing import Frontend, RenderContext, layout
from ezdxf.addons.drawing import pymupdf as pdf_backend
from ezdxf.addons.drawing.config import BackgroundPolicy, Configuration
from ezdxf.fonts import fonts
from ezdxf.math import BoundingBox2d

from draw import choose_font
from codec import prepare_codec

PROJECT = Path(__file__).resolve().parent / "dwg"
DLL = PROJECT / "bin/Release/net10.0/Drawing.dll"


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def convert(src, dest):
    local = PROJECT.parents[1] / ".dotnet" / ("dotnet.exe" if os.name == "nt" else "dotnet")
    exe = str(local) if local.is_file() else shutil.which("dotnet")
    if not exe:
        raise RuntimeError("找不到 dotnet，请使用 .NET 10 SDK 或指定其 PATH。")
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1")

    def run(args):
        p = subprocess.run([exe, *args], text=True, capture_output=True, timeout=180, env=env)
        if p.returncode:
            raise RuntimeError("DWG 引擎失败：" + (p.stderr or p.stdout)[-1800:])
        return p.stdout

    if not DLL.exists() or any(
        f.stat().st_mtime > DLL.stat().st_mtime for f in (PROJECT / "Program.cs", PROJECT / "Drawing.csproj")
    ):
        prepare_codec()
        run(
            [
                "build",
                PROJECT,
                "-c",
                "Release",
                "-p:TargetFrameworks=net10.0",
                "-p:GeneratePackageOnBuild=false",
                "-p:SignAssembly=false",
            ]
        )
    return json.loads(run([DLL, src, dest]).strip().splitlines()[-1])


def read_dwg(path):
    with tempfile.TemporaryDirectory() as tmp:
        intermediate = Path(tmp) / "drawing.dxf"
        info = convert(path, intermediate)
        d = ezdxf.readfile(intermediate)
    # Explicit zero thickness in DXF breaks ezdxf's extrusion transform inside blocks.
    for block in d.blocks:
        for e in block:
            if e.dxf.hasattr("thickness") and e.dxf.thickness == 0:
                e.dxf.discard("thickness")
    if Counter(e.dxftype() for e in d.modelspace()) != info["counts"]:
        raise ValueError("DWG 与中间图的模型空间实体统计不一致。")
    return d


def write_dwg(d, path):
    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp) / "drawing.dxf"
        if d.header.get("$DIMSTYLE") not in d.dimstyles:
            d.header["$DIMSTYLE"] = "Standard"
        d.saveas(file)
        convert(file, path)
    if path.read_bytes()[:6] != b"AC1032":
        raise ValueError("DWG 版本校验失败，应为 AC1032。")


def model_counts(doc):
    return Counter((e.dxf.layer, e.dxftype()) for e in doc.modelspace())


def check_roundtrip(before, after):
    counts = model_counts(before)
    actual = model_counts(after)
    if counts != actual:
        raise ValueError(f"DWG 回读实体异常，缺少 {counts - actual}，多出 {actual - counts}")
    if after.units != 4:
        raise ValueError("DWG 回读单位不为 mm。")

    def geometry(doc):
        def pt(v):
            return tuple(round(float(n), 5) for n in tuple(v)[:2])

        for e in doc.modelspace():
            kind = e.dxftype()
            key = (e.dxf.layer, kind)
            if kind == "LINE":
                yield key + (pt(e.dxf.start), pt(e.dxf.end))
            elif kind == "LWPOLYLINE":
                yield key + (
                    e.closed,
                    tuple(pt(p) for p in e.get_points("xy")),
                    round(e.dxf.const_width, 4),
                    e.dxf.linetype.upper(),
                )
            elif kind in ("ARC", "CIRCLE"):
                yield key + (pt(e.dxf.center), round(e.dxf.radius, 4))
            elif kind == "INSERT":
                yield key + (
                    e.dxf.name,
                    pt(e.dxf.insert),
                    round(e.dxf.rotation % 360, 4),
                    round(e.dxf.xscale, 5),
                    round(e.dxf.yscale, 5),
                )
            elif kind == "TEXT":
                yield key + (e.dxf.text, pt(e.dxf.insert))
            elif kind == "MTEXT":
                yield key + (e.plain_text(), pt(e.dxf.insert))
            elif kind == "SOLID":
                yield key + tuple(pt(e.dxf.get(f"vtx{i}")) for i in range(3))
            elif kind == "HATCH" and e.dxf.layer.startswith("FF_"):
                yield key + (tuple(pt(p) for p in e.paths[0].vertices), e.dxf.true_color)
            if e.dxf.layer.startswith("FF_"):
                yield key + (e.dxf.get("true_color"),)

    expected = Counter(geometry(before))
    received = Counter(geometry(after))
    if expected != received:
        item = next(iter(expected - received or received - expected))
        raise ValueError(f"DWG 回读几何、文字或样式不一致：{str(item)[:180]}")
    return dict(Counter(e.dxftype() for e in after.modelspace()))


def plot(doc, window, path):
    ctx = RenderContext(doc)
    face = fonts.find_font_face(choose_font("食品工厂物料动线图分区图例门窗㎡²→"))
    # Plot with a local CJK face even if the source refers to an unavailable SHX.
    for key in ctx.fonts:
        ctx.fonts[key] = face
    backend = pdf_backend.PyMuPdfBackend()
    cfg = Configuration(background_policy=BackgroundPolicy.WHITE)
    Frontend(ctx, backend, config=cfg).draw_layout(doc.modelspace())
    page = layout.Page(841, 594, layout.Units.mm)
    pdf = backend.get_pdf_bytes(page, render_box=BoundingBox2d([window[:2], window[2:]]))
    path.write_bytes(pdf)
    with pymupdf.open(path) as result:
        box = result[0].rect
        if (
            len(result) != 1
            or abs(box.width * 25.4 / 72 - 841) > 0.5
            or abs(box.height * 25.4 / 72 - 594) > 0.5
        ):
            raise ValueError("PDF 幅面或页数异常。")
        n = len(result[0].get_drawings())
        if n < 20:
            raise ValueError("PDF 矢量路径过少。")
        return {"pages": 1, "paper": "A1", "paths": n, "source": "DWG readback"}
