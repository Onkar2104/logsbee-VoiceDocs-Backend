import base64
import logging
import re
import smtplib
import ssl
from email.headerregistry import Address
from email.message import EmailMessage

import httpx
from app.core.config import settings
from app.services.payment_reminder_template import build_payment_reminder
from app.services.email_branding import delivery_html, LOGO_BASE64, LOGO_BYTES, LOGO_CID

log = logging.getLogger(__name__)


def selected_provider():
    return settings.email_provider.strip().lower()


def email_provider_ready():
    provider = selected_provider()
    if provider == "mailjet":
        required = (settings.mailjet_apikey_public, settings.mailjet_apikey_private, settings.mailjet_sender_email)
    elif provider == "smtp":
        required = (settings.gmail_address, settings.gmail_app_password, settings.smtp_host)
        if not 1 <= settings.smtp_port <= 65535:
            return False
    else:
        return False
    return all(value and value.strip() for value in required)


def _mailjet_error_codes(payload):
    codes = []
    if isinstance(payload, dict):
        for key, value in payload.items():
            if key in ("ErrorCode", "ErrorIdentifier") and isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,80}", value):
                codes.append(value)
            elif isinstance(value, (dict, list)):
                codes.extend(_mailjet_error_codes(value))
    elif isinstance(payload, list):
        for item in payload:
            codes.extend(_mailjet_error_codes(item))
    return codes[:10]


def _send_mailjet(recipient, sender_name, subject, text, html=None, attachment=None):
    message = {
        "From": {"Email": settings.mailjet_sender_email.strip(), "Name": sender_name},
        "To": [{"Email": recipient}], "Subject": subject, "TextPart": text,
    }
    message["HTMLPart"] = delivery_html(text, html)
    if "cid:" + LOGO_CID in message["HTMLPart"]:
        message["InlinedAttachments"] = [{"ContentType": "image/png", "Filename": "docsbee-logo.png", "ContentID": LOGO_CID, "Base64Content": LOGO_BASE64}]
    if attachment is not None:
        filename, content = attachment
        message["Attachments"] = [{"ContentType": "application/pdf", "Filename": filename, "Base64Content": base64.b64encode(content).decode("ascii")}]
    response = httpx.post("https://api.mailjet.com/v3.1/send",
        auth=(settings.mailjet_apikey_public.strip(), settings.mailjet_apikey_private.strip()),
        timeout=15, json={"Messages": [message]})
    try:
        payload = response.json()
    except ValueError:
        payload = {}
    if not response.is_success:
        log.warning("Mailjet HTTP status=%s error_codes=%s", response.status_code, _mailjet_error_codes(payload))
    response.raise_for_status()
    messages = payload.get("Messages", []) if isinstance(payload, dict) else []
    if not messages or messages[0].get("Status") != "success":
        log.warning("Mailjet acceptance not confirmed; status=%s error_codes=%s", response.status_code, _mailjet_error_codes(payload))
        raise RuntimeError("Email provider acceptance not confirmed.")


def _send_smtp(recipient, sender_name, subject, text, html=None, attachment=None):
    message = EmailMessage()
    message["From"] = Address(display_name=sender_name, addr_spec=settings.gmail_address.strip())
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(text)
    branded_html = delivery_html(text, html)
    message.add_alternative(branded_html, subtype="html")
    if "cid:" + LOGO_CID in branded_html:
        message.get_payload()[-1].add_related(LOGO_BYTES, maintype="image", subtype="png", cid=f"<{LOGO_CID}>", disposition="inline", filename="docsbee-logo.png")
    if attachment is not None:
        filename, content = attachment
        message.add_attachment(content, maintype="application", subtype="pdf", filename=filename)
    context = ssl.create_default_context()
    if settings.smtp_port == 465:
        connection = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15, context=context)
    else:
        connection = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15)
    with connection as smtp:
        if settings.smtp_port != 465:
            smtp.ehlo()
            smtp.starttls(context=context)
            smtp.ehlo()
        smtp.login(settings.gmail_address.strip(), settings.gmail_app_password)
        refused = smtp.send_message(message)
        if refused:
            raise RuntimeError("SMTP recipient acceptance not confirmed.")


def _send_email(recipient, sender_name, subject, text, html=None, attachment=None):
    provider = selected_provider()
    if not email_provider_ready():
        raise RuntimeError("Selected email provider is not configured.")
    send = _send_mailjet if provider == "mailjet" else _send_smtp
    try:
        send(recipient, sender_name, subject, text, html, attachment)
    except Exception as exc:
        # Do not log exception bodies: they can contain addresses or credentials.
        log.warning("Payment email delivery failed: provider=%s exception_type=%s", provider, type(exc).__name__)
        raise


def receipt_email_ready():
    return bool(settings.payment_email_enabled and email_provider_ready())


def reminder_email_ready():
    return bool(settings.payment_reminder_email_enabled and email_provider_ready())


def send_receipt_email(recipient, receipt_number, pdf):
    if not receipt_email_ready():
        raise RuntimeError("Payment email is not configured.")
    _send_email(recipient, "DocsBee", "Payment receipt " + receipt_number,
        "Please find your payment receipt attached. This is a payment acknowledgement, not a tax invoice.\n\nSent via DocsBee.",
        attachment=(receipt_number + ".pdf", pdf))


def send_payment_reminder(recipient, due_date, outstanding, stage, *, organization):
    if not reminder_email_ready():
        raise RuntimeError("Reminder email is disabled.")
    message = build_payment_reminder(due_date, outstanding, stage, organization)
    _send_email(recipient, message["sender_name"], message["subject"], message["text"], message["html"])
