# Production deployment

Use Python 3.12.10. Render build: `python -m pip install -r requirements-prod.txt && python -m pip check`. Start: `python -m alembic upgrade head && uvicorn main:app --host 0.0.0.0 --port $PORT` (review migrations and backups before deploying).

Set production values in Render Environment using `env/.env.production.example` as a reference. For an isolated production connection, copy that example to `env/.env.production`, fill in values and set `VOICEDOCS_ENV_FILE=env/.env.production` before starting Python. Explicit app selection does not automatically load local CRON settings; clear any existing VOICEDOCS_CRON_ENV_FILE override or explicitly select a matching production CRON file. Process environment variables take precedence. Never commit secrets or run tests against production.

The core profile supports browser transcription; server model requests require their optional dependencies. For server Whisper or the full local model stack install `requirements.txt` instead; the AI4Bharat NeMo fork requires separate installation as documented in README. IndicWhisper configuration is retained, but the current dispatcher does not implement it. No model inference verification has been performed.

Test a fresh environment with `pip install -r requirements.txt`, `pip check`, `python -m pytest -q` and `python -m alembic check` against a test database. Review production migrations and seed data separately before switching traffic. Do not use production credentials for tests.

## Moving existing private files

After checking out the restructuring branch, move root-level private .env files into env/ locally. Do not overwrite existing destination files; compare privately first. The repo tracks only the three examples. Default selection is env/.env and env/.env.cron, with root-level fallback for each absent file. Explicit path overrides remain supported, and production is never selected automatically. Reset the overrides after production operations: `Remove-Item Env:VOICEDOCS_ENV_FILE, Env:VOICEDOCS_CRON_ENV_FILE -ErrorAction SilentlyContinue`.
