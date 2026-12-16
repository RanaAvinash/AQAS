import os

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text

from app.db import Base, Database

POSTGRES_URL = os.environ.get("AQAS_TEST_POSTGRES_URL")
HEAD = "0006"


def _diff(db: Database):
    with db.engine.connect() as conn:
        ctx = MigrationContext.configure(conn, opts={"compare_type": True})
        return compare_metadata(ctx, Base.metadata)


def test_fresh_database_matches_models(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'fresh.db'}")
    db.migrate()
    assert _diff(db) == []
    db.migrate()  # running again is a no-op


def test_pre_migration_database_is_stamped_and_upgraded(tmp_path):
    """Databases made by create_all before Alembic existed keep their data."""
    db = Database(f"sqlite:///{tmp_path / 'legacy.db'}")
    later = {
        "ai_events",
        "transcript_segments",
        "case_references",
        "code_suggestions",
        "document_summaries",
    }
    legacy_tables = [t for name, t in Base.metadata.tables.items() if name not in later]
    Base.metadata.create_all(db.engine, tables=legacy_tables)
    with db.engine.begin() as conn:
        # Columns added to existing tables by later migrations.
        for column in ("transcript_status", "transcript_error"):
            conn.execute(text(f"ALTER TABLE documents DROP COLUMN {column}"))
        conn.execute(
            text(
                "INSERT INTO projects (name, description, created_at) "
                "VALUES ('Old', '', '2026-01-01')"
            )
        )

    db.migrate()

    tables = set(inspect(db.engine).get_table_names())
    assert later | {"alembic_version"} <= tables
    with db.engine.connect() as conn:
        assert conn.execute(text("SELECT name FROM projects")).scalar() == "Old"
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == HEAD
    assert _diff(db) == []


@pytest.mark.skipif(not POSTGRES_URL, reason="set AQAS_TEST_POSTGRES_URL to test PostgreSQL")
def test_migrations_on_postgres():
    db = Database(POSTGRES_URL)
    with db.engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    db.migrate()
    assert _diff(db) == []
