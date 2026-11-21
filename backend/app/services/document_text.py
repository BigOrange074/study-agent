"""Local document-to-text conversion before the knowledge extraction chain runs."""

import csv
import io
import re
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from zipfile import ZipFile

MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_TEXT_CHARS = 100_000
SUPPORTED = {".txt", ".md", ".csv", ".html", ".htm", ".pdf", ".docx", ".pptx", ".xlsx"}


class DocumentError(ValueError):
    pass


def decode(raw):
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("gb18030")


class HTMLText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden += 1
        if tag in ("p", "div", "br", "tr", "li", "h1", "h2", "h3"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = max(0, self.hidden - 1)
        if tag in ("p", "div", "tr", "li"):
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def local_name(element):
    return element.tag.rsplit("}", 1)[-1]


def office_text(raw, suffix):
    with ZipFile(io.BytesIO(raw)) as archive:
        if sum(i.file_size for i in archive.infolist()) > 80 * 1024 * 1024:
            raise DocumentError("解压后的文件过大，请拆分后上传")
        names = archive.namelist()
        if suffix == ".docx":
            root = ET.fromstring(archive.read("word/document.xml"))
            return "\n".join(
                "".join(e.text or "" for e in p.iter() if local_name(e) == "t")
                for p in root.iter()
                if local_name(p) == "p"
            )
        if suffix == ".pptx":
            slides = sorted(
                (n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                key=lambda n: int(re.search(r"slide(\d+)", n).group(1)),
            )
            return "\n\n".join(
                f"[幻灯片 {i}]\n"
                + "\n".join(
                    "".join(e.text or "" for e in p.iter() if local_name(e) == "t")
                    for p in ET.fromstring(archive.read(name)).iter()
                    if local_name(p) == "p"
                )
                for i, name in enumerate(slides, 1)
            )
        shared = []
        if "xl/sharedStrings.xml" in names:
            shared = [
                "".join(e.text or "" for e in item.iter() if local_name(e) == "t")
                for item in ET.fromstring(archive.read("xl/sharedStrings.xml"))
            ]
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        relationships = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        targets = {e.attrib["Id"]: e.attrib["Target"] for e in relationships}
        output = []
        for sheet in workbook.iter():
            if local_name(sheet) != "sheet":
                continue
            rid = sheet.attrib[
                "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
            ]
            target = targets[rid]
            name = target.lstrip("/") if target.startswith("/") else "xl/" + target
            output.append("[工作表 " + sheet.attrib["name"] + "]")
            for row in ET.fromstring(archive.read(name)).iter():
                if local_name(row) != "row":
                    continue
                cells = []
                for cell in row:
                    value = next(
                        (e.text or "" for e in cell if local_name(e) == "v"), ""
                    )
                    if cell.attrib.get("t") == "s":
                        value = shared[int(value)]
                    elif cell.attrib.get("t") == "inlineStr":
                        value = "".join(
                            e.text or "" for e in cell.iter() if local_name(e) == "t"
                        )
                    formula = next((e.text for e in cell if local_name(e) == "f"), None)
                    cells.append(
                        cell.attrib.get("r", "")
                        + ": "
                        + (value or ("=" + formula if formula else ""))
                    )
                output.append(" | ".join(cells))
        return "\n".join(output)


def extract_text(filename, raw):
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED:
        raise DocumentError(
            "支持 PDF、DOCX、PPTX、XLSX、CSV、HTML、TXT、Markdown；旧版 DOC/PPT/XLS 请先另存为新版格式"
        )
    if len(raw) > MAX_FILE_BYTES:
        raise DocumentError("文件不能超过 20 MB")
    try:
        if suffix == ".pdf":
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(raw))
            if reader.is_encrypted:
                raise DocumentError("请先解除 PDF 密码保护后上传")
            pages = [
                (i, (page.extract_text() or "").strip())
                for i, page in enumerate(reader.pages, 1)
            ]
            if not any(text for _, text in pages):
                raise DocumentError("PDF 中没有可提取文字，扫描件暂不支持 OCR")
            text = "\n\n".join(f"[第 {i} 页]\n{body}" for i, body in pages if body)
        elif suffix in (".docx", ".pptx", ".xlsx"):
            text = office_text(raw, suffix)
        elif suffix in (".html", ".htm"):
            parser = HTMLText()
            parser.feed(decode(raw))
            text = "".join(parser.parts)
        elif suffix == ".csv":
            text = "\n".join(
                " | ".join(row) for row in csv.reader(io.StringIO(decode(raw)))
            )
        else:
            text = decode(raw)
    except DocumentError:
        raise
    except Exception as exc:
        raise DocumentError(
            "无法解析文件，请确认文件未损坏、未加密且格式与扩展名一致"
        ) from exc
    text = text.strip()
    if not text or not any(ch.isalnum() for ch in text):
        raise DocumentError("文件中没有可提取正文；图片和扫描件暂不支持 OCR")
    if len(text) > MAX_TEXT_CHARS:
        raise DocumentError("提取正文超过 100000 字符，请拆分材料后上传")
    return text
