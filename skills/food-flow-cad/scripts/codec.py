"""Prepare the locked .NET 10 writer sources outside the bridge compile glob."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent / ".codec"
SOURCES = {
    "ACadSharp": (
        "697f6e680abcf80c9457a486b71e74e3f7652f84",
        "0bd7522c31f5dfe13b1f2919082c7ecac37b46dfbf50b794ae765232ea01d752",
    ),
    "CSUtilities": (
        "319efd226e116da5e15b4a74e9a7f8469248a535",
        "74fae4fc250fae005b2e044a4c467f9cebc7d1c017dfe1cff2822b4e8717018a",
    ),
}


def unpack(name, dest):
    rev, checksum = SOURCES[name]
    with urlopen(f"https://codeload.github.com/DomCR/{name}/zip/{rev}", timeout=120) as response:
        data = response.read()
    if sha256(data).hexdigest() != checksum:
        raise ValueError(f"{name} 源码校验失败。")
    with ZipFile(BytesIO(data)) as archive:
        for item in archive.infolist():
            rel = item.filename.removeprefix(f"{name}-{rev}/")
            if item.is_dir() or not rel.startswith(("LICENSE", "src/ACadSharp/", "CSMath/", "CSUtilities/")):
                continue
            target = dest / rel
            if not target.resolve().is_relative_to(dest.resolve()):
                raise ValueError("源码压缩包路径异常。")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(item))


def substitute(file, old, new):
    data = file.read_text(encoding="utf-8")
    if data.count(old) != 1:
        raise ValueError(f"DWG 写入器版本不匹配：{file.name}")
    file.write_text(data.replace(old, new), encoding="utf-8")


def prepare_codec():
    if ROOT.is_dir():
        return
    with TemporaryDirectory(dir=ROOT.parent) as tmp:
        build = Path(tmp) / "source"
        unpack("ACadSharp", build)
        unpack("CSUtilities", build / "src/CSUtilities")
        path = build / "src/ACadSharp/IO/DWG/DwgStreamWriters"
        # The section map itself occupies a page counted by DWG readers.
        substitute(
            path / "DwgFileHeaderWriterAC18.cs",
            "SectionAmount = (uint)(this._localSectionsMaps.Count - 1);",
            "SectionAmount = (uint)this._localSectionsMaps.Count;",
        )
        # Some default plot-style placeholders have no object in the DWG map.
        substitute(
            path / "DwgObjectWriter.Objects.cs",
            "this._writer.HandleReference(DwgReferenceType.HardPointer, dictionary.DefaultEntry);",
            """CadObject entry = null;
        if (dictionary.DefaultEntry != null)
            this._document.TryGetCadObject(dictionary.DefaultEntry.Handle, out entry);
        this._writer.HandleReference(DwgReferenceType.HardPointer, entry);""",
        )
        if not ROOT.exists():
            build.rename(ROOT)


if __name__ == "__main__":
    prepare_codec()
