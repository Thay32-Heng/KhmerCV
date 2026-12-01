"""The editable PowerPoint export: structure, not pixel-perfect layout."""

from __future__ import annotations

import io

from fastapi.testclient import TestClient
from PIL import Image
from pptx import Presentation
from pptx.oxml.ns import qn
from pptx.util import Mm

from app.pptx_view import _photo_png, build_cv_pptx
from app.schemas import Certificate, CVOut

ROW = """Name\tGender\tDOB\tPhone\tAddress\tEducation\tWork\t2nd\t3rd\tCerts\tLangs\tReference\tRecommendation\tPosition\tSoft skills
Seng Hour\tMale\t08.07.1987\t0883364466\tSandaor Village\t1999-2002 Primary School\t2009-2010 Garment Factory Worker\t\t\t2008 Basic Computer\tKorean a little\tHem Chankanha Farmer 0883364466\t\t\t"""

PERSON = {
    "name_km": "សេង ហួរ",
    "name_en": "Seng Huor",
    "gender": "Male",
    "birth_date": "8 July 1987",
    "phone": "0883364466",
    "phone_is_telegram": True,
    "address_km": "ភូមិសណ្ដោរ",
    "address_en": "Sandaor Village",
    "experiences": [
        {
            "start": "2009",
            "end": "2010",
            "title_en": "Garment Factory Worker",
            "description_en": "Worked in a garment factory.",
            "description_km": "ធ្វើការរោងចក្រ",
        }
    ],
    "education": [
        {
            "start": "1999",
            "end": "2002",
            "institution": "Ang Serei Primary School",
            "level": "Primary",
        }
    ],
    "certificates": [{"date": "2008", "name": "Basic Computer", "provider": "HRCC"}],
    "skills": ["Teamwork"],
    "languages": [{"name": "Korean", "proficiency": "Basic"}],
    "reference": {"name": "Hem Chankanha", "occupation": "Farmer", "phone": "0883364466"},
}


class JsonProvider:
    name = "fake"

    def complete_json(self, system: str, user: str):
        return PERSON, ""


def _imported(client: TestClient, monkeypatch) -> str:
    monkeypatch.setattr("app.import_cv._build_translator", lambda settings: JsonProvider())
    response = client.post("/api/cvs/import", json={"row": ROW})
    assert response.status_code == 201, response.text
    return response.json()["cv"]["id"]


def test_pptx_is_a_real_powerpoint_file(client: TestClient, monkeypatch) -> None:
    cv_id = _imported(client, monkeypatch)

    response = client.get(f"/api/cvs/{cv_id}/pptx")

    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    )
    assert "attachment" in response.headers["content-disposition"]
    assert ".pptx" in response.headers["content-disposition"]

    deck = Presentation(io.BytesIO(response.content))
    assert deck.slide_width == Mm(210)
    assert deck.slide_height == Mm(297)
    assert len(deck.slides) == 1


def test_pptx_carries_the_cv_content(client: TestClient, monkeypatch) -> None:
    cv_id = _imported(client, monkeypatch)

    deck = Presentation(io.BytesIO(client.get(f"/api/cvs/{cv_id}/pptx").content))
    slide = deck.slides[0]
    text = " ".join(
        shape.text_frame.text for shape in slide.shapes if shape.has_text_frame
    )
    upper = text.upper()

    assert "SENG HUOR" in upper
    assert "WORK EXPERIENCE" in upper
    assert "EDUCATION" in upper
    assert "SHORT COURSES" in upper
    assert "SOFT SKILLS" in upper
    assert "Garment Factory Worker" in text
    assert "Ang Serei Primary School" in text
    assert "Basic Computer" in text
    assert "Seang Mengsang" in text  # the default reference
    assert "Khmer" in text
    assert "(Telegram)" in text


def test_pptx_keeps_ascii_filenames(client: TestClient, monkeypatch) -> None:
    cv_id = _imported(client, monkeypatch)

    response = client.get(f"/api/cvs/{cv_id}/pptx")

    disposition = response.headers["content-disposition"]
    disposition.encode("latin-1")  # must not raise
    assert "Seng-Huor-CV-" in disposition


def test_pptx_of_an_unknown_cv_is_404(client: TestClient) -> None:
    assert client.get("/api/cvs/does-not-exist/pptx").status_code == 404


def test_the_portrait_is_a_picture_filled_frame() -> None:
    """Canva keeps an image-filled shape as an editable frame, so the portrait
    must not arrive as one flat picture (nor the mat disappear with it)."""
    source = io.BytesIO()
    Image.new("RGB", (300, 400), "white").save(source, format="PNG")
    cv = CVOut(id="x", created_at="", updated_at="")

    slide = Presentation(io.BytesIO(build_cv_pptx(cv, source.getvalue()))).slides[0]
    frames = [s for s in slide.shapes if s._element.spPr.find(qn("a:blipFill")) is not None]

    assert len(frames) == 1
    frame = frames[0]
    # 208 sidebar - 2*6 mat padding - 2*3 white keyline = 190 CSS px wide;
    # 200 photo height - the same insets = 182 CSS px tall.
    assert round(frame.width / 36000, 2) == 50.25
    assert round(frame.height / 36000, 2) == 48.14


def test_the_portrait_png_keeps_its_rounded_corners() -> None:
    source = io.BytesIO()
    Image.new("RGB", (300, 400), "white").save(source, format="PNG")
    cv = CVOut(id="x", created_at="", updated_at="")

    image = Image.open(io.BytesIO(_photo_png(source.getvalue(), cv, 196, 206)))

    assert image.size == (588, 618)  # 3x the 196x206 frame
    frame = image.convert("RGBA")
    assert frame.getpixel((294, 309)) == (255, 255, 255, 255)  # the portrait
    assert frame.getpixel((0, 0)) == (0, 0, 0, 0)  # rounded, so the corner is empty


def test_certificate_photographs_get_their_own_sheets() -> None:
    """The site prints certificate photos as six-per-sheet appendix pages; the
    deck has to carry them too, or Canva imports a CV with no certificates."""
    source = io.BytesIO()
    Image.new("RGB", (300, 400), "white").save(source, format="PNG")
    cv = CVOut(id="x", created_at="", updated_at="")

    deck = Presentation(io.BytesIO(build_cv_pptx(cv, None, [source.getvalue()] * 7)))

    assert len(deck.slides) == 3  # the CV, then 6 + 1 on two appendix sheets


def _preset(shape) -> str:
    geom = shape._element.spPr.find(qn("a:prstGeom"))
    return "" if geom is None else str(geom.get("prst") or "")


def _paragraphs(raw: bytes) -> list[str]:
    deck = Presentation(io.BytesIO(raw))
    return [
        paragraph.text.strip()
        for slide in deck.slides
        for shape in slide.shapes
        if getattr(shape, "has_text_frame", False)
        for paragraph in shape.text_frame.paragraphs  # type: ignore[attr-defined]
        if paragraph.text.strip()
    ]


def test_short_course_is_the_name_then_the_year_under_it() -> None:
    """One entry = name, then the year on its own line. No bullet, no prefix."""
    cv = CVOut(
        id="x",
        created_at="",
        updated_at="",
        certificates=[
            Certificate(
                id="c1",
                name="Microsoft Office (Word, Excel, PowerPoint)",
                date="2010",
            ),
            Certificate(
                id="c2",
                name="Furniture Decoration Skills Training",
                organization="HRCC",
                date="2026",
            ),
        ],
    )

    paragraphs = _paragraphs(build_cv_pptx(cv, None, []))

    first = paragraphs.index("Microsoft Office (Word, Excel, PowerPoint)")
    second = paragraphs.index("Furniture Decoration Skills Training — HRCC")
    assert paragraphs[first + 1] == "2010"
    assert paragraphs[second + 1] == "2026"
    assert not any("•" in line for line in (paragraphs[first], paragraphs[second]))


def test_navy_draws_the_rail_and_the_circle_portrait() -> None:
    """Navy Circle is a different sheet, not a recoloured Modern Blue one."""
    from app.pptx_view import _mm

    source = io.BytesIO()
    Image.new("RGB", (300, 400), "white").save(source, format="PNG")
    cv = CVOut(id="x", created_at="", updated_at="", template="navy", name_en="Sok Dara")

    slide = Presentation(
        io.BytesIO(build_cv_pptx(cv, source.getvalue(), template="navy"))
    ).slides[0]

    rail = [s for s in slide.shapes if s.left == 0 and s.top == 0 and s.width == _mm(286)]
    assert rail, "the 286px navy rail is missing"
    assert rail[0].height == _mm(1123)

    frames = [s for s in slide.shapes if s._element.spPr.find(qn("a:blipFill")) is not None]
    assert len(frames) == 1
    assert _preset(frames[0]) == "ellipse", "the navy portrait must be circular"


def test_an_unknown_template_falls_back_to_modern() -> None:
    cv = CVOut(id="x", created_at="", updated_at="", template="navy")

    slide = Presentation(io.BytesIO(build_cv_pptx(cv, template="ribbon"))).slides[0]

    # Modern Blue always paints the rounded sidebar card first.
    assert _preset(slide.shapes[0]) == "roundRect"


def test_the_requested_template_reaches_the_pptx(client: TestClient, monkeypatch) -> None:
    """The route must pass the CV's template through, or every deck is Modern."""
    cv_id = _imported(client, monkeypatch)
    assert client.put(f"/api/cvs/{cv_id}", json={"template": "navy"}).status_code == 200

    deck = Presentation(io.BytesIO(client.get(f"/api/cvs/{cv_id}/pptx").content))

    assert _preset(deck.slides[0].shapes[0]) == "rect"  # the rail, not a rounded card


def test_slate_rail_gets_its_own_deck() -> None:
    """Choosing Slate Rail must not ship a Modern Blue deck to Canva."""
    cv = CVOut(
        id="x",
        created_at="",
        updated_at="",
        template="muth",
        name_en="Thol Samnang",
        position_en="Furniture Installation",
        profile_en="Furniture installer with five years of experience.",
        profile_enabled=True,
        experiences=[
            {
                "id": "e1",
                "title_en": "Furniture Installation Worker",
                "location": "Korea",
                "start": "2013",
                "end": "2018",
                "description_km": "ដំឡើងគ្រឿងសង្ហារឹម",
                "description_en": "Installed chairs and furniture.",
                "source_snapshot": "ដំឡើងគ្រឿងសង្ហារឹម",
                "approved": True,
            }
        ],
        education=[
            {"id": "d1", "institution": "Wat Koh High School", "start": "2009", "end": "2012"}
        ],
        skills_en=["Teamwork"],
        languages=[{"id": "l1", "name": "Khmer", "proficiency": "Native"}],
        certificates=[Certificate(id="c1", name="Microsoft Office", date="2010")],
        references=[
            {"id": "r1", "name": "Seang Mengsang", "relationship": "HRCC", "phone": "092 499 747"}
        ],
    )

    paragraphs = _paragraphs(build_cv_pptx(cv, None, [], template="muth"))

    assert "THOL SAMNANG" in paragraphs
    assert "ABOUT ME" in paragraphs
    assert "WORK EXPERIENCE" in paragraphs
    assert "TRAINING AND COURSES" in paragraphs
    assert "REFERENCE" in paragraphs
    # Modern Blue's band wording must not leak into the rail deck.
    assert "Short courses" not in paragraphs
    assert not any("Position applied for" in line for line in paragraphs)
    # Course entries keep the shared name-then-year order.
    first = paragraphs.index("Microsoft Office")
    assert paragraphs[first + 1] == "2010"


def test_slate_rail_portrait_is_a_circle() -> None:
    source = io.BytesIO()
    Image.new("RGB", (300, 400), "white").save(source, format="PNG")
    cv = CVOut(
        id="x", created_at="", updated_at="", template="muth",
        name_en="Sok Dara", photo_crop_confirmed=True,
    )

    deck = Presentation(
        io.BytesIO(build_cv_pptx(cv, source.getvalue(), [], template="muth"))
    )

    portrait = next(shape for shape in deck.slides[0].shapes if shape.name == "Portrait")
    assert _preset(portrait) == "ellipse"
    assert portrait._element.spPr.find(qn("a:blipFill")) is not None


def test_a_corrupt_icon_asset_never_breaks_the_export(monkeypatch, tmp_path) -> None:
    """A stripped asset costs the glyph, not the document.

    The icons were once committed as 129-byte Git LFS pointers, and every PPTX
    export answered 500 with ``PIL.UnidentifiedImageError``.
    """
    from app import pptx_view

    (tmp_path / "phone.png").write_bytes(
        b"version https://git-lfs.github.com/spec/v1\noid sha256:deadbeef\n"
    )
    monkeypatch.setattr(pptx_view, "_ICON_DIR", tmp_path)
    pptx_view._icon_png.cache_clear()
    try:
        assert pptx_view._icon_png("phone") is None
        cv = CVOut(
            id="x",
            created_at="",
            updated_at="",
            template="muth",
            name_en="Sok Dara",
            phone="012345678",
        )
        deck = Presentation(io.BytesIO(build_cv_pptx(cv, None, [], template="muth")))
        assert deck.slides
    finally:
        pptx_view._icon_png.cache_clear()


def test_a_truncated_icon_is_skipped_not_exported(monkeypatch, tmp_path) -> None:
    """A file with a valid PNG signature but junk bytes fails inside pptx itself."""
    from app import pptx_view

    (tmp_path / "phone.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"not really a png")
    monkeypatch.setattr(pptx_view, "_ICON_DIR", tmp_path)
    pptx_view._icon_png.cache_clear()
    try:
        assert pptx_view._icon_png("phone") is not None  # passes the signature check
        cv = CVOut(
            id="x",
            created_at="",
            updated_at="",
            template="muth",
            name_en="Sok Dara",
            phone="012345678",
        )
        deck = Presentation(io.BytesIO(build_cv_pptx(cv, None, [], template="muth")))
        assert deck.slides
    finally:
        pptx_view._icon_png.cache_clear()


def test_slate_rail_respects_the_about_me_toggle() -> None:
    cv = CVOut(
        id="x", created_at="", updated_at="", template="muth",
        name_en="Sok Dara",
        profile_en="Furniture installer with five years of experience.",
        profile_enabled=False,
    )

    paragraphs = _paragraphs(build_cv_pptx(cv, None, [], template="muth"))

    assert "ABOUT ME" not in paragraphs
    assert "Furniture installer with five years of experience." not in paragraphs
