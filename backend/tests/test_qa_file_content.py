"""只使用内存样本，覆盖合法格式、无文字和伪装文件。"""
from io import BytesIO
from unittest import TestCase
from zipfile import ZipFile

from fastapi import HTTPException
from openpyxl import Workbook
from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.modules.data_qa.file_content import MAX_BYTES, prepare_file


class FileContentTest(TestCase):
    def test_office_and_text_limits(self):
        doc = BytesIO()
        with ZipFile(doc, "w") as archive:
            archive.writestr("[Content_Types].xml", "<Types/>")
            archive.writestr("word/document.xml",
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                '<w:p><w:r><w:t>合同</w:t><w:t>条款</w:t></w:r></w:p></w:document>')
        self.assertEqual(prepare_file("a.DOCX", doc.getvalue()).text, "合同条款")
        with self.assertRaises(HTTPException):
            prepare_file("a.xlsx", doc.getvalue())
        book = Workbook()
        book.active.append(["收入", 123])
        table = BytesIO()
        book.save(table)
        self.assertEqual(prepare_file("a.xlsx", table.getvalue()).text, "收入\t123")
        self.assertEqual(prepare_file("a.txt", b"x" * MAX_BYTES).text, "x" * 8000)
        self.assertEqual(prepare_file("a.md", "汇总".encode("utf-8-sig")).text, "汇总")

    def test_pdf_and_images(self):
        writer = PdfWriter()
        writer.add_blank_page(width=50, height=50)
        blank = BytesIO()
        writer.write(blank)
        self.assertEqual(prepare_file("a.pdf", blank.getvalue()).status, "empty")
        page = writer.pages[0]
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                 NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica")})
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 10 Tf 5 15 Td (Hello) Tj ET")
        page[NameObject("/Contents")] = stream
        pdf = BytesIO()
        writer.write(pdf)
        self.assertEqual(prepare_file("report.pdf", pdf.getvalue()).text, "Hello")
        for suffix in ("jpeg", "jpg"):
            output = BytesIO()
            Image.new("RGB", (100, 120)).save(output, "JPEG")
            image = prepare_file("a." + suffix, output.getvalue())
            self.assertEqual((image.status, image.mime, image.text), ("success", "image/jpeg", None))
        with self.assertRaises(HTTPException):
            prepare_file("a.pdf", b"not a PDF")
