"""Worker scheduling and backup behavior without live Drive or database writes."""
from unittest.mock import MagicMock, Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy.dialects import postgresql

from app.api.routes import internal_jobs as jobs
from app.services import content_backup_worker as worker
from app.services import docx_backup_recovery, audio_transcript_storage


@pytest.fixture
def enabled_jobs(monkeypatch):
    for flag in ("cron_enabled", "cron_backup_enabled", "cron_content_expiration_enabled"):
        monkeypatch.setattr(jobs.settings, flag, True)
    monkeypatch.setattr(jobs.settings, "cron_secret", "x" * 40)
    monkeypatch.setattr(jobs.settings, "content_expiration_apply_enabled", False)
    monkeypatch.setattr(jobs.settings, "verified_content_cleanup_enabled", False)
    engine = MagicMock()
    monkeypatch.setattr(jobs, "engine", engine)
    return engine, "Bearer " + "x" * 40


def test_disabled_jobs_never_connect(enabled_jobs, monkeypatch):
    engine, authorization = enabled_jobs
    monkeypatch.setattr(jobs.settings, "cron_enabled", False)
    with pytest.raises(HTTPException) as exc:
        jobs.run_job("backup", authorization)
    assert exc.value.status_code == 503
    engine.connect.assert_not_called()


@pytest.mark.parametrize("authorization", ["", "Bearer wrong"])
def test_invalid_job_credentials_never_connect(enabled_jobs, authorization):
    engine, _ = enabled_jobs
    with pytest.raises(HTTPException) as exc:
        jobs.run_job("backup", authorization)
    assert exc.value.status_code == 401
    engine.connect.assert_not_called()


def test_backup_and_expiration_share_lock(enabled_jobs, monkeypatch):
    engine, authorization = enabled_jobs
    connection = engine.connect.return_value.__enter__.return_value
    connection.execute.return_value.scalar.return_value = False
    session = Mock()
    monkeypatch.setattr(jobs, "SessionLocal", session)
    assert jobs.run_job("backup", authorization)["status"] == "already_running"
    assert jobs.run_job("expire-content", authorization)["status"] == "already_running"
    keys = [call.args[1]["key"] for call in connection.execute.call_args_list]
    assert keys[0] == keys[1]
    session.assert_not_called()


def test_job_unlocks_after_worker_failure(enabled_jobs, monkeypatch):
    engine, authorization = enabled_jobs
    connection = engine.connect.return_value.__enter__.return_value
    connection.execute.return_value.scalar.return_value = True
    monkeypatch.setattr(jobs, "SessionLocal", MagicMock())
    monkeypatch.setattr(worker, "run_backup", Mock(side_effect=RuntimeError("simulated")))
    with pytest.raises(RuntimeError):
        jobs.run_job("backup", authorization)
    assert "pg_advisory_unlock" in str(connection.execute.call_args.args[0])
    connection.commit.assert_called_once()


@pytest.mark.parametrize("automatic", [True, False])
def test_worker_preference_and_owner_selection(monkeypatch, automatic):
    owner = uuid4()
    db = MagicMock()
    db.execute.return_value.all.return_value = []
    monkeypatch.setattr(docx_backup_recovery, "run_docx_recovery", Mock(return_value={}))
    assert worker.run_backup(db, owner_id=owner, automatic=automatic)["total"] == 0
    for call in db.execute.call_args_list:
        compiled = call.args[0].compile(dialect=postgresql.dialect())
        assert owner in compiled.params.values()
        assert ("automatic_backup_enabled IS true" in str(compiled)) == automatic


def test_worker_verifies_canonical_and_keeps_recording_copies(monkeypatch):
    owner, doc, audio, transcript = uuid4(), uuid4(), uuid4(), uuid4()
    db = MagicMock()
    db.execute.return_value.all.side_effect = [
        [(doc, owner)], [], [], [(audio, owner)], [(transcript, owner)],
    ]
    stage = Mock(return_value=True)
    backup_audio = Mock()
    backup_transcript = Mock(return_value="backed_up")
    monkeypatch.setattr(worker, "stage", stage)
    monkeypatch.setattr(worker.GoogleDriveService, "backup_recording", backup_audio)
    monkeypatch.setattr(audio_transcript_storage, "backup_transcript", backup_transcript)
    monkeypatch.setattr(docx_backup_recovery, "run_docx_recovery", Mock(return_value={}))
    result = worker.run_backup(db)
    assert result["total"] == result["backed_up"] == 3
    assert result["failed"] == 0
    assert stage.call_args.kwargs["verify_readback"] is True
    backup_audio.assert_called_once_with(db, str(owner), audio, preserve_fallback=True)
    backup_transcript.assert_called_once_with(db, owner, transcript, clear=False)
