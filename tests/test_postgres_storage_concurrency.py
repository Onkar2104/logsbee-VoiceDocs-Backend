"""Opt-in PostgreSQL integration tests; never use the application database URL.

Requires VOICEDOCS_TEST_DATABASE_URL pointing at a dedicated local *_test DB.
All Drive operations are replaced with deterministic fake responses.
"""
import os
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

import app.models
from app.db.base import Base
from app.models.document import Document, DocumentShare
from app.models.organization_ai_policy import OrganizationAIPolicy
from app.models.document_format_version import DocumentFormatVersion
from app.models.google_drive import AudioRecording, ContentRetentionNotice
from app.models.legal_template import LegalTemplate, LegalTemplateVersion
from app.services import content_backup_worker as backup
from app.services import verified_content_cleanup as cleanup
from app.services import content_retention_worker as retention
from app.services import content_retention_notices as notices

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)
FIELDS = ("content", "template_values_snapshot")


@pytest.fixture
def pg():
    value = os.getenv("VOICEDOCS_TEST_DATABASE_URL")
    if not value:
        pytest.skip("Set VOICEDOCS_TEST_DATABASE_URL for isolated PostgreSQL tests")
    url = make_url(value)
    if (url.drivername != "postgresql+psycopg" or url.host not in ("localhost", "127.0.0.1", "::1")
            or not url.database or not url.database.endswith("_test") or url.query):
        pytest.fail("Integration tests require an explicit local postgresql+psycopg *_test database URL without query options")
    schema = "vd_test_" + uuid4().hex
    engine = create_engine(url, connect_args={"options": f"-c search_path={schema} -c statement_timeout=10000 -c lock_timeout=3000"})
    created = False
    try:
        with engine.begin() as conn:
            assert conn.scalar(text("SELECT current_database()")) == url.database
            conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        created = True
        with engine.begin() as conn:
            assert conn.scalar(text("SELECT current_schema()")) == schema
            # Client search indexes use pg_trgm. Install it inside the disposable
            # schema when absent, or expose its existing namespace only for DDL.
            extension_schema = conn.scalar(text(
                "SELECT n.nspname FROM pg_extension e JOIN pg_namespace n "
                "ON n.oid = e.extnamespace WHERE e.extname = 'pg_trgm'"
            ))
            if extension_schema is None:
                conn.execute(text(f'CREATE EXTENSION pg_trgm WITH SCHEMA "{schema}"'))
            elif extension_schema != schema:
                conn.execute(text(
                    "SELECT set_config('search_path', format('%I, %I', "
                    "CAST(:schema AS text), CAST(:extension_schema AS text)), true)"
                ), {"schema": schema, "extension_schema": extension_schema})
            tables = {m.__table__ for m in (Document, DocumentShare, DocumentFormatVersion, AudioRecording,
                      ContentRetentionNotice, LegalTemplate, LegalTemplateVersion, OrganizationAIPolicy)}
            pending = list(tables)
            while pending:
                for fk in pending.pop().foreign_keys:
                    target = fk.column.table
                    if target not in tables:
                        tables.add(target)
                        pending.append(target)
            Base.metadata.create_all(conn, tables=list(tables), checkfirst=False)
        yield engine
    finally:
        try:
            if created:
                with engine.begin() as conn:
                    conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        finally:
            engine.dispose()


def seed(pg, *, age=1, backed=False):
    owner, rid = uuid4(), uuid4()
    with Session(pg) as db:
        db.add(Document(id=rid, owner_user_id=owner, account_id=uuid4(),
                        title="Isolated test", content="original",
                        fallback_created_at=NOW-timedelta(days=age),
                        backup_status="backed_up" if backed else "not_backed_up",
                        canonical_drive_file_id="fake-file" if backed else None,
                        canonical_content_sha256="a"*64 if backed else None))
        db.commit()
    return rid, owner


def test_edit_committed_by_second_session_rejects_stale_backup(pg, monkeypatch):
    rid, owner = seed(pg)
    payload = {"schema_version": 1, "content": "original", "template_values_snapshot": None}
    def upload(*args, **kwargs):
        with Session(pg) as writer:
            writer.get(Document, rid).content = "latest edit"
            writer.commit()
        return {"file_id": "fake-file", "sha256": "a"*64}
    monkeypatch.setattr(backup.DriveContentStorage, "upload", upload)
    monkeypatch.setattr(backup.DriveContentStorage, "download", lambda *a: payload)
    with Session(pg, expire_on_commit=False) as db:
        assert not backup.stage(db, Document, rid, owner, FIELDS, verify_readback=True)
    with Session(pg) as db:
        row = db.get(Document, rid)
        assert row.content == "latest edit"
        assert row.canonical_drive_file_id is None


def test_edit_during_readback_prevents_cleanup(pg, monkeypatch):
    rid, owner = seed(pg, backed=True)
    monkeypatch.setattr(cleanup.settings, "verified_content_cleanup_enabled", True)
    def download(*args):
        with Session(pg) as writer:
            writer.get(Document, rid).content = "latest edit"
            writer.commit()
        return {"schema_version": 1, "content": "original", "template_values_snapshot": None}
    monkeypatch.setattr(cleanup.DriveContentStorage, "download", download)
    with Session(pg) as db:
        assert not cleanup.clear_verified(db, Document, rid, owner, dry_run=False)
    with Session(pg) as db:
        assert db.get(Document, rid).content == "latest edit"


def test_expiration_skips_locked_rows_and_protects_backed_up(pg, monkeypatch):
    locked_id, _ = seed(pg, age=15)
    eligible_id, _ = seed(pg, age=15)
    protected_id, _ = seed(pg, age=16, backed=True)
    young_id, _ = seed(pg, age=14)
    monkeypatch.setattr(retention.settings, "content_retention_days", 15)
    for flag in ("cron_enabled", "cron_content_expiration_enabled", "content_expiration_apply_enabled"):
        monkeypatch.setattr(retention.settings, flag, True)
    with Session(pg) as locker, Session(pg) as worker:
        locker.scalar(select(Document).where(Document.id == locked_id).with_for_update())
        result = retention.expire_unbacked_content(worker, now=NOW, dry_run=False)
        assert result["expired"]["documents"] == 1
        locker.rollback()
    with Session(pg) as db:
        assert db.get(Document, eligible_id).content_expired_at == NOW
        for rid in (locked_id, protected_id, young_id):
            assert db.get(Document, rid).content == "original"
            assert db.get(Document, rid).content_expired_at is None


def test_warning_generation_is_idempotent_in_real_database(pg):
    rid, owner = seed(pg, age=7)
    with Session(pg) as first, Session(pg) as second:
        assert notices.generate_retention_notices(first, owner_id=owner, now=NOW)["created"] == 1
        assert notices.generate_retention_notices(second, owner_id=owner, now=NOW)["created"] == 0
        rows = second.scalars(notices.active_notices(second, owner)).all()
        assert len(rows) == 1 and rows[0].resource_id == rid and rows[0].threshold == 7


def test_advisory_lock_blocks_second_connection(pg):
    # Random key prevents interference with any actual application job.
    key = uuid4().int % (2**62)
    with pg.connect() as first, pg.connect() as second:
        sql = text("SELECT pg_try_advisory_lock(:key)")
        try:
            assert first.scalar(sql, {"key": key}) is True
            first.commit()
            assert second.scalar(sql, {"key": key}) is False
        finally:
            first.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": key})
            first.commit()
        try:
            assert second.scalar(sql, {"key": key}) is True
        finally:
            second.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": key})
            second.commit()


def test_trash_preview_counts_cutoff_and_linked_content(pg, monkeypatch):
    from unittest.mock import Mock
    from app.services.document_service import DocumentService, GoogleDriveService

    owner, account = uuid4(), uuid4()
    cutoff = NOW - timedelta(days=30)
    old, boundary, young, active = (uuid4() for _ in range(4))
    remote_delete = Mock(side_effect=AssertionError("Dry run must not contact Drive"))
    monkeypatch.setattr(GoogleDriveService, "delete_drive_file", remote_delete)

    with Session(pg) as db:
        for rid, deleted, deleted_at in (
            (old, True, cutoff - timedelta(days=1)),
            (boundary, True, cutoff),
            (young, True, cutoff + timedelta(seconds=1)),
            (active, False, cutoff),
        ):
            db.add(Document(id=rid, owner_user_id=owner, account_id=account,
                            title="Trash fixture", content="keep",
                            is_deleted=deleted, deleted_at=deleted_at))
        db.flush()
        for parent, number, deleted, deleted_at in (
            (old, 1, False, None),
            (boundary, 1, True, cutoff),
            (active, 1, True, cutoff),
            (active, 2, True, cutoff + timedelta(seconds=1)),
            (active, 3, False, cutoff),
            (young, 1, True, cutoff),
        ):
            db.add(DocumentFormatVersion(document_id=parent, version_number=number,
                       content_json={}, content_html="keep", created_by=owner,
                       is_deleted=deleted, deleted_at=deleted_at))
        for parent, deleted, deleted_at in (
            (old, False, None),
            (boundary, True, cutoff),
            (None, True, cutoff),
            (active, True, cutoff),
            (young, True, cutoff),
            (None, True, cutoff + timedelta(seconds=1)),
            (None, False, cutoff),
        ):
            db.add(AudioRecording(user_id=owner, document_id=parent,
                       file_name="test.webm", mime_type="audio/webm", file_size=4,
                       file_data=b"keep", is_deleted=deleted, deleted_at=deleted_at))
        db.commit()

    with Session(pg) as db:
        result = DocumentService.purge_expired_trash(db, now=NOW)
        assert result == {
            "dry_run": True, "retention_days": 30,
            "candidates": {"documents": 2, "versions": 1, "audio": 3,
                           "linked_versions": 2, "linked_audio": 2},
        }
        assert DocumentService.purge_expired_trash(db, now=NOW) == result
        assert not db.new and not db.dirty and not db.deleted
    with Session(pg) as db:
        assert db.query(Document).count() == 4
        assert db.query(DocumentFormatVersion).count() == 6
        assert db.query(AudioRecording).count() == 7
        assert db.get(Document, old).content == "keep"
        assert all(row.file_data == b"keep" for row in db.query(AudioRecording))
    remote_delete.assert_not_called()


def test_trash_cleanup_protects_primary_case_document(pg, monkeypatch):
    from unittest.mock import Mock
    from app.core.config import settings
    from app.models.client import Client, ClientCase
    from app.services.document_service import DocumentService, GoogleDriveService

    owner, account, client_id, case_id = (uuid4() for _ in range(4))
    template_id, version_id, protected_id, ordinary_id = (uuid4() for _ in range(4))
    cutoff = NOW - timedelta(days=31)
    remote_delete = Mock(side_effect=AssertionError("Protected Drive file must not be deleted"))
    monkeypatch.setattr(GoogleDriveService, "delete_drive_file", remote_delete)
    for flag in ("cron_enabled", "cron_trash_cleanup_enabled", "trash_cleanup_apply_enabled"):
        monkeypatch.setattr(settings, flag, True)

    with Session(pg) as db:
        db.add(Client(id=client_id, account_id=account, first_name="Test",
                      last_name="Client", phone_number="0000000000", created_by=owner))
        db.add(LegalTemplate(id=template_id, name="Test primary template",
                 template_key="test-primary", template_scope="system",
                 template_kind="primary", legal_category="civil",
                 case_type="test", document_type="petition"))
        db.flush()
        db.add(LegalTemplateVersion(id=version_id, template_id=template_id,
                 version_number=1, language_code="en", content_html="test",
                 field_schema={}))
        db.flush()
        db.add(ClientCase(id=case_id, account_id=account, client_id=client_id,
                          case_title="Test case", case_type="test", created_by=owner))
        db.flush()
        db.add(Document(id=protected_id, owner_user_id=owner, account_id=account,
                        client_id=client_id, case_id=case_id, source_type="template",
                        template_version_id=version_id, is_primary_case_document=True,
                        title="Protected primary document", content="preserve",
                        is_deleted=True, deleted_at=cutoff, drive_file_id="protected-file"))
        db.add(Document(id=ordinary_id, owner_user_id=owner, account_id=account,
                        title="Ordinary expired document", content="expired",
                        is_deleted=True, deleted_at=cutoff))
        db.commit()

    with Session(pg) as db:
        preview = DocumentService.purge_expired_trash(db, now=NOW)
        assert preview["candidates"]["documents"] == 1
        # Test actual apply only against disposable fixture rows. Mock remote calls
        # and the linked-backup helper, which normally commits Drive cleanup state.
        helper = Mock(return_value=[])
        monkeypatch.setattr(DocumentService, "_delete_document_drive_backups", helper)
        result = DocumentService.purge_expired_trash(db, dry_run=False, now=NOW)
        assert result["documents"] == 1
        helper.assert_called_once()
        assert helper.call_args.args[1].id == ordinary_id

    with Session(pg) as db:
        protected = db.get(Document, protected_id)
        assert protected is not None
        assert protected.content == "preserve"
        assert protected.drive_file_id == "protected-file"
        assert db.get(Document, ordinary_id) is None
    remote_delete.assert_not_called()


@pytest.fixture
def trash_apply(monkeypatch):
    from app.core.config import settings
    from app.services.document_service import DocumentService
    for flag in ("cron_enabled", "cron_trash_cleanup_enabled", "trash_cleanup_apply_enabled"):
        monkeypatch.setattr(settings, flag, True)
    return DocumentService


def test_trash_skips_document_locked_for_restore(pg, monkeypatch, trash_apply):
    from unittest.mock import Mock
    from app.services.google_drive_service import GoogleDriveService
    rid, owner = seed(pg, backed=True)
    with Session(pg) as db:
        row = db.get(Document, rid)
        row.is_deleted = True
        row.deleted_at = NOW - timedelta(days=31)
        db.commit()
    remote = Mock(side_effect=AssertionError("Locked content must not be deleted"))
    monkeypatch.setattr(GoogleDriveService, "delete_drive_file", remote)
    with Session(pg) as restoring, Session(pg) as worker:
        row = restoring.scalar(select(Document).where(Document.id == rid).with_for_update())
        row.is_deleted = False
        row.deleted_at = None
        restoring.flush()
        result = trash_apply.purge_expired_trash(worker, dry_run=False, now=NOW)
        assert result["documents"] == 0
        assert result["skipped"] == 1
        restoring.commit()
        assert trash_apply.purge_expired_trash(worker, dry_run=False, now=NOW)["documents"] == 0
    with Session(pg) as db:
        assert db.get(Document, rid).is_deleted is False
        assert db.get(Document, rid).canonical_drive_file_id == "fake-file"
    remote.assert_not_called()


@pytest.mark.parametrize("child_kind", ["audio", "version"])
def test_trash_defers_parent_when_linked_child_locked(pg, monkeypatch, trash_apply, child_kind):
    from unittest.mock import Mock
    from app.services.google_drive_service import GoogleDriveService
    rid, owner = seed(pg, backed=True)
    cid = uuid4()
    cutoff = NOW - timedelta(days=31)
    with Session(pg) as db:
        parent = db.get(Document, rid)
        parent.is_deleted = True
        parent.deleted_at = cutoff
        if child_kind == "audio":
            model = AudioRecording
            child = model(id=cid, user_id=owner, document_id=rid,
                          file_name="test.webm", mime_type="audio/webm",
                          file_size=4, file_data=b"keep", drive_file_id="child-file",
                          is_deleted=True, deleted_at=cutoff)
        else:
            model = DocumentFormatVersion
            child = model(id=cid, document_id=rid, version_number=1,
                          content_json={}, content_html="keep", created_by=owner,
                          drive_file_id="child-file", is_deleted=True, deleted_at=cutoff)
        db.add(child)
        db.commit()
    remote = Mock(side_effect=AssertionError("No remote deletion before all child locks"))
    monkeypatch.setattr(GoogleDriveService, "delete_drive_file", remote)
    with Session(pg) as locker, Session(pg) as worker:
        locker.scalar(select(model).where(model.id == cid).with_for_update())
        result = trash_apply.purge_expired_trash(worker, dry_run=False, now=NOW)
        assert result["documents"] == result["audio"] == result["versions"] == 0
        assert result["skipped"] == 1
        locker.rollback()
    with Session(pg) as db:
        assert db.get(Document, rid).canonical_drive_file_id == "fake-file"
        assert db.get(model, cid).drive_file_id == "child-file"
    remote.assert_not_called()


def test_trash_failed_drive_cleanup_retains_parent_and_retries(pg, monkeypatch, trash_apply):
    from fastapi import HTTPException
    from unittest.mock import Mock
    from app.services.google_drive_service import GoogleDriveService
    rid, owner = seed(pg, backed=True)
    aid = uuid4()
    cutoff = NOW - timedelta(days=31)
    with Session(pg) as db:
        row = db.get(Document, rid)
        row.is_deleted = True
        row.deleted_at = cutoff
        row.drive_file_id = "docx-file"
        db.add(AudioRecording(id=aid, user_id=owner, document_id=rid,
                              file_name="test.webm", mime_type="audio/webm",
                              file_size=4, file_data=b"keep", drive_file_id="audio-file",
                              is_deleted=True, deleted_at=cutoff))
        db.commit()
    def delete(_db, _owner, file_id):
        if file_id == "fake-file":
            raise HTTPException(502, "Simulated Drive failure")
    remote = Mock(side_effect=delete)
    monkeypatch.setattr(GoogleDriveService, "delete_drive_file", remote)
    with Session(pg) as worker:
        result = trash_apply.purge_expired_trash(worker, dry_run=False, now=NOW)
        assert result["failed"] == 1
        assert result["documents"] == result["audio"] == 0
    with Session(pg) as db:
        row = db.get(Document, rid)
        assert row.is_deleted and row.drive_file_id is None
        assert row.canonical_drive_file_id == "fake-file"
        assert row.canonical_content_sha256 == "a"*64
        child = db.get(AudioRecording, aid)
        assert child.file_data == b"keep"
        assert child.drive_file_id is None
    assert {call.args[2] for call in remote.call_args_list} == {"fake-file", "docx-file", "audio-file"}
    remote.reset_mock(side_effect=True)
    with Session(pg) as worker:
        result = trash_apply.purge_expired_trash(worker, dry_run=False, now=NOW)
        assert result["documents"] == 1 and result["failed"] == 0
    assert [call.args[2] for call in remote.call_args_list] == ["fake-file"]
    with Session(pg) as db:
        assert db.get(Document, rid) is None
        assert db.get(AudioRecording, aid) is None


def test_audio_restore_reloads_stale_identity_map(pg, monkeypatch):
    from types import SimpleNamespace
    from app.services.google_drive_service import GoogleDriveService
    from fastapi import HTTPException
    aid, owner = uuid4(), uuid4()
    with Session(pg) as db:
        db.add(AudioRecording(id=aid, user_id=owner, file_name="test.webm",
                              mime_type="audio/webm", file_size=4, file_data=b"keep",
                              is_deleted=True, deleted_at=NOW))
        db.commit()
    with Session(pg) as stale, Session(pg) as other:
        old = stale.get(AudioRecording, aid)
        assert old.is_deleted
        row = other.get(AudioRecording, aid)
        row.is_deleted = False
        row.deleted_at = None
        other.commit()
        monkeypatch.setattr(GoogleDriveService, "_can_manage_recording", lambda *args: True)
        with pytest.raises(HTTPException) as exc:
            GoogleDriveService.restore_recording(stale, aid, SimpleNamespace(id=str(owner)))
        assert exc.value.status_code == 404
        assert old.is_deleted is False
        stale.rollback()


@pytest.fixture
def encrypted_settings(monkeypatch):
    import base64
    import json
    from app.core.config import settings
    monkeypatch.setattr(settings, "fallback_content_encryption_enabled", True)
    monkeypatch.setattr(settings, "fallback_content_encryption_keys",
                        json.dumps({"test": base64.b64encode(b"x" * 32).decode()}))
    monkeypatch.setattr(settings, "fallback_content_encryption_active_key", "test")
    return settings


def test_encrypted_migration_roundtrip_and_retry(pg, encrypted_settings):
    from app.services.fallback_encryption_migration import migrate
    from app.services.document_fallback_storage import read_document_payload
    rid, _ = seed(pg)
    with Session(pg) as db:
        preview = migrate(db, category="documents")
        assert preview["categories"]["documents"] == {
            "candidates": 1, "encrypted": 0, "failed": 0, "mixed_fields": 0}
        assert db.get(Document, rid).content == "original"
        report = migrate(db, apply=True, category="documents")
        assert report["categories"]["documents"] == {
            "candidates": 1, "encrypted": 1, "failed": 0, "mixed_fields": 0}
        assert migrate(db, apply=True, category="documents")["categories"]["documents"]["candidates"] == 0
    with Session(pg) as db:
        row = db.get(Document, rid)
        assert row.content == ""
        assert row.content_encrypted.startswith("v1:test:")
        assert read_document_payload(encrypted_settings, row)["content"] == "original"


def test_encrypted_migration_reports_mixed_content_without_discarding_it(pg, encrypted_settings):
    from app.services.fallback_encryption_migration import migrate
    from app.services.document_fallback_storage import write_document_payload, read_document_payload
    rid, _ = seed(pg)
    with Session(pg) as db:
        row = db.get(Document, rid)
        write_document_payload(encrypted_settings, row, content="original",
                               template_values_snapshot=None)
        row.content = "conflicting plaintext"
        envelope = row.content_encrypted
        db.commit()
        for apply in (False, True):
            report = migrate(db, apply=apply, category="documents")
            assert report["categories"]["documents"] == {
                "candidates": 0, "encrypted": 0, "failed": 0, "mixed_fields": 1}
            db.expire_all()
            row = db.get(Document, rid)
            assert row.content == "conflicting plaintext"
            assert row.content_encrypted == envelope
            assert read_document_payload(encrypted_settings, row)["content"] == "original"


def test_encrypted_verified_cleanup(pg, monkeypatch, encrypted_settings):
    from app.services.document_fallback_storage import write_document_payload
    rid, owner = seed(pg, backed=True)
    with Session(pg) as db:
        row = db.get(Document, rid)
        write_document_payload(encrypted_settings, row, content="original",
                               template_values_snapshot=None)
        db.commit()
    monkeypatch.setattr(cleanup.settings, "verified_content_cleanup_enabled", True)
    monkeypatch.setattr(cleanup.DriveContentStorage, "download",
                        lambda *args: {"schema_version": 1, "content": "original",
                                       "template_values_snapshot": None})
    with Session(pg) as db:
        assert cleanup.clear_verified(db, Document, rid, owner, dry_run=True)
        assert db.get(Document, rid).content_encrypted
        assert cleanup.clear_verified(db, Document, rid, owner, dry_run=False)
    with Session(pg) as db:
        row = db.get(Document, rid)
        assert row.content_encrypted is None
        assert row.content == ""
        assert row.fallback_created_at is None
        assert row.canonical_drive_file_id == "fake-file"


def test_encrypted_expiration_clears_audio_and_transcript(pg, monkeypatch, encrypted_settings):
    from app.services.audio_fallback_storage import protect_audio
    rid, owner = uuid4(), uuid4()
    with Session(pg) as db:
        row = AudioRecording(id=rid, user_id=owner, file_name="test.webm",
            mime_type="audio/webm", file_size=4, file_data=b"test",
            transcript="private", backup_status="not_backed_up",
            fallback_created_at=NOW-timedelta(days=15),
            transcript_fallback_created_at=NOW-timedelta(days=15))
        protect_audio(row)
        db.add(row)
        db.commit()
    monkeypatch.setattr(retention.settings, "content_retention_days", 15)
    for flag in ("cron_enabled", "cron_content_expiration_enabled", "content_expiration_apply_enabled"):
        monkeypatch.setattr(retention.settings, flag, True)
    with Session(pg) as db:
        preview = retention.expire_unbacked_content(db, now=NOW)
        assert preview["candidates"]["audio"] == preview["candidates"]["transcripts"] == 1
        result = retention.expire_unbacked_content(db, now=NOW, dry_run=False)
        assert result["expired"]["audio"] == result["expired"]["transcripts"] == 1
    with Session(pg) as db:
        row = db.get(AudioRecording, rid)
        assert row.file_data is None and row.file_data_encrypted is None
        assert row.transcript is None and row.transcript_encrypted is None
        assert row.content_expired_at == row.transcript_expired_at == NOW


def _ai_member(account_id, *, admin=True):
    from types import SimpleNamespace
    account = str(account_id)
    return SimpleNamespace(id=str(uuid4()), account_id=account, is_email_verified=True,
        account=SimpleNamespace(id=account, is_active=True, is_deleted=False),
        role=SimpleNamespace(name="admin" if admin else "user", is_system_role=True))


def test_ai_policy_isolation_and_persistence(pg):
    from app.api.routes.organization_ai_policy import AIPolicyUpdate, get_policy, update_policy
    from app.services.organization_ai_policy import require_external_ai_consent
    from fastapi import HTTPException
    a, b = uuid4(), uuid4()
    admin_a, admin_b = _ai_member(a), _ai_member(b)
    with Session(pg) as db:
        assert get_policy(db, admin_a)["policy_source"] == "default_enabled"
        assert get_policy(db, admin_b)["policy_source"] == "default_enabled"
        update_policy(AIPolicyUpdate(external_ai_enabled=False), db, admin_a)
    with Session(pg) as db:
        assert get_policy(db, admin_a)["policy_source"] == "admin_disabled"
        assert get_policy(db, admin_b)["policy_source"] == "default_enabled"
        with pytest.raises(HTTPException) as exc:
            require_external_ai_consent(db, a)
        assert exc.value.status_code == 403
        assert require_external_ai_consent(db, b) == "default_enabled"
        update_policy(AIPolicyUpdate(external_ai_enabled=True), db, admin_a)
    with Session(pg) as db:
        assert require_external_ai_consent(db, a) == "admin_enabled"
        assert require_external_ai_consent(db, b) == "default_enabled"
        assert db.get(OrganizationAIPolicy, a).updated_by == UUID(admin_a.id)
        assert db.get(OrganizationAIPolicy, b) is None


def test_ai_policy_regular_member_cannot_change_saved_opt_out(pg):
    from app.api.routes.organization_ai_policy import AIPolicyUpdate, get_policy, update_policy
    from fastapi import HTTPException
    account = uuid4()
    admin, member = _ai_member(account), _ai_member(account, admin=False)
    with Session(pg) as db:
        update_policy(AIPolicyUpdate(external_ai_enabled=False), db, admin)
    with Session(pg) as db:
        assert get_policy(db, member)["can_manage"] is False
        with pytest.raises(HTTPException) as exc:
            update_policy(AIPolicyUpdate(external_ai_enabled=True), db, member)
        assert exc.value.status_code == 403
    with Session(pg) as db:
        assert get_policy(db, admin)["external_ai_enabled"] is False


def test_ai_provider_retry_rechecks_committed_policy(pg):
    from unittest.mock import Mock
    from fastapi import HTTPException
    import httpx
    from app.api.routes.organization_ai_policy import AIPolicyUpdate, update_policy
    from app.services.organization_ai_policy import require_external_ai_consent
    from app.services.ai_security_audit import AuditedConsent, audited_post
    account = uuid4()
    admin = _ai_member(account)
    post = Mock(return_value=httpx.Response(503))
    with Session(pg) as reader:
        consent = AuditedConsent(lambda: require_external_ai_consent(reader, account),
                                 "document_format", account, admin.id)
        assert audited_post(post, consent, "gemini-3.8-flash", "https://example.invalid").status_code == 503
        with Session(pg) as writer:
            update_policy(AIPolicyUpdate(external_ai_enabled=False), writer, admin)
        with pytest.raises(HTTPException) as exc:
            audited_post(post, consent, "gemini-3.8-flash", "https://example.invalid")
        assert exc.value.status_code == 403
        assert post.call_count == 1


def _export_fixture(pg):
    rid, owner_id = seed(pg)
    with Session(pg) as db:
        account = db.get(Document, rid).account_id
        owner = _ai_member(account, admin=False)
        owner.id = str(owner_id)
        viewer = _ai_member(account, admin=False)
        share = DocumentShare(document_id=rid, shared_with_user_id=UUID(viewer.id),
                              shared_by_user_id=owner_id, edit_request_status="approved")
        db.add(share)
        db.commit()
        assert share.can_export is False
        return rid, owner, viewer, account


def test_export_grant_and_revocation_persist_across_sessions(pg):
    from fastapi import HTTPException
    from app.services.document_export_policy import require_export, set_export_permission
    rid, owner, viewer, account = _export_fixture(pg)
    with Session(pg) as db:
        with pytest.raises(HTTPException) as exc:
            require_export(db, rid, viewer, "pdf")
        assert exc.value.status_code == 403
        set_export_permission(db, rid, UUID(viewer.id), True, owner)
    with Session(pg) as db:
        assert require_export(db, rid, viewer, "docx").id == rid
        admin = _ai_member(account)
        set_export_permission(db, rid, UUID(viewer.id), False, admin)
    with Session(pg) as db:
        with pytest.raises(HTTPException) as exc:
            require_export(db, rid, viewer, "docx")
        assert exc.value.status_code == 403
        share = db.scalar(select(DocumentShare).where(DocumentShare.document_id == rid))
        assert share.edit_request_status == "approved"


def test_export_grant_cannot_cross_organization_or_be_self_granted(pg):
    from fastapi import HTTPException
    from app.services.document_export_policy import require_export, set_export_permission
    rid, owner, viewer, _ = _export_fixture(pg)
    foreign = _ai_member(uuid4())
    with Session(pg) as db:
        for actor, expected in ((viewer, 403), (foreign, 404)):
            with pytest.raises(HTTPException) as exc:
                set_export_permission(db, rid, UUID(viewer.id), True, actor)
            assert exc.value.status_code == expected
        set_export_permission(db, rid, UUID(viewer.id), True, owner)
    with Session(pg) as db:
        with pytest.raises(HTTPException) as exc:
            require_export(db, rid, foreign, "pdf")
        assert exc.value.status_code == 404


def test_export_grant_removed_when_share_is_revoked(pg):
    from fastapi import HTTPException
    from app.services.document_export_policy import require_export, set_export_permission
    from app.services.document_service import DocumentService
    rid, owner, viewer, _ = _export_fixture(pg)
    with Session(pg) as db:
        set_export_permission(db, rid, UUID(viewer.id), True, owner)
        DocumentService.revoke_share(db, rid, UUID(viewer.id), owner)
    with Session(pg) as db:
        with pytest.raises(HTTPException) as exc:
            require_export(db, rid, viewer, "pdf")
        assert exc.value.status_code == 404
        db.add(DocumentShare(document_id=rid, shared_with_user_id=UUID(viewer.id),
                             shared_by_user_id=UUID(owner.id)))
        db.commit()
    with Session(pg) as db:
        with pytest.raises(HTTPException) as exc:
            require_export(db, rid, viewer, "pdf")
        assert exc.value.status_code == 403


@pytest.mark.parametrize("during_readback", [False, True])
def test_encrypted_cleanup_preserves_mixed_plaintext(pg, monkeypatch, encrypted_settings, during_readback):
    from app.services.document_fallback_storage import write_document_payload, read_document_payload
    rid, owner = seed(pg, backed=True)
    with Session(pg) as db:
        row = db.get(Document, rid)
        write_document_payload(encrypted_settings, row, content="original",
                               template_values_snapshot=None)
        envelope = row.content_encrypted
        if not during_readback:
            row.content = "conflict"
        db.commit()
    calls = []
    def download(*args):
        calls.append(True)
        with Session(pg) as other:
            other.get(Document, rid).content = "conflict"
            other.commit()
        return {"schema_version": 1, "content": "original", "template_values_snapshot": None}
    monkeypatch.setattr(cleanup.settings, "verified_content_cleanup_enabled", True)
    monkeypatch.setattr(cleanup.DriveContentStorage, "download", download)
    with Session(pg) as db:
        assert not cleanup.clear_verified(db, Document, rid, owner, dry_run=False)
    assert bool(calls) is during_readback
    with Session(pg) as db:
        row = db.get(Document, rid)
        assert row.content == "conflict"
        assert row.content_encrypted == envelope
        assert row.fallback_created_at is not None
        assert read_document_payload(encrypted_settings, row)["content"] == "original"


def test_encrypted_legacy_snapshot_recovery(pg, monkeypatch, encrypted_settings):
    from app.services import legacy_snapshot_recovery as recovery
    from app.services.fallback_row_storage import write_payload
    from app.services.document_fallback_storage import read_document_payload
    rid, owner = seed(pg, backed=True)
    snapshot = '{"client.name":"Example"}'
    with Session(pg) as db:
        row = db.get(Document, rid)
        row.content = ""
        row.fallback_created_at = None
        write_payload(encrypted_settings, row, "documents", {"template_values_snapshot": snapshot})
        db.commit()
    payload = {"schema_version": 1, "content": "original", "template_values_snapshot": snapshot}
    def download(db, owner_id, file_id, digest):
        return {"schema_version": 1, "content": "original"} if file_id == "fake-file" else payload
    def upload(db, owner_id, document_id, value):
        assert value == payload
        return {"file_id": "replacement", "sha256": "new-digest"}
    monkeypatch.setattr(recovery.DriveContentStorage, "download", download)
    monkeypatch.setattr(recovery.DriveContentStorage, "upload", upload)
    with Session(pg) as db:
        assert recovery.recover_legacy_snapshot(db, rid, owner)
    with Session(pg) as db:
        row = db.get(Document, rid)
        assert row.content == "" and row.template_values_snapshot is None
        assert row.content_encrypted and row.template_values_snapshot_encrypted
        assert read_document_payload(encrypted_settings, row) == payload
        assert row.canonical_drive_file_id == "replacement"
        assert row.fallback_created_at is not None


@pytest.mark.parametrize("variant", ["original", "formatted"])
def test_encrypted_custom_template_workspace_lifecycle(pg, monkeypatch, encrypted_settings, variant):
    from app.repositories.legal_template_repository import LegalTemplateRepository as Repository
    from app.services.legal_template_workspace import LegalTemplateWorkspace as Workspace
    from app.services.legal_template_activation import LegalTemplateActivation as Activation
    from app.services.template_content_storage import TemplateContentStorage as Storage
    from app.services.verified_template_cleanup import clear_verified_template
    from fastapi import HTTPException

    tid, owner, account = uuid4(), uuid4(), uuid4()
    with Session(pg) as db:
        db.add(LegalTemplate(id=tid, account_id=account, name="Isolated template",
            template_key="test-private", template_scope="custom", template_kind="supporting",
            legal_category="civil", case_type="test", document_type="notice", created_by=owner))
        db.commit()

    # Exercise the actual workspace and activation services with an isolated
    # authorized parent lookup; authorization itself has separate tests.
    def managed(db, user, template_id, *, lock=False):
        assert template_id == tid
        return db.scalar(select(LegalTemplate).where(LegalTemplate.id == tid).with_for_update())
    monkeypatch.setattr(Repository, "get_managed", managed)

    def check(db, vid, expected):
        row = db.get(LegalTemplateVersion, vid)
        assert Storage.local_payload(row) == expected
        raw = db.execute(text(
            "SELECT content_html, original_content_html, formatted_content_html, "
            "content_html_encrypted, original_content_html_encrypted, formatted_content_html_encrypted "
            "FROM legal_template_versions WHERE id = :id"), {"id": vid}).one()
        assert tuple(raw[:3]) == ("", "", "")
        assert all(value.startswith("v1:test:") for value in raw[3:])
        return row

    original, formatted = "<p>Private source</p>", "<h1>Private formatted</h1>"
    expected = {"original_content_html": original, "formatted_content_html": formatted,
                "content_html": original if variant == "original" else formatted}
    with Session(pg) as db:
        row = Workspace.save_draft(db, None, tid, language_code="en",
            original_content_html=original, formatted_content_html=formatted,
            active_content_variant=variant)
        vid = row.id
        db.commit()
    with Session(pg) as db:
        check(db, vid, expected)
        original = "<p>Edited private source</p>"
        formatted = "<h1>Edited private formatted</h1>"
        Workspace.save_draft(db, None, tid, language_code="en", version_id=vid,
            original_content_html=original, formatted_content_html=formatted,
            active_content_variant=variant)
        db.commit()
    expected = {"original_content_html": original, "formatted_content_html": formatted,
                "content_html": original if variant == "original" else formatted}
    with Session(pg) as db:
        check(db, vid, expected)
        Activation.activate(db, None, tid, vid)
        db.commit()
    with Session(pg) as db:
        row = check(db, vid, expected)
        assert row.activated_at is not None
        assert db.get(LegalTemplate, tid).status == "published"
        with pytest.raises(HTTPException) as exc:
            Workspace.save_draft(db, None, tid, language_code="en", version_id=vid,
                original_content_html=original)
        assert exc.value.status_code == 409
        db.rollback()
        revision = Workspace.create_revision(db, None, tid, vid)
        revision_id = revision.id
        assert revision_id != vid
        db.commit()
    with Session(pg) as db:
        check(db, vid, expected)
        revision = check(db, revision_id, expected)
        assert revision.activated_at is None
        assert revision.version_number == 2
        row = db.get(LegalTemplateVersion, vid)
        row.canonical_drive_file_id = "verified-template"
        row.canonical_content_sha256 = "a" * 64
        db.commit()
    monkeypatch.setattr(cleanup.settings, "verified_content_cleanup_enabled", True)
    monkeypatch.setattr(Storage, "drive_content", lambda *args: expected.copy())
    with Session(pg) as db:
        assert clear_verified_template(db, vid, dry_run=True)
        check(db, vid, expected)
        assert clear_verified_template(db, vid, dry_run=False)
    with Session(pg) as db:
        row = db.get(LegalTemplateVersion, vid)
        assert row.fallback_created_at is None
        assert all(getattr(row, field + "_encrypted") is None for field in Storage.FIELDS)
        assert Storage.resolve(db, db.get(LegalTemplate, tid), row) == expected
        check(db, revision_id, expected)
