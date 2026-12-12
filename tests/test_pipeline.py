"""Actual DWG round trips and checks on the installed skill's minimal project."""

from hashlib import sha256
import json
from pathlib import Path
import sys

import ezdxf
import pymupdf
import pytest
from ezdxf import reorder

SKILL = Path(__file__).resolve().parents[1] / "skills" / "food-flow-cad"
sys.path.insert(0, str(SKILL / "scripts"))
from cad import read_dwg, write_dwg  # noqa: E402
from flow import generate, inspect_drawing, prepare  # noqa: E402


@pytest.fixture
def project(tmp_path):
    sample = (SKILL / "references/spec.md").read_text(encoding="utf-8")
    data = json.loads(sample.split("```json")[1].split("```")[0])
    doc = ezdxf.new("R2018", units=4)
    model = doc.modelspace()
    outline = model.add_lwpolyline(data["zones"][0]["polygon"], close=True)
    for a, b in data["walls"]:
        model.add_line(a, b)
    model.set_redraw_order([(outline.dxf.handle, "0")])
    base = tmp_path / "厂房 底图.dwg"
    write_dwg(doc, base)
    report = inspect_drawing(base)
    assert report["entities"] == 3 and report["insunits"] == 4
    assert len(report["closed"]) == 1
    data["zones"][0].pop("polygon")
    data["zones"][0]["handle"] = report["closed"][0]["handle"]
    brief = tmp_path / "工艺.json"
    brief.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return base, brief


def test_true_dwg_pdf_and_scene_isolation(tmp_path, project):
    base, brief = project
    original = base.read_bytes()
    for scenario, expected in [("normal", 1), ("empty", 0)]:
        out = tmp_path / scenario
        report = generate(base, brief, out, scenario, host=(expected == 1))
        assert report["routes"] == expected
        assert report["audit"]["autocad_executed"] is False
        assert base.read_bytes() == original
        drawing = out / "plan.dwg"
        assert drawing.read_bytes().startswith(b"AC1032")
        d = read_dwg(drawing)
        model = d.modelspace()
        route = [e for e in model if e.dxf.layer == "FF_ROUTE_M1"]
        assert sum(e.dxftype() == "LWPOLYLINE" for e in route) == expected
        assert any(e.dxftype() == "SOLID" for e in route) == bool(expected)
        ordered = list(reorder.ascending(model, list(model.get_redraw_order())))
        assert [e.dxftype() for e in ordered[:2]] == ["HATCH", "HATCH"]
        hatch = next(e for e in model if e.dxf.layer == "FF_ZONE_A" and e.dxftype() == "HATCH")
        assert hatch.dxf.true_color == (0xFFF0CC if expected else 0xD9F2DE)
        assert len([e for e in model if e.dxf.layer == "0"]) == 3
        assert ("FF_ROUTE_M1" in d.layers) == bool(expected)
        with pymupdf.open(out / "plan.pdf") as pdf:
            assert len(pdf) == 1 and len(pdf[0].get_drawings()) >= 35
            assert not pdf[0].get_images()
            assert abs(pdf[0].rect.width * 25.4 / 72 - 841) < 0.5
            assert abs(pdf[0].rect.height * 25.4 / 72 - 594) < 0.5
        for name, digest in report["output_sha256"].items():
            assert sha256((out / name).read_bytes()).hexdigest() == digest
        if expected:
            assert (out / "autocad/base.dwg").read_bytes() == original
            overlay = read_dwg(out / "autocad/overlay.dwg")
            assert all(e.dxf.layer.startswith("FF_") for e in overlay.modelspace())
        with pytest.raises(FileExistsError):
            generate(base, brief, out)
        with pytest.raises(ValueError, match="FF_"):
            prepare(drawing, brief, None)


def test_reject_invalid_handle_and_duplicate_fields(tmp_path, project):
    base, brief = project
    data = json.loads(brief.read_text(encoding="utf-8"))
    data["zones"][0]["handle"] = "BADBAD"
    brief.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="BADBAD"):
        generate(base, brief, tmp_path / "bad")
    assert not (tmp_path / "bad").exists()
    brief.write_text('{"title":"a", "title":"b"}', encoding="utf-8")
    with pytest.raises(ValueError, match="重复"):
        prepare(base, brief, None)


@pytest.mark.parametrize("scenario,count", [("normal", 15), ("wash", 4)])
def test_packaged_bakery_sheets_match_the_brief(scenario, count):
    root = SKILL.parents[1] / "examples/bakery"
    base, brief = root / "base.dwg", root / "brief.json"
    original, spec, warnings = prepare(base, brief, scenario)
    assert not warnings and len(spec["routes"]) == count
    assert len(spec["zones"]) >= 20 and len(spec["walls"]) >= 100
    assert len({f["kind"] for f in spec["fixtures"]}) == 6
    out = root / scenario
    report = json.loads((out / "check.json").read_text(encoding="utf-8"))
    assert report["input_sha256"] == {
        "base": sha256(base.read_bytes()).hexdigest(),
        "spec": sha256(brief.read_bytes()).hexdigest(),
    }
    for filename, expected in report["output_sha256"].items():
        assert sha256((out / filename).read_bytes()).hexdigest() == expected
    model = read_dwg(out / "plan.dwg").modelspace()
    assert sum(not e.dxf.layer.startswith("FF_") for e in model) == len(original.modelspace())
    assert {e.dxf.layer for e in model if e.dxf.layer.startswith("FF_ROUTE_")} == {
        "FF_ROUTE_" + r["id"] for r in spec["routes"]
    }
    for dim in model.query("DIMENSION"):
        labels = [e.plain_text() for e in dim.virtual_entities() if e.dxftype() == "MTEXT"]
        assert labels == [str(round(dim.get_measurement()))]
