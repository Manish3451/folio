"""Typed parsing and the "does the quote hold the value" check."""

from __future__ import annotations

import pytest

from app.docai.values import parse, supports, to_date, to_money
from app.domain.schema import FieldSpec


@pytest.mark.parametrize(
    ("text", "iso"),
    [
        ("2026-12-02", "2026-12-02"),
        ("12/02/2026", "2026-12-02"),
        ("02.12.2026", "2026-12-02"),
        ("Issued 02 Dec 2026", "2026-12-02"),
        ("December 2, 2026", "2026-12-02"),
        ("2nd December 2026", "2026-12-02"),
        ("25/12/2026", "2026-12-25"),
        ("Dec. 2, 26", None),
        ("2-Dec-2026", "2026-12-02"),
        ("31/02/2026", None),
    ],
)
def test_dates_in_many_formats(text, iso):
    assert to_date(text) == iso


@pytest.mark.parametrize(
    ("text", "amount"),
    [
        ("$1,690.20", 1690.2),
        ("Total due (USD) 1,690.20", 1690.2),
        ("Tax 8% 125.20", 125.2),
        ("EUR1500.23", 1500.23),
        ("1.234,56", 1234.56),
        ("Due 12/30/2026: 75.00", 75.0),
        ("(8%)", None),
        ("2.100.00", 2100.0),
    ],
)
def test_money(text, amount):
    assert to_money(text) == amount


def test_percent_fields_need_a_percent_sign():
    rate = FieldSpec(name="tax_rate", type="number")
    assert parse(rate, "(8.25%)") == 8.25
    assert parse(rate, "125.20") is None


def test_ids_must_match_exactly_text_by_words():
    text = FieldSpec(name="invoice_number")
    assert supports(text, "KOS-20431", "Invoice No: KOS 20431") is None
    assert supports(text, "KOS-20432", "Invoice No: KOS-20431") == "KOS-20432 is not in the quote"
    name = FieldSpec(name="buyer_name")
    assert supports(name, "Harbor & Pine Distribution", "Bill To: Harbor & Pine Distribution") is None
    assert supports(name, "Acme Holdings", "Bill To: Harbor & Pine Distribution").startswith("only 0/2 words")


def test_numbers_dates_booleans_must_appear_in_the_quote():
    money = FieldSpec(name="total", type="money")
    assert supports(money, 1690.2, "Total $1,690.20") is None
    assert supports(money, 1600.0, "Total $1,690.20") == "1600 does not appear in the quote"
    when = FieldSpec(name="d", type="date")
    assert supports(when, "2026-12-02", "Issued 02 Dec 2026") is None
    assert supports(when, "2026-12-03", "Issued 02 Dec 2026") is not None
    flag = FieldSpec(name="signed", type="boolean")
    assert supports(flag, True, "Signed: yes") is None and supports(flag, True, "Signed:") is not None
