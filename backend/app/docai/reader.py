"""Read any accepted file into a ParsedDoc, choosing the cheapest reader that works, PAGE BY PAGE.

    read_document(data, "invoice.pdf", ocr=RapidOCRAdapter(), vlm=None)
      for each page:
        has a real text layer (≥ 20 characters)? ── yes ─▶ "text"  exact glyph positions, free
        │ no (a scan, a photo, a PNG/JPEG file)
        ▼
        render 200 dpi ─▶ OCR with layout (boxes, tilt fix, rows)  ─▶ "ocr"  free, local
        │ poor_reason(page)?  mean confidence < 0.6, < 20 characters, or > 30% low lines
        │ no ─▶ keep OCR
        ▼ yes
        vision model given and the budget allows? ── yes ─▶ "vlm"  this page only (paid)
        │ no
        ▼
        keep the OCR text, low_quality=True  (the fields on it go to a person)

Every Page records which reader won and a sentence saying why (Page.strategy_reason), so the
pipeline view can show "page 3: OCR was poor (mean confidence 0.42), read with the vision model".

pdfium is not thread safe, so every pdfium call runs under one lock. OCR runs outside it.
"""

from __future__ import annotations

import io
import threading
import time
from collections.abc import Callable
from difflib import SequenceMatcher
from typing import Literal

from app.docai.layout import Piece, build_lines, normalize
from app.docai.tables import detect_tables
from app.domain.parsed import Line, Page, ParsedDoc
from app.ports import BudgetExceeded, CostMeter, OCRPort, ProviderError, VLMPort

ACCEPTED_MIME = ("application/pdf", "image/png", "image/jpeg")

ErrorCode = Literal["password_protected", "unsupported_type", "corrupt", "empty", "too_many_pages"]

MIN_TEXT_CHARS = 20  # a PDF page with fewer real characters than this is treated as a scan
MAX_UNICODE_ERRORS = 0.3  # a text layer where this share of glyphs has no unicode is garbage
OCR_DPI = 200  # enough for RapidOCR to read 8-point print
OCR_MAX_SIDE = 2600  # bigger photos are shrunk first: OCR time grows with pixels

# "poor" OCR page (same thresholds as Continuity's ocr.poor_reason)
POOR_MEAN_CONFIDENCE = 0.6
POOR_MIN_CHARS = 20
POOR_LOW_SHARE = 0.3
LOW_LINE_CONFIDENCE = 0.5

# The vision model only returns text. Its lines get this confidence: a model's self-report, so
# never 1.0. A line it read that matches an OCR line closely borrows that line's box.
VLM_LINE_CONFIDENCE = 0.85
VLM_BOX_MATCH = 0.8
# A deliberately high guess of one page's vision cost, used ONLY to refuse early when the budget
# cannot cover it. The adapter charges the real cost from the provider's token counts.
VLM_PAGE_ESTIMATE_USD = 0.01
VLM_MAX_SIDE = 1600  # pixels: enough for a model to read, keeps images (and cost) small

_pdfium_lock = threading.Lock()


class DocumentReadError(Exception):
    """The file cannot be read at all. str(e) is a sentence a person can read."""

    def __init__(self, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.code: ErrorCode = code


# ---------- file type ----------


def sniff_mime(data: bytes, filename: str) -> str | None:
    """The type from the file's first bytes; None = not a type we accept.

    The filename is deliberately not trusted: "scan.pdf" that is really a JPEG is read as a JPEG,
    and "notes.pdf" that is really a zip file is refused.
    """
    head = data[:1024]
    if head.lstrip(b"\x00\t\n\r ").startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    return None


def _mime_or_raise(data: bytes, filename: str) -> str:
    if not data:
        raise DocumentReadError("empty", "the file is empty")
    mime = sniff_mime(data, filename)
    if mime is None:
        raise DocumentReadError("unsupported_type", "only PDF, PNG and JPEG files can be read")
    return mime


# ---------- PDF helpers (all under the pdfium lock) ----------


def _open_pdf(data: bytes):  # -> pypdfium2.PdfDocument
    import pypdfium2 as pdfium

    try:
        return pdfium.PdfDocument(data)
    except pdfium.PdfiumError as e:
        if getattr(e, "err_code", None) == 4:  # FPDF_ERR_PASSWORD
            raise DocumentReadError("password_protected", "file is password protected") from e
        raise DocumentReadError("corrupt", "the PDF is damaged and cannot be opened") from e


def _text_layer(pdf_page, number: int) -> tuple[list[Line], int]:
    """Lines (boxes in points, top-left origin) from the page's text layer, and the glyph count."""
    import pypdfium2.raw as raw

    _, height = pdf_page.get_size()
    textpage = pdf_page.get_textpage()
    try:
        pieces, errors = [], 0
        for i in range(textpage.count_chars()):
            code = raw.FPDFText_GetUnicode(textpage.raw, i)
            if raw.FPDFText_IsGenerated(textpage.raw, i) == 1 or code == 0:
                continue
            ch = chr(code) if code < 0x110000 else "�"
            if ch.isspace() or not ch.isprintable():
                continue
            if raw.FPDFText_HasUnicodeMapError(textpage.raw, i) == 1:
                errors += 1
            left, bottom, right, top = textpage.get_charbox(i, loose=True)  # loose = full font height
            if right <= left or top <= bottom:
                continue
            pieces.append(Piece(text=ch, left=left, top=height - top, right=right, bottom=height - bottom))
    finally:
        textpage.close()
    if pieces and errors / len(pieces) > MAX_UNICODE_ERRORS:
        return [], 0  # glyphs without real characters behind them: read the page as an image
    return build_lines(pieces, number, glyphs=True), len(pieces)


def _render(pdf_page, max_side: int, dpi: int = OCR_DPI) -> bytes:
    width, height = pdf_page.get_size()
    scale = min(dpi / 72, max_side / max(width, height))
    img = pdf_page.render(scale=scale).to_pil().convert("RGB")
    return _png(img)


def _png(img) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def _shrink(png: bytes, max_side: int) -> bytes:
    from PIL import Image

    img = Image.open(io.BytesIO(png))
    if max(img.size) <= max_side:
        return png
    img.thumbnail((max_side, max_side))
    return _png(img)


def _open_image(data: bytes, max_side: int):  # -> PIL.Image.Image
    from PIL import Image, ImageOps

    try:
        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img)  # phone photos store "rotate me" in EXIF
        img = img.convert("RGB")
    except Exception as e:
        raise DocumentReadError("corrupt", "the image is damaged and cannot be opened") from e
    img.thumbnail((max_side, max_side))
    return img


def page_count(data: bytes, mime: str) -> int:
    if mime != "application/pdf":
        return 1
    with _pdfium_lock:
        pdf = _open_pdf(data)
        try:
            return len(pdf)
        finally:
            pdf.close()


def render_page_png(data: bytes, mime: str, page_number: int, *, max_side: int = 1600) -> bytes:
    """One page as a PNG no bigger than max_side pixels, for the viewer and the vision model."""
    if mime != "application/pdf":
        return _png(_open_image(data, max_side))
    with _pdfium_lock:
        pdf = _open_pdf(data)
        try:
            if not 1 <= page_number <= len(pdf):
                raise ValueError(f"page {page_number} does not exist (the file has {len(pdf)} pages)")
            return _render(pdf[page_number - 1], max_side)
        finally:
            pdf.close()


# ---------- quality ----------


def mean_confidence(lines: list[Line]) -> float:
    return round(sum(ln.confidence for ln in lines) / len(lines), 3) if lines else 0.0


def poor_reason(page: Page) -> str | None:
    """Why a page's text is not good enough to trust, or None if it is fine."""
    if page.strategy == "text":
        return None  # a native text layer is exact by definition
    if not page.lines:
        return "no text found"
    chars = sum(len(ln.text) for ln in page.lines)
    if chars < POOR_MIN_CHARS:
        return f"only {chars} characters found"
    mean = mean_confidence(page.lines)
    if mean < POOR_MEAN_CONFIDENCE:
        return f"mean OCR confidence {mean:.2f} < {POOR_MEAN_CONFIDENCE}"
    low = sum(ln.confidence < LOW_LINE_CONFIDENCE for ln in page.lines) / len(page.lines)
    if low > POOR_LOW_SHARE:
        return f"{low:.0%} of lines below confidence {LOW_LINE_CONFIDENCE} (handwriting or stamps?)"
    return None


# ---------- one page ----------


def _ocr_page(png: bytes, number: int, width: float, height: float, ocr: OCRPort | None, why: str) -> Page:
    """OCR one rendered page. width/height are the page's own size (points, or pixels for images)."""
    if ocr is None:
        return Page(number=number, width=width, height=height, strategy="ocr", mean_confidence=0.0,
                    strategy_reason=f"{why}, and OCR is switched off")  # fmt: skip
    got = ocr.read_image(png)
    lines = [ln.model_copy(update={"page": number}) for ln in normalize(got.lines, got.width, got.height)]
    mean = mean_confidence(lines)
    return Page(
        number=number,
        width=width,
        height=height,
        angle=got.angle,
        strategy="ocr",
        strategy_reason=f"{why}, read with OCR ({ocr.name}): mean confidence {mean:.2f} over {len(lines)} lines",
        mean_confidence=mean,
        lines=lines,
    )


def _vlm_lines(texts: list[str], ocr_page: Page) -> list[Line]:
    """The vision model's lines; each borrows the box of the OCR line it matches, if any."""
    lines = []
    for text in (t.strip() for t in texts):
        if not text:
            continue
        box = None
        best = max(ocr_page.lines, key=lambda ln: SequenceMatcher(None, ln.text, text).ratio(), default=None)
        if best is not None and SequenceMatcher(None, best.text, text).ratio() >= VLM_BOX_MATCH:
            box = best.box
        lines.append(Line(page=ocr_page.number, number=len(lines) + 1, text=text,
                          confidence=VLM_LINE_CONFIDENCE, box=box))  # fmt: skip
    return lines


def _escalate(
    poor: list[tuple[Page, bytes, str]], vlm: VLMPort | None, meter: CostMeter | None, doc: ParsedDoc
) -> dict[int, Page]:
    """Send poor OCR pages to the vision model when allowed; otherwise mark them low quality."""
    out: dict[int, Page] = {}
    blocked = "the vision model is off" if vlm is None else ""
    if vlm is not None and meter is not None:
        try:
            meter.ensure(VLM_PAGE_ESTIMATE_USD * len(poor))
        except BudgetExceeded as e:
            blocked = f"the vision model was skipped ({e})"
    texts: list[list[str]] = []
    if vlm is not None and not blocked:
        try:
            texts, cost = vlm.read_pages([_shrink(png, VLM_MAX_SIDE) for _, png, _ in poor])
            doc.cost_usd = round(doc.cost_usd + cost, 6)
        except (BudgetExceeded, ProviderError) as e:
            blocked = f"the vision model failed ({e})"
    for i, (page, _, problem) in enumerate(poor):
        lines = _vlm_lines(texts[i], page) if not blocked and i < len(texts) else []
        if lines:
            out[page.number] = page.model_copy(update={
                "strategy": "vlm", "lines": lines, "mean_confidence": VLM_LINE_CONFIDENCE, "low_quality": False,
                "strategy_reason": f"{problem}, read with the vision model ({vlm.name})",
            })  # fmt: skip
            continue
        why = blocked or "the vision model returned no text"
        out[page.number] = page.model_copy(update={
            "low_quality": True,
            "strategy_reason": f"{problem} and {why}: kept what was read, needs a human check",
        })  # fmt: skip
        doc.warnings.append(f"page {page.number}: low quality ({problem})")
    return out


# ---------- the router ----------


def read_document(
    data: bytes,
    filename: str,
    *,
    ocr: OCRPort | None,
    vlm: VLMPort | None = None,
    meter: CostMeter | None = None,
    max_pages: int = 200,
    on_page: Callable[[Page, float], None] | None = None,
) -> ParsedDoc:
    """Read every page with the cheapest reader that works. Raises DocumentReadError if it cannot."""
    mime = _mime_or_raise(data, filename)
    doc = ParsedDoc(filename=filename, file_type="pdf" if mime == "application/pdf" else "image")
    pages: dict[int, Page] = {}
    seconds: dict[int, float] = {}
    renders: dict[int, bytes] = {}  # page images of OCR pages, reused if the vision model reads them
    poor: list[tuple[Page, bytes, str]] = []

    def finish(page: Page, started: float) -> None:
        seconds[page.number] = time.perf_counter() - started
        reason = poor_reason(page)
        if reason:
            off = ocr is None and page.strategy == "ocr"
            problem = page.strategy_reason if off else f"OCR was poor ({reason})"
            poor.append((page, renders[page.number], problem))
            return
        pages[page.number] = page
        if on_page:
            on_page(page, seconds[page.number])

    if mime == "application/pdf":
        with _pdfium_lock:
            pdf = _open_pdf(data)
        try:
            count = len(pdf)
            if count == 0:
                raise DocumentReadError("empty", "the PDF has no pages")
            if count > max_pages:
                raise DocumentReadError("too_many_pages", f"the PDF has {count} pages, the limit is {max_pages}")
            for n in range(1, count + 1):
                started = time.perf_counter()
                with _pdfium_lock:
                    pdf_page = pdf[n - 1]
                    width, height = pdf_page.get_size()
                    lines, glyphs = _text_layer(pdf_page, n)
                    if glyphs < MIN_TEXT_CHARS:
                        renders[n] = _render(pdf_page, OCR_MAX_SIDE)
                if n in renders:
                    why = "no text layer" if glyphs == 0 else f"text layer has only {glyphs} characters"
                    page = _ocr_page(renders[n], n, width, height, ocr, why)
                else:
                    reason = f"text layer with {glyphs} characters, read exactly (no OCR needed)"
                    page = Page(number=n, width=width, height=height, strategy="text", strategy_reason=reason,
                                mean_confidence=1.0, lines=normalize(lines, width, height))  # fmt: skip
                finish(page, started)
        finally:
            with _pdfium_lock:
                pdf.close()
    else:
        started = time.perf_counter()
        img = _open_image(data, OCR_MAX_SIDE)
        renders[1] = _png(img)
        finish(_ocr_page(renders[1], 1, img.width, img.height, ocr, "image file"), started)

    if poor:
        started = time.perf_counter()
        escalated = _escalate(poor, vlm, meter, doc)
        share = (time.perf_counter() - started) / len(poor)
        for number, page in escalated.items():
            pages[number] = page
            if on_page:
                on_page(page, seconds[number] + share)

    doc.pages = [pages[n] for n in sorted(pages)]
    for page in doc.pages:
        doc.tables.extend(detect_tables(page))
    return doc
