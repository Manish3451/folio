"""Was it read clearly enough to trust? Two different doubts, two review reasons:

    "low confidence"    a required field's extractor confidence < min (0.8), or the OCR confidence of
                        the line it came from < ocr_min (0.5)
    "low quality page"  any value read from a page the reader marked low quality (poor OCR and no
                        better reader was allowed), so a person looks at that page

A field can be right and still be doubtful; this check does not judge the value, only how sure we are.
"""

from __future__ import annotations

from app.verify.registry import CheckInput, Outcome, fields_param, number_param, register
from app.verify.values import is_missing


def _low_quality_pages(c: CheckInput) -> set[int]:
    return c.ctx.low_quality_pages | {p.number for p in c.doc.pages if p.low_quality}


def _required_paths(c: CheckInput) -> set[str]:
    return set(c.params.get("fields") or c.schema.required_fields)


@register(
    "min_confidence",
    kind="confidence",
    reason="low confidence",
    title="Confident enough to trust",
    description="Required fields were read with enough confidence, and no value comes from a low-quality page.",
    params={
        "min": number_param("Minimum field confidence", "Extractor confidence, 0 to 1.", 0.8, 0),
        "ocr_min": number_param("Minimum OCR confidence", "OCR confidence of the quoted line, 0 to 1.", 0.5, 0),
        "fields": fields_param("Fields to check (empty = the schema's required fields).", []),
    },
)
def min_confidence(c: CheckInput) -> list[Outcome]:
    minimum = float(c.params.get("min", 0.8))
    ocr_min = float(c.params.get("ocr_min", 0.5))
    required = _required_paths(c)
    present = [f for f in c.extraction.fields if not is_missing(f.value) and f.source != "human"]
    out: list[Outcome] = []

    unsure = []
    for f in present:
        if f.path not in required:
            continue
        ocr = f.evidence.ocr_confidence if f.evidence else 1.0
        if f.confidence < minimum:
            unsure.append((f.path, f"{f.path} {f.confidence:.2f} < {minimum:.2f}"))
        elif ocr < ocr_min:
            unsure.append((f.path, f"{f.path} OCR {ocr:.2f} < {ocr_min:.2f}"))
    if unsure:
        text = ", ".join(why for _, why in unsure)
        out.append(Outcome("fail", f"Low confidence on required fields: {text}.", [p for p, _ in unsure]))

    bad_pages = _low_quality_pages(c)
    on_bad = [f for f in present if f.evidence and f.evidence.page in bad_pages]
    if on_bad:
        numbers = sorted({f.evidence.page for f in on_bad if f.evidence})
        pages = ("pages " if len(numbers) > 1 else "page ") + ", ".join(str(p) for p in numbers)
        out.append(
            Outcome(
                "fail",
                f"{len(on_bad)} values come from low-quality {pages}; a person should look at it.",
                [f.path for f in on_bad],
                reason="low quality page",
            )
        )

    if out:
        return out
    checked = sum(f.path in required for f in present)
    return [Outcome("pass", f"{checked} required fields read with confidence >= {minimum:.2f}, no low-quality pages.")]
