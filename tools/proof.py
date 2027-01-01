# @internal
"""Local, read-only OOXML comparison and evidence for a single delivery."""
import hashlib
import re
import subprocess
from dataclasses import dataclass
from itertools import zip_longest
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from .content import fingerprint


def _xml(node):
    return ET.canonicalize(ET.tostring(node, encoding="unicode"))


def _text(node):
    return "".join(t.text or "" for t in node.findall(".//{*}t"))


def _word(root, part, fields):
    for i, paragraph in enumerate(root.iterfind(".//{*}p"), 1):
        key = f"{part}/p{i}"
        fields[key] = _text(paragraph)
        for j, run in enumerate(paragraph.findall(".//{*}t"), 1):
            fields[f"{key}/t{j}"] = run.text or ""
            run.text = None
            run.attrib.pop("{http://www.w3.org/XML/1998/namespace}space", None)
        # Keep run formatting and table/section properties in the structure.
        fields[f"{key}/格式"] = _xml(paragraph)
        paragraph.clear()


def _sheet(root, part, fields, strings, issues):
    for cell in root.findall(".//{*}sheetData/{*}row/{*}c"):
        key = f"{part}/{cell.attrib['r']}"
        if key in fields:
            raise ValueError("重复单元格")
        value = cell.findtext("{*}v")
        formula = cell.find("{*}f")
        kind = cell.get("t", "n")
        if formula is not None:
            fields[key + "/公式"] = _xml(formula)
            if not value:
                issues.append(key + " 缺少重算结果")
            cell.remove(formula)
        if kind == "e":
            issues.append(key + " 单元格错误")
        if kind == "s":
            index = int(value)
            if not 0 <= index < len(strings):
                raise ValueError("共享字符串索引异常")
            value, rich = strings[index]
        elif kind == "inlineStr":
            inline = cell.find("{*}is")
            value, rich = _string(inline) if inline is not None else ("", ())
        else:
            rich = ()
        if rich:
            fields[key + "/富文本"] = rich
        fields[key] = value or ""
        fields[key + "/类型"] = "text" if kind in ("s", "inlineStr") else kind
        for tag in ("v", "is"):
            element = cell.find("{*}" + tag)
            if element is not None:
                cell.remove(element)
        cell.attrib.pop("t", None)
        fields[key + "/格式"] = _xml(cell)
        cell.clear()


def _string(node):
    return _text(node), tuple((_text(r), _xml(r.find("{*}rPr")) if r.find("{*}rPr") is not None else "")
                              for r in node.findall("{*}r"))


def _layout(root, part, fields):
    # Keep the whole XML comparison too, including properties outside this list.
    groups = {
        "合并区域": ("mergeCells",),
        "列宽": ("cols",),
        "打印设置": ("pageSetup", "pageMargins", "printOptions", "headerFooter",
                     "rowBreaks", "colBreaks", "sheetPr"),
        "默认行列尺寸": ("sheetFormatPr",),
        "窗格": ("sheetViews",),
    }
    for label, tags in groups.items():
        values = tuple(_xml(node) for tag in tags for node in root.findall("{*}" + tag))
        if values:
            fields[f"{part}/{label}"] = values
    for index, row in enumerate(root.findall("{*}sheetData/{*}row"), 1):
        dims = tuple(row.get(k) for k in ("ht", "customHeight", "hidden"))
        if any(v is not None for v in dims):
            fields[f"{part}/行尺寸/{row.get('r', index)}"] = dims


def baseline(path):
    """Return local values and structural properties. Never log their contents."""
    path = Path(path)
    suffix = path.suffix.lower()
    main = {".docx": "word/document.xml", ".xlsx": "xl/workbook.xml"}[suffix]
    fields, issues = {}, []
    with ZipFile(path) as archive:
        names = archive.namelist()
        if main not in names or len(names) != len(set(names)):
            raise ValueError("文件结构异常")
        strings = []
        if "xl/sharedStrings.xml" in names:
            strings = [_string(s) for s in ET.fromstring(archive.read("xl/sharedStrings.xml"))]
        for name in names:
            if name == "xl/sharedStrings.xml" or not name.startswith(("word/", "xl/")):
                continue
            raw = archive.read(name)
            if not name.endswith((".xml", ".rels")):
                fields[name] = hashlib.sha256(raw).hexdigest()
                continue
            root = ET.fromstring(raw)
            if name.startswith("word/"):
                _word(root, name, fields)
            elif name.startswith("xl/worksheets/"):
                _layout(root, name, fields)
                _sheet(root, name, fields, strings, issues)
            elif name == "xl/workbook.xml":
                for item in root.findall("{*}definedNames/{*}definedName"):
                    if item.get("name") in ("_xlnm.Print_Area", "_xlnm.Print_Titles"):
                        key = f"{name}/打印范围与标题/{item.get('localSheetId', '*')}/{item.get('name')}"
                        fields[key] = _xml(item)
            fields[name] = _xml(root)
    if suffix == ".xlsx" and not any(n.startswith("xl/worksheets/") for n in names):
        raise ValueError("缺少工作表")
    return fields, tuple(issues)


@dataclass(frozen=True)
class Comparison:
    master: str
    final: str
    changes: tuple
    issues: tuple
    excel: bool


def compare(master, final, *, expected=None):
    """Expected maps editable paragraph/cell keys to exact, required stored values."""
    master, final = Path(master), Path(final)
    if master.samefile(final) or master.suffix.lower() != final.suffix.lower():
        raise ValueError("请核对同格式的独立副本")
    hashes = fingerprint(master), fingerprint(final)
    before, _ = baseline(master)
    after, errors = baseline(final)
    issues = list(errors)
    changes = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
    for key, value in (expected or {}).items():
        if not re.fullmatch(r"(?:word/.+\.xml/p[1-9]\d*|xl/worksheets/[^/]+\.xml/[A-Z]+[1-9]\d*)", key):
            raise ValueError("只允许填写段落或单元格")
        if key not in before or not str(value).strip() or value is None or after.get(key) != str(value):
            issues.append(key + " 必填内容不符")
        else:
            changes.discard(key)
            if key.startswith("word/"):
                changes -= {k for k in changes if re.fullmatch(re.escape(key) + r"/t\d+", k)}
    for key, text in after.items():
        if re.search(r"/(?:p\d+|[A-Z]+\d+)$", key) and re.search(r"待填写|待补全|\{\{[^{}]+\}\}|\$\{[^{}]+\}", text):
            issues.append(key + " 占位符未清理")
    if hashes != (fingerprint(master), fingerprint(final)):
        raise ValueError("核对期间文件发生变化")
    return Comparison(*hashes, tuple(sorted(changes)), tuple(issues), final.suffix.lower() == ".xlsx")


@dataclass(frozen=True)
class Preview:
    source: str
    pdf: str
    pages: tuple


def render(source, pdf, folder, *, exported_from):
    """Render one fresh Office PDF into a new private scratch directory."""
    pdf, folder = Path(pdf).resolve(), Path(folder)
    if pdf != Path(source).resolve().with_suffix(".pdf") or pdf.stat().st_mtime_ns < Path(source).stat().st_mtime_ns:
        raise ValueError("请使用该副本本次导出的同名 PDF")
    if fingerprint(Path(source)) != exported_from:
        raise ValueError("导出后文件已变更")
    digest = fingerprint(pdf)
    info = subprocess.run(["pdfinfo", str(pdf)], check=True, capture_output=True, timeout=30)
    count = re.search(rb"^Pages:\s+(\d+)", info.stdout, re.M)
    if not count or not int(count[1]):
        raise ValueError("无法核对 PDF 页数")
    folder.mkdir(mode=0o700)
    subprocess.run(["pdftoppm", "-png", "-r", "110", str(pdf), str(folder / "page")],
                   check=True, timeout=180, stderr=subprocess.PIPE)
    pages = sorted(folder.glob("page-*.png"), key=lambda p: int(p.stem.split("-")[-1]))
    if len(pages) != int(count[1]) or digest != fingerprint(pdf) or fingerprint(Path(source)) != exported_from:
        raise ValueError("预览缺失或文件已变更")
    return Preview(exported_from, digest, tuple(fingerprint(p) for p in pages))


def changed_pages(base, final):
    """Page numbers to inspect first, including inserted and removed pages."""
    pairs = zip_longest(base.pages, final.pages)
    return tuple(i for i, (left, right) in enumerate(pairs, 1) if left != right)


def verdict(check, master, final, *, previews=(), reviewed=(), accepted=(), manual=None):
    """Only reviewed evidence for the exact file pair can pass. Never authorizes sending."""
    if (fingerprint(Path(master)), fingerprint(Path(final))) != (check.master, check.final):
        return "待复核"
    manual = manual or {}
    required = {"选版", "内容", "样式", "结构", "版式", "分页", "打印"}
    if check.excel:
        required.add("重算")
    if check.issues or any(manual.get(k) is False for k in required):
        return "失败"
    if set(check.changes) != set(accepted):
        return "失败"
    if any(manual.get(k) is not True for k in required):
        return "漏检"
    if len(previews) != 2 or tuple(p.source for p in previews) != (check.master, check.final):
        return "漏检"
    if any(not p.pages for p in previews) or tuple(reviewed) != tuple(p.pages for p in previews):
        return "漏检"
    return "通过"
