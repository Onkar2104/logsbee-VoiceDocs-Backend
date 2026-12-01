from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql

from app.api.routes import google_drive as routes
from app.services.google_drive_service import GoogleDriveService


@pytest.mark.parametrize("local,remote,digest,expired,status,available,unavailable", [
    (None, "file", "digest", False, "backed_up", True, False),
    ("local text", None, None, False, "not_backed_up", True, False),
    (None, None, None, False, "none", False, False),
    (None, "file", None, False, "none", False, True),
    ("expired text", "file", "digest", True, "expired", False, False),
])
def test_list_transcript_metadata_never_downloads(monkeypatch, local, remote, digest,
                                                   expired, status, available, unavailable):
    read = Mock(side_effect=AssertionError("List must not access Drive"))
    monkeypatch.setattr(routes, "read_transcript", read)
    row = SimpleNamespace(transcript=local, transcript_drive_file_id=remote,
                          transcript_sha256=digest, transcript_fallback_created_at=None,
                          transcript_expired_at=datetime.now(timezone.utc) if expired else None)
    result = routes.recording_transcript_fields(row)
    assert result["transcript_backup_status"] == status
    assert result["transcript_available"] is available
    assert result["transcript_unavailable"] is unavailable
    assert result["transcript"] == (None if expired else local)
    read.assert_not_called()


def test_audio_list_query_does_not_load_binary_content():
    db = MagicMock()
    db.scalar.return_value = 0
    db.scalars.return_value = []
    result = GoogleDriveService.recordings(db, str(uuid4()), 1, 10)
    statement = db.scalars.call_args.args[0]
    query = str(statement.compile(dialect=postgresql.dialect())).lower()
    assert "audio_recordings.file_data" not in query
    assert "audio_recordings.user_id" in query
    assert "audio_recordings.is_deleted is false" in query
    assert result["pagination"]["total_records"] == 0


def test_remote_recording_list_does_not_fetch_transcript(monkeypatch):
    owner, rid = uuid4(), uuid4()
    row = SimpleNamespace(id=rid, file_name="recording.webm", mime_type="audio/webm",
                          file_size=100, duration_seconds=2, language="en",
                          transcript=None, transcript_drive_file_id="remote",
                          transcript_sha256="digest", transcript_fallback_created_at=None,
                          transcript_expired_at=None, fallback_created_at=None,
                          content_expired_at=None, backup_status="backed_up",
                          document_id=None, created_at=datetime.now(timezone.utc))
    monkeypatch.setattr(GoogleDriveService, "recordings", Mock(return_value={
        "items": [row], "pagination": {"total_records": 1}}))
    read = Mock(side_effect=AssertionError("List must not access Drive"))
    monkeypatch.setattr(routes, "read_transcript", read)
    response = routes.list_recordings(page=1, page_size=10, db=MagicMock(),
                                      user=SimpleNamespace(id=str(owner)))
    assert response["items"][0]["id"] == str(rid)
    assert response["items"][0]["transcript_available"] is True
    assert response["items"][0]["transcript"] is None
    read.assert_not_called()
