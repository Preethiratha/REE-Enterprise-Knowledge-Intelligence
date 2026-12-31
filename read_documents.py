
import os
import csv
import json
import logging
from io import BytesIO
from html.parser import HTMLParser

from pypdf import PdfReader
from docx import Document
from openpyxl import load_workbook
from pptx import Presentation

import pymupdf
import pytesseract
from PIL import Image

from backend.core.config import settings


# =========================================
# REE DOCUMENT EXTRACTION CONFIGURATION
# =========================================

DOCUMENT_FOLDER = settings.DOCUMENT_FOLDER
logger = logging.getLogger("REE.DOCUMENTS")

if settings.OCR_TESSERACT_PATH:
    pytesseract.pytesseract.tesseract_cmd = settings.OCR_TESSERACT_PATH

OCR_CONFIG = settings.OCR_CONFIG


# =========================================
# TEXT FILE EXTRACTION
# =========================================

def read_txt(file_path):
    with open(file_path, "r", encoding="utf-8-sig") as file:
        return file.read()


def read_markdown(file_path):
    return read_txt(file_path)


# =========================================
# OCR IMAGE EXTRACTION
# =========================================

def read_image(file_path):
    with Image.open(file_path) as image:
        image = image.convert("RGB")

        text = pytesseract.image_to_string(
            image,
            lang=settings.OCR_LANGUAGE,
            config=OCR_CONFIG
        )

    return text


# =========================================
# PDF EXTRACTION WITH OCR FALLBACK
# =========================================

def read_pdf(file_path):
    pdf_document = pymupdf.open(file_path)

    pages = []

    try:
        for page_number, pdf_page in enumerate(pdf_document, start=1):
            # PyMuPDF preserves page order and provides table/image geometry.
            text = pdf_page.get_text("text", sort=True) or ""
            page_parts = []
            if text.strip():
                page_parts.append(text.strip())

            # Extract digital tables as rows with their header context instead
            # of relying only on PDF text order, which often interleaves cells.
            find_tables = getattr(pdf_page, "find_tables", None)
            if callable(find_tables):
                try:
                    table_finder = find_tables()
                    for table_number, table in enumerate(table_finder.tables, start=1):
                        rows = table.extract() or []
                        formatted_rows = []
                        for row in rows:
                            cells = [str(cell or "").strip().replace("|", "\\|") for cell in row]
                            if any(cells):
                                formatted_rows.append("| " + " | ".join(cells) + " |")
                        if formatted_rows:
                            page_parts.append(
                                f"Table {table_number} (page {page_number})\n"
                                + "\n".join(formatted_rows)
                            )
                except Exception as error:
                    # Keep text/OCR available when a PDF table detector cannot
                    # interpret a particular page.
                    logger.warning(
                        "PDF table extraction failed page=%s error_type=%s",
                        page_number,
                        type(error).__name__,
                    )

            # OCR image regions even when the page also contains selectable
            # text. This catches screenshots of SQL and rasterized table cells.
            image_regions = []
            try:
                for image_info in pdf_page.get_image_info(xrefs=True):
                    bbox = image_info.get("bbox")
                    if not bbox:
                        continue
                    rect = pymupdf.Rect(bbox) & pdf_page.rect
                    if rect.is_empty or rect.width < 2 or rect.height < 2:
                        continue
                    image_regions.append(rect)
            except Exception:
                image_regions = []

            ocr_parts = []
            for region_number, rect in enumerate(image_regions, start=1):
                try:
                    pixmap = pdf_page.get_pixmap(
                        matrix=pymupdf.Matrix(3, 3), clip=rect, alpha=False
                    )
                    image = Image.open(BytesIO(pixmap.tobytes("png"))).convert("RGB")
                    image_text = pytesseract.image_to_string(
                        image, lang=settings.OCR_LANGUAGE, config=OCR_CONFIG
                    ).strip()
                    if image_text and image_text not in text:
                        ocr_parts.append(
                            f"OCR image region {region_number} (page {page_number})\n"
                            f"```text\n{image_text}\n```"
                        )
                except Exception as error:
                    logger.warning(
                        "PDF image OCR failed page=%s region=%s error_type=%s",
                        page_number,
                        region_number,
                        type(error).__name__,
                    )
                    continue

            # A page with no usable text or image geometry still gets a full
            # page OCR pass, preserving the previous scanned-PDF fallback.
            if not text.strip() and not ocr_parts:
                try:
                    pixmap = pdf_page.get_pixmap(matrix=pymupdf.Matrix(3, 3), alpha=False)
                    image = Image.open(BytesIO(pixmap.tobytes("png"))).convert("RGB")
                    image_text = pytesseract.image_to_string(
                        image, lang=settings.OCR_LANGUAGE, config=OCR_CONFIG
                    ).strip()
                    if image_text:
                        ocr_parts.append(f"Full-page OCR (page {page_number})\n```text\n{image_text}\n```")
                except Exception as error:
                    logger.warning(
                        "PDF full-page OCR failed page=%s error_type=%s",
                        page_number,
                        type(error).__name__,
                    )

            page_parts.extend(ocr_parts)
            if page_parts:
                pages.append(f"=== PAGE {page_number} ===\n" + "\n\n".join(page_parts))

    finally:
        pdf_document.close()

    return "\n\n".join(pages)


# =========================================
# WORD DOCUMENT EXTRACTION
# =========================================

def read_docx(file_path):
    document = Document(file_path)
    content = []

    for paragraph in document.paragraphs:
        if paragraph.text.strip():
            content.append(paragraph.text)

    for table_number, table in enumerate(
        document.tables,
        start=1
    ):
        content.append(f"Table {table_number}")

        for row in table.rows:
            values = [
                cell.text.strip()
                for cell in row.cells
            ]

            content.append(" | ".join(values))

    return "\n".join(content)


# =========================================
# EXCEL EXTRACTION
# =========================================

def read_excel(file_path):
    workbook = load_workbook(
        file_path,
        read_only=True,
        data_only=True
    )

    content = []

    try:
        for sheet in workbook.worksheets:

            content.append(f"Sheet: {sheet.title}")

            for row in sheet.iter_rows(values_only=True):

                values = [
                    str(value) if value is not None else ""
                    for value in row
                ]

                if any(values):
                    content.append(" | ".join(values))

    finally:
        workbook.close()

    return "\n".join(content)


# =========================================
# POWERPOINT EXTRACTION
# =========================================

def read_pptx(file_path):
    presentation = Presentation(file_path)
    content = []

    for slide_number, slide in enumerate(
        presentation.slides,
        start=1
    ):

        content.append(f"Slide {slide_number}")

        for shape in slide.shapes:

            if shape.has_text_frame:
                text = shape.text.strip()

                if text:
                    content.append(text)

            if shape.has_table:

                for row in shape.table.rows:

                    values = [
                        cell.text.strip()
                        for cell in row.cells
                    ]

                    content.append(" | ".join(values))

    return "\n".join(content)


# =========================================
# CSV EXTRACTION
# =========================================

def read_csv(file_path):
    content = []

    with open(
        file_path,
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        reader = csv.reader(file)

        for row_number, row in enumerate(reader, start=1):

            if any(value.strip() for value in row):

                content.append(
                    f"Row {row_number}: " + " | ".join(row)
                )

    return "\n".join(content)


# =========================================
# JSON EXTRACTION
# =========================================

def read_json(file_path):
    with open(
        file_path,
        "r",
        encoding="utf-8-sig"
    ) as file:

        data = json.load(file)

    return json.dumps(
        data,
        indent=2,
        ensure_ascii=False
    )


# =========================================
# HTML EXTRACTION
# =========================================

class VisibleTextParser(HTMLParser):

    def __init__(self):
        super().__init__()
        self.content = []
        self.skip_tags = {"script", "style", "noscript"}
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):

        if tag in self.skip_tags:
            self.skip_depth += 1

    def handle_endtag(self, tag):

        if tag in self.skip_tags and self.skip_depth > 0:
            self.skip_depth -= 1

    def handle_data(self, data):

        if self.skip_depth == 0 and data.strip():
            self.content.append(data.strip())


def read_html(file_path):
    html = read_txt(file_path)

    parser = VisibleTextParser()
    parser.feed(html)
    parser.close()

    return "\n".join(parser.content)


# =========================================
# DOCUMENT LOADER
# =========================================

def load_documents(document_folder=None):

    document_folder = document_folder or DOCUMENT_FOLDER

    documents = []

    if not os.path.exists(document_folder):
        raise FileNotFoundError(
            f"Document folder not found: {document_folder}"
        )

    supported_extensions = {
        ".txt",
        ".md",
        ".pdf",
        ".docx",
        ".xlsx",
        ".xlsm",
        ".pptx",
        ".csv",
        ".json",
        ".html",
        ".htm",
        ".png",
        ".jpg",
        ".jpeg",
        ".bmp",
        ".tif",
        ".tiff"
    }

    for filename in sorted(os.listdir(document_folder)):

        file_path = os.path.join(
            document_folder,
            filename
        )

        if not os.path.isfile(file_path):
            continue

        extension = os.path.splitext(filename)[1].lower()

        if extension not in supported_extensions:
            continue

        try:

            if extension == ".txt":
                text = read_txt(file_path)

            elif extension == ".md":
                text = read_markdown(file_path)

            elif extension == ".pdf":
                text = read_pdf(file_path)

            elif extension == ".docx":
                text = read_docx(file_path)

            elif extension in {".xlsx", ".xlsm"}:
                text = read_excel(file_path)

            elif extension == ".pptx":
                text = read_pptx(file_path)

            elif extension == ".csv":
                text = read_csv(file_path)

            elif extension == ".json":
                text = read_json(file_path)

            elif extension in {".html", ".htm"}:
                text = read_html(file_path)

            elif extension in {
                ".png",
                ".jpg",
                ".jpeg",
                ".bmp",
                ".tif",
                ".tiff"
            }:
                text = read_image(file_path)

            else:
                continue

            if text and text.strip():

                documents.append({
                    "filename": filename,
                    "content": text
                })

                print(f"Successfully extracted: {filename}")

            else:
                print(f"No text extracted: {filename}")

        except Exception as error:

            print(
                f"Error reading {filename}: {error}"
            )

    return documents


# =========================================
# TEST DOCUMENT EXTRACTION
# =========================================

if __name__ == "__main__":

    docs = load_documents()

    print("\n================================")
    print("REE DOCUMENT EXTRACTION REPORT")
    print("================================")

    print("Total documents:", len(docs))

    for doc in docs:

        print("\nDocument:", doc["filename"])

        print("Content preview:")
        print(doc["content"][:500])

        print("--------------------------------")
