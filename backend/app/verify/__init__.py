"""Verification: independent, plain-code checks on every extraction (no AI decides here).

    registry.py   the @register decorator and CheckInput / Outcome
    checks/       one small pure function per check (schema, arithmetic, evidence, business...)
    engine.py     run_checks() runs a doc type's enabled rules; decide() -> done | needs_review
    case.py       cross-document checks for a case (claim form vs policy vs invoices)
    catalog.py    catalog() for the rules editor, default_rules() seeded for every new org
    quotes.py     "is this quote on the page, and does it hold the value?"
    values.py     read values by path, numbers, dates, money formatting
"""
