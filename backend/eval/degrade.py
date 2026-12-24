"""Turn a clean PDF into what an office scanner or a phone camera would give you (SYNTHETIC).

    clean PDF ──render──▶ page image ─┬─ scan : grey paper, tilt 0.5-3°, blur, dust, JPEG artefacts
                                      └─ photo: desk around the page, perspective, tilt, uneven light,
                                                blur, sensor noise, JPEG

Why: a text PDF has its words built in, so reading it is easy. Most real paperwork arrives as images,
where the words must be found by OCR. Scoring the same kinds of invoices in all three forms shows how
much accuracy the image path costs. Every effect takes its numbers from `rng`, so a seed gives the
same files every time.
"""

from __future__ import annotations

import io
import random

import numpy as np
import pypdfium2 as pdfium
from PIL import Image, ImageFilter

from eval.invoices import FIXED_DATE


def render(pdf_bytes: bytes, dpi: int, page: int = 0) -> Image.Image:
    """One PDF page as an RGB image."""
    doc = pdfium.PdfDocument(pdf_bytes)
    try:
        return doc[page].render(scale=dpi / 72).to_pil().convert("RGB")
    finally:
        doc.close()


def page_count(pdf_bytes: bytes) -> int:
    doc = pdfium.PdfDocument(pdf_bytes)
    try:
        return len(doc)
    finally:
        doc.close()


def _jpeg_roundtrip(img: Image.Image, quality: int) -> Image.Image:
    """Save and reload as JPEG: adds the blocky artefacts every scanner and camera leaves."""
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)
    return Image.open(io.BytesIO(buf.getvalue())).convert(img.mode)


def scan(page: Image.Image, rng: random.Random) -> tuple[Image.Image, float]:
    """Office scan of a rendered page. Returns the image and the tilt used (degrees)."""
    grey = page.convert("L")
    paper = 200 + rng.randint(0, 25)  # scanner paper is never pure white
    grey = grey.point(lambda v: paper + (v * (255 - paper)) // 255 if v > 128 else v // 2)
    angle = rng.choice((-1, 1)) * rng.uniform(0.5, 3.0)
    grey = grey.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=paper - 30)
    grey = grey.filter(ImageFilter.GaussianBlur(rng.uniform(0.3, 0.7)))
    px = grey.load()
    w, h = grey.size
    for _ in range(w * h // rng.randint(120, 260)):  # dust on the glass
        px[rng.randrange(w), rng.randrange(h)] = rng.choice((30, 80, 245))
    return _jpeg_roundtrip(grey, rng.randint(35, 65)), angle


def _perspective_coeffs(src: list[tuple[float, float]], dst: list[tuple[float, float]]) -> list[float]:
    """The 8 numbers Pillow needs to map each OUTPUT corner (dst) back to an INPUT corner (src)."""
    rows, rhs = [], []
    for (x, y), (u, v) in zip(dst, src, strict=True):
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        rhs += [u, v]
    return [float(c) for c in np.linalg.solve(np.array(rows, dtype=float), np.array(rhs, dtype=float))]


def photo(page: Image.Image, rng: random.Random) -> tuple[Image.Image, float]:
    """Phone photo of a printed page lying on a desk. Returns the image and the tilt used (degrees)."""
    w, h = page.size
    margin = int(0.08 * max(w, h))
    desk = tuple(rng.randint(60, 120) for _ in range(3))
    canvas = Image.new("RGB", (w + 2 * margin, h + 2 * margin), desk)
    canvas.paste(page, (margin, margin))
    cw, ch = canvas.size

    jitter = 0.035
    corners = [(0, 0), (cw, 0), (cw, ch), (0, ch)]
    moved = [(x + rng.uniform(-jitter, jitter) * cw, y + rng.uniform(-jitter, jitter) * ch) for x, y in corners]
    canvas = canvas.transform(
        (cw, ch),
        Image.Transform.PERSPECTIVE,
        _perspective_coeffs(corners, moved),
        resample=Image.Resampling.BICUBIC,
        fillcolor=desk,
    )
    angle = rng.choice((-1, 1)) * rng.uniform(1.0, 5.0)
    canvas = canvas.rotate(angle, resample=Image.Resampling.BICUBIC, expand=False, fillcolor=desk)

    # Uneven light: a brightness ramp in a random direction, darker towards one side.
    arr = np.asarray(canvas, dtype=np.float32)
    yy, xx = np.mgrid[0:ch, 0:cw].astype(np.float32)
    theta = rng.uniform(0, 2 * np.pi)
    ramp = (np.cos(theta) * xx / cw + np.sin(theta) * yy / ch + 1) / 2  # 0..1 across the photo
    light = rng.uniform(0.6, 0.8) + rng.uniform(0.25, 0.4) * ramp
    warm = np.array([1.0, 0.97, 0.9], dtype=np.float32)  # indoor light is yellowish
    arr = arr * light[..., None] * warm
    noise = np.random.default_rng(rng.randint(0, 2**32 - 1)).normal(0, rng.uniform(3, 7), arr.shape)
    arr = np.clip(arr + noise, 0, 255).astype(np.uint8)
    out = Image.fromarray(arr, "RGB").filter(ImageFilter.GaussianBlur(rng.uniform(0.6, 1.2)))
    return _jpeg_roundtrip(out, rng.randint(55, 75)), angle


def image_pdf(images: list[Image.Image], dpi: int) -> bytes:
    """Pages as an image-only PDF (no text layer), like most scanners produce."""
    buf = io.BytesIO()
    first, rest = images[0], images[1:]
    first.save(
        buf,
        "PDF",
        resolution=dpi,
        save_all=True,
        append_images=rest,
        creationDate=FIXED_DATE.utctimetuple(),
        modDate=FIXED_DATE.utctimetuple(),
        title="SYNTHETIC scanned document",
    )
    return buf.getvalue()


def image_bytes(img: Image.Image, fmt: str) -> bytes:
    buf = io.BytesIO()
    if fmt == "JPEG":
        img.save(buf, "JPEG", quality=85)
    else:
        img.save(buf, "PNG", optimize=True)
    return buf.getvalue()
