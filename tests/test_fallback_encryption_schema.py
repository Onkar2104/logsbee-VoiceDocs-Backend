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
