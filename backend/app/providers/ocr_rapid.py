"""RapidOCRAdapter: free, local OCR (ONNX models on the CPU, no account) behind the OCRPort.

    page PNG
        │ 1. RapidOCR    → boxes (4 corner points), texts, scores (0..1)
        │ 2. angle       tilted text has sloped box tops → median slope = page angle
        │ 3. straighten  rotate every box by -angle around the page centre, so rows are level
        │ 4. layout      app.docai.layout: rows, reading order, wide gaps → separate Lines
        ▼
    OCRPage(width, height, lines with boxes in PIXELS, angle)   (the reader turns pixels into 0..1)

Why step 2-3 matter: on a scan tilted by 3 degrees, the right end of a row sits lower than its
left end. Without straightening, one printed row would fall apart into two rows of word soup.

The engine loads its models once per process (a few seconds), on first use, not at import, so
the API starts fast and tests that never OCR never pay for it.
"""

from __future__ import annotations

import io
import math
import threading
from functools import lru_cache
from statistics import median
from typing import Any

from app.docai.layout import Piece, build_lines
from app.ports import OCRPage

MIN_SCORE = 0.3  # RapidOCR drops boxes below 0.5 by default; we keep them and let the router judge


@lru_cache(maxsize=1)
def _engine() -> Any:
    from rapidocr import RapidOCR

    return RapidOCR(params={"Global.log_level": "critical", "Global.text_score": MIN_SCORE})


_lock = threading.Lock()  # one ONNX session shared by threads: run one page at a time


def estimate_angle(quads: list[list[tuple[float, float]]]) -> float:
    """Page angle in degrees (counter-clockwise) from the slope of each box's top edge.

    Each quad is [top-left, top-right, bottom-right, bottom-left]. Short boxes ("2") give noisy
    slopes, so only boxes at least 3x wider than tall count.
    """
    slopes = []
    for q in quads:
        (x1, y1), (x2, y2) = q[0], q[1]
        width, height = x2 - x1, abs(q[3][1] - q[0][1]) or 1
        if width > 3 * height:
            slopes.append(math.degrees(math.atan2(y2 - y1, width)))
    # image y points DOWN, so a top edge rising to the right (negative slope) = counter-clockwise
    return -median(slopes) if slopes else 0.0


def straighten(
    quads: list[list[tuple[float, float]]], angle: float, cx: float, cy: float
) -> list[tuple[float, float, float, float]]:
    """Rotate every box around the page centre so the text is level; return (left, top, right, bottom)."""
    t = math.radians(-angle)
    cos, sin = math.cos(t), math.sin(t)
    out = []
    for q in quads:
        pts = [(cx + (x - cx) * cos + (y - cy) * sin, cy - (x - cx) * sin + (y - cy) * cos) for x, y in q]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        out.append((min(xs), min(ys), max(xs), max(ys)))
    return out


class RapidOCRAdapter:
    name = "rapidocr"

    def read_image(self, png: bytes) -> OCRPage:
        from PIL import Image

        img = Image.open(io.BytesIO(png)).convert("RGB")
        width, height = img.size
        with _lock:
            result = _engine()(img)
        if result.boxes is None or not len(result.boxes):
            return OCRPage(width=width, height=height, lines=[])
        quads = [[(float(x), float(y)) for x, y in q] for q in result.boxes]
        angle = estimate_angle(quads)
        boxes = straighten(quads, angle, width / 2, height / 2)
        pieces = [
            Piece(text=t.strip(), left=b[0], top=b[1], right=b[2], bottom=b[3], confidence=float(s))
            for t, s, b in zip(result.txts, result.scores, boxes, strict=False)
            if t.strip()
        ]
        return OCRPage(width=width, height=height, lines=build_lines(pieces, 1, glyphs=False), angle=round(angle, 2))
