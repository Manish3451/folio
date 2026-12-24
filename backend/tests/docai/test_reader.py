"""The page reader and its per-page strategy router, on SYNTHETIC files."""

from __future__ import annotations

import io

import pytest
from PIL import Image

from app.docai import reader
from app.docai.reader import DocumentReadError, page_count, read_document, render_page_png, sniff_mime
from app.domain.parsed import Box, Line
from app.ports import CostMeter, OCRPage
from app.providers.ocr_rapid import estimate_angle
from tests.docai import samples


def test_sniff_mime_trusts_bytes_not_names():
    pdf = samples.invoice_pdf()
    assert sniff_mime(pdf, "invoice.pdf") == "application/pdf"
    assert sniff_mime(samples.png_bytes(Image.new("RGB", (4, 4))), "photo.pdf") == "image/png"
    buf = io.BytesIO()
    Image.new("RGB", (4, 4)).save(buf, "JPEG")
    assert sniff_mime(buf.getvalue(), "x.png") == "image/jpeg"
    assert sniff_mime(b"PK\x03\x04 zip", "invoice.pdf") is None
    assert sniff_mime(b"", "x.pdf") is None


def test_text_layer_page_is_read_exactly_with_reason(text_docs):
    page = text_docs["classic"].pages[0]
    assert page.strategy == "text"
    assert "text layer with" in page.strategy_reason and "no OCR needed" in page.strategy_reason
    assert page.mean_confidence == 1.0 and not page.low_quality
    assert page.width == pytest.approx(595.28, abs=0.1) and page.height == pytest.approx(841.89, abs=0.1)
    texts = [ln.text for ln in page.lines]
    assert "Invoice No:" in texts and "KOS-20431" in texts  # label and a far-right value are separate Lines


def test_boxes_are_fractions_and_sit_over_their_text(text_docs):
    page = text_docs["classic"].pages[0]
    for ln in page.lines:
        assert ln.box is not None
        assert 0 <= ln.box.left < ln.box.right <= 1 and 0 <= ln.box.top < ln.box.bottom <= 1
    vendor = next(ln for ln in page.lines if ln.text == "Kestrel Office Supply Ltd")
    # drawn at the left margin (10 mm of 210 mm) on the first row (y = 10 mm of 297 mm)
    assert vendor.box.left == pytest.approx(10 / 210, abs=0.01)
    assert vendor.box.top == pytest.approx(10 / 297, abs=0.015)
    total = next(ln for ln in page.lines if ln.text == "USD 1,690.20")
    assert total.box.right == pytest.approx(200 / 210, abs=0.01)  # right-aligned in its cell ending at 200 mm
    assert total.box.top > vendor.box.top


def test_multi_page_pdf_keeps_page_numbers_and_calls_on_page(text_docs):
    seen: list[tuple[int, float]] = []
    doc = read_document(samples.policy_pdf(), "policy.pdf", ocr=None, on_page=lambda p, s: seen.append((p.number, s)))
    assert [p.number for p in doc.pages] == [1, 2] and [n for n, _ in seen] == [1, 2]
    assert all(s >= 0 for _, s in seen)
    assert all(ln.page == 2 for ln in doc.pages[1].lines)


def test_image_only_pdf_goes_to_ocr_with_reason(ocr, scan_img):
    doc = read_document(samples.image_only_pdf(scan_img), "scan.pdf", ocr=ocr)
    page = doc.pages[0]
    assert page.strategy == "ocr"
    assert page.strategy_reason.startswith("no text layer, read with OCR (rapidocr): mean confidence")
    assert page.mean_confidence > 0.8 and not page.low_quality
    assert "KOS-20431" in page.text


def test_tilted_png_is_straightened_and_boxes_cover_the_text(scan_doc):
    page = scan_doc.pages[0]
    assert scan_doc.file_type == "image" and page.strategy == "ocr"
    assert page.strategy_reason.startswith("image file, read with OCR")
    assert page.angle == pytest.approx(-2.0, abs=1.0)  # the scan was tilted by -2 degrees
    vendor = next(ln for ln in page.lines if "Kestrel" in ln.text)
    number = next(ln for ln in page.lines if ln.text == "KOS-20431")
    assert 0 <= vendor.box.left < 0.2 and vendor.box.top < number.box.top
    assert all(0 <= ln.box.left < ln.box.right <= 1 for ln in page.lines)


def test_estimate_angle_from_box_slopes():
    import math

    slope = math.tan(math.radians(5))
    quads = [[(0, 100), (300, 100 - 300 * slope), (300, 130 - 300 * slope), (0, 130)]]
    assert estimate_angle(quads) == pytest.approx(5.0, abs=0.01)


class BlurryOCR:
    """An OCR engine that reads the page but is unsure of everything (like a photo of handwriting)."""

    name = "blurry"

    def read_image(self, png: bytes) -> OCRPage:
        lines = [
            Line(
                page=1,
                number=i,
                text=f"smudged line number {i}",
                confidence=0.4,
                box=Box(left=10, top=10 * i, right=90, bottom=10 * i + 8),
            )
            for i in (1, 2, 3)
        ]
        return OCRPage(width=100, height=100, lines=lines)


class FakeVLM:
    name = "fake-vlm"

    def __init__(self) -> None:
        self.calls = 0

    def read_pages(self, pngs: list[bytes]) -> tuple[list[list[str]], float]:
        self.calls += 1
        assert all(p.startswith(b"\x89PNG") for p in pngs)
        return [["Invoice No: KOS-20431", "smudged line number 2"] for _ in pngs], 0.003


def _scan_pdf(scan_img) -> bytes:
    return samples.image_only_pdf(scan_img)


def test_poor_ocr_without_vision_model_is_low_quality(scan_img):
    doc = read_document(_scan_pdf(scan_img), "scan.pdf", ocr=BlurryOCR())
    page = doc.pages[0]
    assert page.strategy == "ocr" and page.low_quality
    assert "mean OCR confidence 0.40 < 0.6" in page.strategy_reason
    assert "the vision model is off" in page.strategy_reason and "needs a human check" in page.strategy_reason
    assert any("low quality" in w for w in doc.warnings)


def test_poor_ocr_goes_to_the_vision_model_on_that_page_only(scan_img):
    vlm = FakeVLM()
    seen = []
    doc = read_document(
        _scan_pdf(scan_img),
        "scan.pdf",
        ocr=BlurryOCR(),
        vlm=vlm,
        meter=CostMeter(1.0),
        on_page=lambda p, s: seen.append(p.strategy),
    )
    page = doc.pages[0]
    assert page.strategy == "vlm" and not page.low_quality and seen == ["vlm"]
    assert (
        page.strategy_reason == "OCR was poor (mean OCR confidence 0.40 < 0.6), read with the vision model (fake-vlm)"
    )
    assert [ln.text for ln in page.lines] == ["Invoice No: KOS-20431", "smudged line number 2"]
    assert page.lines[1].box == Box(left=0.1, top=0.2, right=0.9, bottom=0.28)  # borrowed from the OCR line
    assert page.lines[0].box is None  # nothing like it in the OCR text
    assert page.lines[0].confidence == reader.VLM_LINE_CONFIDENCE
    assert doc.cost_usd == pytest.approx(0.003)


def test_text_pages_never_go_to_the_vision_model():
    vlm = FakeVLM()
    doc = read_document(samples.invoice_pdf(), "x.pdf", ocr=BlurryOCR(), vlm=vlm)
    assert doc.pages[0].strategy == "text" and vlm.calls == 0


def test_budget_cap_keeps_the_ocr_text(scan_img):
    vlm = FakeVLM()
    doc = read_document(_scan_pdf(scan_img), "scan.pdf", ocr=BlurryOCR(), vlm=vlm, meter=CostMeter(0.0))
    assert vlm.calls == 0 and doc.pages[0].low_quality
    assert "the vision model was skipped (would spend" in doc.pages[0].strategy_reason


def test_ocr_off_marks_scans_low_quality(scan_img):
    page = read_document(_scan_pdf(scan_img), "scan.pdf", ocr=None).pages[0]
    assert page.low_quality and "OCR is switched off" in page.strategy_reason


@pytest.mark.parametrize(
    ("data", "code", "message"),
    [
        (samples.password_pdf(), "password_protected", "file is password protected"),
        (b"%PDF-1.7\n garbage that is not a pdf", "corrupt", "the PDF is damaged and cannot be opened"),
        (b"", "empty", "the file is empty"),
        (b"PK\x03\x04", "unsupported_type", "only PDF, PNG and JPEG files can be read"),
        (b"\x89PNG\r\n\x1a\n broken", "corrupt", "the image is damaged and cannot be opened"),
    ],
)
def test_unreadable_files_raise_a_readable_error(data, code, message):
    with pytest.raises(DocumentReadError) as e:
        read_document(data, "file", ocr=None)
    assert e.value.code == code and str(e.value) == message


def test_too_many_pages():
    with pytest.raises(DocumentReadError) as e:
        read_document(samples.policy_pdf(), "p.pdf", ocr=None, max_pages=1)
    assert e.value.code == "too_many_pages" and str(e.value) == "the PDF has 2 pages, the limit is 1"


def test_render_page_png_and_page_count(scan_img):
    pdf = samples.policy_pdf()
    assert page_count(pdf, "application/pdf") == 2
    png = render_page_png(pdf, "application/pdf", 2, max_side=800)
    img = Image.open(io.BytesIO(png))
    assert img.format == "PNG" and max(img.size) == 800
    big = samples.png_bytes(scan_img)
    assert page_count(big, "image/png") == 1
    assert max(Image.open(io.BytesIO(render_page_png(big, "image/png", 1, max_side=500))).size) == 500
    with pytest.raises(ValueError):
        render_page_png(pdf, "application/pdf", 3)


def test_generic_tables_are_found_for_search(text_docs):
    tables = text_docs["classic"].tables
    assert len(tables) == 1
    assert tables[0].rows[0] == ["Description", "Qty", "Unit Price", "Amount"]
    assert tables[0].rows[3] == ["Task chair, grey", "4", "189.00", "756.00"]
