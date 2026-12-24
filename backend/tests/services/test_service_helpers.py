"""Small pure helpers: cursors, field paths, webhook signatures, page messages, percentiles."""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime

import pytest

from app.domain.parsed import Page
from app.pipeline.stages import page_message
from app.repositories.base import BadCursor, decode_cursor, encode_cursor
from app.services.analytics import _percentile
from app.services.errors import Unprocessable
from app.services.review import set_path
from app.services.webhooks import sign, verify_signature


def test_cursor_round_trip_and_garbage() -> None:
    at, row = datetime(2026, 12, 24, 9, 30, tzinfo=UTC), uuid.uuid4()
    assert decode_cursor(encode_cursor(at, row)) == (at, row)
    with pytest.raises(BadCursor):
        decode_cursor("not-a-cursor")


def test_set_path_writes_nested_values() -> None:
    data: dict = {"total": 1, "line_items": [{"amount": 5}]}
    set_path(data, "total", 2)
    set_path(data, "line_items[0].amount", 7)
    set_path(data, "line_items[2].amount", 9)
    assert data == {"total": 2, "line_items": [{"amount": 7}, {}, {"amount": 9}]}
    with pytest.raises(Unprocessable):
        set_path(data, "line items", 1)


def test_signature_format_and_replay_window() -> None:
    body = b'{"event":"document.done"}'
    header = sign("whsec_x", body, 1_700_000_000)
    assert header.startswith("t=1700000000,v1=") and len(header.split("v1=")[1]) == 64
    assert not verify_signature("whsec_x", body, header)  # far too old: a replay
    fresh = sign("whsec_x", body)
    assert verify_signature("whsec_x", body, fresh)
    assert not verify_signature("whsec_x", body + b" ", fresh)
    assert not verify_signature("whsec_x", body, f"t={int(time.time())},v1=deadbeef")


def test_page_message_reads_like_a_sentence() -> None:
    page = Page(
        number=3,
        width=1,
        height=1,
        strategy="ocr",
        mean_confidence=0.41,
        low_quality=True,
        strategy_reason="38% low lines, vision model is off",
    )
    assert page_message(page) == (
        "Page 3 OCR: mean confidence 0.41, 38% low lines, vision model is off, page marked low quality"
    )
    assert page_message(Page(number=1, width=1, height=1)) == "Page 1 plain text"


def test_percentile_nearest_rank() -> None:
    assert _percentile([], 0.95) is None
    assert _percentile([1.0, 2.0, 3.0, 4.0], 0.5) == 2.0
    assert _percentile([float(i) for i in range(1, 101)], 0.95) == 95.0
