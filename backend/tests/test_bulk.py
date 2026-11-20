"""Bulk archive, restore and permanent delete.

The whole point of the batch is that one stale id cannot block the rest, and
that a live CV can never be destroyed by the delete route.
"""

from __future__ import annotations

from fastapi.testclient import TestClient


def _created(client: TestClient, name: str) -> str:
    response = client.post("/api/cvs", json={})
    assert response.status_code == 201, response.text
    cv_id = response.json()["id"]
    saved = client.put(f"/api/cvs/{cv_id}", json={"name_en": name})
    assert saved.status_code == 200, saved.text
    return cv_id


def test_bulk_archive_moves_every_named_cv(client: TestClient) -> None:
    first = _created(client, "First")
    second = _created(client, "Second")

    result = client.post("/api/cvs/bulk/archive", json={"ids": [first, second]})

    assert result.status_code == 200, result.text
    body = result.json()
    assert set(body["updated"]) == {first, second}
    assert body["skipped"] == []
    assert client.get(f"/api/cvs/{first}").json()["archived_at"] is not None
    active = {cv["id"] for cv in client.get("/api/cvs").json()}
    assert first not in active


def test_bulk_archive_skips_an_already_archived_cv(client: TestClient) -> None:
    cv_id = _created(client, "Archived Already")
    client.post(f"/api/cvs/{cv_id}/archive")

    result = client.post("/api/cvs/bulk/archive", json={"ids": [cv_id]})

    assert result.status_code == 200, result.text
    assert result.json()["updated"] == []
    assert result.json()["skipped"] == [cv_id]


def test_bulk_archive_skips_an_unknown_id_without_failing_the_batch(client: TestClient) -> None:
    cv_id = _created(client, "Known")

    result = client.post("/api/cvs/bulk/archive", json={"ids": ["missing-id", cv_id]})

    assert result.status_code == 200, result.text
    assert result.json()["updated"] == [cv_id]
    assert result.json()["skipped"] == ["missing-id"]


def test_bulk_restore_returns_the_selection_to_the_library(client: TestClient) -> None:
    cv_id = _created(client, "Restore Me")
    client.post("/api/cvs/bulk/archive", json={"ids": [cv_id]})

    result = client.post("/api/cvs/bulk/restore", json={"ids": [cv_id]})

    assert result.status_code == 200, result.text
    assert result.json()["updated"] == [cv_id]
    assert client.get(f"/api/cvs/{cv_id}").json()["archived_at"] is None


def test_bulk_delete_refuses_a_live_cv(client: TestClient) -> None:
    live = _created(client, "Still Live")

    result = client.request("DELETE", "/api/cvs/bulk/delete", json={"ids": [live]})

    assert result.status_code == 200, result.text
    assert result.json()["updated"] == []
    assert result.json()["skipped"] == [live]
    assert client.get(f"/api/cvs/{live}").status_code == 200


def test_bulk_delete_removes_an_archived_cv_for_good(client: TestClient) -> None:
    cv_id = _created(client, "Delete Me")
    client.post("/api/cvs/bulk/archive", json={"ids": [cv_id]})

    result = client.request("DELETE", "/api/cvs/bulk/delete", json={"ids": [cv_id]})

    assert result.status_code == 200, result.text
    assert result.json()["updated"] == [cv_id]
    assert client.get(f"/api/cvs/{cv_id}").status_code == 404


def test_duplicate_ids_are_counted_once(client: TestClient) -> None:
    cv_id = _created(client, "Once")

    result = client.post("/api/cvs/bulk/archive", json={"ids": [cv_id, cv_id, cv_id]})

    assert result.status_code == 200, result.text
    assert result.json()["updated"] == [cv_id]


def test_an_empty_selection_is_rejected(client: TestClient) -> None:
    result = client.post("/api/cvs/bulk/archive", json={"ids": []})

    assert result.status_code == 422
