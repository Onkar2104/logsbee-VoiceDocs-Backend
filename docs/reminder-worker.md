# Reminder worker (staging only)

Keep PAYMENT_REMINDER_WORKER_ENABLED=false until integration tests pass.
Email and WhatsApp have separate server flags and organization settings.
Identity is retrieved through the Logsbee User internal API; separate databases are supported. Configure the same dedicated VOICEDOCS_REMINDER_SERVICE_TOKEN (at least 32 characters) in both backend environments. Use HTTPS outside localhost. Never expose the token to the frontend. Keep the identity service running; failed verification prevents delivery.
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

## Email configuration
Set EMAIL_PROVIDER=mailjet (default) or EMAIL_PROVIDER=smtp in the backend environment. For Mailjet set MAILJET_APIKEY_PUBLIC, MAILJET_APIKEY_PRIVATE and MAILJET_SENDER_EMAIL (verified sender). For SMTP set GMAIL_ADDRESS, GMAIL_APP_PASSWORD, SMTP_HOST and SMTP_PORT. Port 465 uses implicit TLS; other ports require STARTTLS. The organization name is the reminder display name; the configured sender address stays fixed. No automatic provider fallback is attempted, because a failed response may conceal a successful delivery. Both manual and automatic reminders use the same English HTML and plain-text template. Enable PAYMENT_REMINDER_EMAIL_ENABLED only for controlled tests, then enable Email reminders in organization settings and record actual client consent. PAYMENT_REMINDER_WORKER_ENABLED must remain false until manual delivery and scheduling are verified. Never commit live credentials. PAYMENT_EMAIL_ENABLED is independent and controls receipt emails.

## Read-only scheduling verification
Run `python -m app.services.reminder_worker --dry-run` with the worker flag false. It reports eligible counts for configured channels, without sending, creating delivery records, recovering attempts or generating notifications. A zero count can mean no eligible due dates, missing consent, disabled channel, or a previous attempt. Run `python -m unittest discover -s tests -p test_reminder_schedule.py -v` for scheduling rule tests. Dry-run counts are snapshots, not guarantees of later delivery.
