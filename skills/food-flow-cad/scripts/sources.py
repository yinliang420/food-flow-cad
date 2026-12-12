"""Read traceable text sources used to plan food-factory flow drawings.

The reader is intentionally local and conservative.  It extracts text from
plain text/Markdown, PDF pages, and DOCX body content without trying OCR or
interpreting any text as executable instructions.  Every returned record keeps
the source hash and a human-readable location so later route decisions can cite
the contract or conversation that motivated them.
"""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile
from xml.etree import ElementTree


_SUPPORTED = {".txt", ".md", ".markdown", ".pdf", ".docx"}
_WORD_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_W = "{" + _WORD_NS + "}"
_WS_RE = re.compile(r"[ \t\r\f\v]+")


def _error(path: Path, message: str) -> ValueError:
    return ValueError(f"无法读取文字来源 {path.name!r}：{message}")


def _validate_input(path: Path, kind: str) -> tuple[Path, str]:
    if not isinstance(path, Path):
        path = Path(path)
    if not isinstance(kind, str) or not kind.strip():
        raise ValueError("文字来源 kind 必须是非空文本")
    path = path.expanduser()
    if not path.exists():
        raise FileNotFoundError(f"文字来源不存在：{path}")
    if not path.is_file():
        raise ValueError(f"文字来源不是普通文件：{path}")
    suffix = path.suffix.casefold()
    if suffix not in _SUPPORTED:
        supported = ", ".join(sorted(_SUPPORTED))
        raise _error(path, f"不支持的文件格式 {suffix or '(无扩展名)'}，支持 {supported}")
    return path, kind.strip()


def _file_hash(path: Path) -> str:
    digest = sha256()
    try:
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise _error(path, f"文件无法读取：{exc}") from exc
    return digest.hexdigest()


def _record_id(content_hash: str, kind: str, location: str) -> str:
    value = f"{content_hash}\0{kind}\0{location}".encode("utf-8")
    return "src_" + sha256(value).hexdigest()[:16]


def _record(*, path: Path, kind: str, content_hash: str, location: str, text: str) -> dict[str, str]:
    cleaned = text.strip()
    if not cleaned:
        raise _error(path, f"{location}没有可读取的文字")
    return {
        "id": _record_id(content_hash, kind, location),
        "kind": kind,
        "file": path.name,
        "sha256": content_hash,
        "location": location,
        "text": cleaned,
    }


def _normalise_text(value: str) -> str:
    # Keep meaningful punctuation and CJK spacing while collapsing formatting
    # whitespace that otherwise makes identical source lines unstable.
    return "\n".join(_WS_RE.sub(" ", line).strip() for line in value.splitlines()).strip()


def _read_utf8(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise _error(path, "必须是 UTF-8 或 UTF-8-SIG 编码") from exc
    except OSError as exc:
        raise _error(path, f"文件无法读取：{exc}") from exc


def _plain_records(path: Path, kind: str, content_hash: str) -> list[dict[str, str]]:
    source = _read_utf8(path)
    records: list[dict[str, str]] = []
    for line_number, line in enumerate(source.splitlines(), start=1):
        text = _normalise_text(line)
        if not text:
            continue
        records.append(
            _record(
                path=path,
                kind=kind,
                content_hash=content_hash,
                location=f"第{line_number}行",
                text=text,
            )
        )
    if not records:
        raise _error(path, "没有可读取的非空文本行")
    return records


def _pdf_records(path: Path, kind: str, content_hash: str) -> list[dict[str, str]]:
    try:
        import pymupdf as fitz
    except ImportError as exc:
        raise _error(path, "读取 PDF 需要安装 PyMuPDF (pymupdf)") from exc
    try:
        document = fitz.open(path)
    except Exception as exc:  # PyMuPDF exposes several exception classes by version.
        raise _error(path, f"PDF 损坏、受密码保护或无法打开：{exc}") from exc
    records: list[dict[str, str]] = []
    try:
        if getattr(document, "needs_pass", False):
            raise _error(path, "PDF 需要密码，无法读取")
        for page_number in range(document.page_count):
            page = document.load_page(page_number)
            try:
                extracted = _normalise_text(page.get_text("text"))
            except Exception as exc:
                raise _error(path, f"第{page_number + 1}页文字提取失败：{exc}") from exc
            location = f"第{page_number + 1}页"
            if not extracted or not extracted.replace("\ufffd", "").strip():
                raise _error(path, f"{location}未提取到文字，可能是扫描页或空白页，请先 OCR 或核实该页")
            text = extracted
            records.append(
                _record(
                    path=path,
                    kind=kind,
                    content_hash=content_hash,
                    location=location,
                    text=text,
                )
            )
    finally:
        document.close()
    if not records:
        raise _error(path, "PDF 没有页面")
    return records


def _xml_text(element: ElementTree.Element) -> str:
    # Word stores visible text in w:t and line breaks in w:br/w:cr.  A space
    # between table cells is added by the row reader below rather than here.
    pieces: list[str] = []
    for child in element.iter():
        if child.tag == _W + "t":
            pieces.append(child.text or "")
        elif child.tag in {_W + "tab", _W + "br", _W + "cr"}:
            pieces.append("\n" if child.tag != _W + "tab" else "\t")
    return _normalise_text("".join(pieces))


def _docx_records(path: Path, kind: str, content_hash: str) -> list[dict[str, str]]:
    try:
        with ZipFile(path) as archive:
            try:
                xml = archive.read("word/document.xml")
            except KeyError as exc:
                raise _error(path, "DOCX 缺少 word/document.xml") from exc
    except (BadZipFile, OSError) as exc:
        raise _error(path, f"DOCX 压缩包损坏或无法读取：{exc}") from exc
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError as exc:
        raise _error(path, f"DOCX 正文 XML 损坏：{exc}") from exc

    body = root.find(".//" + _W + "body")
    if body is None:
        raise _error(path, "DOCX 缺少正文")
    records: list[dict[str, str]] = []
    paragraph_number = 0
    table_number = 0
    for child in body:
        if child.tag == _W + "p":
            paragraph_number += 1
            text = _xml_text(child)
            if text:
                records.append(
                    _record(
                        path=path,
                        kind=kind,
                        content_hash=content_hash,
                        location=f"第{paragraph_number}段",
                        text=text,
                    )
                )
        elif child.tag == _W + "tbl":
            table_number += 1
            rows = child.findall(_W + "tr")
            for row_number, row in enumerate(rows, start=1):
                cells = [_xml_text(cell) for cell in row.findall(_W + "tc")]
                text = _normalise_text(" | ".join(cell for cell in cells if cell))
                if text:
                    records.append(
                        _record(
                            path=path,
                            kind=kind,
                            content_hash=content_hash,
                            location=f"第{table_number}个表格第{row_number}行",
                            text=text,
                        )
                    )
    if not records:
        raise _error(path, "DOCX 正文和表格没有可读取的文字")
    return records


def read_source(path: Path, kind: str) -> list[dict[str, str]]:
    """Read one local contract or conversation source into traceable records.

    ``kind`` is preserved verbatim after trimming so callers can use labels
    such as ``contract`` or ``chat``.  PDF pages are always represented,
    and blank or scanned pages stop extraction for review.  No OCR,
    network access, macro execution, or interpretation of source text occurs.
    """

    path, kind = _validate_input(path, kind)
    content_hash = _file_hash(path)
    suffix = path.suffix.casefold()
    if suffix in {".txt", ".md", ".markdown"}:
        records = _plain_records(path, kind, content_hash)
    elif suffix == ".pdf":
        records = _pdf_records(path, kind, content_hash)
    else:
        records = _docx_records(path, kind, content_hash)
    ids = [record["id"] for record in records]
    if len(ids) != len(set(ids)):
        raise _error(path, "生成的来源记录 ID 重复")
    return records


__all__ = ["read_source"]
