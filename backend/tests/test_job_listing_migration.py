"""Backward-compatible shared company listing columns."""

from __future__ import annotations

from app.migrate import ensure_schema
from sqlalchemy import create_engine, inspect, text


def test_existing_job_rows_get_safe_shared_and_level_defaults() -> None:
    engine = create_engine("sqlite://")
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "CREATE TABLE cvs (id VARCHAR(40) PRIMARY KEY, owner_id VARCHAR(40))"
                )
            )
            connection.execute(
                text("CREATE TABLE certificates (id VARCHAR(40) PRIMARY KEY)")
            )
            connection.execute(
                text(
                    "CREATE TABLE users (id VARCHAR(40) PRIMARY KEY, role VARCHAR(16), "
                    "created_at VARCHAR(40))"
                )
            )
            connection.execute(
                text(
                    "CREATE TABLE file_assets (id VARCHAR(40) PRIMARY KEY, "
                    "stored_name VARCHAR(64))"
                )
            )
            connection.execute(
                text("CREATE TABLE canva_auth (id VARCHAR(40) PRIMARY KEY)")
            )
            connection.execute(
                text(
                    "CREATE TABLE job_listings ("
                    "id VARCHAR(40) PRIMARY KEY, "
                    "owner_id VARCHAR(40), "
                    "source VARCHAR(16) DEFAULT 'volunteer' NOT NULL, "
                    "is_demo BOOLEAN DEFAULT FALSE NOT NULL, "
                    "headcount INTEGER)"
                )
            )
            connection.execute(
                text(
                    "CREATE TABLE job_requirements ("
                    "id VARCHAR(40) PRIMARY KEY, listing_id VARCHAR(40), "
                    "category VARCHAR(16), value TEXT, position INTEGER)"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO job_listings (id, owner_id, source, is_demo) "
                    "VALUES ('existing-1', 'user-1', 'volunteer', FALSE)"
                )
            )

        ensure_schema(engine)

        columns = {item["name"] for item in inspect(engine).get_columns("job_listings")}
        assert {
            "is_shared",
            "source_file",
            "level",
            "requirements_reviewed_at",
        } <= columns
        requirement_columns = {
            item["name"] for item in inspect(engine).get_columns("job_requirements")
        }
        assert "priority" in requirement_columns
        with engine.connect() as connection:
            row = connection.execute(
                text(
                    "SELECT is_shared, source_file, level, requirements_reviewed_at "
                    "FROM job_listings "
                    "WHERE id = 'existing-1'"
                )
            ).one()
        assert row == (0, "", "unclassified", "legacy")
    finally:
        engine.dispose()
