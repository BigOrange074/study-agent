import io
import unittest
from zipfile import ZipFile

from app.services.document_text import MAX_FILE_BYTES, DocumentError, extract_text
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject


def zipped(files):
    data = io.BytesIO()
    with ZipFile(data, "w") as archive:
        for name, body in files.items():
            archive.writestr(name, body)
    return data.getvalue()


class DocumentTests(unittest.TestCase):
    def test_text_encodings_csv_and_html(self):
        self.assertEqual(
            extract_text("笔记.TXT", "中文笔记".encode("gb18030")), "中文笔记"
        )
        self.assertEqual(
            extract_text("笔记.txt", "中文笔记".encode("utf-16")), "中文笔记"
        )
        self.assertEqual(
            extract_text("a.csv", "概念,说明\n函数,返回值".encode()),
            "概念 | 说明\n函数 | 返回值",
        )
        html = "<html><style>hidden</style><p>知识点 &amp; 原文</p><script>secret</script></html>"
        self.assertEqual(extract_text("a.html", html.encode()), "知识点 & 原文")

    def test_docx_paragraphs_and_tables(self):
        raw = zipped(
            {
                "word/document.xml": "<document><body><p><r><t>中文段落</t></r></p><tbl><tr><tc><p><r><t>表格文字</t></r></p></tc></tr></tbl></body></document>"
            }
        )
        self.assertEqual(extract_text("a.docx", raw), "中文段落\n表格文字")

    def test_pptx_numeric_slide_order(self):
        raw = zipped(
            {
                f"ppt/slides/slide{i}.xml": f"<slide><p><r><t>内容{i}</t></r></p></slide>"
                for i in (10, 2, 1)
            }
        )
        text = extract_text("a.pptx", raw)
        self.assertLess(text.index("内容2"), text.index("内容10"))
        self.assertIn("[幻灯片 1]", text)

    def test_xlsx_shared_inline_and_formula(self):
        raw = zipped(
            {
                "xl/workbook.xml": '<workbook xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="复习" r:id="r1"/></sheets></workbook>',
                "xl/_rels/workbook.xml.rels": '<Relationships><Relationship Id="r1" Target="worksheets/sheet1.xml"/></Relationships>',
                "xl/sharedStrings.xml": "<sst><si><t>知识点</t></si></sst>",
                "xl/worksheets/sheet1.xml": '<worksheet><sheetData><row><c r="A1" t="s"><v>0</v></c><c r="B1" t="inlineStr"><is><t>函数</t></is></c><c r="C1"><f>1+2</f><v>3</v></c></row></sheetData></worksheet>',
            }
        )
        text = extract_text("a.xlsx", raw)
        self.assertIn("[工作表 复习]", text)
        self.assertIn("A1: 知识点 | B1: 函数 | C1: 3", text)

    def test_pdf_text_and_empty_scan(self):
        writer = PdfWriter()
        page = writer.add_blank_page(width=300, height=300)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        stream = DecodedStreamObject()
        stream.set_data(
            b"BT /F1 12 Tf 10 200 Td (Python functions return values.) Tj ET"
        )
        page[NameObject("/Contents")] = writer._add_object(stream)
        data = io.BytesIO()
        writer.write(data)
        self.assertIn(
            "[第 1 页]\nPython functions return values.",
            extract_text("a.pdf", data.getvalue()),
        )
        writer = PdfWriter()
        writer.add_blank_page(width=300, height=300)
        data = io.BytesIO()
        writer.write(data)
        with self.assertRaisesRegex(DocumentError, "OCR"):
            extract_text("scan.pdf", data.getvalue())

    def test_invalid_unsupported_and_limits(self):
        for name, raw in [
            ("x.doc", b"x"),
            ("bad.pdf", b"bad"),
            ("bad.docx", b"bad"),
            ("empty.md", b""),
        ]:
            with self.subTest(name=name), self.assertRaises(DocumentError):
                extract_text(name, raw)
        with self.assertRaisesRegex(DocumentError, "20 MB"):
            extract_text("big.txt", b"x" * (MAX_FILE_BYTES + 1))
        with self.assertRaisesRegex(DocumentError, "100000"):
            extract_text("long.txt", b"x" * 100001)
