"""Multi-position employer sheets become one listing per real position.

Two documents in the datasheet folder list four or five roles under numbered
headings. The importer turns one document into one listing, so before this
split the roles existed only as prose inside a summary titled after the document
heading: searching "Machinist" found nothing, and the matcher scored the whole
sheet as one generic job.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from app.job_role_splits import (
    ROLE_SPLITS,
    apply_role_splits,
    multi_role_sheets,
    split_listing,
)

CATALOG_PATH = Path(__file__).resolve().parents[2] / "src" / "data" / "datasheetJobs.json"


def _catalog() -> list[dict]:
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def _parent(role_splits_key: str) -> dict:
    """The shape the importer produces for one document."""
    return {
        "id": role_splits_key,
        "company": "Example Co., Ltd",
        "title": "Job requirement",
        "location": "Phnom Penh, Cambodia",
        "work_type": "Full-time",
        "salary": "Negotiable",
        "benefits": "",
        "category": "Engineering, Construction & Technical",
        "summary": "1. One role\nDo the first job.\n2. Another role\nDo the second job.",
        "responsibilities": "",
        "source_file": "Example Co., Ltd/Job requirement.docx",
        "requirements": {
            "skills": ["Leadership", "Electrical"],
            "experience": ["Engineering, Construction & Technical"],
            "education": [],
            "languages": ["English"],
            "education_fields": ["Management"],
            "duty_keywords": [],
            "inferred_note": "",
        },
    }


def test_every_curated_sheet_splits_into_distinct_positions() -> None:
    for parent_id, roles in ROLE_SPLITS.items():
        children = split_listing(_parent(parent_id))
        assert len(children) == len(roles), parent_id
        titles = [child["title"] for child in children]
        assert len(set(titles)) == len(titles), f"{parent_id} has duplicate titles"
        ids = [child["id"] for child in children]
        assert len(set(ids)) == len(ids), f"{parent_id} has duplicate ids"
        for child, role in zip(children, roles):
            assert child["id"] == f"{parent_id}-{role['slug']}"
            assert child["split_from"] == parent_id
            # Company and provenance still point at the source document; a role
            # may override the place or the pay when the sheet advertises two
            # placements with different terms.
            assert child["company"] == "Example Co., Ltd"
            assert child["location"] == role.get("location", "Phnom Penh, Cambodia")
            assert child["salary"] == role.get("salary", "Negotiable")
            assert child["source_file"].endswith("Job requirement.docx")
            # The summary describes that role, not the whole sheet.
            assert child["summary"] == role["summary"]
            assert "inferred_note" in child["requirements"]


def test_a_child_is_never_given_the_sheet_wide_requirements() -> None:
    """``Management`` and ``Electrical`` describe the whole sheet, not a welder."""
    children = split_listing(_parent("ds-cc6491898a64"))
    welder = next(child for child in children if child["title"] == "Welder")
    assert "Management" not in welder["requirements"]["education_fields"]
    assert "Leadership" not in welder["requirements"]["skills"]
    assert welder["requirements"]["skills"] == ["Welding"]


def test_the_rs_steel_sheet_becomes_five_findable_positions() -> None:
    records = _catalog()
    by_title = {
        record["title"]: record
        for record in records
        if record.get("company", "").startswith("R&S STEEL")
    }
    assert "Machinist / Machine Operator" in by_title
    assert "General Laborer" in by_title
    assert len(by_title) == 5, sorted(by_title)
    for record in by_title.values():
        assert record["split_from"] == "ds-cc6491898a64"
        assert record["requirements"]["duty_keywords"], record["title"]
    assert "ds-cc6491898a64" not in {record["id"] for record in records}


def test_the_taeiltech_sheet_keeps_its_first_role() -> None:
    """The sheet's first heading was lost when the summary was extracted."""
    records = _catalog()
    titles = {
        record["title"]
        for record in records
        if record.get("company", "").startswith("TAEIL")
    }
    assert "Korean-Khmer Interpreter (Manager Level)" in titles
    assert titles == {
        "Korean-Khmer Interpreter (Manager Level)",
        "Accounting Manager",
        "HR & Administration Manager",
        "Technical Manager (Machine Installation & Maintenance)",
    }


def test_splitting_an_already_split_catalog_changes_nothing() -> None:
    records = _catalog()
    once = apply_role_splits(records)
    twice = apply_role_splits(once)
    assert [record["id"] for record in once] == [record["id"] for record in twice]
    assert len(once) == len(twice)


def test_the_bundled_catalog_has_no_duplicate_listing_ids() -> None:
    ids = [record["id"] for record in _catalog()]
    assert len(ids) == len(set(ids))


def test_a_numbered_summary_is_reported_but_never_rewritten() -> None:
    """Duties use numbered lists too, so detection only feeds the curated map."""
    record = _parent("ds-uncurated-example")
    record["summary"] = "1. Weld steel\n2. Inspect welds\n3. Pack finished parts"
    assert multi_role_sheets([record]) == [("ds-uncurated-example", "Job requirement", 3)]
    assert apply_role_splits([record]) == [record]


def test_the_split_survives_the_app_startup_seed(client) -> None:
    """Seeding is what publishes a catalog change, so the roles must arrive there."""
    from app.db import SessionLocal
    from app.models import JobListing

    with SessionLocal() as session:
        # A fresh database never had the sheet: it gets the roles directly.
        assert session.get(JobListing, "ds-cc6491898a64") is None

        for slug, title in (
            ("welder", "Welder"),
            ("machinist-machine-operator", "Machinist / Machine Operator"),
            ("general-laborer", "General Laborer"),
            ("construction-worker", "Construction Worker"),
            ("manager-supervisor", "Manager / Supervisor"),
        ):
            child = session.get(JobListing, f"ds-cc6491898a64-{slug}")
            assert child is not None, slug
            assert child.title == title
            assert child.archived_at is None
            assert child.company.startswith("R&S STEEL")


def test_a_deployment_that_still_has_the_sheet_hides_it(client) -> None:
    """Production already holds the parent row; the seed must retire it, not leave it."""
    from app.db import SessionLocal
    from app.models import JobListing
    from app.seed import archive_split_parents
    from app.util import utcnow_iso

    records = _catalog()
    now = utcnow_iso()
    with SessionLocal() as session:
        session.add(
            JobListing(
                id="ds-cc6491898a64",
                source="company",
                is_shared=True,
                company="R&S STEEL (CAMBODIA) CO., LTD",
                title="RS job requirement",
                location="Phnom Penh, Cambodia",
                created_at=now,
                updated_at=now,
            )
        )
        session.commit()

        assert archive_split_parents(session, records) == 1
        parent = session.get(JobListing, "ds-cc6491898a64")
        assert parent is not None and parent.archived_at

        # Running again (every API boot) must not touch it twice.
        assert archive_split_parents(session, records) == 0

        # A parent is only hidden once every child is really in the database.
        # The gate cannot read the catalog: the seed can skip a record with the
        # garbled-Khmer guard, and hiding the parent then removes the last
        # visible copy of every role on it.
        session.delete(parent)
        session.commit()
        session.add(
            JobListing(
                id="ds-cc6491898a64",
                source="company",
                is_shared=True,
                company="R&S STEEL (CAMBODIA) CO., LTD",
                title="RS job requirement",
                created_at=now,
                updated_at=now,
            )
        )
        session.commit()
        missing = session.get(JobListing, "ds-cc6491898a64-general-laborer")
        assert missing is not None
        missing.archived_at, missing.active = now, False
        session.commit()
        assert archive_split_parents(session, []) == 0
        restored = session.get(JobListing, "ds-cc6491898a64")
        assert restored is not None and restored.archived_at is None
        missing.archived_at, missing.active = None, True
        session.commit()

        # This simulation is not catalog data: leave the seeded database clean.
        session.delete(session.get(JobListing, "ds-cc6491898a64"))
        session.commit()


def test_the_roles_are_offered_as_positions(client) -> None:
    listings = client.get("/api/jobs").json()
    titles = {item["title"] for item in listings}
    assert "RS job requirement" not in titles
    assert "Machinist / Machine Operator" in titles
    assert "General Laborer" in titles
    assert "Korean-Khmer Interpreter (Manager Level)" in titles


def test_every_missing_position_reaches_the_database(client) -> None:
    """The ten roles production carried but the bundled catalog never had."""
    from app.db import SessionLocal
    from app.job_role_splits import EXTRA_LISTINGS
    from app.models import JobListing

    with SessionLocal() as session:
        for record in EXTRA_LISTINGS:
            listing = session.get(JobListing, record["id"])
            assert listing is not None, record["id"]
            assert listing.title == record["title"], record["id"]
            assert listing.summary == record["summary"], record["id"]
            assert listing.archived_at is None, record["id"]


def test_the_renamed_microfinance_roles_lost_their_file_names(client) -> None:
    titles = {item["title"] for item in client.get("/api/jobs").json()}
    assert "Credit Officer" in titles
    assert "Chief Credit Officer" in titles
    assert "Inventory Controller" in titles
    assert "Senior & Sales Consultant" in titles


def test_no_listing_is_titled_after_its_document(client) -> None:
    """The failure this polish removes: a row titled "Job Descriptions" or "Ltd."."""
    titles = [item["title"] for item in client.get("/api/jobs").json()]
    folded = {" ".join(title.split()).lower() for title in titles}
    assert not folded & {
        "ltd.",
        "ltd.)",
        "job descriptions",
        "jd_mekong serenity co., ltd.",
        "gubic and partners job descriptions",
        "s 4 positions of dpnv",
        "sco co",
        "cco",
        "multiple positions",
    }
    by_document_name = [
        title
        for title in titles
        if title.lower().startswith(("jd ", "jd_", "job description_", "job descriptions_"))
    ]
    assert by_document_name == []


def test_stale_sheet_rows_are_hidden_only_when_their_roles_exist(client) -> None:
    from app.db import SessionLocal
    from app.job_role_splits import STALE_LISTINGS
    from app.models import JobListing
    from app.seed import archive_split_parents
    from app.util import utcnow_iso

    catalog = _catalog()
    now = utcnow_iso()
    stale_id = "ds-ee3b9438f3ba"  # "Job Descriptions" for Time Square
    assert stale_id in STALE_LISTINGS

    with SessionLocal() as session:
        session.add(
            JobListing(
                id=stale_id,
                source="company",
                is_shared=True,
                company="Time square",
                title="Job Descriptions",
                created_at=now,
                updated_at=now,
            )
        )
        session.commit()

        # One replacement missing is enough to keep the row visible.
        replacement = session.get(JobListing, STALE_LISTINGS[stale_id][0])
        assert replacement is not None
        replacement.archived_at, replacement.active = now, False
        session.commit()
        assert archive_split_parents(session, catalog) == 0
        still_listed = session.get(JobListing, stale_id)
        assert still_listed is not None and still_listed.archived_at is None

        # With every replacement live, this row - and only this one - is retired.
        replacement.archived_at, replacement.active = None, True
        session.commit()
        assert archive_split_parents(session, catalog) == 1
        row = session.get(JobListing, stale_id)
        assert row is not None and row.archived_at
        assert row.active is False
        assert archive_split_parents(session, catalog) == 0

        session.delete(row)
        session.commit()


MATCHER_TOOL = Path(__file__).resolve().parents[2] / "tools" / "cv-match"


@pytest.mark.skipif(
    not (MATCHER_TOOL / "export_jobs.py").exists(),
    reason="the CV matcher tool is kept outside the repo",
)
def test_the_matcher_catalogue_matches_the_app_catalogue() -> None:
    """tools/cv-match/jobs.json is exported, never hand-edited: the two drifted apart."""
    sys.path.insert(0, str(MATCHER_TOOL))
    try:
        from export_jobs import build  # pyright: ignore[reportMissingImports]
    finally:
        sys.path.remove(str(MATCHER_TOOL))

    matcher = json.loads((MATCHER_TOOL / "jobs.json").read_text(encoding="utf-8"))
    assert [job["id"] for job in matcher] == [job["id"] for job in build(_catalog())]


def test_curating_twice_changes_nothing() -> None:
    """Every boot re-curates the file; a second pass must not add a duplicate."""
    from app.job_role_splits import curate_catalog

    once = curate_catalog(_catalog())
    twice = curate_catalog(once)
    assert [record["id"] for record in once] == [record["id"] for record in twice]
    assert len({record["id"] for record in once}) == len(once)


def test_a_catalog_listing_is_never_curated_into_two_rows() -> None:
    """The ten restored positions use production ids, so they refresh, not duplicate."""
    from app.job_role_splits import EXTRA_LISTINGS, curate_catalog

    catalog = _catalog()
    curated = curate_catalog(catalog)
    for record in EXTRA_LISTINGS:
        assert [item["id"] for item in curated].count(record["id"]) == 1, record["id"]


def test_two_overseas_placements_keep_their_own_terms(client) -> None:
    """One sheet, two countries: a shared location and salary describe neither."""
    listings = {item["title"]: item for item in client.get("/api/jobs").json()}
    japan = listings["Construction & Agriculture Worker (Japan)"]
    singapore = listings["Wedding-Car Fabrication & Wall Plastering Worker (Singapore)"]
    assert "Japan" in japan["location"]
    assert "Singapore" in singapore["location"]
    assert japan["salary"] != singapore["salary"]


def test_reseeding_never_blanks_a_field_production_already_knows(client) -> None:
    """A curated record that omits a salary must not erase the stored one."""
    from app.db import SessionLocal
    from app.models import JobListing
    from app.seed import seed_datasheet_jobs

    listing_id = "ds-51a04cf32b79"  # a curated role whose catalog entry has no salary
    with SessionLocal() as session:
        row = session.get(JobListing, listing_id)
        assert row is not None
        assert row.salary == ""
        row.salary = "300 - 450 USD"
        row.location = "Steung Meanchey, Phnom Penh"
        row.work_type = "Contract"
        session.commit()

        seed_datasheet_jobs(session, force=True)

        session.expire_all()
        row = session.get(JobListing, listing_id)
        assert row is not None
        assert row.salary == "300 - 450 USD"
        assert row.location == "Steung Meanchey, Phnom Penh"
        assert row.work_type == "Contract"
        # The correction the catalog does carry still lands.
        assert row.title == "Credit Officer"


def test_a_hiring_plan_becomes_one_listing_per_advertised_position(client) -> None:
    """GGear's plan is 33 positions / 39 headcount on one image, not one job."""
    from app.job_role_splits import GEAR_HIRING_PLAN, _ALREADY_DESCRIBED

    listings = [item for item in client.get("/api/jobs").json() if "GGear" in item["company"]]
    titles = [item["title"] for item in listings]

    # One listing per position: the hiring plan must not add a second row for a
    # role that already has its own job description in the folder.
    assert len({title.lower() for title in titles}) == len(titles), titles
    assert "Hiring Plan Summary (33 Positions / 39 Headcount)" not in titles

    by_title = {item["title"]: item for item in listings}
    uncovered = [title for title, *_ in GEAR_HIRING_PLAN if title not in _ALREADY_DESCRIBED]
    for title in uncovered:
        assert title in by_title, title
    # 18 positions the plan alone describes + the 12 that already have their own
    # job description (11 of them on the plan) + Senior Project Sales Executive.
    assert len(listings) == len(uncovered) + len(_ALREADY_DESCRIBED) + 1

    assert by_title["ID Sales Manager"]["headcount"] == 1
    assert by_title["Branch Manager (Retail)"]["location"] == "Sihanoukville"
    # Document codes are gone from the titles.
    assert not [title for title in titles if "V1.0" in title or "JDS" in title]


def test_editing_a_curated_role_reaches_an_already_split_catalog() -> None:
    """Once the parent is gone, the child must still take the curated wording."""
    from app.job_role_splits import curate_catalog

    catalog = _catalog()
    child_id = "ds-84c155ed2fe8-senior-real-estate-officer"
    stale = [record for record in catalog if record["id"] == child_id][0]
    patched = [
        {**record, "title": "Old Title", "summary": "Old body"}
        if record["id"] == child_id
        else record
        for record in catalog
    ]

    curated = {record["id"]: record for record in curate_catalog(patched)}

    assert curated[child_id]["title"] == stale["title"]
    assert curated[child_id]["summary"] == stale["summary"]
    assert curated[child_id]["split_from"] == "ds-84c155ed2fe8"


def test_every_listing_has_a_readable_body_and_a_title() -> None:
    """A row with no summary cannot be matched; a document code is not a title."""
    catalog = _catalog()
    non_string = [
        record["id"] for record in catalog if not isinstance(record.get("summary"), str)
    ]
    assert non_string == []
    empty = [
        record["id"] for record in catalog if not record["summary"].strip()
    ]
    assert empty == []
    assert all(record["title"].strip() for record in catalog)


def test_an_english_document_from_a_khmer_named_company_is_not_dropped(client) -> None:
    """"Khmer Alldrim" is a shop, not a Khmer document; the guard dropped it."""
    titles = {item["title"] for item in client.get("/api/jobs").json()}
    assert "Retail Store & Souvenir Shop Staff" in titles


def test_a_curated_child_of_a_khmer_document_reaches_the_database(client) -> None:
    """A curated child is English on purpose; the extractor guard must not skip it."""
    from app.db import SessionLocal
    from app.models import JobListing

    with SessionLocal() as session:
        for slug in (
            "construction-agriculture-japan",
            "wedding-car-wall-plastering-singapore",
        ):
            row = session.get(JobListing, f"ds-c022193729ac-{slug}")
            assert row is not None, slug
            assert row.archived_at is None, slug


def test_every_catalog_listing_becomes_a_live_database_row() -> None:
    """The one invariant that matters: the catalog is what the volunteers see.

    Seeded into an empty database, so a leftover row from another test cannot
    hide the failure. A guard that quietly rejects a record leaves a position in
    the file and out of the site - 4 KSR listings were in exactly that state.
    """
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.models import Base, JobListing
    from app.seed import seed_datasheet_jobs

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed_datasheet_jobs(session, force=True)
        session.commit()
        live = {
            row.id
            for row in session.query(JobListing).filter(JobListing.archived_at.is_(None))
        }

    catalog = _catalog()
    missing = [record["id"] for record in catalog if record["id"] not in live]
    assert missing == []
    assert len(live) == len(catalog)


def test_the_deployed_copy_of_the_catalog_is_identical() -> None:
    """The API ships as one package, so the boot seed reads app/datasheet_catalog.json."""
    repo_copy = CATALOG_PATH.read_text(encoding="utf-8")
    mirror = Path(__file__).resolve().parents[1] / "app" / "datasheet_catalog.json"
    assert mirror.exists(), "run backend/scripts/split_multi_role_listings.py"
    assert mirror.read_text(encoding="utf-8") == repo_copy


def test_every_employer_with_a_job_document_has_at_least_one_listing() -> None:
    """Five fair employers had a document and zero listings.

    Starts Cambodia posts 13 separate jobs, MONGKOL HR recruits for six overseas
    sectors, SOK CHAMNOL has three roles in one file, and Cambodia Securities and
    Kyungshin have one each. A volunteer could not find any of them.
    """
    from app.job_role_splits import (
        CAMBODIA_SECURITIES,
        KYUNGSHIN,
        MONGKOL,
        SOK_CHAMNOL,
        STARTS,
    )

    catalog = _catalog()
    expected = {
        STARTS: 13,
        MONGKOL: 6,
        SOK_CHAMNOL: 3,
        CAMBODIA_SECURITIES: 1,
        KYUNGSHIN: 1,
    }
    for company, minimum in expected.items():
        rows = [record for record in catalog if record["company"] == company]
        assert len(rows) >= minimum, (
            f"{company} has {len(rows)} listings, expected {minimum}"
        )
        for record in rows:
            assert record["title"].strip()
            assert record["summary"].strip(), record["id"]
            assert record["source_file"].strip(), record["id"]
            assert record["category"].strip(), record["id"]


def test_a_role_added_to_an_already_split_document_appears() -> None:
    """Once the parent is gone, the new role is built from a sibling."""
    from app.job_role_splits import ROLE_SPLITS, apply_role_splits

    parent_id = "ds-84c155ed2fe8"
    catalog = [record for record in _catalog() if record.get("split_from") == parent_id]
    assert catalog, "the VnP document must already be split"

    extra = {"slug": "property-manager", "title": "Property Manager", "summary": "Run it."}
    roles = ROLE_SPLITS[parent_id]
    ROLE_SPLITS[parent_id] = (*roles, extra)
    try:
        grown = {record["id"]: record for record in apply_role_splits(catalog)}
    finally:
        ROLE_SPLITS[parent_id] = roles

    created = grown.get(f"{parent_id}-property-manager")
    assert created is not None
    assert created["title"] == "Property Manager"
    assert created["split_from"] == parent_id
    assert created["company"] == catalog[0]["company"]


def test_reseeding_brings_back_a_curated_row_the_catalog_still_lists(client) -> None:
    """A row hidden during one bad boot must not stay hidden for ever."""
    from app.db import SessionLocal
    from app.models import JobListing
    from app.seed import seed_datasheet_jobs
    from app.util import utcnow_iso

    listing_id = "ds-a3ced1dbec04-e-commerce-manager"
    with SessionLocal() as session:
        row = session.get(JobListing, listing_id)
        assert row is not None
        row.archived_at, row.active = utcnow_iso(), False
        session.commit()

        seed_datasheet_jobs(session, force=True)
        session.expire_all()

        row = session.get(JobListing, listing_id)
        assert row is not None
        assert row.archived_at is None
        assert row.active is True


def test_every_position_the_plan_skips_resolves_to_a_live_listing(client) -> None:
    """_ALREADY_DESCRIBED is a hand-written set; each title must match a row."""
    from app.job_role_splits import _ALREADY_DESCRIBED

    listings = [item for item in client.get("/api/jobs").json() if "GGear" in item["company"]]
    titles = [item["title"] for item in listings]
    for covered, title in _ALREADY_DESCRIBED.items():
        assert titles.count(title) == 1, (covered, title)


def test_every_stale_row_has_a_replacement_in_the_catalog() -> None:
    from app.job_role_splits import STALE_LISTINGS

    catalog_ids = {record["id"] for record in _catalog()}
    for stale_id, replacements in STALE_LISTINGS.items():
        assert replacements, stale_id
        assert stale_id not in catalog_ids, stale_id
        for replacement in replacements:
            assert replacement in catalog_ids, (stale_id, replacement)
