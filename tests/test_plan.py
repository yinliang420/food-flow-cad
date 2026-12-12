"""End-to-end and failure checks for the no-coordinate planning workflow."""

from pathlib import Path
import json
import sys
import subprocess
from zipfile import ZipFile

import pytest
import pymupdf

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills/food-flow-cad/scripts"
sys.path.insert(0, str(SCRIPTS))
from cad import read_dwg, sha  # noqa: E402
from planning import compile_brief, audit_sheet  # noqa: E402
from requirements import interpret, parse_clause, clauses  # noqa: E402
from sources import read_source  # noqa: E402

DEMO = ROOT / "examples/from-text"
BASE = DEMO / "base.dwg"


def run(out, *args, expected=0):
    p = subprocess.run(
        [sys.executable, SCRIPTS / "flow.py", "plan", *args, "--out", out],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert p.returncode == expected, p.stdout + p.stderr
    return json.loads((out / "requirements.json").read_text(encoding="utf-8"))


def record(text, ref="new"):
    return {"text": text, "id": ref, "kind": "chat", "location": "第1行", "file": "chat.md"}


def test_change_in_plain_language_and_concurrent_instructions():
    first = record(
        "三文鱼由收货间经解冻间送到切片间。米饭路线：炊饭→冷却。包材从拆包间送至内包装间。熟虾路线：蒸煮→冷却。",
        "old",
    )
    previous = interpret([first])
    next_round = record(
        "三文鱼不在这里解冻了，改成供应商直接配送冷鲜鱼。原来的米饭生产线保留。取消熟虾路线，删除包材路线。"
    )
    revised = interpret([first, next_round], previous=previous)
    assert not revised["questions"]
    assert revised["changes"] == {
        "removed": ["包材", "熟虾"],
        "retained": ["米饭"],
        "added": [],
        "changed": ["三文鱼"],
    }
    assert revised["routes"][0]["steps"] == ["收货间", "切片间"]
    assert previous["routes"][0]["steps"] == ["收货间", "解冻间", "切片间"]


def test_unconfirmed_templates_are_not_orders():
    first = record(
        "主要原料是三文鱼、蔬菜、土豆和大米。三文鱼需要低温解冻，土豆需要蒸煮冷却，成品包装后冷藏发货。员工需要二次更衣，垃圾需要独立外运。",
        "old",
    )
    update = record(
        "三文鱼不在这里解冻了，改成供应商直接配送冷鲜鱼。增加一条熟虾生产线，原来的米饭生产线保留。"
    )
    result = interpret([first, update])
    suggestions = {r["key"]: r for r in result["suggestions"]}
    assert not result["routes"] and result["questions"]
    assert "sushi_shrimp" in suggestions and "sushi_rice" in suggestions
    assert all("解冻" not in step for step in suggestions["sushi_salmon"]["steps"])
    assert "waste_outbound" in suggestions and "clean_personnel_in" in suggestions


def test_unresolved_conflicts_do_not_publish_a_partial_sheet(tmp_path):
    chat = tmp_path / "客户.txt"
    chat.write_text("成品路线：外包装间→成品冷库。成品路线：成品冷库→外包装间。", encoding="utf-8")
    out = tmp_path / "review"
    result = run(out, "--base", BASE, "--chat", chat, "--draw", expected=2)
    assert not result["drawn"] and "冲突" in str(result["questions"])
    assert not (out / "brief.json").exists() and not list(out.rglob("*.dwg"))
    fixed = tmp_path / "more.txt"
    fixed.write_text("成品路线改为外包装间→成品冷库。", encoding="utf-8")
    corrected = run(
        tmp_path / "corrected", "--previous", out / "requirements.json", "--base", BASE, "--chat", fixed
    )
    assert not corrected["questions"]


def test_an_interpretation_needs_an_actual_clause_and_reason():
    records = [record("整箱送去成品库，走原有装车区。")]
    ref = next(clauses(records))["id"]
    action = {
        "action": "set",
        "name": "装箱",
        "kind": "product",
        "steps": ["外包装间", "成品冷库", "发货暂存"],
    }
    with pytest.raises(ValueError, match="编号"):
        interpret(records, {"absent": [action]})
    with pytest.raises(ValueError, match="reason"):
        interpret(records, {ref: [action]})
    action["reason"] = "图中现有装车区对应发货暂存"
    result = interpret(records, {ref: [action]})
    assert result["events"][0]["origin"] == "interpretation"
    assert result["routes"][0]["refs"] == [ref] and not result["questions"]


def test_floor_import_ignores_all_existing_route_coordinates():
    floor = json.loads((ROOT / "examples/bakery/brief.json").read_text(encoding="utf-8"))
    floor["routes"] = [{"id": "OLD", "points": [[-111, -222], [-333, -444]]}]
    floor["scenarios"] = [{"id": "old", "routes": ["OLD"]}]
    report = interpret([record("面粉从拆包筛粉送到称量和面。")])
    report["revision"] = 1
    spec = compile_brief(report, floor)
    assert len(spec["routes"]) == 1 and spec["routes"][0]["id"] != "OLD"
    assert spec["routes"][0]["via"] and spec["routes"][0]["points"] != floor["routes"][0]["points"]
    assert spec["scenarios"][0]["id"] == "normal"


def test_round_trip_from_contract_then_chat_without_path_data(tmp_path):
    original = sha(BASE)
    v1 = tmp_path / "r1"
    first = run(v1, "--contract", DEMO / "contract.txt", "--base", BASE)
    assert not first["questions"] and len(first["routes"]) == 6 and not first["drawn"]
    immutable = sha(v1 / "requirements.json")
    v2 = tmp_path / "r2"
    result = run(
        v2,
        "--previous",
        v1 / "requirements.json",
        "--chat",
        DEMO / "chat.txt",
        "--base",
        BASE,
        "--draw",
        "--host",
    )
    assert result["drawn"] and not result["questions"]
    assert result["changes"]["added"] == ["包材"]
    assert result["changes"]["changed"] == ["成品", "人员"]
    assert result["previous_sha256"] == immutable == sha(v1 / "requirements.json") and sha(BASE) == original
    assert len(result["sheets"]) == 2
    spec = json.loads((v2 / "brief.json").read_text(encoding="utf-8"))
    assert len(spec["zones"]) == 20 and len(spec["obstacles"]) == 5
    assert len(spec["scenarios"][1]["classes"]) == 3
    assert all(r["via"] for r in spec["routes"])
    assert {"contract", "chat"} == {r["kind"] for r in result["records"]}
    assert not any(e.dxf.layer.startswith("FF_") for e in read_dwg(BASE).modelspace())
    for sheet, count in zip(result["sheets"], (7, 3)):
        target = v2 / sheet["id"]
        assert len(sheet["verified_routes"]) == count
        assert all(sha(target / name) == digest for name, digest in sheet["sha256"].items())
        assert (target / "autocad/native_autocad.scr").exists()
        with pymupdf.open(target / "plan.pdf") as doc:
            assert len(doc) == 1 and not doc[0].get_images()
            assert len(doc[0].get_drawings()) >= 100
    spec["routes"][0]["steps"][0] = "不存在的房间"
    with pytest.raises(ValueError, match="工艺"):
        audit_sheet(v2 / "normal", spec, spec["scenarios"][0])


def test_named_rooms_in_real_docx_table_and_pdf(tmp_path):
    word = tmp_path / "工程合同.docx"
    with ZipFile(word, "w") as archive:
        archive.writestr(
            "word/document.xml",
            """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:tbl><w:tr>
        <w:tc><w:p><w:r><w:t>成品</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>外包装间</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>成品冷库</w:t></w:r></w:p></w:tc>
        </w:tr></w:tbl></w:body></w:document>""".encode(),
        )
    pdf = tmp_path / "技术附件.pdf"
    with pymupdf.open() as d:
        d.new_page().insert_text((32, 50), "蔬菜从原料接收间送至原料冷藏库。", fontname="china-s")
        d.save(pdf)
    report = run(tmp_path / "read", "--contract", word, "--contract", pdf, "--base", BASE)
    assert not report["questions"] and [r["name"] for r in report["routes"]] == ["成品", "蔬菜"]
    assert report["records"][0]["location"] == "第1个表格第1行"
    assert report["records"][1]["location"] == "第1页"


def test_missing_or_conflicting_rooms_need_review(tmp_path):
    chat = tmp_path / "需求.txt"
    chat.write_text("分区说明：内包装间属于一般作业区。成品从成品冷库送至发货暂存。", encoding="utf-8")
    report = run(tmp_path / "conflict", "--chat", chat, "--base", BASE, "--draw", expected=2)
    assert not report["sheets"] and "分区冲突" in str(report["questions"])
    chat.write_text("成品从不存在的库房送至成品冷库。", encoding="utf-8")
    report = run(tmp_path / "missing", "--chat", chat, "--base", BASE, "--draw", expected=2)
    assert "不存在的库房" in str(report["questions"])
    assert not list((tmp_path / "missing").rglob("*.pdf"))


def test_negations_and_explicitly_proposed_items_are_not_positive_orders():
    assert parse_clause("请取消熟虾生产线")["name"] == "熟虾"
    assert parse_clause("三文鱼不再需要解冻")["steps"] == ["解冻"]
    result = interpret(
        [record("图上请考虑把新增冷库和独立废弃物出口作为建议。成品从外包装间到成品冷库，不得经过生活区。")]
    )
    assert len(result["routes"]) == 1 and result["routes"][0]["forbidden"] == ["生活区"]
    assert "冷库" in result["suggestions"][0]["name"] and result["questions"]


def test_text_only_trace_and_room_name_ambiguity():
    source = read_source(DEMO / "contract.txt", "contract")
    report = interpret(source)
    assert len(report["routes"]) == 6 and not report["questions"]
    assert report["events"][1]["origin"] == "contract"
    assert report["routes"][0]["refs"][0] == list(clauses(source))[1]["id"]
    from planning import match_room

    with pytest.raises(ValueError, match="多个房间"):
        match_room({"zones": [{"id": "A", "name": "包装间"}, {"id": "B", "name": "包 装 间"}]}, "包装间")


def test_ambiguous_or_conditional_content_blocks_drawing():
    for sentence in (
        "成品路线：内包装间→外包装间或成品冷库。",
        "如果新增冷库，成品从外包装间到新库。",
        "先考虑增加熟虾线。",
    ):
        response = interpret([record(sentence)])
        assert response["questions"] and not response["routes"]
