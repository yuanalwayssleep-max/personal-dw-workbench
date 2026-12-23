"""问答上传策略。只解码允许的格式，不执行 Office 宏、公式或外部链接。"""
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from defusedxml import ElementTree
from fastapi import HTTPException
from openpyxl import load_workbook
from PIL import Image, ImageOps
from pypdf import PdfReader

MAX_ATTACHMENTS = 3
MAX_BYTES = 10 * 1024 * 1024
MAX_TEXT = 8000
IMAGE_EDGE = 2048
MIME = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".txt": "text/plain", ".md": "text/markdown", ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
SIZE_ERROR = "附件大小不能超过 10MB"
TYPE_ERROR = "暂不支持该文件类型，请上传 jpg/png/pdf/docx/txt/md/xlsx"


@dataclass(frozen=True)
class PreparedFile:
    data: bytes
    mime: str
    status: str
    text: str | None = None


def _image(data: bytes, mime: str) -> bytes:
    fmt = "PNG" if mime == "image/png" else "JPEG"
    try:
        with Image.open(BytesIO(data), formats=[fmt]) as image:
            if image.width * image.height > 32_000_000:
                raise HTTPException(422, "图片分辨率过高，请缩小后重试")
            image.verify()
        with Image.open(BytesIO(data), formats=[fmt]) as image:
            image.thumbnail((IMAGE_EDGE, IMAGE_EDGE))
            normalized = ImageOps.exif_transpose(image).convert("RGBA" if fmt == "PNG" else "RGB")
            normalized.info.clear()
            out = BytesIO()
            normalized.save(out, format=fmt, quality=85)
            return out.getvalue()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise HTTPException(422, "图片损坏或与扩展名不符") from None


def _check_office(data: bytes, suffix: str):
    required = "word/document.xml" if suffix == ".docx" else "xl/workbook.xml"
    try:
        with ZipFile(BytesIO(data)) as archive:
            if required not in archive.namelist() or "[Content_Types].xml" not in archive.namelist():
                raise HTTPException(422, TYPE_ERROR)
            parts = archive.infolist()
            if len(parts) > 2048 or sum(p.file_size for p in parts) > 48 * 1024 * 1024:
                raise HTTPException(422, "文档解压后过大，请拆分后上传")
            if any(p.flag_bits & 1 or p.filename.lower().endswith("vbaproject.bin") for p in parts):
                raise HTTPException(422, "不支持加密或含宏的文档")
    except BadZipFile:
        raise HTTPException(422, TYPE_ERROR) from None


def _parts(suffix: str, data: bytes):
    if suffix in (".txt", ".md"):
        encoding = "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        try:
            value = data.decode(encoding)
        except UnicodeDecodeError:
            value = data.decode("gb18030")
        if "\x00" in value:
            raise HTTPException(422, TYPE_ERROR)
        yield value
    elif suffix == ".pdf":
        reader = PdfReader(BytesIO(data))
        for page in reader.pages:
            yield page.extract_text()
    elif suffix == ".docx":
        with ZipFile(BytesIO(data)) as archive, archive.open("word/document.xml") as part:
            ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
            for _, elem in ElementTree.iterparse(part):
                if elem.tag == ns + "p":
                    yield "".join(t.text or "" for t in elem.iter(ns + "t"))
                    elem.clear()
    else:
        book = load_workbook(BytesIO(data), read_only=True, data_only=True, keep_links=False)
        try:
            for sheet in book.worksheets:
                sheet.reset_dimensions()
                for row in sheet.iter_rows(values_only=True):
                    yield "\t".join("" if cell is None else str(cell) for cell in row)
        finally:
            book.close()


def prepare_file(name: str, data: bytes) -> PreparedFile:
    if len(data) > MAX_BYTES:
        raise HTTPException(413, SIZE_ERROR)
    if len(name) > 255 or "/" in name or "\\" in name or any(ord(c) < 32 for c in name):
        raise HTTPException(422, "附件文件名不合法")
    suffix = Path(name).suffix.lower()
    mime = MIME.get(suffix)
    if not mime:
        raise HTTPException(422, TYPE_ERROR)
    if mime.startswith("image/"):
        return PreparedFile(_image(data, mime), mime, "success")
    if suffix in (".xlsx", ".docx"):
        _check_office(data, suffix)
    if suffix == ".pdf" and not data.startswith(b"%PDF-"):
        raise HTTPException(422, TYPE_ERROR)
    text = ""
    try:
        for part in _parts(suffix, data):
            line = part.replace("\x00", "").strip()
            if line:
                text = (text + "\n" + line).strip()[:MAX_TEXT]
                if len(text) == MAX_TEXT:
                    break
    except HTTPException:
        raise
    except Exception:
        # 无法解析的合法附件仍可提交，不把底层解析器错误或文件内容返回给用户。
        return PreparedFile(data, mime, "failed")
    return PreparedFile(data, mime, "success" if text else "empty", text or None)
