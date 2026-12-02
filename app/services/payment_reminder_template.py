from datetime import date
from decimal import Decimal
from html import escape
from app.services.email_branding import logo_header


def build_payment_reminder(due_date, outstanding, stage, organization):
    """Create the same English message for manual and scheduled reminders."""
    name = " ".join(str(organization or "").split())
    if not name:
        raise ValueError("Organization name is required.")
    subject = {
        "upcoming": "Upcoming payment reminder",
        "today": "Payment due today",
        "overdue": "Overdue payment reminder",
    }[stage]
    intro = {
        "upcoming": "This is a friendly reminder of an upcoming payment.",
        "today": "This is a reminder that your payment is due today.",
        "overdue": "Our records show that your payment is past its due date.",
    }[stage]
    due = date.fromisoformat(str(due_date)).strftime("%d %B %Y")
    amount = f"INR {Decimal(str(outstanding)):,.2f}"
    guidance = "Please contact your legal service provider if you have questions or need payment instructions."
    disregard = "If you have already paid, please disregard this reminder."
    opt_out = "To stop receiving payment reminders, please contact your service provider."
    text = "\n\n".join(("Dear Client,", intro, f"Outstanding amount: {amount}\nDue date: {due}", guidance, disregard, f"Regards,\n{name}", opt_out, "Sent via DocsBee."))
    html = f"""<!doctype html><html lang="en"><body style="margin:0;background:#f3f6fa;font-family:Arial,sans-serif;color:#172337">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr><td align="center" style="padding:24px 12px">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:560px;background:#ffffff;border:1px solid #dce3ec;border-radius:12px">
<tr><td>{logo_header()}</td></tr>
<tr><td style="padding:24px;background:#243b5a;color:#ffffff"><strong style="font-size:20px">{escape(name)}</strong></td></tr>
<tr><td style="padding:24px;line-height:1.6"><h1 style="font-size:22px;margin:0 0 16px">{escape(subject)}</h1>
<p>Dear Client,</p><p>{escape(intro)}</p>
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#f3f6fa;border-radius:8px"><tr><td style="padding:16px">
<div style="font-size:13px;color:#475569">Outstanding amount</div><strong style="font-size:24px">{escape(amount)}</strong>
<div style="margin-top:10px;font-size:13px;color:#475569">Due date</div><strong>{escape(due)}</strong></td></tr></table>
<p>{escape(guidance)}</p><p>{escape(disregard)}</p><p>Regards,<br>{escape(name)}</p></td></tr>
<tr><td style="padding:16px 24px;border-top:1px solid #dce3ec;font-size:12px;color:#475569">{escape(opt_out)}<br>Sent via DocsBee.</td></tr>
</table></td></tr></table></body></html>"""
    return {"sender_name": name, "subject": subject, "text": text, "html": html}
