"""Schema-driven extraction: ParsedDoc + DocSchema ─▶ JSON shaped like the schema, with proof for every value.

    extract(doc, TEMPLATES["invoice"], pipeline="rules+llm", llm=...)
      1. tables       header row found by column labels ─▶ one value per cell ("line_items[2].amount")
      2. label rules  for each other field, in the order of how sure each match is:
                        "Invoice No: A123"            same line, label + ":"            quality 1.00
                        "Invoice No:"   "A123"         value to the right, same row      0.97
                        "Invoice A123"                 same line, no separator           0.93
                        "Bill To:" / next row "Acme"   value under the label             0.90
                        big name at the top of page 1  letterhead (FieldSpec.letterhead) 0.85
      3. LLM          (pipeline with "llm" and an LLMPort) fills ONLY the fields still missing,
                      answering {value, quote, page}
      4. quote check  the quote must be on that page AND hold the value (values.supports),
                      else the value goes to `dropped` with the reason
      4b. currency   a "currency" field without a label is read from the code before an amount
      5. validate     data ─▶ the Pydantic model from schema_tools ─▶ valid / validation_errors

    confidence = match quality × the lowest OCR confidence of the lines used (1.0 for a text layer);
                 a value on a low-quality page is capped at 0.5, so it always goes to a person.

"Longest label wins": the line "Total before tax 1,565.00" starts with "total" (total) and with
"total before tax" (subtotal); the longer label is the more specific one, so only subtotal reads it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from app.docai.jsonreply import page_text, parse_json
from app.docai.layout import same_row, x_overlap
from app.docai.schema_tools import build_model
from app.docai.tables import read_receipt_items, read_table
from app.docai.values import coerce, label_pattern, norm, parse, supports
from app.domain.extraction import DroppedValue, Evidence, ExtractedField, ExtractionResult, FieldSource, Pipeline
from app.domain.parsed import Box, Line, Page, ParsedDoc
from app.domain.schema import DocSchema, FieldSpec
from app.ports import BudgetExceeded, CostMeter, LLMPort, ProviderError

Q_COLON, Q_NEIGHBOUR, Q_MIDLINE, Q_INLINE, Q_BELOW, Q_LETTERHEAD, Q_CELL, Q_LLM = (
    1.0, 0.97, 0.95, 0.93, 0.9, 0.85, 0.97, 0.85)  # fmt: skip
LOW_QUALITY_CAP = 0.5
NEIGHBOUR_MAX_GAP = 0.75  # a value further right than this share of the page width belongs to another column
BELOW_MAX_GAP = 2.5  # line heights between a label and the value under it
LETTERHEAD_TOP = 0.3  # the letterhead sits in the top 30% of page 1
MAX_TEXT_VALUE = 200
LLM_ESTIMATE_USD = 0.005  # a high guess for one extraction call, only used to refuse early

LLM_SYSTEM = """You extract fields from a business document. For each field return the value AND the exact
text you read it from, copied character for character from the document (a short phrase or the whole line),
and the page number it is on. If a field is not in the document, return null for it. Do not guess.
Formats: money and numbers as plain numbers (1690.2), dates as YYYY-MM-DD, booleans as true/false.
Reply with JSON only: {"fields": {"<name>": {"value": <value>, "quote": "<exact text>", "page": <n>} or null}}"""

LineKey = tuple[int, int]  # (page, line number)


@dataclass
class _Candidate:
    value: Any
    lines: list[Line]  # every line used (label and value), for the box
    quote_lines: list[Line]  # consecutive lines whose text is the quote
    quality: float

    @property
    def order(self) -> tuple[float, int, int]:
        return (-self.quality, self.lines[0].page, self.lines[0].number)


@dataclass
class _Labels:
    """Every label of the schema's scalar fields, as compiled patterns."""

    by_field: dict[str, list[tuple[str, re.Pattern[str]]]] = field(default_factory=dict)

    @classmethod
    def of(cls, schema: DocSchema) -> _Labels:
        out = cls()
        for spec in schema.fields:
            if spec.type == "table":
                continue
            labels = spec.labels or [spec.name.replace("_", " ")]
            out.by_field[spec.name] = sorted(
                ((lb, re.compile(r"\s*" + label_pattern(lb), re.I)) for lb in labels), key=lambda t: -len(t[0])
            )
        return out

    def longest_at_start(self, text: str) -> int:
        """Length of the longest label of ANY field that the text starts with."""
        best = 0
        for labels in self.by_field.values():
            for lb, pat in labels:
                if len(lb) > best and pat.match(text):
                    best = len(lb)
        return best

    def is_label_line(self, text: str) -> bool:
        """The line is only a label ("Vendor", "Invoice No:"), or a label followed by a colon."""
        t = text.strip()
        for labels in self.by_field.values():
            for _, pat in labels:
                m = pat.match(t)
                if m and (re.fullmatch(r"[\s:#.]*", t[m.end() :]) or re.match(r"\s*[:#]", t[m.end() :])):
                    return True
        return False

    def cut_at_next(self, rest: str, own: str) -> str:
        """'A123 Date: 12/02/2026' → 'A123': OCR can merge two label: value pairs into one line."""
        cut = len(rest)
        for name, labels in self.by_field.items():
            if name == own:
                continue
            for _, pat in labels:
                m = re.search(r"(?<=\s)" + pat.pattern.removeprefix(r"\s*") + r"\s*[:#]", rest, re.I)
                if m:
                    cut = min(cut, m.start())
        return rest[:cut].strip()


# ---------- evidence ----------


def _union(lines: list[Line]) -> Box | None:
    boxes = [ln.box for ln in lines if ln.box is not None]
    if not boxes:
        return None
    box = boxes[0]
    for b in boxes[1:]:
        box = box.union(b)
    return box


def evidence_for(lines: list[Line], quote: str) -> Evidence:
    return Evidence(
        page=lines[0].page,
        box=_union(lines),
        quote=quote,
        line_numbers=sorted({ln.number for ln in lines}),
        ocr_confidence=min(ln.confidence for ln in lines),
    )


def locate(page: Page, quote: str) -> list[Line] | None:
    """The consecutive lines of `page` that hold `quote` (spacing and case ignored), or None."""
    q = norm(quote)
    if not q:
        return None
    for line in page.lines:
        if q in norm(line.text):
            return [line]
    for size in range(2, 7):  # a quote spanning a few lines, read in order
        for i in range(len(page.lines) - size + 1):
            window = page.lines[i : i + size]
            if q in norm(" ".join(ln.text for ln in window)):
                return window
    return None


def _quote(lines: list[Line]) -> str:
    return " ".join(ln.text for ln in lines)


# ---------- 2. label rules ----------


def _valid(spec: FieldSpec, value: Any) -> bool:
    if value is None:
        return False
    if spec.type == "text":
        if len(value) > MAX_TEXT_VALUE:
            return False
        if spec.name.endswith(("_number", "_id", "_no")) and not re.search(r"\d", value):
            return False  # "INVOICE" under a title is not an invoice number
    return True


def _neighbour(page: Page, line: Line, skip: set[LineKey], labels: _Labels) -> Line | None:
    """The nearest line to the right on the same row, if it is close enough and not itself a label."""
    if line.box is None:
        return None
    right = [
        ln for ln in page.lines
        if (ln.page, ln.number) not in skip and ln.box is not None and same_row(ln, line)
        and ln.box.left >= line.box.right - 0.005 and ln.box.left - line.box.right < NEIGHBOUR_MAX_GAP
    ]  # fmt: skip
    if not right:
        return None
    nearest = min(right, key=lambda ln: ln.box.left if ln.box else 1.0)
    return None if labels.is_label_line(nearest.text) else nearest


def _below(page: Page, line: Line, skip: set[LineKey], labels: _Labels) -> Line | None:
    """The line right under a label, overlapping it horizontally."""
    if line.box is None:
        index = page.lines.index(line)
        nxt = page.lines[index + 1] if index + 1 < len(page.lines) else None
        return nxt if nxt is not None and not labels.is_label_line(nxt.text) else None
    box, height = line.box, line.box.bottom - line.box.top
    under = [
        ln for ln in page.lines
        if (ln.page, ln.number) not in skip and ln.box is not None and not same_row(ln, line)
        and ln.box.top >= box.top + height / 2 and ln.box.top - box.bottom < BELOW_MAX_GAP * height
        and x_overlap(ln.box, box) > 0
    ]  # fmt: skip
    if not under:
        return None
    nearest = min(under, key=lambda ln: ln.box.top if ln.box else 1.0)
    return None if labels.is_label_line(nearest.text) else nearest


def _candidates(doc: ParsedDoc, spec: FieldSpec, labels: _Labels, skip: set[LineKey]) -> list[_Candidate]:
    out: list[_Candidate] = []
    own = labels.by_field[spec.name]
    for page in doc.pages:
        for line in page.lines:
            if (line.page, line.number) in skip:
                continue
            text = line.text
            match = next(((lb, m) for lb, pat in own if (m := pat.match(text))), None)
            if match is None:
                for _, pat in own:  # "... Total: 1,690.20" in the middle of a merged OCR line
                    m = re.search(r"(?<=\s)" + pat.pattern.removeprefix(r"\s*") + r"\s*[:#]\s*(.+)$", text, re.I)
                    if m:
                        value = parse(spec, labels.cut_at_next(m.group(1), spec.name))
                        if _valid(spec, value):
                            out.append(_Candidate(value, [line], [line], Q_MIDLINE))
                        break
                continue
            label, m = match
            if labels.longest_at_start(text) > len(label):
                continue  # a longer label of another field fits this line better
            after = text[m.end() :]
            sep = re.match(r"\s*[:#]\s*|\s*-\s+|\s*\.\s+|\s*", after)
            rest = labels.cut_at_next(after[sep.end() if sep else 0 :], spec.name)
            if rest:
                value = parse(spec, rest)
                if _valid(spec, value):
                    quality = Q_COLON if sep and re.search(r"[:#]", sep.group()) else Q_INLINE
                    out.append(_Candidate(value, [line], [line], quality))
                    continue
            for finder, quality in ((_neighbour, Q_NEIGHBOUR), (_below, Q_BELOW)):
                other = finder(page, line, skip, labels)
                if other is None:
                    continue
                value = parse(spec, other.text)
                if _valid(spec, value):
                    adjacent = other.number == line.number + 1
                    out.append(_Candidate(value, [line, other], [line, other] if adjacent else [other], quality))
                    break
    return out


def _strip_all(text: str, patterns: list[str]) -> str:
    for p in patterns:
        text = re.sub(r"(?<![a-z0-9])" + p, " ", text)
    return text


def _letterhead(doc: ParsedDoc, schema: DocSchema, labels: _Labels, skip: set[LineKey]) -> _Candidate | None:
    """The biggest name near the top of page 1 that is not a title, a label, an address or a number."""
    if not doc.pages:
        return None
    page = doc.pages[0]
    titles = [label_pattern(k) for k in [*schema.keywords, schema.title, schema.doc_type.replace("_", " ")]]
    options = []
    for line in page.lines:
        if (line.page, line.number) in skip:
            continue
        if line.box is not None and line.box.top > LETTERHEAD_TOP:
            continue
        if line.box is None and line.number > 5:
            continue
        name = re.split(r"\s{2,}|\s*\|\s*", line.text.strip())[0].strip()
        t = norm(name)
        letters = sum(c.isalpha() for c in t)
        if letters < 3 or sum(c.isdigit() for c in t) > 0.2 * len(t) or re.search(r"@|www\.|https?:", t):
            continue
        if len(re.sub(r"[^a-z]", "", _strip_all(t, titles))) < 3 or labels.longest_at_start(name):
            continue  # only title words ("RECEIPT / INVOICE"), or a label
        if re.search(r"\bsynthetic\b|\bsample\b|not a real|\bpage \d", t):
            continue  # stamps and page headers
        height = line.box.bottom - line.box.top if line.box else 0.0
        options.append((height, -(line.box.top if line.box else line.number), name, line))
    if not options:
        return None
    _, _, name, line = max(options, key=lambda o: (round(o[0], 3), o[1]))
    return _Candidate(name, [line], [line], Q_LETTERHEAD)


ISO_CURRENCIES = ("USD", "EUR", "GBP", "INR", "CAD", "AUD", "NZD", "CHF", "JPY", "CNY", "SGD", "AED", "ZAR", "SEK")


def _currency_from_amounts(doc: ParsedDoc, schema: DocSchema, found: dict[str, ExtractedField]) -> _Candidate | None:
    """A field named "currency" with no label of its own: the ISO code printed in front of an amount
    ("Total  USD 1,690.20"). A bare "$" is not used: it is several currencies."""
    for spec in schema.fields:
        got = found.get(spec.name)
        if spec.type != "money" or got is None or got.evidence is None:
            continue
        page = doc.page(got.evidence.page)
        lines = [ln for ln in page.lines if ln.number in got.evidence.line_numbers] if page else []
        for line in lines:
            m = re.search(r"\b(" + "|".join(ISO_CURRENCIES) + r")\b", line.text)
            if m:
                return _Candidate(m.group(1), [line], [line], Q_INLINE)
    return None


# ---------- 3. LLM for what the rules missed ----------


def _llm_fill(
    doc: ParsedDoc, specs: list[FieldSpec], llm: LLMPort, result: ExtractionResult
) -> dict[str, ExtractedField]:
    fields = "\n".join(f"- {s.name} ({s.type}): {s.description or s.name.replace('_', ' ')}" for s in specs)
    reply = llm.complete_json(LLM_SYSTEM, f"Fields:\n{fields}\n\nDocument:\n<<<\n{page_text(doc)}\n>>>")
    result.cost_usd = round(result.cost_usd + reply.cost_usd, 6)
    proposed = parse_json(reply.text).get("fields") or {}
    found: dict[str, ExtractedField] = {}
    for spec in specs:
        item = proposed.get(spec.name)
        if not isinstance(item, dict):
            continue
        value, quote = coerce(spec, item.get("value")), str(item.get("quote") or "")
        if value is None:
            continue
        page_no = item.get("page")
        pages = [p for p in doc.pages if p.number == page_no] or doc.pages
        lines = next((got for p in pages if (got := locate(p, quote))), None)
        if lines is None:
            where = f"page {page_no}" if isinstance(page_no, int) else "the document"
            result.dropped.append(DroppedValue(path=spec.name, value=value, quote=quote,
                                               reason=f"quote not found on {where}"))  # fmt: skip
            continue
        problem = supports(spec, value, quote)
        if problem:
            result.dropped.append(DroppedValue(path=spec.name, value=value, quote=quote,
                                               reason=f"quote does not support the value: {problem}"))  # fmt: skip
            continue
        found[spec.name] = _field(doc, spec.name, value, lines, _quote(lines), Q_LLM, "llm")
    return found


# ---------- putting it together ----------


def _field(
    doc: ParsedDoc, path: str, value: Any, lines: list[Line], quote: str, quality: float, source: FieldSource
) -> ExtractedField:
    ev = evidence_for(lines, quote)
    confidence = round(quality * ev.ocr_confidence, 3)
    page = doc.page(ev.page)
    if page is not None and page.low_quality:
        confidence = min(confidence, LOW_QUALITY_CAP)
    return ExtractedField(path=path, value=value, confidence=confidence, evidence=ev, source=source)


def _keep(
    doc: ParsedDoc, spec: FieldSpec, path: str, cand: _Candidate, source: FieldSource, result: ExtractionResult
) -> ExtractedField | None:
    quote = _quote(cand.quote_lines)
    problem = supports(spec, cand.value, quote)
    if problem:
        result.dropped.append(DroppedValue(path=path, value=cand.value, quote=quote, reason=problem))
        return None
    return _field(doc, path, cand.value, cand.lines, quote, cand.quality, source)


def _tables(doc: ParsedDoc, spec: FieldSpec, stop: list[str], result: ExtractionResult, used: set[LineKey]):
    rows: list[dict[str, Any]] = []
    fields: list[ExtractedField] = []
    for page in doc.pages:
        table = read_table(page, spec.columns, stop) or read_receipt_items(page, spec.columns)
        if table is None:
            continue
        used.update((ln.page, ln.number) for ln in table.lines)
        for cells in table.rows:
            row: dict[str, Any] = {c.name: None for c in spec.columns}
            row_fields = []
            for col in spec.columns:
                lines = cells.get(col.name)
                if not lines:
                    continue
                value = parse(col, " ".join(ln.text for ln in lines))
                if value is None:
                    continue
                path = f"{spec.name}[{len(rows)}].{col.name}"
                kept = _keep(doc, col, path, _Candidate(value, lines, lines, Q_CELL), "table", result)
                if kept is not None:
                    row[col.name] = value
                    row_fields.append(kept)
            if row_fields:
                rows.append(row)
                fields += row_fields
    return rows, fields


def extract(
    doc: ParsedDoc,
    schema: DocSchema,
    *,
    pipeline: Pipeline = "rules",
    llm: LLMPort | None = None,
    meter: CostMeter | None = None,
) -> ExtractionResult:
    result = ExtractionResult(doc_type=schema.doc_type, schema_version=schema.version, pipeline=pipeline)
    labels = _Labels.of(schema)
    stop = [lb for spec_labels in labels.by_field.values() for lb, _ in spec_labels]
    used: set[LineKey] = set()  # table lines are never read as label: value pairs
    found: dict[str, ExtractedField] = {}
    data: dict[str, Any] = {}

    for spec in schema.fields:
        if spec.type == "table":
            data[spec.name], cells = _tables(doc, spec, stop, result, used)
            result.fields += cells
    for spec in schema.fields:
        if spec.type == "table":
            continue
        for cand in sorted(_candidates(doc, spec, labels, used), key=lambda c: c.order):
            kept = _keep(doc, spec, spec.name, cand, "rules", result)
            if kept is not None:
                found[spec.name] = kept
                break
    evidence_lines = {(f.evidence.page, n) for f in found.values() if f.evidence for n in f.evidence.line_numbers}
    for spec in schema.fields:
        if spec.letterhead and spec.name not in found:
            cand = _letterhead(doc, schema, labels, used | evidence_lines)
            kept = _keep(doc, spec, spec.name, cand, "rules", result) if cand else None
            if kept is not None:
                found[spec.name] = kept

    currency = schema.field("currency")
    if currency is not None and currency.type == "text" and "currency" not in found:
        cand = _currency_from_amounts(doc, schema, found)
        kept = _keep(doc, currency, "currency", cand, "rules", result) if cand else None
        if kept is not None:
            found["currency"] = kept

    missing = [s for s in schema.fields if s.type != "table" and s.name not in found]
    if missing and llm is not None and "llm" in pipeline:
        try:
            if meter is not None:
                meter.ensure(LLM_ESTIMATE_USD)
            found |= _llm_fill(doc, missing, llm, result)
        except (BudgetExceeded, ProviderError, ValueError) as e:
            result.warnings.append(f"the model could not fill the missing fields: {e}")

    for spec in schema.fields:
        if spec.type != "table":
            data[spec.name] = found[spec.name].value if spec.name in found else None
            if spec.name in found:
                result.fields.append(found[spec.name])
    result.fields.sort(key=lambda f: [s.name for s in schema.fields].index(f.path.split("[")[0]))
    result.data = data
    low = [p.number for p in doc.pages if p.low_quality]
    if low:
        result.warnings.append(f"pages {low} were read with low quality: their values need a human check")
    try:
        build_model(schema).model_validate(data)
        result.valid = True
    except ValidationError as e:
        result.validation_errors = [f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors()]
    return result
