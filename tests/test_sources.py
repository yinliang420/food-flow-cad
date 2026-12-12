from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest


SCRIPT_DIR = Path(__file__).parents[1] / "skills" / "food-flow-cad" / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

from sources import read_source  # noqa: E402


def test_utf8_text_and_markdown_are_line_traceable_and_stable():
    with TemporaryDirectory() as temp:
        path = Path(temp) / "meeting.md"
        path.write_text("# 生产需求\n\n三文鱼从冷藏库进入解冻间。\n人员需二次更衣。\n", encoding="utf-8")
        expected_hash = sha256(path.read_bytes()).hexdigest()
        first = read_source(path, "chat")
        second = read_source(path, "chat")
    assert [record["location"] for record in first] == ["第1行", "第3行", "第4行"]
    assert first == second
    assert first[1]["kind"] == "chat"
    assert first[1]["file"] == "meeting.md"
    assert first[1]["sha256"] == expected_hash
    assert "冷藏库" in first[1]["text"]


def test_utf8_sig_and_bad_encoding_are_explicit():
    with TemporaryDirectory() as temp:
        good = Path(temp) / "contract.txt"
        good.write_bytes("合同要求独立废弃物出口。".encode("utf-8-sig"))
        assert read_source(good, "contract")[0]["text"] == "合同要求独立废弃物出口。"
        bad = Path(temp) / "bad.txt"
        bad.write_bytes(b"\xff\xfe\x00")
        with pytest.raises(ValueError, match="UTF-8"):
            read_source(bad, "contract")


def test_docx_preserves_body_and_table_order_without_executing_content():
    document_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>
  <w:p><w:r><w:t>合同标题</w:t></w:r></w:p>
  <w:tbl>
    <w:tr><w:tc><w:p><w:r><w:t>来源</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>原料</w:t></w:r></w:p></w:tc></w:tr>
    <w:tr><w:tc><w:p><w:r><w:t>去向</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>冷藏库</w:t></w:r></w:p></w:tc></w:tr>
  </w:tbl>
  <w:p><w:r><w:t>人员需要换鞋。</w:t></w:r></w:p>
</w:body></w:document>"""
    with TemporaryDirectory() as temp:
        path = Path(temp) / "contract.docx"
        with ZipFile(path, "w") as archive:
            archive.writestr("word/document.xml", document_xml)
        records = read_source(path, "contract")
    assert [record["location"] for record in records] == [
        "第1段",
        "第1个表格第1行",
        "第1个表格第2行",
        "第2段",
    ]
    assert records[1]["text"] == "来源 | 原料"
    assert records[2]["text"] == "去向 | 冷藏库"


def test_partial_pdf_stops_at_unreadable_page():
    fitz = pytest.importorskip("fitz")
    with TemporaryDirectory() as temp:
        path = Path(temp) / "contract.pdf"
        document = fitz.open()
        page = document.new_page()
        page.insert_text((72, 72), "Cold-chain receiving is required.")
        document.new_page()  # Explicit blank page must not disappear.
        document.save(path)
        document.close()
        with pytest.raises(ValueError, match="第2页.*OCR"):
            read_source(path, "contract")


def test_pdf_with_no_extractable_page_fails_instead_of_fabricating_source_text():
    fitz = pytest.importorskip("fitz")
    with TemporaryDirectory() as temp:
        path = Path(temp) / "scan.pdf"
        document = fitz.open()
        document.new_page()
        document.new_page()
        document.save(path)
        document.close()
        with pytest.raises(ValueError, match="第1页.*OCR"):
            read_source(path, "contract")


@pytest.mark.parametrize("suffix", [".xls", ".doc", ".csv", ""])
def test_unknown_or_legacy_formats_fail_clearly(suffix):
    with TemporaryDirectory() as temp:
        path = Path(temp) / ("source" + suffix)
        path.write_bytes(b"data")
        with pytest.raises(ValueError, match="不支持的文件格式"):
            read_source(path, "contract")


def test_bad_docx_and_empty_text_fail_without_partial_records():
    with TemporaryDirectory() as temp:
        empty = Path(temp) / "empty.txt"
        empty.write_text("\n \n", encoding="utf-8")
        with pytest.raises(ValueError, match="非空文本行"):
            read_source(empty, "chat")
        broken = Path(temp) / "broken.docx"
        broken.write_bytes(b"not a zip")
        with pytest.raises(ValueError, match="DOCX"):
            read_source(broken, "contract")
