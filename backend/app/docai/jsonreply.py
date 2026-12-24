"""Read a JSON object out of a model's reply, and build the page-marked text models are shown.

Models in JSON mode still sometimes wrap the object in ```json fences or add a sentence, so we
take the outermost {...}. A reply with no object raises ValueError, which callers turn into a
warning and fall back to the free result.
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.domain.parsed import ParsedDoc

_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)
MAX_DOC_CHARS = 30_000  # about 8k tokens: enough for a few pages, keeps a paid call small


def parse_json(text: str) -> dict[str, Any]:
    m = _FENCE.search(text)
    if m:
        text = m.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError(f"no JSON object in the reply: {text[:120]!r}")
    data = json.loads(text[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("the reply is not a JSON object")
    return data


def page_text(doc: ParsedDoc, limit: int = MAX_DOC_CHARS) -> str:
    """The document as '--- page N ---' blocks, so a model can say which page a quote is on."""
    text = "\n".join(f"--- page {p.number} ---\n{p.text}" for p in doc.pages)
    return text[:limit]
