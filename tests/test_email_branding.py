from app.services.email_branding import LOGO_BYTES, LOGO_DATA_URI, delivery_html
from app.services.payment_reminder_template import build_payment_reminder


def test_docsbee_logo_payment_email():
    assert LOGO_BYTES.startswith(b"\x89PNG\r\n\x1a\n")
    receipt = delivery_html("Payment receipt\n\nSent via DocsBee.")
    assert 'src="cid:docsbee-logo"' in receipt
    assert "Payment receipt" in receipt
    reminder = build_payment_reminder("2026-12-02", 100, "today", "Test & Associates")
    assert LOGO_DATA_URI in reminder["html"]
    html = delivery_html(reminder["text"], reminder["html"])
    assert 'src="cid:docsbee-logo"' in html
    assert LOGO_DATA_URI not in html
    assert "Test &amp; Associates" in html
