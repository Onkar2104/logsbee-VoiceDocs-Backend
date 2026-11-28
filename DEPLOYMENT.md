# Production deployment

Use Python 3.12.10. Render build: `python -m pip install -r requirements-prod.txt && python -m pip check`. Start: `uvicorn main:app --host 0.0.0.0 --port $PORT`.

Set production values in Render Environment using `.env.production.example` as a reference. For a local production simulation, copy that example to `.env.production`, fill in values and set `VOICEDOCS_ENV_FILE=.env.production` before starting Python. Process environment variables take precedence. Never commit secrets.

The core profile supports browser transcription; server model requests require their optional dependencies. For server Whisper install `requirements-whisper.txt` instead. For the full model stack use `requirements-models.txt`; the AI4Bharat NeMo fork requires separate installation as documented in README. IndicWhisper configuration is retained, but the current dispatcher does not implement it. No model inference verification has been performed.

Test a fresh environment with `pip install -r requirements-dev.txt`, `pip check`, `python -m pytest -q` and `python -m alembic check` against a test database. Review production migrations and seed data separately before switching traffic. Do not use production credentials for tests.
