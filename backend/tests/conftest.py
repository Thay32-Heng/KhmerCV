"""Test bootstrap.

Environment is set BEFORE ``app`` is imported, because ``app.config`` reads it at
import time. Crucially ``DATABASE_URL`` is cleared: ``backend/.env`` points at the
hosted Neon database, and a test run must never touch it.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="khmercv-tests-"))

os.environ.update(
    {
        "DATABASE_URL": "",
        "KHMERCV_DB_PATH": str(_TMP / "test.sqlite3"),
        "KHMERCV_UPLOAD_DIR": str(_TMP / "uploads"),
        "KHMERCV_AUTH_MODE": "off",
        "KHMERCV_SECRET_KEY": "test-only-secret",
        "KHMERCV_FILE_STORAGE": "local",
        "KHMERCV_AI_PROVIDER": "none",
        "KHMERCV_AI_API_KEY": "",
        "KHMERCV_AI_MODEL": "",
    }
)

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="session")
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client
