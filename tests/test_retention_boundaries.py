"""Retention regressions using simulated UTC dates and isolated mock sessions."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql

from app.services import content_retention_worker as retention
from app.services import content_retention_notices as notices

NOW = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)


def compile_query(statement):
    return statement.compile(dialect=postgresql.dialect())


def test_inventory_boundary_parameters(monkeypatch):
    monkeypatch.setattr(retention.settings, "content_retention_days", 15)
    db = MagicMock()
    db.scalar.return_value = 0
    retention.retention_inventory(db, now=NOW)
    assert db.scalar.call_count == 20
    expected = [(7, 12), (12, 14), (14, 15), (15,)]
    for category in range(5):
        for index, days in enumerate(expected):
            compiled = compile_query(db.scalar.call_args_list[category * 4 + index].args[0])
            dates = {value for value in compiled.params.values() if isinstance(value, datetime)}
            assert dates == {NOW - timedelta(days=day) for day in days}
            assert "<=" in str(compiled)
            if len(days) == 2:
                assert " > " in str(compiled)
    db.commit.assert_not_called()


def test_expiration_cutoff_and_backup_protection(monkeypatch):
    monkeypatch.setattr(retention.settings, "content_retention_days", 15)
    db = MagicMock()
    db.scalars.return_value.all.return_value = []
    retention.expire_unbacked_content(db, now=NOW)
    for index, call in enumerate(db.scalars.call_args_list):
        compiled = compile_query(call.args[0])
        sql = str(compiled)
        assert NOW - timedelta(days=15) in compiled.params.values()
        assert "<=" in sql
        if index in (0, 1, 2):
            assert "canonical_content_sha256 IS NULL" in sql
            assert "canonical_drive_file_id IS NULL" in sql
        if index in (0, 1, 3):
            assert ".drive_file_id IS NULL" in sql
            assert "backup_status !=" in sql
        if index == 2:
            assert "custom" in compiled.params.values()
        if index == 4:
            assert "transcript_drive_file_id IS NULL" in sql
            assert "transcript_sha256 IS NULL" in sql
    db.commit.assert_not_called()


@pytest.mark.parametrize("flag", [
    "cron_enabled", "cron_content_expiration_enabled", "content_expiration_apply_enabled",
])
def test_each_expiration_switch_is_required(monkeypatch, flag):
    monkeypatch.setattr(retention.settings, "content_retention_days", 15)
    for name in ("cron_enabled", "cron_content_expiration_enabled", "content_expiration_apply_enabled"):
        monkeypatch.setattr(retention.settings, name, name != flag)
    db = MagicMock()
    with pytest.raises(RuntimeError):
        retention.expire_unbacked_content(db, dry_run=False, now=NOW)
    db.scalars.assert_not_called()
    db.commit.assert_not_called()


def test_expiration_clears_only_mock_payloads(monkeypatch):
    monkeypatch.setattr(retention.settings, "content_retention_days", 15)
    for flag in ("cron_enabled", "cron_content_expiration_enabled", "content_expiration_apply_enabled"):
        monkeypatch.setattr(retention.settings, flag, True)
    document = SimpleNamespace(content="source", template_values_snapshot="snapshot")
    version = SimpleNamespace(content_html="<p>source</p>", content_json={"blocks": []})
    template = SimpleNamespace(content_html="source", original_content_html="original",
                               formatted_content_html=None)
    audio = SimpleNamespace(file_data=b"audio")
    transcript = SimpleNamespace(transcript="text", file_data=b"keep")
    db = MagicMock()
    db.scalars.return_value.all.side_effect = [[document], [version], [template], [audio], [transcript]]
    result = retention.expire_unbacked_content(db, dry_run=False, now=NOW)
    assert all(count == 1 for count in result["expired"].values())
    assert document.content == "" and document.template_values_snapshot is None
    assert version.content_html == "" and version.content_json == {}
    assert template.content_html == template.original_content_html == ""
    assert template.formatted_content_html is None
    assert audio.file_data is None
    assert transcript.transcript is None and transcript.file_data == b"keep"
    for row in (document, version, template, audio):
        assert row.content_expired_at == NOW
    assert transcript.transcript_expired_at == NOW
    for call in db.scalars.call_args_list:
        assert "FOR UPDATE SKIP LOCKED" in str(compile_query(call.args[0]))
    db.delete.assert_not_called()


def test_warning_windows_and_owner_filter():
    db = MagicMock()
    db.execute.return_value = []
    owner = uuid4()
    assert notices.generate_retention_notices(db, owner_id=owner, now=NOW) == {"created": 0}
    assert db.execute.call_count == 15
    for category in range(5):
        for index, days in enumerate(((7, 12), (12, 14), (14, 15))):
            compiled = compile_query(db.execute.call_args_list[category * 3 + index].args[0])
            dates = {value for value in compiled.params.values() if isinstance(value, datetime)}
            assert dates == {NOW - timedelta(days=day) for day in days}
            assert owner in compiled.params.values()
            assert "NOT (EXISTS" in str(compiled)


@pytest.mark.parametrize("inserted", [False, True])
def test_warning_insert_is_conflict_safe(monkeypatch, inserted):
    resources = notices.pending_resources()
    monkeypatch.setattr(notices, "pending_resources", lambda: {"document": resources["document"]})
    db = MagicMock()
    owner, rid = uuid4(), uuid4()
    started = NOW - timedelta(days=7)
    result = MagicMock()
    result.rowcount = -1
    result.scalar_one_or_none.return_value = uuid4() if inserted else None
    db.execute.side_effect = [[(rid, owner, started)], result, [], []]
    assert notices.generate_retention_notices(db, now=NOW) == {"created": int(inserted)}
    result.scalar_one_or_none.assert_called_once()
    statement = str(compile_query(db.execute.call_args_list[1].args[0]))
    assert "ON CONFLICT ON CONSTRAINT uq_retention_notice_event DO NOTHING" in statement
    assert "RETURNING" in statement


def test_pending_warning_protects_backup_references():
    for kind, query in notices.pending_resources().items():
        sql = str(compile_query(query))
        if kind in ("document", "formatted_version", "custom_template"):
            assert "canonical_content_sha256 IS NULL" in sql
            assert "canonical_drive_file_id IS NULL" in sql
        if kind in ("document", "formatted_version", "audio"):
            assert ".drive_file_id IS NULL" in sql
            assert "backup_status !=" in sql
        if kind == "transcript":
            assert "transcript_sha256 IS NULL" in sql
            assert "transcript_drive_file_id IS NULL" in sql
