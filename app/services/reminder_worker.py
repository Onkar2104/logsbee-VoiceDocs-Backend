"""One-shot scheduler. Run via an external cron or dedicated worker service."""
import logging
from datetime import datetime, timezone, timedelta
from uuid import uuid4
from sqlalchemy.dialects.postgresql import insert
from app.core.config import settings
from app.db.session import SessionLocal
from app.models.client import Client
from app.models.reminder_delivery import ReminderDelivery
from app.models.payment_reminder_settings import PaymentReminderSettings
from app.services.reminder_consent import consent_state
from app.services.payment_email import reminder_email_ready, send_payment_reminder
from app.services.payment_whatsapp import reminder_whatsapp_ready, send_whatsapp_reminder
from app.api.routes.payments import due_report_for_account

log = logging.getLogger(__name__)
IST = timezone(timedelta(hours=5, minutes=30))
CHANNELS = {"email": (reminder_email_ready, send_payment_reminder),
            "whatsapp": (reminder_whatsapp_ready, send_whatsapp_reminder)}

def candidates(db, account_id):
    return (due_report_for_account(db,account_id,1,False,365,all_rows=True)
            + due_report_for_account(db,account_id,1,True,all_rows=True))

def process(account_id, candidate, channel):
    ready, send = CHANNELS[channel]
    with SessionLocal() as db:
        client = db.query(Client).filter_by(account_id=account_id,id=candidate["client_id"]).with_for_update().one_or_none()
        prefs = db.get(PaymentReminderSettings,account_id)
        now = datetime.now(IST)
        if not client or not prefs or not ready() or not getattr(prefs,channel+"_enabled") or now.strftime("%H:%M") < prefs.send_time:
            return
        row = next((x for x in candidates(db,account_id) if x["kind"]==candidate["kind"] and x["id"]==candidate["id"]),None)
        state = consent_state(db,client,channel)
        if not row or not state["granted"] or (now.date()-row["due_date"]).days not in prefs.day_offsets:
            return
        key = f'{channel}:{row["kind"]}:{row["id"]}:{row["due_date"]}:{now.date()}'
        attempt_id = uuid4()
        claimed = db.execute(insert(ReminderDelivery).values(id=attempt_id,account_id=account_id,client_id=client.id,event_key=key,recipient=state["recipient"],status="pending",created_at=datetime.now(timezone.utc)).on_conflict_do_nothing(index_elements=["account_id","event_key"])).rowcount
        db.commit()
        if not claimed:
            return
        # Durable claim precedes network I/O. Never automatically retry ambiguous sends.
        client = db.query(Client).filter_by(account_id=account_id,id=candidate["client_id"]).with_for_update().one()
        attempt = db.query(ReminderDelivery).filter_by(id=attempt_id,account_id=account_id).with_for_update().one()
        if attempt.status != "pending":
            return
        db.refresh(prefs)
        state = consent_state(db,client,channel)
        row = next((x for x in candidates(db,account_id) if x["kind"]==candidate["kind"] and x["id"]==candidate["id"]),None)
        current = datetime.now(IST)
        if (not row or not state["granted"] or state["recipient"]!=attempt.recipient
            or not ready() or not getattr(prefs,channel+"_enabled") or current.date()!=now.date()
            or current.strftime("%H:%M") < prefs.send_time
            or (current.date()-row["due_date"]).days not in prefs.day_offsets
            or key != f'{channel}:{row["kind"]}:{row["id"]}:{row["due_date"]}:{current.date()}'):
            attempt.status="cancelled"
        else:
            stage = "overdue" if row["due_date"]<current.date() else "today" if row["due_date"]==current.date() else "upcoming"
            try:
                send(attempt.recipient,row["due_date"],row["outstanding"],stage)
                attempt.status="accepted"
            except Exception:
                attempt.status="uncertain"
        db.commit()

def recover_interrupted():
    # Lock rows without waiting for active network calls. An ambiguous attempt
    # is never requeued; its unique event key remains reserved.
    cutoff = datetime.now(timezone.utc)-timedelta(minutes=30)
    with SessionLocal() as db:
        rows = db.query(ReminderDelivery).filter(ReminderDelivery.status=="pending",ReminderDelivery.created_at<cutoff).order_by(ReminderDelivery.created_at).limit(500).with_for_update(skip_locked=True).all()
        for row in rows:
            row.status="uncertain"
        db.commit()
        log.info("Recovered %d interrupted reminder attempts",len(rows))

def run_once():
    if not settings.payment_reminder_worker_enabled:
        return
    recover_interrupted()
    with SessionLocal() as db:
        accounts = [p.account_id for p in db.query(PaymentReminderSettings).all() if p.email_enabled or p.whatsapp_enabled]
    for account_id in accounts:
        try:
            with SessionLocal() as db:
                rows = candidates(db,account_id)
            for row in rows:
                for channel in CHANNELS:
                    try:
                        process(account_id,row,channel)
                    except Exception:
                        log.error("Reminder job failed; inspect delivery ledger.")
        except Exception:
            log.error("Reminder account scan failed.")

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_once()
