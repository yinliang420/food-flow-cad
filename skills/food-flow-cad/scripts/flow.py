#!/usr/bin/env python3
"""Inspect DWGs or build a validated food-factory flow drawing."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

import ezdxf
from ezdxf import bbox
import pymupdf

from autocad import write_host
from cad import check_roundtrip, plot, read_dwg, sha, write_dwg
from draw import Sheet
from validate import validate


def encode(value):
    return json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError(f"重复 JSON 字段：{k}")
        result[k] = v
    return result


def inspect_drawing(base):
    doc = read_dwg(base)
    m = doc.modelspace()
    ext = bbox.extents(m, fast=True)

    def xy(v):
        return [round(v[0], 5), round(v[1], 5)]

    layers = {}
    closed, labels, fixtures, lines = [], [], [], []
    paths, hatches, arcs = [], [], []
    for e in m:
        layer = e.dxf.layer
        kind = e.dxftype()
        layers.setdefault(layer, Counter())[kind] += 1
        info = {"layer": layer, "handle": e.dxf.handle}
        if kind == "LWPOLYLINE" and e.closed and not e.has_arc:
            closed.append({**info, "polygon": [xy(v) for v in e.vertices_in_wcs()]})
        elif kind == "LWPOLYLINE" and not e.has_arc:
            paths.append(
                {
                    **info,
                    "points": [xy(v) for v in e.vertices_in_wcs()],
                    "linetype": e.dxf.linetype,
                    "rgb": e.rgb,
                }
            )
        elif kind == "HATCH" and e.dxf.extrusion.isclose((0, 0, 1)):
            rings = [
                [xy(v) for v in path.vertices]
                for path in e.paths
                if hasattr(path, "vertices") and not any(v[2] for v in path.vertices)
            ]
            hatches.append(
                {
                    **info,
                    "pattern": e.dxf.pattern_name,
                    "rgb": e.rgb,
                    "linear_rings": rings,
                    "boundary_count": len(e.paths),
                }
            )
        elif kind == "ARC":
            arcs.append(
                {
                    **info,
                    "center": xy(e.dxf.center),
                    "radius": e.dxf.radius,
                    "start": e.dxf.start_angle,
                    "end": e.dxf.end_angle,
                }
            )
        elif kind in ("TEXT", "MTEXT"):
            labels.append({**info, "text": e.plain_text(), "at": xy(e.dxf.insert)})
        elif kind == "INSERT":
            fixtures.append(
                {
                    **info,
                    "name": e.dxf.name,
                    "at": xy(e.dxf.insert),
                    "rotation": e.dxf.rotation,
                    "xscale": e.dxf.xscale,
                    "yscale": e.dxf.yscale,
                }
            )
        elif kind == "LINE":
            lines.append({**info, "points": [xy(e.dxf.start), xy(e.dxf.end)]})
    return {
        "sha256": sha(base),
        "format": doc.dxfversion,
        "insunits": doc.units,
        "bounds": [*xy(ext.extmin), *xy(ext.extmax)] if ext.has_data else None,
        "entities": len(m),
        "layers": layers,
        "closed": closed,
        "texts": labels,
        "inserts": fixtures,
        "lines": lines,
        "polylines": paths,
        "hatches": hatches,
        "arcs": arcs,
    }


def resolve(spec, doc):
    if not isinstance(spec.get("zones", []), list):
        raise ValueError("zones 必须为数组")
    for zone in spec.get("zones", []):
        if not isinstance(zone, dict) or "handle" not in zone:
            continue
        key = str(zone.pop("handle")).upper()
        e = doc.entitydb.get(key)
        if (
            "polygon" in zone
            or e is None
            or e.dxftype() != "LWPOLYLINE"
            or not e.closed
            or e.has_arc
            or e.dxf.owner != doc.modelspace().layout_key
        ):
            raise ValueError(f"分区 {zone.get('id')} 需要唯一的模型空间闭合直线多段线：{key}")
        zone["polygon"] = [[v.x, v.y] for v in e.vertices_in_wcs()]


def prepare(base, brief, scenario):
    spec = json.loads(brief.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    if not isinstance(spec, dict):
        raise ValueError("清单必须为 JSON 对象。")
    doc = read_dwg(base)
    if doc.units != 4:
        raise ValueError("底图 INSUNITS 必须是毫米 (4)，请核实单位。")
    if any(layer.dxf.name.upper().startswith("FF_") for layer in doc.layers):
        raise ValueError("底图含保留图层 FF_，请从未叠加的底图生成。")
    if any(b.block.is_xref for b in doc.blocks):
        raise ValueError("请先在副本中绑定外部参照，再生成独立 DWG。")
    resolve(spec, doc)
    selected, warnings = validate(spec, scenario)
    if not selected.get("walls"):
        warnings.append("未提供实墙线段，未进行穿墙检查。")
    if selected.get("existing_fixtures") or any(f.get("existing") for f in selected["fixtures"]):
        warnings.append("沿用底图门窗符号，已有设施的通行权限需人工核对。")
    if selected.get("existing_labels") and not any(
        e.dxftype() in ("TEXT", "MTEXT") for e in doc.modelspace()
    ):
        raise ValueError("要求沿用房名，但底图模型空间中没有文字。")
    envelope = bbox.extents(doc.modelspace(), fast=True)
    x0, y0, x1, y1 = selected["bounds"]
    if envelope.has_data and (
        envelope.extmin.x < x0 - 1
        or envelope.extmin.y < y0 - 1
        or envelope.extmax.x > x1 + 1
        or envelope.extmax.y > y1 + 1
    ):
        raise ValueError(f"bounds 未覆盖底图范围 {envelope}，请核对坐标或裁出对应厂房。")
    return doc, selected, list(dict.fromkeys(warnings))


def generate(base, brief, out, scenario=None, host=False):
    if out.exists():
        raise FileExistsError(f"输出目录已存在：{out}，请使用新目录。")
    inputs = {"base": sha(base), "spec": sha(brief)}
    doc, spec, warnings = prepare(base, brief, scenario)
    base_count = len(doc.modelspace())
    if doc.dxfversion != "AC1032":
        doc.dxfversion = "AC1032"
    drawing = Sheet(doc, spec)
    window = drawing.draw()
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        work = Path(tmp)
        dwg, pdf = work / "plan.dwg", work / "plan.pdf"
        write_dwg(doc, dwg)
        reopened = read_dwg(dwg)
        objects = check_roundtrip(doc, reopened)
        audit = reopened.audit()
        if audit.errors or audit.fixes:
            raise ValueError(f"回读审计异常：{(audit.errors or audit.fixes)[0].message}")
        plotted = plot(reopened, window, pdf)
        if host:
            folder = work / "autocad"
            folder.mkdir()
            shutil.copyfile(base, folder / "base.dwg")
            overlay = ezdxf.new("R2018", units=4)
            Sheet(overlay, spec).draw()
            write_dwg(overlay, folder / "overlay.dwg")
            check_roundtrip(overlay, read_dwg(folder / "overlay.dwg"))
            write_host(folder, window)
        if inputs != {"base": sha(base), "spec": sha(brief)}:
            raise RuntimeError("输入文件在运行期间已改变，已中止发布。")
        summary = {
            "status": "review" if warnings else "ok",
            "errors": [],
            "warnings": warnings,
            "version": spec["version"],
            "drawing": spec["drawing"],
            "scenario": spec["scenario"]["id"],
            "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "input_sha256": inputs,
            "output_sha256": {"plan.dwg": sha(dwg), "plan.pdf": sha(pdf)},
            "base_entities": base_count,
            "modelspace": objects,
            "scale": drawing.scale,
            "zones": len(spec["zones"]),
            "routes": len(spec["routes"]),
            "branches": sum(len(r.get("branches", [])) for r in spec["routes"]),
            "walls": len(spec["walls"]),
            "new_fixtures": sum(not f.get("existing") for f in spec["fixtures"]),
            "existing_fixtures": sum(bool(f.get("existing")) for f in spec["fixtures"]),
            "legend_entities": sum(e.dxf.layer == "FF_LEGEND" for e in reopened.modelspace()),
            "pdf": plotted,
            "engine": {
                "dwg": "ACadSharp 3.8.86 (697f6e6 + section and handle fixes)",
                "dxf": ezdxf.__version__,
                "pymupdf": pymupdf.__version__,
                "font": drawing.font,
            },
            "audit": {
                "model_readback": True,
                "ezdxf_errors": 0,
                "ezdxf_fixes": 0,
                "autocad_executed": False,
                "host_package": host,
            },
        }
        (work / "check.json").write_text(encode(summary), encoding="utf-8")
        if out.exists():
            raise FileExistsError(out)
        work.rename(out)
    return summary


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    subs = cli.add_subparsers(dest="command", required=True)
    inspect = subs.add_parser("inspect", help="读取模型空间几何和标注")
    inspect.add_argument("base", type=Path)
    inspect.add_argument("--out", type=Path)
    gen = subs.add_parser("generate", help="生成 DWG、A1 PDF 和审查记录")
    gen.add_argument("--base", type=Path, required=True)
    gen.add_argument("--spec", type=Path, required=True)
    gen.add_argument("--out", type=Path, required=True)
    gen.add_argument("--scenario")
    gen.add_argument("--host", action="store_true", help="附带 AutoCAD 原生执行文件")
    plan = subs.add_parser("plan", help="从合同与对话识别需求、规划路线，按需出图")
    plan.add_argument("--contract", type=Path, action="append", default=[], help="合同或技术附件，可重复")
    plan.add_argument("--chat", type=Path, action="append", default=[], help="按时间顺序追加的对话，可重复")
    plan.add_argument("--previous", type=Path, help="上一轮 requirements.json")
    plan.add_argument("--interpret", type=Path, help="按原文编号补充的语义解释")
    plan.add_argument("--base", type=Path, help="房间、墙与开口已标注的 DWG")
    plan.add_argument("--floor", type=Path, help="可选，经确认的几何清单；忽略其中全部旧路线")
    plan.add_argument("--out", type=Path, required=True)
    plan.add_argument("--draw", action="store_true", help="完成规划并通过检查后出 DWG 和 PDF")
    plan.add_argument("--host", action="store_true", help="附带 AutoCAD 执行包")
    args = cli.parse_args()
    if args.command == "plan":
        from planning import run_plan

        result = run_plan(args, inspect_drawing, generate, unique)
        print(encode(result), end="")
        if args.draw and not result["drawn"]:
            sys.exit(2)
        return
    if args.command == "inspect":
        report = encode(inspect_drawing(args.base))
        if args.out:
            with args.out.open("x", encoding="utf-8") as file:
                file.write(report)
        else:
            print(report, end="")
    else:
        print(encode(generate(args.base, args.spec, args.out, args.scenario, args.host)), end="")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, OSError, ezdxf.DXFError) as exc:
        print(encode({"status": "failed", "errors": [str(exc)]}), file=sys.stderr)
        sys.exit(1)
