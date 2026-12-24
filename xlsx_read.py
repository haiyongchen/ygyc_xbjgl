"""Minimal xlsx reader using only the Python standard library."""

from __future__ import annotations

import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from xml.etree import ElementTree as ET

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"


def _col_index(cell_ref: str) -> int:
    letters = "".join(ch for ch in cell_ref if ch.isalpha())
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch.upper()) - 64)
    return n - 1


def _excel_datetime(value: float) -> datetime:
    base = datetime(1899, 12, 30)
    whole = int(value)
    frac = value - whole
    seconds = round(frac * 86400)
    return base + timedelta(days=whole, seconds=seconds)


def _shared_strings(zf: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in zf.namelist():
        return []
    root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
    out = []
    for si in root.findall("m:si", NS):
        texts = [t.text or "" for t in si.findall(".//m:t", NS)]
        out.append("".join(texts))
    return out


def _sheet_targets(zf: zipfile.ZipFile) -> list[tuple[str, str]]:
    wb = ET.fromstring(zf.read("xl/workbook.xml"))
    rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
    rid_to_target = {}
    for rel in rels:
        rid_to_target[rel.attrib.get("Id")] = rel.attrib.get("Target")
    sheets = []
    for sh in wb.findall("m:sheets/m:sheet", NS):
        name = sh.attrib.get("name") or ""
        rid = sh.attrib.get(REL + "id")
        target = rid_to_target.get(rid, "")
        if target.startswith("/"):
            path = target.lstrip("/")
        else:
            path = "xl/" + target.lstrip("/")
        sheets.append((name, path))
    return sheets


def _cell_value(cell, strings: list[str], date_styles: set[int]):
    kind = cell.attrib.get("t")
    if kind == "inlineStr":
        texts = [t.text or "" for t in cell.findall(".//m:t", NS)]
        return "".join(texts)
    node = cell.find("m:v", NS)
    if node is None or node.text is None:
        return ""
    raw = node.text
    if kind == "s":
        try:
            return strings[int(raw)]
        except (ValueError, IndexError):
            return raw
    if kind == "b":
        return "是" if raw == "1" else "否"
    if kind in ("str", "e"):
        return raw
    try:
        num = float(raw)
    except ValueError:
        return raw
    # Date cells are usually styled; callers also parse datetime objects and strings.
    style = cell.attrib.get("s")
    if style is not None:
        try:
            if int(style) in date_styles:
                return _excel_datetime(num)
        except ValueError:
            pass
    if num.is_integer():
        return str(int(num))
    return str(num)


_DATE_STYLE_CACHE: dict[int, set[int]] = {}


def _looks_like_date_style(cell, style: str) -> bool:
    # Filled later per workbook; default False unless marked.
    marked = getattr(cell, "_date_styles", None)
    if marked is None:
        return False
    try:
        return int(style) in marked
    except ValueError:
        return False


def _date_style_indexes(zf: zipfile.ZipFile) -> set[int]:
    if "xl/styles.xml" not in zf.namelist():
        return set()
    root = ET.fromstring(zf.read("xl/styles.xml"))
    date_fmt_ids = {14, 15, 16, 17, 18, 19, 20, 21, 22, 45, 46, 47}
    for fmt in root.findall("m:numFmts/m:numFmt", NS):
        code = (fmt.attrib.get("formatCode") or "").lower()
        if any(token in code for token in ("yy", "mm", "dd", "h", "ss")):
            try:
                date_fmt_ids.add(int(fmt.attrib.get("numFmtId", "0")))
            except ValueError:
                pass
    indexes = set()
    xfs = root.find("m:cellXfs", NS)
    if xfs is None:
        return indexes
    for i, xf in enumerate(list(xfs)):
        try:
            fmt_id = int(xf.attrib.get("numFmtId", "0"))
        except ValueError:
            continue
        if fmt_id in date_fmt_ids:
            indexes.add(i)
    return indexes


def read_xlsx(path: str | Path) -> dict[str, list[list]]:
    path = Path(path)
    with zipfile.ZipFile(path) as zf:
        strings = _shared_strings(zf)
        date_styles = _date_style_indexes(zf)
        result = {}
        for name, sheet_path in _sheet_targets(zf):
            root = ET.fromstring(zf.read(sheet_path))
            rows = []
            for row in root.findall("m:sheetData/m:row", NS):
                values: dict[int, object] = {}
                max_idx = -1
                for cell in row.findall("m:c", NS):
                    ref = cell.attrib.get("r") or ""
                    idx = _col_index(ref) if ref else max_idx + 1
                    values[idx] = _cell_value(cell, strings, date_styles)
                    max_idx = max(max_idx, idx)
                line = [values.get(i, "") for i in range(max_idx + 1)]
                rows.append(line)
            result[name] = rows
        return result
