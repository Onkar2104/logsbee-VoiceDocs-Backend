import re
import httpx
from app.core.config import settings

def reminder_whatsapp_ready():
    return bool(settings.payment_reminder_whatsapp_enabled and settings.whatsapp_access_token
        and re.fullmatch(r"[0-9]+", settings.whatsapp_phone_number_id)
        and re.fullmatch(r"v[0-9]+\.[0-9]+", settings.whatsapp_graph_version)
        and re.fullmatch(r"[a-z0-9_]+", settings.whatsapp_reminder_template)
        and re.fullmatch(r"[a-z]{2,3}(?:_[A-Z]{2})?", settings.whatsapp_template_language))

def send_whatsapp_reminder(recipient, due_date, outstanding, stage):
    if not reminder_whatsapp_ready() or not re.fullmatch(r"\+[1-9][0-9]{7,14}", recipient):
        raise RuntimeError("WhatsApp reminder is not configured.")
    response = httpx.post(
        f"https://graph.facebook.com/{settings.whatsapp_graph_version}/{settings.whatsapp_phone_number_id}/messages",
        headers={"Authorization": "Bearer " + settings.whatsapp_access_token},
        timeout=15, follow_redirects=False,
        json={"messaging_product":"whatsapp","to":recipient[1:],"type":"template",
              "template":{"name":settings.whatsapp_reminder_template,
                          "language":{"code":settings.whatsapp_template_language},
                          "components":[{"type":"body","parameters":[
                              {"type":"text","text":str(outstanding)},
                              {"type":"text","text":str(due_date)}
                          ]}]}})
    response.raise_for_status()
    messages = response.json().get("messages", [])
    if not messages or not messages[0].get("id"):
        raise RuntimeError("Provider acceptance not confirmed.")
