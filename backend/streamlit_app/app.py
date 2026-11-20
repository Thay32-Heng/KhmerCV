"""KhmerCV — local volunteer console (Streamlit).

This is a local frontend over the FastAPI backend. It never talks to a cloud
service, never imports browser localStorage, and never edits a file outside the
backend's private data folder.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

import streamlit as st

from client import ApiClientError, Client

st.set_page_config(
    page_title="KhmerCV — local volunteer console",
    page_icon="📄",
    layout="wide",
)

api = Client(token=st.session_state.get("token", ""))

PAGES = ["Dashboard", "My CVs", "CV Builder", "Job Matching", "Local backend"]
STEPS = [
    "Personal information",
    "Work experience",
    "Education",
    "Skills & languages",
    "Certificates",
    "References",
    "Review",
    "Template & export",
]
TEMPLATES = {
    "modern": "Modern Blue",
    "navy": "Navy Circle",
    "ribbon": "Blue Ribbon",
    "sheet": "HRCC Form Sheet",
    "classic": "Classic Gray",
    "slate": "Executive Slate",
    "purple": "Minimal Purple",
}

# --------------------------------------------------------------------------- #
# sign in (every API call needs an account)
# --------------------------------------------------------------------------- #
if not st.session_state.get("token"):
    st.title("KhmerCV — volunteer console")
    st.caption("Sign in with the account an administrator created for you.")
    with st.form("sign-in"):
        email = st.text_input("Email", placeholder="you@organisation.org")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign in", type="primary")
    if submitted:
        try:
            result = Client().login(email.strip(), password)
            st.session_state.token = result["token"]
            st.session_state.user = result["user"]
            st.rerun()
        except ApiClientError as exc:
            st.error(exc)
    st.stop()

api = Client(token=st.session_state["token"])

# A disabled or removed account invalidates the session on the next call.
try:
    account = api.me()["user"]
except ApiClientError as exc:
    if exc.status == 401:
        st.session_state.pop("token", None)
        st.session_state.pop("user", None)
        st.warning("Your session expired. Sign in again.")
        st.stop()
    account = st.session_state.get("user", {"name": "Signed in", "role": "user"})

# Initialise navigation before any widget is created, so buttons can jump pages.
if "page" not in st.session_state:
    st.session_state.page = PAGES[0]
if "pending_page" in st.session_state:
    st.session_state.page = st.session_state.pop("pending_page")
if "pending_cv" in st.session_state:
    st.session_state.cv_id = st.session_state.pop("pending_cv")


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def go_to(page: str) -> None:
    st.session_state.pending_page = page
    st.rerun()


def open_cv(cv_id: str) -> None:
    st.session_state.pending_cv = cv_id
    st.session_state.pending_page = "CV Builder"
    st.rerun()


def flash(message: str, kind: str = "success") -> None:
    st.session_state.flash = (kind, message)


def show_flash() -> None:
    item = st.session_state.pop("flash", None)
    if not item:
        return
    if isinstance(item, tuple):
        kind, message = item
    else:
        kind, message = "success", item
    {"success": st.success, "warning": st.warning, "info": st.info, "error": st.error}.get(
        kind, st.success
    )(message)


def store_cv(cv: dict[str, Any]) -> None:
    st.session_state.cv = cv
    st.session_state.cv_id = cv["id"]


def load_cv(cv_id: str) -> dict[str, Any] | None:
    if st.session_state.get("cv_id") != cv_id or "cv" not in st.session_state:
        try:
            store_cv(api.get_cv(cv_id))
        except ApiClientError as exc:
            st.error(str(exc))
            return None
    return st.session_state.cv


def describe_error(exc: ApiClientError) -> None:
    st.error(str(exc))
    details = exc.details
    if isinstance(details, dict) and isinstance(details.get("issues"), list):
        for issue in details["issues"]:
            st.markdown(
                f"- **Step {int(issue.get('step', 0)) + 1} · {issue.get('section', '')}** — "
                f"{issue.get('field', '')}: {issue.get('message', '')}"
            )


RESULT_TYPE_LABELS = {
    "prototype": "prototype sample",
    "ai": "AI generated · verify every fact",
    "manual": "volunteer-entered",
}


def result_type_label(row: dict) -> str:
    """Never call an AI result 'volunteer-entered': the reviewer must know."""
    return RESULT_TYPE_LABELS.get(str(row.get("result_type") or ""), "volunteer-entered")


def pretty_time(value: str | None) -> str:
    if not value:
        return "—"
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value
    return moment.astimezone().strftime("%d %b %Y, %H:%M")


def text(value: Any) -> str:
    return "" if value is None else str(value)


def check_connection() -> dict[str, Any] | None:
    health = api.health_or_none()
    if health is None:
        st.error(
            "The local backend is not reachable. Start it first: from the `backend/` folder run "
            "`.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000`."
        )
    return health


# --------------------------------------------------------------------------- #
# sidebar
# --------------------------------------------------------------------------- #
health = api.health_or_none()
with st.sidebar:
    st.title("KhmerCV")
    st.caption("HRCC volunteer console · local only")
    if health:
        st.success(f"Backend connected · v{health.get('version', '?')}")
        st.caption(f"{health.get('cvs', {}).get('draft', 0)} draft · "
                   f"{health.get('cvs', {}).get('completed', 0)} completed")
    else:
        st.error("Backend not reachable")
    st.radio("Section", PAGES, key="page")
    st.divider()
    role_label = "Administrator" if account.get("role") == "admin" else "Volunteer"
    st.caption(f"{account.get('name') or account.get('email')} · {role_label}")
    if st.button("Sign out", use_container_width=True):
        st.session_state.pop("token", None)
        st.session_state.pop("user", None)
        st.rerun()
    st.divider()
    st.caption(f"API: {api.base_url}")
    st.caption("No cloud storage · no external AI · demo data is fictional")

page = st.session_state.page
show_flash()

if health is None and page != "Local backend":
    st.stop()


# --------------------------------------------------------------------------- #
# Dashboard
# --------------------------------------------------------------------------- #
def page_dashboard() -> None:
    st.title("Volunteer dashboard")
    st.caption("Local database only. Browser localStorage is never read or changed.")

    try:
        cvs = api.list_cvs()
    except ApiClientError as exc:
        describe_error(exc)
        return

    drafts = [cv for cv in cvs if cv["status"] == "Draft"]
    completed = [cv for cv in cvs if cv["status"] == "Completed"]
    demo = [cv for cv in cvs if cv.get("is_demo")]

    columns = st.columns(4)
    columns[0].metric("CVs", len(cvs))
    columns[1].metric("Drafts", len(drafts))
    columns[2].metric("Completed", len(completed))
    columns[3].metric("Demo records", len(demo))

    left, right = st.columns([2, 1])
    with left:
        st.subheader("Recently updated")
        if not cvs:
            st.info("No CVs yet. Use **My CVs → Create CV**, or open the demo record.")
        for cv in cvs[:6]:
            with st.container(border=True):
                top = st.columns([3, 1])
                name = cv["name_en"] or cv["name_km"] or "Unnamed candidate"
                top[0].markdown(f"**{name}**  \n{cv['position_en'] or '—'}")
                top[1].caption(f"{cv['status']} · step {cv['wizard_step'] + 1}/8")
                detail = st.columns([2, 1])
                detail[0].caption(f"Updated {pretty_time(cv['updated_at'])}")
                if detail[1].button("Open", key=f"dash-open-{cv['id']}"):
                    open_cv(cv["id"])
    with right:
        st.subheader("Start")
        if st.button("Create a blank CV", type="primary", use_container_width=True):
            try:
                cv = api.create_cv()
                store_cv(cv)
                go_to("CV Builder")
            except ApiClientError as exc:
                describe_error(exc)
        try:
            demo_cv = next((cv for cv in cvs if cv.get("is_demo")), None)
        except ApiClientError:
            demo_cv = None
        if demo_cv and st.button("Open the fictional demo CV", use_container_width=True):
            open_cv(demo_cv["id"])
        st.info(
            "Prototype only: translation uses documented samples, certificate text is not "
            "extracted, and the outfit overlay is a visual demo that is never saved or printed."
        )


# --------------------------------------------------------------------------- #
# My CVs
# --------------------------------------------------------------------------- #
def page_my_cvs() -> None:
    st.title("My CVs")
    st.caption("Archive instead of deleting. Nothing here is permanently removed.")

    with st.container(border=True):
        filters = st.columns(4)
        include_archived = filters[0].checkbox("Show archived", value=False)
        status_filter = filters[1].selectbox("Status", ["All", "Draft", "Completed"])
        show_demo = filters[2].selectbox("Records", ["All", "Demo only", "Real only"])
        if filters[3].button("Create CV", type="primary", use_container_width=True):
            try:
                cv = api.create_cv()
                store_cv(cv)
                go_to("CV Builder")
            except ApiClientError as exc:
                describe_error(exc)

    try:
        cvs = api.list_cvs(include_archived=include_archived)
    except ApiClientError as exc:
        describe_error(exc)
        return

    filtered = []
    for cv in cvs:
        if status_filter != "All" and cv["status"] != status_filter:
            continue
        if show_demo == "Demo only" and not cv.get("is_demo"):
            continue
        if show_demo == "Real only" and cv.get("is_demo"):
            continue
        filtered.append(cv)

    if not filtered:
        st.info("No CVs match these filters.")
        return

    for cv in filtered:
        name = cv["name_en"] or cv["name_km"] or "Unnamed candidate"
        with st.container(border=True):
            info = st.columns([4, 1])
            label = "**DEMO** · " if cv.get("is_demo") else ""
            archived = " · archived" if cv.get("archived_at") else ""
            info[0].markdown(f"{label}{name}")
            info[0].caption(
                f"{cv['position_en'] or cv['position_km'] or 'No position'} · "
                f"updated {pretty_time(cv['updated_at'])}{archived}"
            )
            info[1].markdown(f"**{cv['status']}**")
            info[1].caption(f"step {cv['wizard_step'] + 1}/8")

            actions = st.columns(4)
            if not cv.get("archived_at"):
                if actions[0].button("Open", key=f"open-{cv['id']}", use_container_width=True):
                    open_cv(cv["id"])
                actions[1].link_button("Print", api.print_url(cv["id"]), use_container_width=True)
                if actions[2].button(
                    "Duplicate", key=f"dup-{cv['id']}", use_container_width=True
                ):
                    try:
                        copy = api.duplicate_cv(cv["id"])
                        flash(f"Created a draft copy · {copy['id']}")
                        st.rerun()
                    except ApiClientError as exc:
                        describe_error(exc)
                if actions[3].button(
                    "Archive", key=f"arch-{cv['id']}", use_container_width=True
                ):
                    try:
                        api.archive_cv(cv["id"])
                        flash("CV archived. You can restore it from the archived filter.")
                        st.rerun()
                    except ApiClientError as exc:
                        describe_error(exc)
            else:
                if actions[0].button(
                    "Restore", key=f"restore-{cv['id']}", use_container_width=True
                ):
                    try:
                        api.restore_cv(cv["id"])
                        flash("CV restored.")
                        st.rerun()
                    except ApiClientError as exc:
                        describe_error(exc)
                actions[1].link_button("Print", api.print_url(cv["id"]), use_container_width=True)


# --------------------------------------------------------------------------- #
# CV Builder
# --------------------------------------------------------------------------- #
def builder_header(cv: dict[str, Any]) -> None:
    st.title(cv["name_en"] or cv["name_km"] or "New CV")
    st.caption(
        f"Step {cv['wizard_step'] + 1} of 8 · {cv['status']} · version {cv['version']} · "
        f"updated {pretty_time(cv['updated_at'])}"
    )
    if cv.get("is_demo"):
        st.warning("DEMO record · all names, employers, and contacts are fictional.")
    if cv["status"] == "Completed":
        st.info(
            "This CV is Completed. Changing any content returns it to Draft, exactly like the "
            "browser app. Moving between steps does not change its status."
        )


def save_step(
    cv: dict[str, Any],
    updates: dict[str, Any],
    *,
    mode: str = "update",
    message: str = "Saved",
) -> None:
    st.session_state.get("translations", {}).pop(cv["id"], None)
    payload = dict(cv)
    payload.update(updates)
    try:
        if mode == "draft":
            result = api.save_draft(payload)
            store_cv(result["cv"])
            flash(f"Draft saved · {pretty_time(result['saved_at'])}")
        elif mode == "finish":
            store_cv(api.finish(payload))
            flash("CV marked Completed · required fields passed validation")
        else:
            store_cv(api.update_cv(payload))
            flash(message)
        st.rerun()
    except ApiClientError as exc:
        describe_error(exc)


def step_navigation(cv: dict[str, Any]) -> None:
    step = cv["wizard_step"]
    columns = st.columns([1, 1, 2])
    if columns[0].button("← Previous", disabled=step == 0, use_container_width=True):
        save_step(cv, {"wizard_step": max(0, step - 1)}, message="Step saved")
    if columns[1].button("Next →", disabled=step >= 7, use_container_width=True):
        save_step(cv, {"wizard_step": min(7, step + 1)}, message="Step saved")
    labels = [f"{index + 1}. {label}" for index, label in enumerate(STEPS)]
    target = columns[2].selectbox(
        "Jump to step",
        labels,
        index=step,
        key=f"{cv['id']}-jump",
        label_visibility="collapsed",
    )
    if labels.index(target) != step:
        save_step(cv, {"wizard_step": labels.index(target)}, message="Step saved")


def translation_state(cv: dict[str, Any], field_key: str) -> dict[str, Any] | None:
    rows = st.session_state.get("translations", {}).get(cv["id"])
    if rows is None:
        try:
            rows = api.translations(cv["id"])
        except ApiClientError:
            rows = []
        st.session_state.setdefault("translations", {})[cv["id"]] = rows
    return next((row for row in rows if row["field_key"] == field_key), None)


def refresh_translations(cv_id: str) -> None:
    try:
        st.session_state.setdefault("translations", {})[cv_id] = api.translations(cv_id)
    except ApiClientError:
        st.session_state.setdefault("translations", {})[cv_id] = []


def translation_controls(
    cv: dict[str, Any], field_key: str, label: str, *, allow_sample: bool = True
) -> None:
    row = translation_state(cv, field_key)
    columns = st.columns([1, 1, 2])
    if not allow_sample:
        columns[0].caption("Names are never auto-translated")
    elif columns[0].button("Prototype sample", key=f"{cv['id']}-{field_key}-sample"):
        try:
            result = api.prototype_sample(cv["id"], field_key)
            if result.get("available"):
                flash(result.get("message", "Prototype sample generated"))
                store_cv(api.get_cv(cv["id"]))
            else:
                flash(
                    result.get("message", "Sample output unavailable"),
                    "warning",
                )
            refresh_translations(cv["id"])
            st.rerun()
        except ApiClientError as exc:
            describe_error(exc)
    if columns[1].button(
        "Approve English",
        key=f"{cv['id']}-{field_key}-approve",
        disabled=not (row and row.get("source_matches") and row.get("english_result")),
    ):
        try:
            store_cv(api.approve_translation(cv["id"], field_key))
            refresh_translations(cv["id"])
            flash(f"{label} approved for this exact Khmer text")
            st.rerun()
        except ApiClientError as exc:
            describe_error(exc)

    if row is None or not row.get("english_result"):
        columns[2].caption("No English result yet. Nothing is generated automatically.")
    elif row.get("approved"):
        columns[2].success(f"Approved · {pretty_time(row.get('approved_at'))}")
    elif row.get("source_matches"):
        columns[2].warning("Needs review · " + result_type_label(row))
    else:
        columns[2].error("Not linked to the current Khmer text. Link or re-approve it.")


def step_personal(cv: dict[str, Any]) -> None:
    st.subheader("Personal information")
    key = f"{cv['id']}-personal"
    columns = st.columns(2)
    name_km = columns[0].text_input("Khmer name *", value=cv["name_km"], key=f"{key}-name-km")
    name_en = columns[1].text_input(
        "English name (volunteer-confirmed spelling)", value=cv["name_en"], key=f"{key}-name-en"
    )
    st.caption(
        "Names are never translated automatically. Type the spelling the candidate confirms, "
        "save, then approve it."
    )
    translation_controls(cv, "contact-name", "English name", allow_sample=False)

    columns = st.columns(2)
    position_km = columns[0].text_input(
        "Position in Khmer *", value=cv["position_km"], key=f"{key}-position-km"
    )
    position_en = columns[1].text_input(
        "Position in English", value=cv["position_en"], key=f"{key}-position-en"
    )
    translation_controls(cv, "contact-position", "English position")

    columns = st.columns(2)
    phone = columns[0].text_input("Phone *", value=cv["phone"], key=f"{key}-phone")
    email = columns[1].text_input("Email", value=cv["email"], key=f"{key}-email")
    st.caption("A CV needs a phone number or an email address to be completed.")

    columns = st.columns(3)
    birth = columns[0].text_input(
        "Date of birth (optional)", value=cv["birth_date"], key=f"{key}-birth"
    )
    gender = columns[1].selectbox(
        "Gender (optional)",
        ["", "Female", "Male", "Prefer not to say"],
        index=(
            ["", "Female", "Male", "Prefer not to say"].index(cv["gender"])
            if cv["gender"] in ["", "Female", "Male", "Prefer not to say"]
            else 0
        ),
        key=f"{key}-gender",
    )

    address_km = st.text_area(
        "Address in Khmer", value=cv["address_km"], height=80, key=f"{key}-address-km"
    )
    address_en = st.text_area(
        "Address in English", value=cv["address_en"], height=80, key=f"{key}-address-en"
    )
    translation_controls(cv, "contact-address", "English address")

    st.divider()
    st.subheader("Photo")
    st.caption(
        "Only the original file and the crop you confirm are stored. The outfit/blazer in the "
        "browser app is a visual demo: it is never saved and never printed. No AI photo editing "
        "service is connected."
    )
    photo_columns = st.columns([1, 2])
    with photo_columns[0]:
        if cv.get("photo_file_id"):
            image = api.photo_bytes(cv["id"])
            if image:
                st.image(image, caption="Confirmed photo", use_container_width=True)
        else:
            st.info("No photo attached.")
    with photo_columns[1]:
        upload = st.file_uploader(
            "Replace photo (JPG, PNG, WebP · max 1 MB)",
            type=["jpg", "jpeg", "png", "webp"],
            key=f"{key}-photo",
        )
        if upload is not None and st.button("Upload photo", key=f"{key}-photo-upload"):
            if upload.size > 1024 * 1024:
                st.error("That photo is larger than 1 MB. Choose a smaller file.")
            else:
                try:
                    store_cv(
                        api.upload_photo(
                            cv, upload.getvalue(), upload.name, upload.type or "image/jpeg"
                        )
                    )
                    flash("Photo uploaded. Crop defaults to 50% / 50% at 100%.")
                    st.rerun()
                except ApiClientError as exc:
                    describe_error(exc)
        if cv.get("photo_file_id") and st.button("Remove photo", key=f"{key}-photo-remove"):
            try:
                store_cv(api.delete_photo(cv["id"]))
                flash("Photo removed from this CV.")
                st.rerun()
            except ApiClientError as exc:
                describe_error(exc)

        x = st.slider("Horizontal position", 0, 100, int(cv["photo_position_x"]), key=f"{key}-px")
        y = st.slider("Vertical position", 0, 100, int(cv["photo_position_y"]), key=f"{key}-py")
        zoom = st.slider("Zoom", 50, 300, int(cv["photo_zoom"] * 100), step=5, key=f"{key}-pz")
        confirmed = st.checkbox(
            "I confirmed this crop for the CV",
            value=bool(cv["photo_crop_confirmed"]),
            key=f"{key}-pcrop",
        )
        consent = st.checkbox(
            "The candidate consents to a photo being sent to an image-editing service",
            value=bool(cv.get("photo_consent", {}).get("given")),
            key=f"{key}-pconsent",
            help="No such service is connected. This only records the consent decision.",
        )
        st.caption("Consent is recorded, but no image-editing service exists in this prototype.")

    if st.button("Save personal information", type="primary", key=f"{key}-save"):
        save_step(
            cv,
            {
                "name_km": name_km,
                "name_en": name_en,
                "position_km": position_km,
                "position_en": position_en,
                "phone": phone,
                "email": email,
                "birth_date": birth,
                "gender": gender,
                "address_km": address_km,
                "address_en": address_en,
                "photo_position_x": x,
                "photo_position_y": y,
                "photo_zoom": zoom / 100,
                "photo_crop_confirmed": confirmed,
                "photo_consent": {
                    "given": consent,
                    "at": (
                        cv.get("photo_consent", {}).get("at")
                        if consent
                        else None
                    )
                    or (
                        datetime.now(timezone.utc)
                        .isoformat(timespec="seconds")
                        .replace("+00:00", "Z")
                        if consent
                        else None
                    ),
                },
            },
            message="Personal information saved",
        )


def step_experience(cv: dict[str, Any]) -> None:
    st.subheader("Work experience")
    st.caption(
        "Every experience keeps its own Khmer source, English result, and approval. Editing the "
        "Khmer text unlinks the English but never deletes it."
    )
    experiences = list(cv["experiences"])
    updates: list[dict[str, Any] | None] = []

    for index, item in enumerate(experiences):
        key = f"{cv['id']}-exp-{item['id']}"
        with st.expander(
            f"{index + 1}. {item['title_en'] or item['title_km'] or 'New experience'}", expanded=True
        ):
            columns = st.columns(2)
            title_km = columns[0].text_input("Job title (Khmer)", value=item["title_km"], key=f"{key}-tkm")
            title_en = columns[1].text_input("Job title (English)", value=item["title_en"], key=f"{key}-ten")
            columns = st.columns(2)
            company = columns[0].text_input("Company", value=item["company"], key=f"{key}-company")
            location = columns[1].text_input("Location", value=item["location"], key=f"{key}-location")
            columns = st.columns(3)
            start = columns[0].text_input("Start", value=item["start"], key=f"{key}-start")
            end = columns[1].text_input("End", value=item["end"], key=f"{key}-end")
            current = columns[2].checkbox("Current job", value=item["current"], key=f"{key}-current")
            description_km = st.text_area(
                "Description in Khmer", value=item["description_km"], height=90, key=f"{key}-dkm"
            )
            description_en = st.text_area(
                "Description in English", value=item["description_en"], height=90, key=f"{key}-den"
            )
            translation_controls(cv, f"experience:{item['id']}", "English description")
            remove = st.checkbox("Remove this experience", key=f"{key}-remove")
            updates.append(
                None
                if remove
                else {
                    **item,
                    "title_km": title_km,
                    "title_en": title_en,
                    "company": company,
                    "location": location,
                    "start": start,
                    "end": end,
                    "current": current,
                    "description_km": description_km,
                    "description_en": description_en,
                }
            )

    if st.button("Add experience", key=f"{cv['id']}-exp-add"):
        save_step(
            cv,
            {
                "experiences": [
                    *experiences,
                    {
                        "id": os.urandom(5).hex(),
                        "title_km": "",
                        "title_en": "",
                        "company": "",
                        "location": "",
                        "start": "",
                        "end": "",
                        "current": False,
                        "description_km": "",
                        "description_en": "",
                        "approved": False,
                        "source_snapshot": "",
                        "result_type": "manual",
                    },
                ]
            },
            message="Experience added",
        )
    if st.button("Save work experience", type="primary", key=f"{cv['id']}-exp-save"):
        save_step(
            cv,
            {"experiences": [item for item in updates if item is not None]},
            message="Work experience saved",
        )


def step_education(cv: dict[str, Any]) -> None:
    st.subheader("Education")
    rows = list(cv["education"])
    updates = []
    for index, item in enumerate(rows):
        key = f"{cv['id']}-edu-{item['id']}"
        with st.expander(f"{index + 1}. {item['institution'] or 'New education record'}", expanded=True):
            columns = st.columns(2)
            institution = columns[0].text_input("Institution", value=item["institution"], key=f"{key}-i")
            level = columns[1].text_input("Level", value=item["level"], key=f"{key}-l")
            columns = st.columns(3)
            field = columns[0].text_input("Field of study", value=item["field"], key=f"{key}-f")
            start = columns[1].text_input("Start", value=item["start"], key=f"{key}-s")
            end = columns[2].text_input("End", value=item["end"], key=f"{key}-e")
            description = st.text_area(
                "Description", value=item["description"], height=70, key=f"{key}-d"
            )
            remove = st.checkbox("Remove this record", key=f"{key}-r")
            updates.append(
                None
                if remove
                else {
                    **item,
                    "institution": institution,
                    "level": level,
                    "field": field,
                    "start": start,
                    "end": end,
                    "description": description,
                }
            )

    if st.button("Add education", key=f"{cv['id']}-edu-add"):
        save_step(
            cv,
            {
                "education": [
                    *rows,
                    {
                        "id": os.urandom(5).hex(),
                        "institution": "",
                        "level": "",
                        "field": "",
                        "start": "",
                        "end": "",
                        "description": "",
                    },
                ]
            },
            message="Education record added",
        )
    if st.button("Save education", type="primary", key=f"{cv['id']}-edu-save"):
        save_step(cv, {"education": [row for row in updates if row]}, message="Education saved")


def step_skills(cv: dict[str, Any]) -> None:
    st.subheader("Skills & languages")
    key = f"{cv['id']}-skills"
    columns = st.columns(2)
    skills_en = columns[0].text_area(
        "Skills in English (one per line)",
        value="\n".join(cv["skills_en"]),
        height=130,
        key=f"{key}-en",
    )
    skills_km = columns[1].text_area(
        "Skills in Khmer (one per line)",
        value="\n".join(cv["skills_km"]),
        height=130,
        key=f"{key}-km",
    )

    languages = list(cv["languages"])
    language_updates = []
    st.markdown("**Languages**")
    for index, item in enumerate(languages):
        columns = st.columns([2, 2, 1])
        name = columns[0].text_input(
            f"Language {index + 1}", value=item["name"], key=f"{key}-lang-{item['id']}-name"
        )
        proficiency = columns[1].text_input(
            "Proficiency", value=item["proficiency"], key=f"{key}-lang-{item['id']}-prof"
        )
        remove = columns[2].checkbox("Remove", key=f"{key}-lang-{item['id']}-remove")
        language_updates.append(None if remove else {**item, "name": name, "proficiency": proficiency})

    if st.button("Add language", key=f"{key}-lang-add"):
        save_step(
            cv,
            {
                "languages": [
                    *languages,
                    {"id": os.urandom(5).hex(), "name": "", "proficiency": ""},
                ]
            },
            message="Language row added",
        )

    if st.button("Save skills & languages", type="primary", key=f"{key}-save"):
        save_step(
            cv,
            {
                "skills_en": [line.strip() for line in skills_en.splitlines() if line.strip()],
                "skills_km": [line.strip() for line in skills_km.splitlines() if line.strip()],
                "languages": [row for row in language_updates if row],
            },
            message="Skills and languages saved",
        )


def step_certificates(cv: dict[str, Any]) -> None:
    st.subheader("Certificates & training")
    rows = list(cv["certificates"])
    updates = []
    for index, item in enumerate(rows):
        key = f"{cv['id']}-cert-{item['id']}"
        with st.expander(f"{index + 1}. {item['name'] or 'New certificate'}", expanded=True):
            columns = st.columns(2)
            name = columns[0].text_input("Certificate name", value=item["name"], key=f"{key}-n")
            organization = columns[1].text_input(
                "Organization", value=item["organization"], key=f"{key}-o"
            )
            columns = st.columns([1, 2])
            date = columns[0].text_input("Date", value=item["date"], key=f"{key}-d")
            description = columns[1].text_input(
                "Description", value=item["description"], key=f"{key}-desc"
            )
            remove = st.checkbox("Remove this certificate", key=f"{key}-r")
            if item.get("file_id"):
                columns = st.columns([2, 1])
                columns[0].caption(
                    f"File: {item.get('file_name') or 'attached'} "
                    f"({round((item.get('file_size') or 0) / 1024)} KB)"
                )
                columns[1].link_button("Download", api.file_url(cv["id"], item["file_id"]))
            else:
                st.caption("No file attached. Save the row first, then upload a scan.")
            upload = st.file_uploader(
                "Attach a scan (JPG, PNG, WebP, PDF · max 8 MB)",
                type=["jpg", "jpeg", "png", "webp", "pdf"],
                key=f"{key}-file",
            )
            if upload is not None and st.button("Upload scan", key=f"{key}-upload"):
                if upload.size > 8 * 1024 * 1024:
                    st.error("That file is larger than 8 MB.")
                else:
                    try:
                        store_cv(
                            api.upload_certificate_file(
                                cv,
                                item["id"],
                                upload.getvalue(),
                                upload.name,
                                upload.type or "application/pdf",
                            )
                        )
                        flash("Certificate file attached.")
                        st.rerun()
                    except ApiClientError as exc:
                        describe_error(exc)
            updates.append(
                None
                if remove
                else {
                    **item,
                    "name": name,
                    "organization": organization,
                    "date": date,
                    "description": description,
                }
            )

    if st.button("Add certificate", key=f"{cv['id']}-cert-add"):
        save_step(
            cv,
            {
                "certificates": [
                    *rows,
                    {
                        "id": os.urandom(5).hex(),
                        "name": "",
                        "organization": "",
                        "date": "",
                        "description": "",
                        "confirmed": False,
                    },
                ]
            },
            message="Certificate row added",
        )
    if st.button("Save certificates", type="primary", key=f"{cv['id']}-cert-save"):
        save_step(
            cv,
            {"certificates": [row for row in updates if row]},
            message="Certificates saved",
        )


def step_references(cv: dict[str, Any]) -> None:
    st.subheader("References")
    rows = list(cv["references"])
    updates = []
    for index, item in enumerate(rows):
        key = f"{cv['id']}-ref-{item['id']}"
        with st.expander(f"{index + 1}. {item['name'] or 'New reference'}", expanded=True):
            columns = st.columns(2)
            name = columns[0].text_input("Name", value=item["name"], key=f"{key}-n")
            relation = columns[1].text_input(
                "Relationship", value=item["relationship"], key=f"{key}-r"
            )
            organization = st.text_input("Organization", value=item["organization"], key=f"{key}-o")
            columns = st.columns(2)
            phone = columns[0].text_input("Phone", value=item["phone"], key=f"{key}-p")
            email = columns[1].text_input("Email", value=item["email"], key=f"{key}-e")
            remove = st.checkbox("Remove this reference", key=f"{key}-remove")
            updates.append(
                None
                if remove
                else {
                    **item,
                    "name": name,
                    "relationship": relation,
                    "organization": organization,
                    "phone": phone,
                    "email": email,
                }
            )

    if st.button("Add reference", key=f"{cv['id']}-ref-add"):
        save_step(
            cv,
            {
                "references": [
                    *rows,
                    {
                        "id": os.urandom(5).hex(),
                        "name": "",
                        "relationship": "",
                        "organization": "",
                        "phone": "",
                        "email": "",
                    },
                ]
            },
            message="Reference row added",
        )
    if st.button("Save references", type="primary", key=f"{cv['id']}-ref-save"):
        save_step(
            cv, {"references": [row for row in updates if row]}, message="References saved"
        )


def step_review(cv: dict[str, Any]) -> None:
    st.subheader("Review before finishing")
    try:
        result = api.validation(cv["id"])
    except ApiClientError as exc:
        describe_error(exc)
        return

    if result["complete"]:
        st.success("All completion checks pass. You can mark this CV Completed.")
    else:
        st.warning("This CV cannot be Completed yet.")
        for issue in result["issues"]:
            columns = st.columns([4, 1])
            columns[0].markdown(
                f"**Step {issue['step'] + 1} · {issue['section']}** — {issue['field']}: "
                f"{issue['message']}"
            )
            if columns[1].button("Open step", key=f"{cv['id']}-issue-{issue['field']}-{issue['step']}"):
                save_step(cv, {"wizard_step": issue["step"]}, message="Moved to the step")

    st.divider()
    st.markdown("**Translation status**")
    refresh_translations(cv["id"])
    rows = st.session_state.get("translations", {}).get(cv["id"], [])
    if not rows:
        st.info("No translation bindings yet.")
    for row in rows:
        label = row["field_key"].replace("contact-", "").replace("experience:", "experience ")
        if row.get("approved"):
            st.success(f"{label} · approved for the current Khmer text")
        elif row.get("source_matches"):
            st.warning(f"{label} · needs review ({result_type_label(row)})")
        else:
            st.error(f"{label} · not linked to the current Khmer text")


def step_export(cv: dict[str, Any]) -> None:
    st.subheader("Template & export")
    template = st.selectbox(
        "CV template",
        list(TEMPLATES),
        index=list(TEMPLATES).index(cv["template"]) if cv["template"] in TEMPLATES else 0,
        format_func=lambda value: TEMPLATES[value],
        key=f"{cv['id']}-template",
    )
    if template != cv["template"]:
        if st.button("Save template", key=f"{cv['id']}-save-template"):
            save_step(cv, {"template": template}, message="Template saved")

    st.link_button("Open print / PDF view", api.print_url(cv["id"]), type="primary")
    st.caption(
        "The print view opens in a new tab. Use the browser's Print → Save as PDF. "
        "No external service is involved."
    )
    st.divider()

    st.markdown("**Finish**")
    st.caption(
        "Finish CV validates the same requirements as the browser app. If anything is missing, "
        "nothing changes and the issues are listed."
    )
    if st.button("Finish CV", type="primary", key=f"{cv['id']}-finish"):
        save_step(cv, {}, mode="finish")
    if st.button("Save as draft", key=f"{cv['id']}-draft"):
        save_step(cv, {}, mode="draft")

    st.divider()
    st.markdown("**Record actions**")
    columns = st.columns(3)
    if columns[0].button("Duplicate", key=f"{cv['id']}-dup"):
        try:
            copy = api.duplicate_cv(cv["id"])
            flash(f"Created a draft copy · {copy['id']}")
            open_cv(copy["id"])
        except ApiClientError as exc:
            describe_error(exc)
    if columns[1].button("Archive", key=f"{cv['id']}-archive"):
        try:
            store_cv(api.archive_cv(cv["id"]))
            flash("CV archived. It can be restored from My CVs.")
            st.rerun()
        except ApiClientError as exc:
            describe_error(exc)
    if cv.get("archived_at") and columns[2].button("Restore", key=f"{cv['id']}-restore"):
        try:
            store_cv(api.restore_cv(cv["id"]))
            flash("CV restored.")
            st.rerun()
        except ApiClientError as exc:
            describe_error(exc)


def page_builder() -> None:
    cv_id = st.session_state.get("cv_id")
    if not cv_id:
        st.title("CV Builder")
        st.info("Choose a CV from **My CVs**, or create one from the dashboard.")
        if st.button("Create a blank CV", type="primary"):
            try:
                cv = api.create_cv()
                store_cv(cv)
                st.rerun()
            except ApiClientError as exc:
                describe_error(exc)
        return

    try:
        cv = load_cv(cv_id)
    except ApiClientError as exc:
        describe_error(exc)
        return
    if cv is None:
        return

    builder_header(cv)
    step_navigation(cv)
    st.divider()

    step = cv["wizard_step"]
    if step == 0:
        step_personal(cv)
    elif step == 1:
        step_experience(cv)
    elif step == 2:
        step_education(cv)
    elif step == 3:
        step_skills(cv)
    elif step == 4:
        step_certificates(cv)
    elif step == 5:
        step_references(cv)
    elif step == 6:
        step_review(cv)
    else:
        step_export(cv)


# --------------------------------------------------------------------------- #
# Job Matching
# --------------------------------------------------------------------------- #
def page_matching() -> None:
    st.title("Job matching")
    st.caption(
        "Rule-based comparison only. Skills 40% · Work experience 30% · Languages 20% · "
        "Education 10%. A volunteer must review every suggestion; this is not a hiring decision."
    )
    st.info(
        "Scoring never reads name, phone, email, address, date of birth, gender, or photo. "
        "DEMO listings are fictional; volunteer listings are real but stored only on this computer."
    )

    try:
        cvs = api.list_cvs()
        jobs = api.list_jobs()
    except ApiClientError as exc:
        describe_error(exc)
        return
    if not cvs:
        st.warning("Create a CV first.")
        return

    options = {cv["id"]: f"{cv['name_en'] or cv['name_km'] or 'Unnamed'} · {cv['status']}" for cv in cvs}
    selected = st.selectbox(
        "Candidate", list(options), format_func=lambda value: options[value], key="match-cv"
    )

    try:
        matches = api.matches(selected)
    except ApiClientError as exc:
        describe_error(exc)
        return

    cv = next((item for item in cvs if item["id"] == selected), None)
    suggested = set(cv.get("suggested_job_ids", []) if cv else [])
    st.caption(f"{len(matches)} active listings · suggestions are stored per CV")

    for match in matches:
        job = match["job"]
        badge = "DEMO · fictional" if job["is_demo"] else "VOLUNTEER-ENTERED"
        with st.container(border=True):
            header = st.columns([4, 1])
            header[0].markdown(f"### {job['title']}")
            header[0].caption(f"{job['company']} · {job.get('location') or '—'} · {job.get('work_type') or ''}")
            header[1].metric("Match", f"{match['percentage']}%")
            st.progress(match["percentage"] / 100)
            tag = st.columns([1, 1, 2])
            tag[0].caption(badge)
            tag[1].caption("⚠ Volunteer review required")

            for category in match["category_scores"]:
                if not category["total"]:
                    continue
                st.markdown(
                    f"**{category['label']} · weight {category['weight']}%** — "
                    f"{category['matched']}/{category['total']} matched"
                )
                st.progress(category["score"] / 100)
                if category["matched_items"]:
                    st.caption("Matched: " + ", ".join(category["matched_items"]))
                if category["missing_items"]:
                    st.caption("Missing: " + ", ".join(category["missing_items"]))

            actions = st.columns([1, 1, 2])
            label = "Remove suggestion" if job["id"] in suggested else "Mark as suggested"
            if actions[0].button(label, key=f"suggest-{selected}-{job['id']}"):
                try:
                    api.toggle_suggestion(selected, job["id"])
                    flash(
                        "Suggestion removed"
                        if job["id"] in suggested
                        else "Marked as a suggested match for this candidate"
                    )
                    st.rerun()
                except ApiClientError as exc:
                    describe_error(exc)

    st.divider()
    st.subheader("Company listings")
    st.caption("DEMO listings are fictional reference data and cannot be edited or archived.")

    try:
        all_jobs = api.list_jobs(include_archived=True)
    except ApiClientError as exc:
        describe_error(exc)
        return

    for job in all_jobs:
        columns = st.columns([3, 1, 2])
        tag = "DEMO" if job["is_demo"] else "VOLUNTEER"
        archived = " · archived" if job.get("archived_at") else ""
        columns[0].markdown(f"**{job['title']}** — {job['company']}  \n`{tag}`{archived}")
        columns[1].caption(f"{job.get('location') or '—'}")
        if job["is_demo"]:
            columns[2].caption("Read-only demo listing")
        elif job.get("archived_at"):
            if columns[2].button("Restore listing", key=f"job-restore-{job['id']}"):
                try:
                    api.restore_job(job["id"])
                    flash("Listing restored")
                    st.rerun()
                except ApiClientError as exc:
                    describe_error(exc)
        else:
            if columns[2].button("Archive listing", key=f"job-archive-{job['id']}"):
                try:
                    api.archive_job(job["id"])
                    flash("Listing archived (recoverable)")
                    st.rerun()
                except ApiClientError as exc:
                    describe_error(exc)

    st.markdown("**Add a real company listing**")
    st.caption("Stored only in this local database. The app cannot verify who edits it.")
    with st.form("new-listing"):
        columns = st.columns(2)
        title = columns[0].text_input("Job title *")
        company = columns[1].text_input("Company *")
        columns = st.columns(2)
        location = columns[0].text_input("Location")
        work_type = columns[1].text_input("Work type (full-time, contract…)")
        summary = st.text_area("Summary", height=70)
        columns = st.columns(2)
        skills = columns[0].text_area("Required skills (one per line)", height=70)
        experience = columns[1].text_area("Required experience (one per line)", height=70)
        columns = st.columns(2)
        education = columns[0].text_area("Required education (one per line)", height=70)
        languages = columns[1].text_area("Required languages (one per line)", height=70)
        submitted = st.form_submit_button("Save company listing", type="primary")
    if submitted:
        if not title.strip() or not company.strip():
            st.error("A listing needs a job title and a company name.")
        else:
            try:
                api.create_job(
                    {
                        "title": title,
                        "company": company,
                        "location": location,
                        "work_type": work_type,
                        "summary": summary,
                        "requirements": {
                            "skills": [line.strip() for line in skills.splitlines() if line.strip()],
                            "experience": [
                                line.strip() for line in experience.splitlines() if line.strip()
                            ],
                            "education": [
                                line.strip() for line in education.splitlines() if line.strip()
                            ],
                            "languages": [
                                line.strip() for line in languages.splitlines() if line.strip()
                            ],
                        },
                    }
                )
                flash("Company listing saved to the local database")
                st.rerun()
            except ApiClientError as exc:
                describe_error(exc)


# --------------------------------------------------------------------------- #
# Local backend page
# --------------------------------------------------------------------------- #
def page_backend() -> None:
    st.title("Local backend")
    if health:
        st.success("Backend is running on 127.0.0.1 only.")
        st.json(health)
    else:
        st.error("Backend not reachable.")
        st.code(
            "cd backend\n.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000",
            language="bash",
        )

    st.subheader("What is real, what is a prototype")
    st.markdown(
        "- **Real:** the SQLite database, the CV draft/finish rules, private local files, "
        "job matching maths, and the print/PDF view.\n"
        "- **Prototype:** translation (documented samples only), certificate text extraction "
        "(none), and the outfit/blazer overlay (a browser-only visual demo, never saved).\n"
        "- **Not present:** cloud storage, user accounts, external AI providers, image-editing "
        "services, deployment."
    )

    st.subheader("Where data lives")
    st.markdown(
        "- Database and uploads default to `backend/data/` (SQLite file plus a private "
        "`uploads/` folder).\n"
        "- Override with `KHMERCV_DB_PATH` and `KHMERCV_UPLOAD_DIR` in `backend/.env`.\n"
        "- The API never returns filesystem paths."
    )

    st.subheader("Back up before changes")
    st.code(
        "cd backend\n"
        "mkdir -p backups\n"
        "cp data/khmercv.sqlite3 backups/khmercv-$(date +%Y%m%d-%H%M).sqlite3\n"
        "tar -czf backups/uploads-$(date +%Y%m%d-%H%M).tar.gz data/uploads",
        language="bash",
    )
    st.caption("Keep backups on this computer or an encrypted drive. Nothing is uploaded.")


# --------------------------------------------------------------------------- #
# dispatch
# --------------------------------------------------------------------------- #
if page == "Dashboard":
    page_dashboard()
elif page == "My CVs":
    page_my_cvs()
elif page == "CV Builder":
    page_builder()
elif page == "Job Matching":
    page_matching()
else:
    page_backend()
