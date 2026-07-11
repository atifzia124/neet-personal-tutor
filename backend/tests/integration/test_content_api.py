"""End-to-end API tests through the real FastAPI app, with fake repositories
injected via dependency override. Exercises routing, DTO mapping, and the
structured-error -> HTTP status handler."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}


def test_ready(client: TestClient) -> None:
    assert client.get("/ready").status_code == 200


def test_list_subjects(client: TestClient) -> None:
    resp = client.get("/api/v1/content/subjects")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    assert body[0]["name"] == "biology"
    assert body[0]["neet_weightage_marks"] == 360


def test_get_subject_found(client: TestClient, seed_data: dict) -> None:
    resp = client.get(f"/api/v1/content/subjects/{seed_data['subject'].id}")
    assert resp.status_code == 200
    assert resp.json()["branch"] == "botany"


def test_get_subject_404_maps_to_structured_error(client: TestClient) -> None:
    resp = client.get(f"/api/v1/content/subjects/{uuid.uuid4()}")
    assert resp.status_code == 404
    body = resp.json()
    assert body["error"]["code"] == "subject_not_found"
    assert body["error"]["category"] == "not_found"


def test_list_concepts_flow(client: TestClient, seed_data: dict) -> None:
    resp = client.get(f"/api/v1/content/chapters/{seed_data['chapter'].id}/concepts")
    assert resp.status_code == 200
    assert resp.json()[0]["title"] == "Taxonomy"


def test_correlation_id_header_present(client: TestClient) -> None:
    resp = client.get("/health")
    assert "X-Correlation-ID" in resp.headers
