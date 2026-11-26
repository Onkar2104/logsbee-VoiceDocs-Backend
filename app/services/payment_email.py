import base64
import httpx
from app.core.config import settings

def send_receipt_email(recipient, receipt_number, pdf):
    if not settings.payment_email_enabled or not all((settings.mailjet_apikey_public, settings.mailjet_apikey_private, settings.mailjet_sender_email)):
        raise RuntimeError("Payment email is not configured.")
    response = httpx.post("https://api.mailjet.com/v3.1/send",
        auth=(settings.mailjet_apikey_public, settings.mailjet_apikey_private),
        timeout=15, json={"Messages":[{
            "From":{"Email":settings.mailjet_sender_email,"Name":"VoiceDocs"},
            "To":[{"Email":recipient}],
            "Subject":"Payment receipt "+receipt_number,
            "TextPart":"Please find your payment receipt attached. This is a payment acknowledgement, not a tax invoice.",
            "Attachments":[{"ContentType":"application/pdf","Filename":receipt_number+".pdf","Base64Content":base64.b64encode(pdf).decode("ascii")}]
        }]})
    response.raise_for_status()
    messages = response.json().get("Messages",[])
    if not messages or messages[0].get("Status") != "success":
        raise RuntimeError("Email provider did not accept the receipt.")


def reminder_email_ready():
    return bool(settings.payment_reminder_email_enabled and settings.mailjet_apikey_public and settings.mailjet_apikey_private and settings.mailjet_sender_email)

def send_payment_reminder(recipient, due_date, outstanding, stage):
    if not reminder_email_ready():
        raise RuntimeError("Reminder email is disabled.")
    subject = {"upcoming":"Upcoming payment reminder","today":"Payment due today","overdue":"Overdue payment reminder"}[stage]
    response = httpx.post("https://api.mailjet.com/v3.1/send", auth=(settings.mailjet_apikey_public,settings.mailjet_apikey_private),timeout=15,json={"Messages":[{
        "From":{"Email":settings.mailjet_sender_email,"Name":"VoiceDocs"},
        "To":[{"Email":recipient}],"Subject":subject,
        "TextPart":f"Payment reminder: INR {outstanding} outstanding, due {due_date}. Please contact your legal service provider for details. If you have already paid, please disregard this reminder. To stop reminders, contact your service provider."
    }]})
    response.raise_for_status()
    messages = response.json().get("Messages",[])
    if not messages or messages[0].get("Status") != "success":
        raise RuntimeError("Provider acceptance not confirmed.")
