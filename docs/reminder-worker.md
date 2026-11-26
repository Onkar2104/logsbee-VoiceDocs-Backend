# Reminder worker (staging only)

Keep PAYMENT_REMINDER_WORKER_ENABLED=false until integration tests pass.
Email and WhatsApp have separate server flags and organization settings.
Use a shared PostgreSQL database containing the identity and VoiceDocs tables.
Apply reviewed migrations before running the worker.

From the backend root, with its virtual environment active:
`python -m app.services.reminder_worker`

The command runs one cycle and exits. For local testing use Windows Task Scheduler
with the virtual environment Python executable, arguments
`-m app.services.reminder_worker`, and backend root as working directory.
For Render, configure a separate cron job using the same backend branch,
dependencies and secure environment variables. Suggested cron: */15 * * * *
and command: python -m app.services.reminder_worker.
Do not deploy or enable live delivery before approval. Hosting costs are not verified.

Catch-up is limited to yesterday's most recent eligible external event.
Today's delivery key is reserved to prevent duplicate manual/automatic sends.
Consent and organization settings must predate the scheduled event.
Uncertain deliveries are never automatically retried.
Dashboard notifications currently use exact-day scheduling only.
Review logs and delivery history; cycle completion does not imply every send succeeded.
