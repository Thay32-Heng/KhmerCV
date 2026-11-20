"""Typed-ish client for the local KhmerCV API.

The Streamlit app is a thin client: every rule (draft, finish, archive, file
validation, matching, translation bindings) lives on the server.
"""

from __future__ import annotations

import os
from typing import Any

import requests

DEFAULT_BASE_URL = "http://127.0.0.1:8000"


class ApiClientError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        code: str = "api_error",
        status: int | None = None,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.details = details


class ConnectionFailed(ApiClientError):
    def __init__(self, base_url: str) -> None:
        super().__init__(
            f"The local backend is not reachable at {base_url}. Start it with "
            "`backend/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000` "
            "from the backend folder.",
            code="connection_failed",
        )
        self.base_url = base_url


class Client:
    def __init__(
        self,
        base_url: str | None = None,
        timeout: float = 15.0,
        token: str | None = None,
    ) -> None:
        self.base_url = (base_url or os.environ.get("KHMERCV_API_URL") or DEFAULT_BASE_URL).rstrip(
            "/"
        )
        self.timeout = timeout
        self.token = token or ""

    def with_token(self, token: str | None) -> "Client":
        """Return a client that sends the given session token."""
        return Client(self.base_url, self.timeout, token)

    # -- plumbing ---------------------------------------------------------
    def _request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        files: Any = None,
        data: Any = None,
        params: Any = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        url = f"{self.base_url}{path}"
        merged_headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        if headers:
            merged_headers.update(headers)
        try:
            response = requests.request(
                method,
                url,
                json=json,
                files=files,
                data=data,
                params=params,
                headers=merged_headers or None,
                timeout=self.timeout,
            )
        except requests.ConnectionError as exc:
            raise ConnectionFailed(self.base_url) from exc
        except requests.Timeout as exc:
            raise ApiClientError(
                "The local backend did not answer in time. Nothing was saved.",
                code="timeout",
            ) from exc

        if response.status_code >= 400:
            payload: dict[str, Any] = {}
            try:
                payload = response.json()
            except ValueError:
                payload = {}
            error = payload.get("error", {}) if isinstance(payload, dict) else {}
            raise ApiClientError(
                error.get("message") or f"Request failed with status {response.status_code}.",
                code=error.get("code", "api_error"),
                status=response.status_code,
                details=error.get("details"),
            )

        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    # -- auth -------------------------------------------------------------
    def login(self, email: str, password: str) -> dict[str, Any]:
        return self._request("POST", "/api/auth/login", json={"email": email, "password": password})

    def me(self) -> dict[str, Any]:
        return self._request("GET", "/api/auth/me")

    # -- health -----------------------------------------------------------
    def health(self) -> dict[str, Any]:
        return self._request("GET", "/api/health")

    def health_or_none(self) -> dict[str, Any] | None:
        try:
            return self.health()
        except ApiClientError:
            return None

    # -- CVs --------------------------------------------------------------
    def list_cvs(self, *, include_archived: bool = False) -> list[dict[str, Any]]:
        return self._request("GET", "/api/cvs", params={"include_archived": include_archived})

    def get_cv(self, cv_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/cvs/{cv_id}")

    def create_cv(self, template: str = "modern") -> dict[str, Any]:
        return self._request("POST", "/api/cvs", json={"template": template, "is_demo": False})

    def update_cv(self, cv: dict[str, Any]) -> dict[str, Any]:
        payload = self._cv_payload(cv)
        return self._request(
            "PUT",
            f"/api/cvs/{cv['id']}",
            json=payload,
            headers={"If-Match": str(cv.get("version", 1))},
        )

    def save_draft(self, cv: dict[str, Any]) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/cvs/{cv['id']}/save-draft",
            json=self._cv_payload(cv),
            headers={"If-Match": str(cv.get("version", 1))},
        )

    def finish(self, cv: dict[str, Any]) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/cvs/{cv['id']}/finish",
            json=self._cv_payload(cv),
            headers={"If-Match": str(cv.get("version", 1))},
        )

    def validation(self, cv_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/cvs/{cv_id}/validation")

    def archive_cv(self, cv_id: str) -> dict[str, Any]:
        return self._request("POST", f"/api/cvs/{cv_id}/archive")

    def restore_cv(self, cv_id: str) -> dict[str, Any]:
        return self._request("POST", f"/api/cvs/{cv_id}/restore")

    def duplicate_cv(self, cv_id: str) -> dict[str, Any]:
        return self._request("POST", f"/api/cvs/{cv_id}/duplicate")

    def print_url(self, cv_id: str) -> str:
        return f"{self.base_url}/api/cvs/{cv_id}/print"

    @staticmethod
    def _cv_payload(cv: dict[str, Any]) -> dict[str, Any]:
        """Strip server-owned fields before sending the editable payload."""
        keys = [
            "template",
            "wizard_step",
            "name_km",
            "name_en",
            "position_km",
            "position_en",
            "phone",
            "email",
            "birth_date",
            "gender",
            "address_km",
            "address_en",
            "photo_position_y",
            "photo_position_x",
            "photo_zoom",
            "photo_crop_confirmed",
            "photo_consent",
            "experiences",
            "education",
            "skills_km",
            "skills_en",
            "languages",
            "certificates",
            "references",
            "translations",
            "review_approvals",
            "suggested_job_ids",
        ]
        payload = {key: cv[key] for key in keys if key in cv}
        payload.setdefault("photo_consent", {"given": False, "at": None})
        return payload

    # -- files ------------------------------------------------------------
    def upload_photo(
        self, cv: dict[str, Any], data: bytes, filename: str, mime: str
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/cvs/{cv['id']}/photo",
            files={"photo": (filename, data, mime)},
            headers={"If-Match": str(cv.get("version", 1))},
        )

    def delete_photo(self, cv_id: str) -> dict[str, Any]:
        return self._request("DELETE", f"/api/cvs/{cv_id}/photo")

    def upload_certificate_file(
        self,
        cv: dict[str, Any],
        certificate_id: str,
        data: bytes,
        filename: str,
        mime: str,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/cvs/{cv['id']}/files",
            params={"certificate_id": certificate_id},
            files={"file": (filename, data, mime)},
            headers={"If-Match": str(cv.get("version", 1))},
        )

    def photo_bytes(self, cv_id: str) -> bytes | None:
        try:
            response = requests.get(f"{self.base_url}/api/cvs/{cv_id}/photo", timeout=self.timeout)
        except requests.RequestException:
            return None
        if response.status_code != 200:
            return None
        return response.content

    def file_url(self, cv_id: str, file_id: str) -> str:
        return f"{self.base_url}/api/cvs/{cv_id}/files/{file_id}"

    # -- jobs -------------------------------------------------------------
    def list_jobs(self, *, include_archived: bool = False) -> list[dict[str, Any]]:
        return self._request("GET", "/api/jobs", params={"include_archived": include_archived})

    def create_job(self, listing: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/api/jobs", json=listing)

    def update_job(self, job_id: str, listing: dict[str, Any]) -> dict[str, Any]:
        return self._request("PUT", f"/api/jobs/{job_id}", json=listing)

    def archive_job(self, job_id: str) -> dict[str, Any]:
        return self._request("POST", f"/api/jobs/{job_id}/archive")

    def restore_job(self, job_id: str) -> dict[str, Any]:
        return self._request("POST", f"/api/jobs/{job_id}/restore")

    def matches(self, cv_id: str) -> list[dict[str, Any]]:
        return self._request("GET", f"/api/cvs/{cv_id}/matches")

    def toggle_suggestion(self, cv_id: str, job_id: str) -> dict[str, Any]:
        return self._request("POST", f"/api/cvs/{cv_id}/suggestions/{job_id}")

    # -- translation ------------------------------------------------------
    def translations(self, cv_id: str) -> list[dict[str, Any]]:
        return self._request("GET", f"/api/cvs/{cv_id}/translations")

    def prototype_sample(self, cv_id: str, field_key: str) -> dict[str, Any]:
        return self._request("POST", f"/api/cvs/{cv_id}/translations/{field_key}/prototype-sample")

    def approve_translation(self, cv_id: str, field_key: str) -> dict[str, Any]:
        return self._request("POST", f"/api/cvs/{cv_id}/translations/{field_key}/approve")

    def unlink_translation(self, cv_id: str, field_key: str) -> dict[str, Any]:
        return self._request("POST", f"/api/cvs/{cv_id}/translations/{field_key}/unlink")

    def write_translation(
        self, cv_id: str, field_key: str, english: str, *, result_type: str = "manual"
    ) -> dict[str, Any]:
        return self._request(
            "PUT",
            f"/api/cvs/{cv_id}/translations/{field_key}",
            json={
                "source_snapshot": "",
                "english_result": english,
                "result_type": result_type,
                "is_demo_output": result_type == "prototype",
            },
        )
