"""Step 6: a realistic CV, end to end, through the real HTTP surface.

The point is not coverage — it is one honest scenario: a volunteer works on a CV
that looks like the ones the tool is built for (an HRCC-style two-column CV with a
Thai farm job, a Korean factory job, and a short course), and the approval gate is
proved to hold all the way to the printed page.

Every value here is fiction. No candidate data is copied from a real document.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.ai.provider import ProviderResult

# Khmer source text, written for this test only.
POSITION_KM = "ជំនួយការផលិតកម្ម"
ADDRESS_KM = "ភូមិសាមគ្គី ស្រុកបាកាន ខេត្តពោធិ៍សាត់"
FARM_KM = "ធ្វើការនៅកសិដ្ឋានបន្លែ ៤ ឆ្នាំ ដាំបន្លែ និងប្រមូលផល"
FACTORY_KM = "ធ្វើការនៅរោងចក្រ ២ ឆ្នាំ ត្រួតពិនិត្យគុណភាពផលិតផល"

FARM_EN = "Worked at a vegetable farm for four years, planting and harvesting crops."
FACTORY_EN = "Worked in a factory for two years, checking product quality."
POSITION_EN = "Production Assistant"
ADDRESS_EN = "Samaki Village, Bakan District, Pursat Province"


class ScriptedProvider:
    """Answers with the text this test registered for each Khmer source."""

    name = "scripted"

    def __init__(self, answers: dict[str, str]) -> None:
        self.answers = answers

    def translate(self, field_key: str, source: str, mode: str) -> ProviderResult:
        answer = self.answers.get(source)
        if answer is None:
            return ProviderResult(ok=False, code="provider_refused", provider=self.name)
        return ProviderResult(ok=True, text=answer, provider=self.name)


def _build_cv(client: TestClient) -> str:
    created = client.post("/api/cvs", json={"template": "modern"})
    assert created.status_code == 201, created.text
    return created.json()["id"]


def test_a_realistic_cv_cannot_complete_until_every_result_is_approved(
    client: TestClient, monkeypatch
) -> None:
    provider = ScriptedProvider(
        {
            POSITION_KM: POSITION_EN,
            ADDRESS_KM: ADDRESS_EN,
            FARM_KM: FARM_EN,
            FACTORY_KM: FACTORY_EN,
        }
    )
    monkeypatch.setattr("app.translation.default_translator", lambda: provider)

    cv_id = _build_cv(client)
    contact = {
        "name_km": "សុខ ដារា",
        "name_en": "Sok Dara",
        "position_km": POSITION_KM,
        "address_km": ADDRESS_KM,
        "phone": "012 345 678",
    }
    saved = client.put(f"/api/cvs/{cv_id}", json=contact)
    assert saved.status_code == 200, saved.text

    # Two jobs, exactly as a volunteer would enter them: Khmer first, English empty.
    body = client.get(f"/api/cvs/{cv_id}").json()
    farm_id, factory_id = f"farm-{cv_id[:8]}", f"factory-{cv_id[:8]}"
    updated = client.put(
        f"/api/cvs/{cv_id}",
        json={
            **contact,
            "experiences": [
                {
                    "id": farm_id,
                    "title_km": "កម្មករកសិដ្ឋាន",
                    "title_en": "Farm Worker",
                    "company": "Fictional Farm Co.",
                    "start": "2019",
                    "end": "2023",
                    "description_km": FARM_KM,
                },
                {
                    "id": factory_id,
                    "title_km": "កម្មកររោងចក្រ",
                    "title_en": "Factory Worker",
                    "company": "Fictional Factory Ltd.",
                    "start": "2023",
                    "end": "2025",
                    "description_km": FACTORY_KM,
                },
            ],
            "education": [
                {
                    "id": f"edu-{cv_id[:8]}",
                    "institution": "Fictional High School",
                    "level": "High school",
                    "start": "2012",
                    "end": "2018",
                }
            ],
            "languages": [
                {"id": f"l1-{cv_id[:8]}", "name": "Khmer", "proficiency": "Native"},
                {"id": f"l2-{cv_id[:8]}", "name": "Thai", "proficiency": "Basic"},
            ],
            "references": [
                {"id": f"ref-{cv_id[:8]}", "name": "Fictional Referee", "relationship": "Former supervisor"}
            ],
        },
    )
    assert updated.status_code == 200, updated.text
    assert body["id"] == cv_id

    # 1. Position and address: generate, then approve exactly that binding.
    for key, field in (("contact-position", "position_en"), ("contact-address", "address_en")):
        generated = client.post(f"/api/cvs/{cv_id}/translations/{key}/generate")
        assert generated.status_code == 200, generated.text
        assert generated.json().get("available") is True, generated.json()
        after = client.get(f"/api/cvs/{cv_id}").json()
        assert after[field].strip(), f"{field} stayed empty after a successful generation"
        approved = client.post(f"/api/cvs/{cv_id}/translations/{key}/approve")
        assert approved.status_code == 200, approved.text

    # A generation commits server-side and bumps the version. A client that kept
    # the old one would be told its next save conflicts, which it never did.
    probe = _build_cv(client)
    client.put(
        f"/api/cvs/{probe}",
        json={"name_km": "សុខ ដារា", "position_km": POSITION_KM, "phone": "012 345 678"},
    )
    version_before = client.get(f"/api/cvs/{probe}").json()["version"]
    assert client.post(f"/api/cvs/{probe}/translations/contact-position/generate").status_code == 200
    version_after = client.get(f"/api/cvs/{probe}").json()["version"]
    assert version_after > version_before

    stale = client.put(
        f"/api/cvs/{probe}",
        json={"name_km": "សុខ ដារា", "position_km": POSITION_KM, "phone": "012 345 678"},
        headers={"If-Match": str(version_before)},
    )
    assert stale.status_code == 409, stale.text
    fresh = client.put(
        f"/api/cvs/{probe}",
        json={"name_km": "សុខ ដារា", "position_km": POSITION_KM, "phone": "012 345 678"},
        headers={"If-Match": str(version_after)},
    )
    assert fresh.status_code == 200, fresh.text

    # 1. The name may be offered by AI, but a refusal writes nothing and the
    #    volunteer's own spelling is what gets approved.
    name_attempt = client.post(f"/api/cvs/{cv_id}/translations/contact-name/generate")
    assert name_attempt.status_code == 200, name_attempt.text
    assert name_attempt.json()["available"] is False
    assert client.post(f"/api/cvs/{cv_id}/translations/contact-name/approve").status_code == 200

    # 2. Both experience descriptions: generated but NOT yet approved.
    for experience_id in (farm_id, factory_id):
        generated = client.post(
            f"/api/cvs/{cv_id}/translations/experience:{experience_id}/generate"
        )
        assert generated.status_code == 200, generated.text
        assert generated.json().get("available") is True, generated.json()
        assert generated.json()["result_type"] == "ai"

    midway = client.get(f"/api/cvs/{cv_id}/validation").json()
    assert midway["complete"] is False
    assert any("needs volunteer review" in issue["message"].lower() for issue in midway["issues"])

    # A completed CV must be refused while an AI result is unapproved.
    refused = client.post(f"/api/cvs/{cv_id}/finish")
    assert refused.status_code == 422, refused.text
    assert client.get(f"/api/cvs/{cv_id}").json()["status"] == "Draft"
    codes = {issue["field"] for issue in refused.json()["error"]["details"]["issues"]}
    assert {"Farm Worker", "Factory Worker"} <= codes

    # 3. Approve both, and only now can the CV be completed.
    for experience_id in (farm_id, factory_id):
        approved = client.post(f"/api/cvs/{cv_id}/translations/experience:{experience_id}/approve")
        assert approved.status_code == 200, approved.text

    final = client.get(f"/api/cvs/{cv_id}/validation").json()
    assert final["complete"] is True, final["issues"]

    finished = client.post(f"/api/cvs/{cv_id}/finish")
    assert finished.status_code == 200, finished.text
    assert finished.json()["status"] == "Completed"


def test_the_printed_page_uses_linked_english_never_khmer_and_flags_unreviewed_text(
    client: TestClient, monkeypatch
) -> None:
    provider = ScriptedProvider({FARM_KM: FARM_EN})
    monkeypatch.setattr("app.translation.default_translator", lambda: provider)

    cv_id = _build_cv(client)
    client.put(
        f"/api/cvs/{cv_id}",
        json={
            "name_km": "សុខ ដារា",
            "name_en": "Sok Dara",
            "position_km": POSITION_KM,
            "position_en": "Production Assistant",
            "phone": "012 345 678",
            "experiences": [
                {
                    "id": f"farm-{cv_id[:8]}",
                    "title_en": "Farm Worker",
                    "description_km": FARM_KM,
                }
            ],
        },
    )
    generated = client.post(f"/api/cvs/{cv_id}/translations/experience:farm-{cv_id[:8]}/generate")
    assert generated.json().get("available") is True, generated.json()

    page = client.get(f"/api/cvs/{cv_id}/print")
    assert page.status_code == 200
    html = page.text

    # The layout is the reference one: a sidebar card, and the role under a
    # regular "Position applied for:" label with the value bold.
    assert "<aside>" in html
    assert "Position applied for" in html
    assert "Sok Dara" in html
    # A freshly generated result is bound to its source, so it prints — but the
    # Khmer paragraph must never leak into an English CV as body copy.
    assert FARM_EN in html
    assert FARM_KM not in html
    # Unapproved model text must be disclosed on the page itself.
    assert "needs volunteer review" in html

    client.post(f"/api/cvs/{cv_id}/translations/experience:farm-{cv_id[:8]}/approve")
    approved_html = client.get(f"/api/cvs/{cv_id}/print").text
    assert FARM_EN in approved_html
    assert FARM_KM not in approved_html
    assert "needs volunteer review" not in approved_html

    # Changing the Khmer text unlinks the result: the page must drop the stale
    # English instead of quietly printing words written for another sentence.
    client.put(
        f"/api/cvs/{cv_id}",
        json={
            "name_km": "សុខ ដារា",
            "name_en": "Sok Dara",
            "position_km": POSITION_KM,
            "position_en": "Production Assistant",
            "phone": "012 345 678",
            "experiences": [
                {
                    "id": f"farm-{cv_id[:8]}",
                    "title_en": "Farm Worker",
                    "description_km": FARM_KM + " និងថែរក្សាសត្វ",
                }
            ],
        },
    )
    changed_html = client.get(f"/api/cvs/{cv_id}/print").text
    assert FARM_EN not in changed_html


def test_editing_the_khmer_after_approval_never_blocks_completion(
    client: TestClient, monkeypatch
) -> None:
    """Most CVs arrive already in English, so the Khmer beside it is not a contract.

    Correcting the Khmer wording must leave the approved English usable instead of
    forcing a re-link or a second approval.
    """
    provider = ScriptedProvider({POSITION_KM: POSITION_EN})
    monkeypatch.setattr("app.translation.default_translator", lambda: provider)

    cv_id = _build_cv(client)
    contact = {
        "name_km": "សុខ ដារា",
        "name_en": "Sok Dara",
        "phone": "012 345 678",
    }
    assert client.put(f"/api/cvs/{cv_id}", json=contact).status_code == 200
    # A refused name generation still leaves the volunteer's spelling approvable.
    assert client.post(f"/api/cvs/{cv_id}/translations/contact-name/generate").status_code == 200
    assert client.post(f"/api/cvs/{cv_id}/translations/contact-name/approve").status_code == 200

    experience_id = f"exp-{cv_id[:8]}"
    experience = {
        "id": experience_id,
        "title_km": "កម្មករកសិដ្ឋាន",
        "title_en": "Farm Worker",
        "description_km": FARM_KM,
        "description_en": FARM_EN,
    }
    assert (
        client.put(
            f"/api/cvs/{cv_id}", json={**contact, "experiences": [experience]}
        ).status_code
        == 200
    )
    approved = client.post(f"/api/cvs/{cv_id}/translations/experience:{experience_id}/approve")
    assert approved.status_code == 200, approved.text

    # Later the volunteer corrects the Khmer wording. The English is unchanged, so
    # the approval must survive and nothing may ask for a re-link.
    edited = client.put(
        f"/api/cvs/{cv_id}",
        json={
            **contact,
            "experiences": [{**experience, "description_km": FARM_KM + " ។"}],
        },
    )
    assert edited.status_code == 200, edited.text

    validation = client.get(f"/api/cvs/{cv_id}/validation").json()
    assert validation["complete"] is True, validation["issues"]
    finished = client.post(f"/api/cvs/{cv_id}/finish")
    assert finished.status_code == 200, finished.text
    assert finished.json()["status"] == "Completed"


def test_an_english_only_cv_completes_without_any_khmer(client: TestClient) -> None:
    """Scanned CVs arrive in English; the Khmer columns are optional extras.

    A CV with an English name, an English job and an English description must
    reach Completed without a single Khmer character.
    """
    cv_id = _build_cv(client)
    experience_id = f"exp-{cv_id[:8]}"
    saved = client.put(
        f"/api/cvs/{cv_id}",
        json={
            "name_en": "Sok Dara",
            "phone": "012 345 678",
            "experiences": [
                {
                    "id": experience_id,
                    "title_en": "Farm Worker",
                    "company": "Fictional Farm Co.",
                    "start": "2019",
                    "end": "2023",
                    "description_en": FARM_EN,
                    "approved": True,
                }
            ],
            "review_approvals": {"contact-name": True},
        },
    )
    assert saved.status_code == 200, saved.text

    validation = client.get(f"/api/cvs/{cv_id}/validation").json()
    assert validation["complete"] is True, validation["issues"]
    finished = client.post(f"/api/cvs/{cv_id}/finish")
    assert finished.status_code == 200, finished.text
    assert finished.json()["status"] == "Completed"


def test_a_khmer_description_still_needs_its_english(client: TestClient) -> None:
    """English is what prints, so Khmer text without English cannot complete."""
    cv_id = _build_cv(client)
    experience_id = f"exp-{cv_id[:8]}"
    contact = {"name_en": "Sok Dara", "phone": "012 345 678"}
    saved = client.put(
        f"/api/cvs/{cv_id}",
        json={
            **contact,
            "experiences": [
                {
                    "id": experience_id,
                    "title_km": "កម្មករកសិដ្ឋាន",
                    "company": "Fictional Farm Co.",
                    "description_km": FARM_KM,
                }
            ],
        },
    )
    assert saved.status_code == 200, saved.text

    validation = client.get(f"/api/cvs/{cv_id}/validation").json()
    assert validation["complete"] is False
    messages = [issue["message"] for issue in validation["issues"]]
    assert "English result is missing." in messages, messages


def test_english_only_text_still_needs_a_volunteer_approval(client: TestClient) -> None:
    """English-only is not a shortcut past review: the printed text is approved text."""
    cv_id = _build_cv(client)
    experience_id = f"exp-{cv_id[:8]}"
    saved = client.put(
        f"/api/cvs/{cv_id}",
        json={
            "name_en": "Sok Dara",
            "phone": "012 345 678",
            "experiences": [
                {
                    "id": experience_id,
                    "title_en": "Farm Worker",
                    "company": "Fictional Farm Co.",
                    "description_en": FARM_EN,
                }
            ],
        },
    )
    assert saved.status_code == 200, saved.text

    validation = client.get(f"/api/cvs/{cv_id}/validation").json()
    assert validation["complete"] is False
    messages = [issue["message"] for issue in validation["issues"]]
    assert "English result needs volunteer review." in messages, messages
    assert "English result is missing." not in messages, messages

    finished = client.post(f"/api/cvs/{cv_id}/finish")
    assert finished.status_code == 422
    assert finished.json()["error"]["code"] == "validation_failed"


def test_an_english_name_needs_no_khmer_name(client: TestClient) -> None:
    """The name rule is the one place a Khmer-only check would hide: it must accept English."""
    cv_id = _build_cv(client)
    saved = client.put(
        f"/api/cvs/{cv_id}", json={"name_en": "Sok Dara", "phone": "012 345 678"}
    )
    assert saved.status_code == 200, saved.text

    validation = client.get(f"/api/cvs/{cv_id}/validation").json()
    messages = [issue["message"] for issue in validation["issues"]]
    assert "Name is required in Khmer or English." not in messages, messages
