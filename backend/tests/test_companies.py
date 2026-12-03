"""Company profiles, bulk scanned listings, and the draft/live switch."""

from __future__ import annotations

import re
from uuid import uuid4


def _listing(title: str, *, skills: list[str] | None = None) -> dict:
    return {
        "client_id": f"scan-{uuid4().hex}",
        "title": title,
        "company": "",
        "headcount": 2,
        "location": "Phnom Penh",
        "work_type": "Monday-Friday",
        "summary": f"{title} duties",
        "category": "Sales, Business & Customer Service",
        "salary": "",
        "benefits": "",
        "responsibilities": "",
        "source_file": f"{title}.pdf",
        "level": "entry",
        "requirements": {
            "skills": skills or [],
            "experience": [],
            "education": [],
            "languages": [],
        },
    }


def _company(name: str, listings: list[dict] | None = None) -> dict:
    return {
        "client_id": f"co-{uuid4().hex}",
        "name": name,
        "introduction": "A test employer.",
        "address": "Phnom Penh",
        "contact": "012 345 678",
        "working_conditions": "Monday-Friday",
        "listings": listings or [],
    }


def _create(client, name: str, listings: list[dict] | None = None) -> dict:
    response = client.post("/api/companies", json=_company(name, listings))
    assert response.status_code == 201, response.text
    return response.json()


def test_create_company_with_many_listings_starts_as_drafts(client) -> None:
    name = f"Scan Draft Co {uuid4()}"
    created = _create(
        client,
        name,
        [_listing("Sales Assistant", skills=["Excel"]), _listing("Cashier")],
    )

    assert created["status"] == "draft"
    assert created["total_listings"] == 2
    assert created["draft_count"] == 2
    assert created["live_count"] == 0
    assert all(item["status"] == "draft" for item in created["listings"])
    assert all(item["company"] == name for item in created["listings"])

    drafts = client.get("/api/companies?status=draft").json()
    assert any(item["id"] == created["id"] for item in drafts)
    live = client.get("/api/companies?status=live").json()
    assert all(item["id"] != created["id"] for item in live)


def test_publish_is_blocked_without_requirements(client) -> None:
    created = _create(client, f"Empty Requirements Co {uuid4()}", [_listing("Helper")])

    response = client.post(f"/api/companies/{created['id']}/publish")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "job_requirements_empty"

    detail = client.get(f"/api/companies/{created['id']}").json()
    assert detail["status"] == "draft"
    assert detail["listings"][0]["published_at"] is None


def test_publish_makes_listings_live_and_job_feed_can_filter(client) -> None:
    created = _create(
        client,
        f"Publish Co {uuid4()}",
        [_listing("Warehouse Worker", skills=["FIFO", "Excel"])],
    )
    job_id = created["listings"][0]["id"]

    published = client.post(f"/api/companies/{created['id']}/publish")
    assert published.status_code == 200, published.text
    body = published.json()
    assert body["status"] == "live"
    assert body["live_count"] == 1
    assert body["listings"][0]["status"] == "live"
    assert body["listings"][0]["published_at"]
    assert body["listings"][0]["requirements_reviewed_at"]

    live_jobs = client.get("/api/jobs?status=live").json()
    assert any(item["id"] == job_id for item in live_jobs)
    draft_jobs = client.get("/api/jobs?status=draft").json()
    assert all(item["id"] != job_id for item in draft_jobs)

    # Unpublishing returns it to draft without archiving it.
    unpublished = client.post(f"/api/jobs/{job_id}/unpublish")
    assert unpublished.status_code == 200
    assert unpublished.json()["status"] == "draft"
    assert unpublished.json()["archived_at"] is None


def test_archive_company_hides_its_listings_and_restore_returns_them(client) -> None:
    created = _create(
        client,
        f"Archive Co {uuid4()}",
        [_listing("Storekeeper", skills=["Stock Count"])],
    )
    job_id = created["listings"][0]["id"]
    assert client.post(f"/api/companies/{created['id']}/publish").status_code == 200

    archived = client.post(f"/api/companies/{created['id']}/archive")
    assert archived.status_code == 200
    body = archived.json()
    assert body["status"] == "archived"
    assert body["listings"][0]["status"] == "archived"
    assert body["listings"][0]["archived_at"]

    live_jobs = client.get("/api/jobs?status=live").json()
    assert all(item["id"] != job_id for item in live_jobs)

    archived_companies = client.get("/api/companies?status=archived").json()
    assert any(item["id"] == created["id"] for item in archived_companies)

    restored = client.post(f"/api/companies/{created['id']}/restore")
    assert restored.status_code == 200
    body = restored.json()
    assert body["status"] == "live"
    assert body["listings"][0]["archived_at"] is None
    assert body["listings"][0]["status"] == "live"


def test_duplicate_spelling_is_refused_by_canonical_key(client) -> None:
    token = uuid4().hex[:6].upper()
    first = _create(client, f"VINH {token} & CO., LTD")

    response = client.post(
        "/api/companies", json=_company(f"VINH {token} and CO")
    )
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "company_exists"
    assert error["details"]["company_id"] == first["id"]


def test_rename_company_keeps_listings_in_step(client) -> None:
    created = _create(
        client,
        f"Old Name Co {uuid4()}",
        [_listing("Driver", skills=["Driving Licence"])],
    )
    new_name = f"New Name Co {uuid4()}"
    payload = _company(new_name)
    response = client.put(f"/api/companies/{created['id']}", json=payload)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["name"] == new_name
    assert body["listings"][0]["company"] == new_name


def test_add_listings_to_existing_company(client) -> None:
    created = _create(client, f"Growing Co {uuid4()}", [_listing("Cleaner")])
    response = client.post(
        f"/api/companies/{created['id']}/listings",
        json={"listings": [_listing("Security Guard", skills=["Patrolling"])]},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total_listings"] == 2
    assert body["draft_count"] == 2


def test_unknown_company_is_404(client) -> None:
    assert client.get("/api/companies/does-not-exist").status_code == 404
    assert client.get("/api/companies?status=nonsense").status_code == 422


def test_seeded_catalog_is_linked_and_live(client) -> None:
    """Pre-existing catalog rows must not become drafts when publish ships."""
    live = client.get("/api/companies?status=live").json()
    assert len(live) > 10
    assert all(company["live_count"] > 0 for company in live)
    live_jobs = client.get("/api/jobs?status=live").json()
    assert len(live_jobs) > 100
    assert all(item["published_at"] for item in live_jobs)



def test_a_retried_create_replays_instead_of_duplicating(client) -> None:
    payload = _company(f"Retry Co {uuid4()}", [_listing("Loader", skills=["Forklift"])])
    first = client.post("/api/companies", json=payload)
    assert first.status_code == 201, first.text

    # The browser retries the same request after a dropped response. The same
    # client IDs must resolve to the rows that already exist.
    second = client.post("/api/companies", json=payload)
    assert second.status_code == 200, second.text
    assert second.json()["id"] == first.json()["id"]
    assert second.json()["total_listings"] == 1

    detail = client.get(f"/api/companies/{first.json()['id']}").json()
    assert detail["total_listings"] == 1


def test_a_listing_cannot_be_restored_while_its_company_is_archived(client) -> None:
    created = _create(
        client, f"Cascade Co {uuid4()}", [_listing("Guard", skills=["Patrolling"])]
    )
    job_id = created["listings"][0]["id"]
    assert client.post(f"/api/companies/{created['id']}/publish").status_code == 200
    assert client.post(f"/api/companies/{created['id']}/archive").status_code == 200

    # Restoring one row would put an archived employer's position back in the
    # public feed and in matching.
    restored = client.post(f"/api/jobs/{job_id}/restore")
    assert restored.status_code == 409
    assert restored.json()["error"]["code"] == "company_archived"
    assert client.post(f"/api/jobs/{job_id}/publish").status_code == 409

    live_jobs = client.get("/api/jobs?status=live").json()
    assert all(item["id"] != job_id for item in live_jobs)


def test_archived_company_is_hidden_unless_include_archived(client) -> None:
    created = _create(
        client, f"Hidden Co {uuid4()}", [_listing("Host", skills=["Greeting"])]
    )
    client.post(f"/api/companies/{created['id']}/publish")
    client.post(f"/api/companies/{created['id']}/archive")

    default = client.get("/api/companies").json()
    assert all(item["id"] != created["id"] for item in default)

    with_archived = client.get("/api/companies?include_archived=true").json()
    assert any(item["id"] == created["id"] for item in with_archived)


def test_seeded_listings_are_published_and_reviewed(client) -> None:
    """A live but unreviewed catalog returns 0 CV matches, so review must stick."""
    jobs = client.get("/api/jobs?status=live").json()
    assert len(jobs) > 100
    assert all(item["published_at"] for item in jobs)
    assert all(item["requirements_reviewed_at"] for item in jobs)


def test_a_boot_that_loses_the_seed_race_skips_instead_of_crashing(client, monkeypatch) -> None:
    """Two cold starts used to seed at once; the loser raised IntegrityError
    inside lifespan and served nothing until Vercel recycled it. Holding the
    lock elsewhere must make this pass a no-op, never an exception."""
    from contextlib import contextmanager

    from app import seed as seed_module
    from app.db import SessionLocal

    @contextmanager
    def busy_elsewhere(_session):
        yield False

    monkeypatch.setattr(seed_module, "_seed_lock", busy_elsewhere)

    with SessionLocal() as session:
        assert seed_module.seed_datasheet_jobs(session, force=True) == 0


def test_a_mid_list_collision_does_not_discard_the_rows_before_it(monkeypatch) -> None:
    """The seed used to call ``session.rollback()`` on a duplicate key, which threw
    away every listing the same pass had already flushed — and still stamped the
    fingerprint, so the next boot skipped the seed and the catalog stayed short.

    Runs on its own database: wiping the catalog here would leave the shared test
    database without the company links the other tests rely on.
    """
    import json
    import tempfile
    from pathlib import Path

    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker

    from app.models import Base, JobListing
    from app.seed import seed_datasheet_jobs
    from app.util import utcnow_iso

    catalog = json.loads(
        (Path(__file__).resolve().parents[2] / "src/data/datasheetJobs.json").read_text()
    )
    records = catalog if isinstance(catalog, list) else catalog.get("jobs") or []
    ids = [record.get("id") or record.get("job_id") for record in records]
    assert len(ids) > 10
    target = ids[len(ids) // 2]

    with tempfile.TemporaryDirectory() as folder:
        engine = create_engine(f"sqlite:///{folder}/seed-race.sqlite3")
        Base.metadata.create_all(engine)
        Session = sessionmaker(bind=engine)
        with Session() as session:
            # Leave the target row behind, as another instance would have
            # committed it a moment earlier, then hide it from the existence
            # check so this pass tries to insert it again.
            now = utcnow_iso()
            session.add(
                JobListing(
                    id=target,
                    company="Race Co",
                    title="Race in progress",
                    created_at=now,
                    updated_at=now,
                )
            )
            session.commit()

            from sqlalchemy.orm import Session as OrmSession

            real_get = OrmSession.get

            def fake_get(self, entity, ident, *args, **kwargs):
                if entity is JobListing and ident == target:
                    return None
                return real_get(self, entity, ident, *args, **kwargs)

            monkeypatch.setattr(OrmSession, "get", fake_get)
            seeded = seed_datasheet_jobs(session, force=True)
            monkeypatch.undo()

            remaining = session.scalars(
                select(JobListing.id).where(JobListing.id.in_(ids))
            ).all()
            assert seeded > 0
            # Every catalog row is present, including the ones before the
            # collision that a full rollback used to discard.
            assert len(remaining) == len(ids)
        engine.dispose()


def test_an_unchanged_catalog_is_not_replayed_on_the_next_boot(client) -> None:
    """The boot pass used to replay 271 upserts on every cold start, which is
    most of a 5 s serverless start. The stored fingerprint must make it a no-op
    while a forced run still seeds."""
    from app.db import SessionLocal
    from app.seed import CATALOG_STATE_KEY, seed_datasheet_jobs

    with SessionLocal() as session:
        from app.models import AppState

        state = session.get(AppState, CATALOG_STATE_KEY)
        assert state is not None and state.value
        stored = state.value

        assert seed_datasheet_jobs(session) == 0
        assert seed_datasheet_jobs(session, force=True) > 0

        session.expire_all()
        after = session.get(AppState, CATALOG_STATE_KEY)
        assert after is not None
        assert after.value == stored


def test_reseeding_keeps_an_unpublished_catalog_row_unpublished(client) -> None:
    from app.db import SessionLocal
    from app.seed import seed_datasheet_jobs

    job = client.get("/api/jobs?status=live").json()[0]
    unpublished = client.post(f"/api/jobs/{job['id']}/unpublish")
    assert unpublished.status_code == 200
    assert unpublished.json()["published_at"] is None

    with SessionLocal() as session:
        seed_datasheet_jobs(session, force=True)

    draft_jobs = client.get("/api/jobs?status=draft").json()
    assert any(item["id"] == job["id"] for item in draft_jobs)


def test_an_admin_archive_of_a_catalog_row_survives_the_next_boot(client) -> None:
    """The seed re-asserts the catalog's visibility, not its own. A row a human
    removed must stay removed; only an explicit Restore brings it back."""
    from app.db import SessionLocal
    from app.seed import seed_datasheet_jobs

    job = next(
        item
        for item in client.get("/api/jobs?status=live").json()
        # A split child is a curated catalog row with a role slug on its id, and
        # those are the rows the seed used to hand back on the next boot.
        if re.fullmatch(r"ds-[0-9a-f]+-.+", item["id"])
    )
    archived = client.post(f"/api/jobs/{job['id']}/archive")
    assert archived.status_code == 200, archived.text
    assert archived.json()["status"] == "archived"

    with SessionLocal() as session:
        seed_datasheet_jobs(session, force=True)

    removed = client.get("/api/jobs?status=archived").json()
    assert any(item["id"] == job["id"] for item in removed)

    restored = client.post(f"/api/jobs/{job['id']}/restore")
    assert restored.status_code == 200, restored.text
    assert restored.json()["status"] == "live"


def test_an_admin_company_archive_survives_the_next_boot(client) -> None:
    """The company path is where the bundled catalog rows actually live. Archiving
    the employer hides its rows, and the seed must not hand them back."""
    from app.db import SessionLocal
    from app.seed import seed_datasheet_jobs

    job = next(
        item
        for item in client.get("/api/jobs?status=live").json()
        if re.fullmatch(r"ds-[0-9a-f]+-.+", item["id"]) and item["company_id"]
    )
    company_id = job["company_id"]

    archived = client.post(f"/api/companies/{company_id}/archive")
    assert archived.status_code == 200, archived.text
    assert archived.json()["status"] == "archived"

    with SessionLocal() as session:
        seed_datasheet_jobs(session, force=True)

    hidden = client.get("/api/jobs?status=archived").json()
    assert any(item["id"] == job["id"] for item in hidden)

    restored = client.post(f"/api/companies/{company_id}/restore")
    assert restored.status_code == 200, restored.text
    live = {item["id"]: item for item in client.get("/api/jobs?status=live").json()}
    assert job["id"] in live
