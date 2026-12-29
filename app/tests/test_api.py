"""Pruebas de la API sin servicios externos (router, identidad y errores)."""

from __future__ import annotations

import pytest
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


def test_document_total_text_limit_is_enforced(unit_client: TestClient, make_token) -> None:
    from main import MAX_DOCUMENT_CHARS

    half = "a" * 200_000
    pages_needed = MAX_DOCUMENT_CHARS // len(half) + 2
    response = unit_client.post(
        "/v1/documents",
        json={
            "document_id": "doc-enorme",
            "pages": [{"page": index + 1, "text": half} for index in range(pages_needed)],
        },
        headers=auth(make_token()),
    )
    assert response.status_code == 422


def test_oversized_request_body_is_rejected_before_parsing(unit_client: TestClient) -> None:
    big_body = '{"message":"' + ("a" * (9 * 1024 * 1024)) + '"}'
    response = unit_client.post(
        "/v1/chat",
        content=big_body.encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413


def test_rag_ingest_and_citation_end_to_end(memory_rag_client: TestClient, make_token) -> None:
    headers = auth(make_token())
    ingest = memory_rag_client.post(
        "/v1/documents",
        json={
            "document_id": "manual-bomba",
            "pages": [
                {"page": 1, "text": "Revisión mensual del filtro de la bomba de agua."},
                {
                    "page": 2,
                    "text": "Procedimiento de seguridad del panel eléctrico y ausencia de tensión.",
                },
            ],
        },
        headers=headers,
    )
    assert ingest.status_code == 201, ingest.text
    assert ingest.json()["chunks"] == 2

    answer = memory_rag_client.post(
        "/v1/chat",
        json={"message": "¿Qué dice el procedimiento de seguridad del panel eléctrico?"},
        headers=headers,
    )
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["mode"] == "rag"
    assert body["citations"][0]["document_id"] == "manual-bomba"
    assert body["citations"][0]["page"] == 2


def test_rag_irrelevant_question_returns_no_citations(
    memory_rag_client: TestClient, make_token
) -> None:
    headers = auth(make_token())
    ingest = memory_rag_client.post(
        "/v1/documents",
        json={
            "document_id": "manual-bomba",
            "pages": [{"page": 1, "text": "Revisión mensual del filtro de la bomba de agua."}],
        },
        headers=headers,
    )
    assert ingest.status_code == 201, ingest.text

    answer = memory_rag_client.post(
        "/v1/chat",
        json={"message": "¿Cuál es el procedimiento para solicitar vacaciones?"},
        headers=headers,
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["citations"] == []
    assert "No encontré" in answer.json()["reply"]


def test_pdf_ingestion_end_to_end(memory_rag_client: TestClient, make_token) -> None:
    from tests.pdf_factory import build_pdf

    pdf_bytes = build_pdf(
        [
            "Manual de la instalacion. Esta pagina describe el alcance general.",
            "Procedimiento de seguridad del panel electrico y verificacion de tension.",
        ]
    )
    headers = auth(make_token())
    response = memory_rag_client.post(
        "/v1/documents/pdf",
        data={"document_id": "manual-pdf"},
        files={"file": ("manual.pdf", pdf_bytes, "application/pdf")},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    assert response.json()["pages"] == 2

    query = memory_rag_client.post(
        "/v1/chat",
        json={"message": "¿Qué dice el procedimiento de seguridad del panel eléctrico?"},
        headers=headers,
    )
    assert query.status_code == 200, query.text
    assert query.json()["citations"][0]["document_id"] == "manual-pdf"
    assert query.json()["citations"][0]["page"] == 2


def test_pdf_rejects_non_pdf_magic_bytes(memory_rag_client: TestClient, make_token) -> None:
    response = memory_rag_client.post(
        "/v1/documents/pdf",
        data={"document_id": "manual-falso"},
        files={"file": ("manual.pdf", b"esto no es un PDF", "application/pdf")},
        headers=auth(make_token()),
    )
    assert response.status_code == 422


def test_placeholder_credentials_are_rejected() -> None:
    from pydantic import SecretStr, ValidationError

    from config import Settings

    with pytest.raises(ValidationError):
        Settings(session_secret=SecretStr("CHANGE_ME"), db_password=None, db_url=None)
    with pytest.raises(ValidationError):
        Settings(
            session_secret=SecretStr("x" * 40),
            db_password=SecretStr("CHANGE_ME"),
            db_url=None,
        )
    with pytest.raises(ValidationError):
        Settings(
            session_secret=SecretStr("x" * 40),
            db_password=None,
            db_url=SecretStr("postgresql://bridge_app:CHANGE_ME@localhost:5433/bridgemind"),
        )
