from io import BytesIO

import pytest
from fastapi import HTTPException
from pypdf import PdfWriter
from pypdf.generic import FloatObject, NameObject

from docling_serve.page_size_guard import (
    largest_pdf_page_megapixels,
    reject_oversized_pdf_pages,
)

LETTER = (612, 792)
# 66 x 66 inches: 203 megapixels at the OCR scale, the size of the map sheets
# that got the production pod OOMKilled.
MAP_SHEET = (4752, 4752)


def make_pdf(*page_sizes: tuple[float, float], user_unit: float | None = None) -> bytes:
    writer = PdfWriter()
    for width, height in page_sizes:
        page = writer.add_blank_page(width=width, height=height)
        if user_unit is not None:
            page[NameObject("/UserUnit")] = FloatObject(user_unit)
    buf = BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_measures_the_largest_page_at_the_ocr_scale():
    megapixels = largest_pdf_page_megapixels(make_pdf(LETTER, MAP_SHEET, LETTER))

    assert megapixels == pytest.approx(4752 * 4752 * 9 / 1_000_000)


def test_user_unit_scales_the_page():
    megapixels = largest_pdf_page_megapixels(make_pdf(LETTER, user_unit=10))

    assert megapixels == pytest.approx(612 * 792 * 100 * 9 / 1_000_000)


@pytest.mark.parametrize("data", [b"", b"PK\x03\x04 not a pdf", b"%PDF-1.7 truncated"])
def test_unreadable_input_is_not_measured(data: bytes):
    assert largest_pdf_page_megapixels(data) is None


def test_rejects_a_document_with_one_oversized_page():
    with pytest.raises(HTTPException) as excinfo:
        reject_oversized_pdf_pages("map.pdf", make_pdf(LETTER, MAP_SHEET), 178)

    assert excinfo.value.status_code == 422
    assert "'map.pdf'" in excinfo.value.detail
    assert "203 megapixels" in excinfo.value.detail


def test_accepts_ordinary_and_poster_pages():
    # A0 (33.1 x 46.8 in) and ARCH E (36 x 48 in) both render under the limit.
    reject_oversized_pdf_pages(
        "a.pdf", make_pdf(LETTER, (2384, 3370), (2592, 3456)), 178
    )


def test_accepts_what_it_cannot_measure():
    reject_oversized_pdf_pages("notes.docx", b"PK\x03\x04 not a pdf", 178)


def test_zero_limit_disables_the_check():
    reject_oversized_pdf_pages("map.pdf", make_pdf(MAP_SHEET), 0)
