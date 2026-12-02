from datetime import date
from decimal import Decimal
import unittest

from app.services.payment_reminder_template import build_payment_reminder


class PaymentReminderTemplateTests(unittest.TestCase):
    def test_all_stages(self):
        for stage in ("upcoming", "today", "overdue"):
            with self.subTest(stage=stage):
                result = build_payment_reminder(date(2026, 12, 1), Decimal("1250.50"), stage, "Example Legal")
                self.assertEqual(result["sender_name"], "Example Legal")
                for key in ("text", "html"):
                    self.assertIn("INR 1,250.50", result[key])
                    self.assertIn("01 December 2026", result[key])
                    self.assertIn("Example Legal", result[key])
                    self.assertIn("stop receiving", result[key])
                    self.assertIn("Sent via DocsBee.", result[key])
                    self.assertNotIn("VoiceDocs", result[key])

    def test_organization_is_escaped_in_html(self):
        result = build_payment_reminder(date(2026, 12, 1), "10", "today", "<Legal & Co>")
        self.assertIn("&lt;Legal &amp; Co&gt;", result["html"])
        self.assertNotIn("<Legal & Co>", result["html"])

    def test_blank_organization_rejected(self):
        with self.assertRaises(ValueError):
            build_payment_reminder(date(2026, 12, 1), "10", "today", "   ")
