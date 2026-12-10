"""Pruebas de la API sin servicios externos (router, identidad y errores)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from config import Settings
from main import create_app
from tests.conftest import TEST_ORG_ALFA


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_health_reports_unconfigured_components(unit_client: TestClient) -> None:
    response = unit_client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "bridgemind-api"
    assert body["components"]["session"] == "configured"
    assert body["components"]["database"] == "unconfigured"
    assert body["components"]["qdrant"] == "unconfigured"


def test_direct_mode(unit_client: TestClient, make_token) -> None:
    response = unit_client.post(
        "/v1/chat",
        json={"message": "Hola"},
        headers=auth(make_token()),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "direct"
    assert body["reply"]
    assert body["citations"] == []
    assert body["metrics"] == []


def test_clarify_mode(unit_client: TestClient, make_token) -> None:
    response = unit_client.post(
        "/v1/chat",
        json={"message": "Necesito información"},
        headers=auth(make_token()),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "clarify"
    assert "documentos" in body["reply"].lower()


def test_missing_and_invalid_token(unit_client: TestClient) -> None:
    no_token = unit_client.post("/v1/chat", json={"message": "Hola"})
    assert no_token.status_code == 401
    assert no_token.headers["www-authenticate"] == "Bearer"

    invalid = unit_client.post(
        "/v1/chat",
        json={"message": "Hola"},
        headers={"Authorization": "Bearer token.invalido.firma"},
    )
    assert invalid.status_code == 401

    wrong_scheme = unit_client.post(
        "/v1/chat",
        json={"message": "Hola"},
        headers={"Authorization": "Basic abc"},
    )
    assert wrong_scheme.status_code == 401


def test_api_without_session_secret_fails_closed() -> None:
    settings = Settings(
        session_secret=None,
        db_password=None,
        db_url=None,
        qdrant_url=None,
        qdrant_api_key=None,
        cors_allow_origins="",
    )
    with TestClient(create_app(settings)) as client:
        response = client.post(
            "/v1/chat",
            json={"message": "Hola"},
            headers={"Authorization": "Bearer cualquier.cosa"},
        )
    assert response.status_code == 503
    assert "SESSION_SECRET" in response.json()["detail"]


def test_identity_cannot_come_from_body(unit_client: TestClient, make_token) -> None:
    token = make_token()
    for extra in (
        {"user_id": "intruso@example.test"},
        {"org_id": "22222222-2222-4222-8222-222222222222"},
        {"user_id": "intruso@example.test", "org_id": "22222222-2222-4222-8222-222222222222"},
    ):
        response = unit_client.post(
            "/v1/chat",
            json={"message": "Hola", **extra},
            headers=auth(token),
        )
        assert response.status_code == 422, extra


def test_request_validation_is_strict(unit_client: TestClient, make_token) -> None:
    token = make_token()
    for payload in (
        {"message": 123},
        {"message": ""},
        {"message": "   "},
        {"message": "Hola", "temperature": 0.7},
        {},
    ):
        response = unit_client.post("/v1/chat", json=payload, headers=auth(token))
        assert response.status_code == 422, payload


def test_conversation_id_is_echoed(unit_client: TestClient, make_token) -> None:
    response = unit_client.post(
        "/v1/chat",
        json={"message": "Hola", "conversation_id": "conv-42"},
        headers=auth(make_token()),
    )
    assert response.status_code == 200
    assert response.json()["conversation_id"] == "conv-42"


def test_rpc_mode_without_database_returns_503(unit_client: TestClient, make_token) -> None:
    response = unit_client.post(
        "/v1/chat",
        json={"message": "¿Cuántas órdenes hay por estado?"},
        headers=auth(make_token(TEST_ORG_ALFA)),
    )
    assert response.status_code == 503
    assert "PostgreSQL" in response.json()["detail"]


def test_rag_mode_without_qdrant_returns_503(unit_client: TestClient, make_token) -> None:
    response = unit_client.post(
        "/v1/chat",
        json={"message": "Según el manual de mantenimiento"},
        headers=auth(make_token()),
    )
    assert response.status_code == 503
    assert "Qdrant" in response.json()["detail"]


def test_documents_without_qdrant_returns_503(unit_client: TestClient, make_token) -> None:
    response = unit_client.post(
        "/v1/documents",
        json={"document_id": "doc-1", "pages": [{"page": 1, "text": "texto"}]},
        headers=auth(make_token()),
    )
    assert response.status_code == 503


def test_documents_identity_fields_rejected(unit_client: TestClient, make_token) -> None:
    response = unit_client.post(
        "/v1/documents",
        json={
            "document_id": "doc-1",
            "pages": [{"page": 1, "text": "texto"}],
            "org_id": "22222222-2222-4222-8222-222222222222",
        },
        headers=auth(make_token()),
    )
    assert response.status_code == 422


def test_unknown_route_is_404(unit_client: TestClient) -> None:
    assert unit_client.get("/v1/ninguna").status_code == 404
