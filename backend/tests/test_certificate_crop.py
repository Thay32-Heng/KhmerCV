"""Certificate crops: the original is kept, the crop replaces the visible file."""

from __future__ import annotations

import io

from fastapi.testclient import TestClient
from PIL import Image


def _desk_photo() -> bytes:
    """A white 'paper' rectangle inside a brown 'desk' border."""
    image = Image.new("RGB", (400, 300), (104, 72, 48))
    for x in range(60, 340):
        for y in range(50, 250):
            image.putpixel((x, y), (250, 250, 248))
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def _square(colour: tuple[int, int, int] = (240, 240, 235)) -> bytes:
    image = Image.new("RGB", (80, 80), colour)
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def _certificate_with_file(client: TestClient, suffix: str) -> tuple[str, str, str]:
    cv_id = client.post("/api/cvs", json={}).json()["id"]
    cert_id = f"{cv_id}-{suffix}"
    saved = client.put(
        f"/api/cvs/{cv_id}",
        json={"certificates": [{"id": cert_id, "name": "Training", "date": "2024"}]},
    )
    assert saved.status_code == 200, saved.text
    version = saved.json()["version"]
    upload = client.post(
        f"/api/cvs/{cv_id}/files?certificate_id={cert_id}",
        files={"file": ("cert.png", _desk_photo(), "image/png")},
        headers={"If-Match": str(version)},
    )
    assert upload.status_code == 200, upload.text
    first = upload.json()["certificates"][0]["file_id"]
    return cv_id, cert_id, first


def test_crop_replaces_the_file_and_keeps_the_original(client: TestClient) -> None:
    cv_id, cert_id, first = _certificate_with_file(client, "crop")

    cropped = client.post(
        f"/api/cvs/{cv_id}/certificates/{cert_id}/crop",
        files={"file": ("crop.jpg", _square(), "image/jpeg")},
    )

    assert cropped.status_code == 200, cropped.text
    payload = cropped.json()
    assert payload["message"].startswith("Cropped")
    cert = payload["cv"]["certificates"][0]
    assert cert["file_id"] not in (None, first)
    assert cert["original_file_id"] == first


def test_restore_puts_the_uploaded_scan_back(client: TestClient) -> None:
    cv_id, cert_id, first = _certificate_with_file(client, "restore")
    cropped = client.post(
        f"/api/cvs/{cv_id}/certificates/{cert_id}/crop",
        files={"file": ("crop.jpg", _square(), "image/jpeg")},
    )
    assert cropped.status_code == 200, cropped.text

    restored = client.post(f"/api/cvs/{cv_id}/certificates/{cert_id}/restore")

    assert restored.status_code == 200, restored.text
    cert = restored.json()["cv"]["certificates"][0]
    assert cert["file_id"] == first
    assert cert["original_file_id"] is None


def test_crop_rejects_a_pdf(client: TestClient) -> None:
    cv_id, cert_id, _first = _certificate_with_file(client, "pdfcrop")
    response = client.post(
        f"/api/cvs/{cv_id}/certificates/{cert_id}/crop",
        files={"file": ("paper.pdf", b"%PDF-1.4 fake", "application/pdf")},
    )
    assert response.status_code in (400, 422)
