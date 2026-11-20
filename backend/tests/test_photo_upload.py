"""A phone-sized photo is accepted; an oversized one gets a clear 413."""

from __future__ import annotations

import io
import os

from fastapi.testclient import TestClient
from PIL import Image

from app.config import UPLOAD_LIMITS


def _noise_png(edge: int) -> bytes:
    image = Image.frombytes("RGB", (edge, edge), os.urandom(edge * edge * 3))
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def _cv(client: TestClient) -> tuple[str, int]:
    cv = client.post("/api/cvs", json={}).json()
    version = client.get(f"/api/cvs/{cv['id']}").json()["version"]
    return cv["id"], version


def test_a_two_megabyte_photo_is_accepted(client: TestClient) -> None:
    data = _noise_png(1000)  # ~3 MB of noise
    assert 2 * 1024 * 1024 < len(data) < UPLOAD_LIMITS["photo"]
    cv_id, version = _cv(client)

    response = client.post(
        f"/api/cvs/{cv_id}/photo",
        files={"photo": ("phone.png", data, "image/png")},
        headers={"If-Match": str(version)},
    )

    assert response.status_code == 200, response.text
    assert response.json()["photo_file_id"]


def test_an_oversized_photo_explains_the_limit(client: TestClient) -> None:
    data = _noise_png(1400)
    assert len(data) > UPLOAD_LIMITS["photo"]
    cv_id, version = _cv(client)

    response = client.post(
        f"/api/cvs/{cv_id}/photo",
        files={"photo": ("huge.png", data, "image/png")},
        headers={"If-Match": str(version)},
    )

    assert response.status_code == 413
    assert "4 MB" in response.json()["error"]["message"]
