"""Refuse PDFs whose pages are too large to rasterize, before converting them.

Docling's OCR stage renders the whole page at ``OCR_RENDER_SCALE`` pixels per
point as RGBA and only then hands the bytes to Pillow, which rejects anything
over about 179 megapixels as a decompression bomb. For a plotter-size page (a
map sheet, say) the render alone is over a gigabyte per page, the stage fails
anyway, and the memory is not given back promptly: a few such documents in a row
get the pod OOMKilled. The page boxes are in the PDF's page tree, so the outcome
is known without rendering anything.
"""

from __future__ import annotations

import logging
from io import BytesIO

from fastapi import HTTPException, status
from pypdf import PdfReader

_log = logging.getLogger(__name__)

# docling's OcrOptions.scale default: pixels per PDF point of the OCR render.
OCR_RENDER_SCALE = 3.0

# A PDF may carry leading junk before its header; readers look this far for it.
_PDF_HEADER_WINDOW = 1024


def largest_pdf_page_megapixels(data: bytes) -> float | None:
    """Megapixels of the largest page once rendered for OCR.

    Returns None when ``data`` is not a PDF or its page tree cannot be read
    (encrypted, damaged): those are left for the converter to accept or fail.
    """
    if b"%PDF-" not in data[:_PDF_HEADER_WINDOW]:
        return None
    try:
        reader = PdfReader(BytesIO(data))
        largest_area = 0.0
        for page in reader.pages:
            # MediaBox, not CropBox: it is never the smaller of the two, so a
            # page is never passed on the strength of a box the renderer ignores.
            box = page.mediabox
            user_unit = float(page.user_unit)
            width = abs(float(box.width)) * user_unit
            height = abs(float(box.height)) * user_unit
            largest_area = max(largest_area, width * height)
    except Exception as exc:
        _log.debug("Could not read PDF page sizes, skipping the size check: %s", exc)
        return None
    return largest_area * OCR_RENDER_SCALE**2 / 1_000_000


def reject_oversized_pdf_pages(name: str, data: bytes, max_megapixels: float) -> None:
    """Raise 422 if any page of the PDF would render above ``max_megapixels``.

    A limit of 0 or less turns the check off.
    """
    if max_megapixels <= 0:
        return
    megapixels = largest_pdf_page_megapixels(data)
    if megapixels is None or megapixels <= max_megapixels:
        return
    _log.warning(
        "Rejecting %s: its largest page would render at %.0f megapixels, "
        "over the limit of %.0f.",
        name,
        megapixels,
        max_megapixels,
    )
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail=(
            f"'{name}' has a page that would render at {megapixels:.0f} megapixels "
            f"for OCR, over the configured maximum of {max_megapixels:.0f}. "
            "Pages this large cannot be converted."
        ),
    )
