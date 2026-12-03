"""The server print view keeps the certificate appendix the app prints.

The route is a plain-HTML fallback, so it has to carry the same six-per-page
grid the React preview uses; otherwise a volunteer who opens the URL gets a CV
whose certificates silently vanish.
"""

from __future__ import annotations

import io

from fastapi.testclient import TestClient
from PIL import Image

from app.print_view import render_cv_html
from app.schemas import CVOut


def _png() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (80, 110), "#ffffff").save(buffer, format="PNG")
    return buffer.getvalue()


def _cv_id(client: TestClient) -> str:
    created = client.post("/api/cvs", json={})
    assert created.status_code == 201, created.text
    cv_id = created.json()["id"]
    # Ids are unique across the whole database, so scope them to this CV: the
    # suite shares one SQLite file and another test already owns "c1".
    saved = client.put(
        f"/api/cvs/{cv_id}",
        json={
            "name_en": "Seng Huor",
            "certificates": [
                {"id": f"{cv_id}-c{index}", "date": "2020", "name": f"Course {index}"}
                for index in range(1, 8)
            ],
        },
    )
    assert saved.status_code == 200, saved.text
    return cv_id


def _upload(client: TestClient, cv_id: str, certificate_id: str) -> None:
    version = client.get(f"/api/cvs/{cv_id}").json()["version"]
    response = client.post(
        f"/api/cvs/{cv_id}/files?certificate_id={certificate_id}",
        files={"file": ("cert.png", _png(), "image/png")},
        headers={"If-Match": str(version)},
    )
    assert response.status_code == 200, response.text


def test_print_view_renders_six_certificates_per_sheet(client: TestClient) -> None:
    cv_id = _cv_id(client)
    for index in range(1, 8):
        _upload(client, cv_id, f"{cv_id}-c{index}")

    html = client.get(f"/api/cvs/{cv_id}/print").text

    assert html.count("<figure>") == 7
    assert html.count('class="sheet cert-sheet"') == 2
    assert "Certificates · page 1 of 2" in html
    assert "Certificates · page 2 of 2" in html
    assert "data:image/png;base64," in html


def test_print_view_without_certificate_files_has_no_appendix(client: TestClient) -> None:
    cv_id = _cv_id(client)

    html = client.get(f"/api/cvs/{cv_id}/print").text

    assert "cert-sheet" in html  # the stylesheet
    assert 'class="sheet cert-sheet"' not in html
    assert "<figure>" not in html


def test_render_cv_html_defaults_to_no_appendix() -> None:
    cv = CVOut(id="x", created_at="2026-01-01T00:00:00Z", updated_at="2026-01-01T00:00:00Z")

    assert "<figure>" not in render_cv_html(cv, None)


def test_short_course_prints_the_name_then_the_year(client: TestClient) -> None:
    """Name first, year on its own line under it — never "2020: Course"."""
    cv_id = _cv_id(client)

    html = client.get(f"/api/cvs/{cv_id}/print").text

    assert "<div class='course'><b>Course 1</b><span>2020</span></div>" in html
    assert "2020: Course 1" not in html
    # Courses are not bullet lines any more; Education keeps its bullet.
    assert "class='inline bullet'>Course" not in html


def test_english_only_generated_paragraph_is_disclosed_as_draft() -> None:
    """An English CV can have AI text with no Khmer beside it; it is still a draft."""
    from app.schemas import Experience

    cv = CVOut(
        id="english-only",
        created_at="2026-01-01T00:00:00Z",
        updated_at="2026-01-01T00:00:00Z",
        name_en="Sok Dara",
        experiences=[
            Experience(
                id="e1",
                title_en="Farm Worker",
                company="Fictional Farm Co.",
                description_en="Worked on a rice farm.",
                approved=False,
                result_type="ai",
            )
        ],
    )

    html = render_cv_html(cv, None)

    assert "DRAFT" in html
    assert "needs volunteer review" in html
