"""Exercise real ORM flush/commit/reload without connecting to configured DB."""
import base64
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import registry, Session

from app.services.fallback_row_storage import write_payload, read_payload
from app.services.fallback_encryption_migration import pending_values


@pytest.fixture
def database():
    engine = sa.create_engine("sqlite://")
    mapper = registry()
    table = sa.Table("documents", mapper.metadata,
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("content_encrypted", sa.Text),
        sa.Column("template_values_snapshot", sa.Text),
        sa.Column("template_values_snapshot_encrypted", sa.Text))
    class Row:
        pass
    mapper.map_imperatively(Row, table)
    mapper.metadata.create_all(engine)
    config = SimpleNamespace(fallback_content_encryption_enabled=True,
        fallback_content_encryption_keys=json.dumps({
            "test": base64.b64encode(b"x" * 32).decode()}),
        fallback_content_encryption_active_key="test")
    try:
        yield engine, Row, config
    finally:
        mapper.dispose()
        engine.dispose()


def test_persist_reload_and_raw_columns(database):
    engine, Row, config = database
    rid = uuid4()
    values = {"content": "गोपनीय legal text",
              "template_values_snapshot": '{"client":"example"}'}
    with Session(engine) as db:
        row = Row(id=rid, **values)
        db.add(row)
        write_payload(config, row, "documents", values)
        db.commit()
    with engine.connect() as conn:
        raw = conn.execute(sa.text(
            "SELECT content, template_values_snapshot, content_encrypted, "
            "template_values_snapshot_encrypted FROM documents")).one()
        assert raw[0:2] == ("", None)
        assert all(value.startswith("v1:test:") for value in raw[2:])
    with Session(engine) as db:
        row = db.get(Row, rid)
        assert read_payload(config, row, "documents") == values
        assert pending_values(row, tuple(values)) == {}


def test_flush_rollback_preserves_existing_plaintext(database):
    engine, Row, config = database
    rid = uuid4()
    with Session(engine) as db:
        db.add(Row(id=rid, content="legacy", template_values_snapshot=None))
        db.commit()
        row = db.get(Row, rid)
        write_payload(config, row, "documents", {"content": "legacy"})
        db.flush()
        assert row.content_encrypted
        db.rollback()
    with Session(engine) as db:
        row = db.get(Row, rid)
        assert row.content == "legacy"
        assert row.content_encrypted is None


def test_migrate_legacy_then_edit_and_reload(database):
    engine, Row, config = database
    rid = uuid4()
    with Session(engine) as db:
        db.add(Row(id=rid, content="legacy", template_values_snapshot="snapshot"))
        db.commit()
        row = db.get(Row, rid)
        values = pending_values(row, ("content", "template_values_snapshot"))
        write_payload(config, row, "documents", values)
        db.commit()
        row = db.get(Row, rid)
        write_payload(config, row, "documents", {"content": "edited"})
        db.commit()
    with Session(engine) as db:
        row = db.get(Row, rid)
        assert read_payload(config, row, "documents") == {
            "content": "edited", "template_values_snapshot": "snapshot"}
        assert row.content == ""
        assert row.template_values_snapshot is None
