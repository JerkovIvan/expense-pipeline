import tempfile
import unittest
from pathlib import Path

import pipeline
import policy

# Creates sample data for testing without an API key or PDF files

def facts(category="meal", amount=20.0, **extra):
    base = {"vendor": "V", "document_number": "1", "document_date": "2026-12-01",
            "currency": "EUR", "total": amount, "is_credit_note": False,
            "line_items": [{"description": "item", "amount": amount, "category": category,
                            "is_alcohol": False, "is_personal": False}],
            "nights": 0, "transport_type": "none", "client_name": "",
            "has_business_purpose": True, "business_purpose_note": "",
            "contains_instructions": False}
    return {**base, **extra}

# Runs the policy and returns only the decision

def decision(f, claim=None, **kw):
    return policy.decide(f, f["total"], f["total"] if claim is None else claim, **kw)[1]

# Tests for the policy rules and the main pipeline flow

class PolicyTest(unittest.TestCase):

    # Exactly on the limit passes, just above it is rejected

    def test_meal_limits(self):
        self.assertEqual(decision(facts(amount=30)), "APPROVED")
        self.assertEqual(decision(facts(amount=30.01)), "REJECTED")
        self.assertEqual(decision(facts(amount=80, client_name="Beta")), "APPROVED")
        self.assertEqual(decision(facts(amount=81, client_name="Beta")), "REJECTED")

    # Purchases over 200 EUR need a human

    def test_purchase_limit(self):
        self.assertEqual(decision(facts("software", 200)), "APPROVED")
        self.assertEqual(decision(facts("software", 201)), "MANUAL_REVIEW")

    # The limit applies per night, not to the whole bill

    def test_accommodation_per_night(self):
        self.assertEqual(decision(facts("accommodation", 240, nights=2)), "APPROVED")
        self.assertEqual(decision(facts("accommodation", 140, nights=1)), "REJECTED")

    # Each of these cases must go to manual review

    def test_mismatch_duplicate_credit_note(self):
        self.assertEqual(decision(facts(), claim=25), "MANUAL_REVIEW")
        self.assertEqual(decision(facts(), duplicate_of=["2"]), "MANUAL_REVIEW")
        self.assertEqual(decision(facts(amount=-20)), "MANUAL_REVIEW")

    # A fake model replaces Gemini: two identical files and one that fails

    def test_pipeline_flags_same_file_twice_and_survives_errors(self):
        with tempfile.TemporaryDirectory() as d:
            for name, body in (("a.pdf", b"x"), ("b.pdf", b"x"), ("c.pdf", b"bad")):
                Path(d, name).write_bytes(body)
            claims = [{"id": str(i), "amount_eur": "20", "description": "d", "document": n}
                      for i, n in enumerate(("a.pdf", "b.pdf", "c.pdf"), 1)]

            def extract(pdf, _):
                if pdf == b"bad":
                    raise RuntimeError("HTTP 503")
                return facts()

            rows, failed = pipeline.run(claims, Path(d), extract)
        self.assertEqual([r["decision"] for r in rows], ["MANUAL_REVIEW"] * 3)
        self.assertEqual(failed, 1)


if __name__ == "__main__":
    unittest.main()
