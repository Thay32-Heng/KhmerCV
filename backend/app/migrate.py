"""Idempotent schema additions for databases created before accounts existed.

``Base.metadata.create_all`` creates missing tables but never alters existing
ones, so the multi-user columns have to be added explicitly. Each change runs in
its own transaction, which keeps a race between two cold starts from poisoning
the whole migration.
"""

from __future__ import annotations

import logging

from sqlalchemy import Engine, inspect, text

logger = logging.getLogger("khmercv.migrate")

_ADDITIONS = (
    ("cvs", "owner_id", "VARCHAR(40)"),
    ("cvs", "phone_telegram", "BOOLEAN DEFAULT FALSE NOT NULL"),
    ("cvs", "profile_km", "TEXT DEFAULT '' NOT NULL"),
    ("cvs", "profile_en", "TEXT DEFAULT '' NOT NULL"),
    ("cvs", "profile_enabled", "BOOLEAN DEFAULT TRUE NOT NULL"),
    ("cvs", "skills_note_en", "TEXT DEFAULT '' NOT NULL"),
    ("cvs", "detail_level", "VARCHAR(8) DEFAULT 'low' NOT NULL"),
    ("certificates", "original_file_id", "VARCHAR(40)"),
    ("job_listings", "owner_id", "VARCHAR(40)"),
    ("job_listings", "headcount", "INTEGER"),
    ("job_listings", "category", "VARCHAR(64) DEFAULT '' NOT NULL"),
    ("job_listings", "salary", "TEXT DEFAULT '' NOT NULL"),
    ("job_listings", "benefits", "TEXT DEFAULT '' NOT NULL"),
    ("job_listings", "responsibilities", "TEXT DEFAULT '' NOT NULL"),
    ("job_listings", "is_shared", "BOOLEAN DEFAULT FALSE NOT NULL"),
    ("job_listings", "source_file", "TEXT DEFAULT '' NOT NULL"),
    ("job_listings", "level", "VARCHAR(16) DEFAULT 'unclassified' NOT NULL"),
    ("job_listings", "requirements_reviewed_at", "VARCHAR(40)"),
    ("job_listings", "published_at", "VARCHAR(40)"),
    ("job_listings", "company_id", "VARCHAR(40)"),
    ("job_listings", "admin_archived", "BOOLEAN DEFAULT FALSE NOT NULL"),
    ("job_requirements", "priority", "VARCHAR(16) DEFAULT 'preferred' NOT NULL"),
    ("users", "token_version", "INTEGER DEFAULT 0 NOT NULL"),
    ("file_assets", "data", "BYTEA"),
    ("canva_auth", "is_shared", "BOOLEAN DEFAULT FALSE NOT NULL"),
    # Set when an account is deleted: the row stays, and this stops the boot-time
    # adoption pass from handing it to an administrator.
    ("cvs", "released_at", "VARCHAR(40)"),
    ("job_listings", "released_at", "VARCHAR(40)"),
    # Idempotency for the chunked import: a retried /complete must return the CV
    # it already built instead of importing the same file twice.
    ("cv_import_uploads", "client_token", "VARCHAR(64)"),
    ("cv_import_uploads", "result_json", "TEXT"),
)


def _columns(engine: Engine, table: str) -> set[str]:
    inspector = inspect(engine)
    if table not in inspector.get_table_names():
        return set()
    return {column["name"] for column in inspector.get_columns(table)}


def _apply(engine: Engine, statement: str, table: str, column: str) -> None:
    try:
        with engine.begin() as connection:
            connection.execute(text(statement))
    except Exception:
        # A second cold start may have won the race; anything else must fail
        # loudly rather than boot with a missing column.
        if column not in _columns(engine, table):
            raise


def _nullable(engine: Engine, table: str, column: str) -> bool | None:
    inspector = inspect(engine)
    if table not in inspector.get_table_names():
        return None
    for item in inspector.get_columns(table):
        if item["name"] == column:
            return bool(item.get("nullable", True))
    return None


def _length(engine: Engine, table: str, column: str) -> int | None:
    """Declared VARCHAR length, or None when the column is not length-limited."""
    inspector = inspect(engine)
    if table not in inspector.get_table_names():
        return None
    for item in inspector.get_columns(table):
        if item["name"] == column:
            length = getattr(item["type"], "length", None)
            return int(length) if length else None
    return None


def ensure_schema(engine: Engine) -> None:
    is_sqlite = engine.dialect.name == "sqlite"
    is_new_review_column = "requirements_reviewed_at" not in _columns(
        engine, "job_listings"
    )
    # Publish state is the draft/live switch. A database that predates it must
    # not turn every visible listing into a draft on the first boot.
    is_new_published_column = "published_at" not in _columns(engine, "job_listings")
    tables = set(inspect(engine).get_table_names())
    for table, column, column_type in _ADDITIONS:
        if table not in tables:
            continue
        if column in _columns(engine, table):
            continue
        resolved = "BLOB" if is_sqlite and column_type == "BYTEA" else column_type
        if is_sqlite and column_type == "BYTEA":
            # SQLite has no BYTEA; a BLOB column behaves the same for us.
            resolved = "BLOB"
        _apply(engine, f"ALTER TABLE {table} ADD COLUMN {column} {resolved}", table, column)

    # The token lookup is on every retry; a fresh database gets the index from
    # the model, an existing one only from here.
    if "cv_import_uploads" in tables and "client_token" in _columns(
        engine, "cv_import_uploads"
    ):
        try:
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS ix_cv_import_uploads_client_token "
                        "ON cv_import_uploads (client_token)"
                    )
                )
        except Exception:  # noqa: BLE001 - a missing index is slow, not broken
            logger.warning("Could not ensure the CV import token index.", exc_info=True)

    if is_new_review_column and "job_listings" in inspect(engine).get_table_names():
        # Existing listings keep working as legacy-reviewed data. New listings
        # start unreviewed and must pass through the review workflow.
        with engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE job_listings SET requirements_reviewed_at = 'legacy' "
                    "WHERE requirements_reviewed_at IS NULL"
                )
            )

    if is_new_published_column and "job_listings" in inspect(engine).get_table_names():
        # Every row that existed before publish state keeps the visibility it
        # had. Archived rows are stamped too: archived wins in the status, and
        # a later restore must return the listing to live, not to a draft.
        columns = _columns(engine, "job_listings")
        stamp = "COALESCE(created_at, 'legacy')" if "created_at" in columns else "'legacy'"
        with engine.begin() as connection:
            connection.execute(
                text(
                    f"UPDATE job_listings SET published_at = {stamp} "
                    "WHERE published_at IS NULL"
                )
            )

    if not is_sqlite and "job_listings" in tables:
        # A split role id is ``ds-<hash>-<role-slug>``; the longest in the catalog
        # is 53 characters, so VARCHAR(40) rejected the insert on Postgres only
        # (SQLite ignores the length) and the boot seed took the API down.
        # The two child tables carry the same ids, so they widen with the parent.
        for table, column, size in (
            # Children first: widening the parent while a foreign key still
            # points at it can be refused, while widening the child is always
            # safe.
            ("job_requirements", "listing_id", 64),
            ("job_suggestions", "listing_id", 64),
            ("job_listings", "id", 64),
        ):
            current = _length(engine, table, column)
            if current is not None and current < size:
                _apply(
                    engine,
                    f"ALTER TABLE {table} ALTER COLUMN {column} TYPE VARCHAR({size})",
                    table,
                    column,
                )

    if not is_sqlite and "file_assets" in inspect(engine).get_table_names():
        # Cloud storage keeps bytes on the row; the filename becomes optional.
        # Best-effort: db mode writes a "db-<id>" sentinel name, so NULL is
        # never required. A privilege error here must not block startup.
        _apply(
            engine,
            "ALTER TABLE file_assets ALTER COLUMN stored_name DROP NOT NULL",
            "file_assets",
            "stored_name",
        )
        try:
            if _nullable(engine, "file_assets", "stored_name") is False:
                logger.warning(
                    "file_assets.stored_name is still NOT NULL; uploads use sentinel names."
                )
        except Exception:  # noqa: BLE001 - inspection must never block boot
            logger.warning("Could not verify file_assets.stored_name nullability.")

    # Adopt pre-account records into the first administrator. Released rows are
    # skipped: they belong to a deleted account and are kept as unowned records,
    # so handing them to the administrator would undo the deletion on this boot.
    if "users" in inspect(engine).get_table_names():
        with engine.begin() as connection:
            admin_id = connection.execute(
                text("SELECT id FROM users WHERE role = 'admin' ORDER BY created_at LIMIT 1")
            ).scalar()
            if admin_id:
                released_cvs = (
                    " AND released_at IS NULL"
                    if "released_at" in _columns(engine, "cvs")
                    else ""
                )
                connection.execute(
                    text(
                        f"UPDATE cvs SET owner_id = :owner "
                        f"WHERE owner_id IS NULL{released_cvs}"
                    ),
                    {"owner": admin_id},
                )
                released_listings = (
                    " AND released_at IS NULL"
                    if "released_at" in _columns(engine, "job_listings")
                    else ""
                )
                connection.execute(
                    text(
                        "UPDATE job_listings SET owner_id = :owner "
                        f"WHERE owner_id IS NULL AND is_demo = :is_demo{released_listings}"
                    ),
                    {"owner": admin_id, "is_demo": False},
                )
