import importlib.util
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations


def load_revision():
    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0039_fallback_encryption.py"
    spec = importlib.util.spec_from_file_location("fallback_encryption_revision", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_additive_migration_preserves_data_and_guards_downgrade():
    revision = load_revision()
    engine = sa.create_engine("sqlite://")
    try:
        with engine.begin() as conn:
            metadata = sa.MetaData()
            for table, fields in revision.FIELDS.items():
                sa.Table(table, metadata, sa.Column("id", sa.Integer, primary_key=True),
                         *(sa.Column(field, sa.Text) for field in fields))
            metadata.create_all(conn)
            for table in metadata.tables.values():
                conn.execute(table.insert().values(id=1, **{
                    column.name: "legacy" for column in table.columns if column.name != "id"
                }))
            with Operations.context(MigrationContext.configure(conn)):
                revision.upgrade()
                for table, fields in revision.FIELDS.items():
                    columns = {column["name"] for column in sa.inspect(conn).get_columns(table)}
                    for field in fields:
                        assert field + "_encrypted" in columns
                        assert conn.execute(sa.text(f"SELECT {field}, {field}_encrypted FROM {table}")).one() == ("legacy", None)
                conn.execute(sa.text("UPDATE documents SET content_encrypted = 'test-envelope'"))
                with pytest.raises(RuntimeError, match="Cannot downgrade"):
                    revision.downgrade()
                conn.execute(sa.text("UPDATE documents SET content_encrypted = NULL"))
                revision.downgrade()
                for table, fields in revision.FIELDS.items():
                    columns = {column["name"] for column in sa.inspect(conn).get_columns(table)}
                    assert columns == {"id", *fields}
                    assert conn.execute(sa.text(f"SELECT count(*) FROM {table}")).scalar_one() == 1
    finally:
        engine.dispose()


def test_postgres_real_migration_preservation_and_downgrade():
    """Run real revisions in a disposable schema, never in the public schema."""
    import os
    import uuid
    from sqlalchemy.engine import make_url
    from app.core.content_encryption import ContentEncryption

    raw = os.environ.get("VOICEDOCS_TEST_DATABASE_URL")
    if not raw:
        pytest.skip("Explicit isolated PostgreSQL test URL required")
    url = make_url(raw)
    assert url.get_backend_name() == "postgresql"
    assert url.host in ("localhost", "127.0.0.1")
    assert url.database == "voicedocs_security_test"
    schema = "migration_security_" + uuid.uuid4().hex
    engine = sa.create_engine(url)
    revision = load_revision()
    try:
        with engine.begin() as conn:
            conn.execute(sa.schema.CreateSchema(schema))
            conn.execute(sa.text(f'SET LOCAL search_path TO "{schema}"'))
            metadata = sa.MetaData()
            # Minimal pre-0039 tables exercise all ten real migration columns.
            for table, fields in revision.FIELDS.items():
                types = {"file_data": sa.LargeBinary, "content_json": sa.JSON,
                         "legal_metadata": sa.JSON}
                sa.Table(table, metadata, sa.Column("id", sa.Integer, primary_key=True),
                         *(sa.Column(field, types.get(field, sa.Text)()) for field in fields))
            metadata.create_all(conn)
            expected = {}
            for table in metadata.tables.values():
                values = {column.name: (b"synthetic audio" if isinstance(column.type, sa.LargeBinary)
                          else {"sample": "synthetic"} if isinstance(column.type, sa.JSON)
                          else "synthetic legacy content") for column in table.columns if column.name != "id"}
                expected[table.name] = values
                conn.execute(table.insert().values(id=1, **values))
            with Operations.context(MigrationContext.configure(conn)):
                revision.upgrade()
                for table, fields in revision.FIELDS.items():
                    for field in fields:
                        row = conn.execute(sa.text(f"SELECT {field}, {field}_encrypted FROM {table}")).one()
                        assert row[0] == expected[table][field]
                        assert row[1] is None
                cipher = ContentEncryption({"test": os.urandom(32)}, "test")
                envelope = cipher.encrypt(b"synthetic legacy content", context=b"test-record")
                conn.execute(sa.text("UPDATE documents SET content_encrypted=:value"), {"value": envelope})
                with pytest.raises(RuntimeError, match="Cannot downgrade"):
                    revision.downgrade()
                assert conn.execute(sa.text("SELECT content_encrypted FROM documents")).scalar_one() == envelope
                conn.execute(sa.text("UPDATE documents SET content_encrypted=NULL"))
                revision.downgrade()
                for table in metadata.tables.values():
                    assert conn.execute(table.select()).mappings().one() == {"id": 1, **expected[table.name]}
            conn.execute(sa.schema.DropSchema(schema, cascade=True))
    finally:
        engine.dispose()
