"""Promote/demote and delete accounts.

Called through the route functions on a real session: the HTTP layer here is
just ``AdminUser``, and the behaviour these tests pin down is the guard logic
and what happens to the records an account leaves behind.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import pytest
from sqlalchemy import select, update

from app.auth import Principal, adopt_orphan_rows, create_user
from app.db import SessionLocal
from app.errors import ApiError
from app.models import CV, User
from app.routers.auth import RolePayload, delete_user, set_role
from app.util import utcnow_iso


def _principal(user: User) -> Principal:
    return Principal(id=user.id, email=user.email, name=user.name, role=user.role)


@pytest.fixture(autouse=True)
def _database(client):
    """Start the app once so the schema exists; these tests use raw sessions."""
    return client


def _make_account(email: str, role: str = "user"):
    session = SessionLocal()
    user = create_user(
        session,
        email=email,
        name=email.split("@")[0],
        role=role,
        password="secret123",
        created_by=None,
    )
    return session, user


def _make_cv(session, owner_id: str) -> CV:
    now = utcnow_iso()
    cv = CV(
        id=f"cv-{owner_id}",
        owner_id=owner_id,
        status="Draft",
        template="modern",
        created_at=now,
        updated_at=now,
    )
    session.add(cv)
    session.commit()
    return cv


@contextmanager
def _only_admin(session, keep_id: str) -> Iterator[None]:
    """Demote every other admin: "last admin" is only true on a clean slate,
    and these tests share one database. Restores them afterwards, so a later
    test (or a different selection) never runs against a deployment with no
    administrator."""
    demoted = session.scalars(
        select(User).where(User.role == "admin", User.id != keep_id)
    ).all()
    for other in demoted:
        other.role = "user"
    session.commit()
    try:
        yield
    finally:
        for other in demoted:
            other.role = "admin"
        session.commit()


def test_an_admin_can_promote_a_volunteer() -> None:
    session, admin = _make_account("promote-admin@example.com", "admin")
    volunteer = create_user(
        session,
        email="promote-volunteer@example.com",
        name="Volunteer",
        role="user",
        password="secret123",
        created_by=admin.id,
    )
    try:
        result = set_role(volunteer.id, RolePayload(role="admin"), _principal(admin), session)
        assert result["user"]["role"] == "admin"
        session.refresh(volunteer)
        assert volunteer.role == "admin"
    finally:
        session.close()


def test_the_only_administrator_cannot_be_demoted() -> None:
    session, admin = _make_account("lone-admin@example.com", "admin")
    with _only_admin(session, admin.id):
        try:
            with pytest.raises(ApiError) as raised:
                set_role(admin.id, RolePayload(role="user"), _principal(admin), session)
            assert raised.value.code == "last_admin"
            session.expire_all()
            kept_admin = session.get(User, admin.id)
            assert kept_admin is not None
            assert kept_admin.role == "admin"
        finally:
            session.close()


def test_deleting_an_account_keeps_its_cvs_unowned() -> None:
    from app.models import JobListing

    session, admin = _make_account("delete-admin@example.com", "admin")
    volunteer = create_user(
        session,
        email="delete-volunteer@example.com",
        name="Volunteer",
        role="user",
        password="secret123",
        created_by=admin.id,
    )
    cv = _make_cv(session, volunteer.id)
    volunteer_id = volunteer.id
    # The adoption pass also owns every unowned, non-demo listing — i.e. the
    # whole catalog in this shared database. Snapshot and restore so a later
    # test never runs against a catalog owned by this test's account.
    listing_owners = session.execute(
        select(JobListing.id, JobListing.owner_id).where(JobListing.is_demo.is_(False))
    ).all()
    try:
        assert delete_user(volunteer_id, _principal(admin), session) == {"ok": True}

        session.expire_all()
        assert session.get(User, volunteer_id) is None
        kept = session.get(CV, cv.id)
        assert kept is not None
        assert kept.owner_id is None

        # The next cold start runs both adoption passes: the ORM one here and the
        # raw-SQL one in ``ensure_schema``. Neither may reclaim the CV.
        adopt_orphan_rows(session, admin)
        session.expire_all()
        kept = session.get(CV, cv.id)
        assert kept is not None
        assert kept.owner_id is None
        assert kept.released_at

        from app.db import engine
        from app.migrate import ensure_schema

        ensure_schema(engine)
        session.expire_all()
        kept = session.get(CV, cv.id)
        assert kept is not None
        assert kept.owner_id is None
    finally:
        for listing_id, owner in listing_owners:
            session.execute(
                update(JobListing)
                .where(JobListing.id == listing_id)
                .values(owner_id=owner)
            )
        session.commit()
        session.close()


def test_a_released_cv_is_not_readable_by_another_volunteer() -> None:
    """Deleting an account keeps its CVs as records for administrators. Every
    signed-in user could read every CV before, so "for administrators" has to be
    an actual rule, not just the sentence in the dialog."""
    from app.models import CV as CVModel
    from app.routers.common import _visible
    from app.util import utcnow_iso

    volunteer = Principal(id="someone-else", email="v@example.com", name="V", role="user")
    admin = Principal(id="an-admin", email="a@example.com", name="A", role="admin")

    owned = CVModel(
        id="cv-visible",
        owner_id="someone-else",
        status="Draft",
        template="modern",
        created_at=utcnow_iso(),
        updated_at=utcnow_iso(),
    )
    assert _visible(owned, volunteer) is True

    released = CVModel(
        id="cv-released",
        owner_id=None,
        status="Draft",
        template="modern",
        created_at=utcnow_iso(),
        updated_at=utcnow_iso(),
        released_at=utcnow_iso(),
    )
    assert _visible(released, volunteer) is False
    assert _visible(released, admin) is True


def test_you_cannot_delete_your_own_account() -> None:
    session, admin = _make_account("self-delete@example.com", "admin")
    try:
        with pytest.raises(ApiError) as raised:
            delete_user(admin.id, _principal(admin), session)
        assert raised.value.code == "cannot_delete_self"
        session.expire_all()
        assert session.get(User, admin.id) is not None
    finally:
        session.close()


def test_the_only_administrator_cannot_be_deleted() -> None:
    session, admin = _make_account("lone-delete@example.com", "admin")
    with _only_admin(session, admin.id):
        volunteer = create_user(
            session,
            email="delete-other@example.com",
            name="Other",
            role="user",
            password="secret123",
            created_by=admin.id,
        )
        try:
            # Signed in as the volunteer: deleting the last admin must be
            # refused, otherwise the deployment can be left with nobody who can
            # administer it.
            with pytest.raises(ApiError) as raised:
                delete_user(admin.id, _principal(volunteer), session)
            assert raised.value.code == "last_admin"
            session.expire_all()
            assert session.get(User, admin.id) is not None
        finally:
            session.close()
