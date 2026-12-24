"""Every document check, one small pure function each. Importing this package registers them all.

structure.py   schema, required          is the JSON complete and well formed?
arithmetic.py  line_items_sum, sum_fields do the numbers add up?
evidence.py    evidence_quote            is every value proven by a quote on its page?
confidence.py  min_confidence            was it read clearly enough to trust?
business.py    duplicate, dates, lists,  the organisation's own rules
               limits, patterns
"""

from app.verify.checks import arithmetic, business, confidence, evidence, structure

__all__ = ["arithmetic", "business", "confidence", "evidence", "structure"]
