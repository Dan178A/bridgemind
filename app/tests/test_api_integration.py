"""Pruebas de integración de la API contra PostgreSQL real y Qdrant en memoria.

Cubren la inyección de identidad desde el token, el aislamiento RLS por
organización, la ingesta por páginas, las citas verificables y la extracción
PDF. Qdrant se ejecuta en memoria para no depender de un servidor; el mismo
cliente se prueba contra un servidor real en `test_rag_server.py`.
"""

from __future__ import annotations

from uuid import UUID

from fastapi.testclient import TestClient

from tests.conftest import TEST_ORG_ALFA, TEST_ORG_BETA, TEST_USER
from tests.pdf_factory import build_pdf


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def metrics_map(body: dict[str, object]) -> dict[str, str]:
    metrics = body.get("metrics")
    assert isinstance(metrics, list)
    result: dict[str, str] = {}
    for metric in metrics:
        assert isinstance(metric, dict)
        label = metric.get("label")
        value = metric.get("value")
        if isinstance(label, str) and isinstance(value, str):
            result[label] = value
    return result


def test_rpc_summary_uses_token_organization(integration_client: TestClient, make_token) -> None:
    alfa = integration_client.post(
        "/v1/chat",
        json={"message": "¿Cuántas órdenes hay por estado?"},
        headers=auth(make_token(TEST_ORG_ALFA)),
    )
    assert alfa.status_code == 200, alfa.text
    body = alfa.json()
    assert body["mode"] == "rpc_query"
    assert metrics_map(body) == {"Abiertas": "3", "En curso": "1", "Cerradas": "2"}
    assert "3 abiertas" in body["reply"]

    beta = integration_client.post(
        "/v1/chat",
        json={"message": "¿Cuántas órdenes hay por estado?"},
        headers=auth(make_token(TEST_ORG_BETA)),
    )
    assert beta.status_code == 200, beta.text
    assert metrics_map(beta.json()) == {"Abiertas": "2", "En curso": "2", "Cerradas": "1"}


def test_rpc_list_is_scoped_to_organization(integration_client: TestClient, make_token) -> None:
    alfa = integration_client.post(
        "/v1/chat",
        json={"message": "Lista las órdenes abiertas"},
        headers=auth(make_token(TEST_ORG_ALFA)),
    )
    assert alfa.status_code == 200, alfa.text
    reply = alfa.json()["reply"]
    assert "OT-1041" in reply
    assert "OT-0207" not in reply

    beta = integration_client.post(
        "/v1/chat",
        json={"message": "Lista las órdenes abiertas"},
        headers=auth(make_token(TEST_ORG_BETA)),
    )
    assert beta.status_code == 200, beta.text
    reply_beta = beta.json()["reply"]
    assert "OT-0207" in reply_beta
    assert "OT-1041" not in reply_beta


def test_body_cannot_override_org_used_for_rls(integration_client: TestClient, make_token) -> None:
    response = integration_client.post(
        "/v1/chat",
        json={
            "message": "¿Cuántas órdenes hay por estado?",
            "org_id": str(TEST_ORG_BETA),
        },
        headers=auth(make_token(TEST_ORG_ALFA)),
    )
    assert response.status_code == 422


def test_empty_organization_returns_no_orders(integration_client: TestClient, make_token) -> None:
    response = integration_client.post(
        "/v1/chat",
        json={"message": "¿Cuántas órdenes hay por estado?"},
        headers=auth(make_token(UUID("33333333-3333-4333-8333-333333333333"))),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert "No hay órdenes" in body["reply"]
    assert body["metrics"] == []


def test_health_summary_returns_session_identity(
    integration_client: TestClient, make_token
) -> None:
    response = integration_client.post(
        "/v1/chat",
        json={"message": "¿Cuál es el estado de la sesión?"},
        headers=auth(make_token(TEST_ORG_ALFA)),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "rpc_query"
    assert TEST_USER in body["reply"]
    assert str(TEST_ORG_ALFA) in body["reply"]


def test_rag_ingestion_and_verifiable_citations(integration_client: TestClient, make_token) -> None:
    alfa_headers = auth(make_token(TEST_ORG_ALFA))
    ingest = integration_client.post(
        "/v1/documents",
        json={
            "document_id": "manual-alfa",
            "pages": [
                {
                    "page": 1,
                    "text": (
                        "Manual de mantenimiento de la bomba de agua. La revisión "
                        "mensual del filtro evita paradas no planificadas."
                    ),
                },
                {
                    "page": 2,
                    "text": (
                        "Procedimiento de seguridad del panel eléctrico. Antes de "
                        "abrir el panel, desconecta la alimentación y verifica la "
                        "ausencia de tensión."
                    ),
                },
            ],
        },
        headers=alfa_headers,
    )
    assert ingest.status_code == 201, ingest.text
    assert ingest.json() == {
        "document_id": "manual-alfa",
        "pages": 2,
        "chunks": 2,
        "collection": ingest.json()["collection"],
    }

    query = integration_client.post(
        "/v1/chat",
        json={"message": "¿Qué dice el procedimiento de seguridad del panel eléctrico?"},
        headers=alfa_headers,
    )
    assert query.status_code == 200, query.text
    body = query.json()
    assert body["mode"] == "rag"
    assert body["citations"], body
    citation = body["citations"][0]
    assert citation["document_id"] == "manual-alfa"
    assert citation["page"] == 2
    assert citation["snippet"]
    assert "manual-alfa, página 2" in body["reply"]

    other_org = integration_client.post(
        "/v1/chat",
        json={"message": "¿Qué dice el procedimiento de seguridad del panel eléctrico?"},
        headers=auth(make_token(TEST_ORG_BETA)),
    )
    assert other_org.status_code == 200, other_org.text
    assert other_org.json()["citations"] == []
    assert "No encontré" in other_org.json()["reply"]


def test_ingest_rejects_identity_from_body(integration_client: TestClient, make_token) -> None:
    response = integration_client.post(
        "/v1/documents",
        json={
            "document_id": "doc-1",
            "pages": [{"page": 1, "text": "texto"}],
            "user_id": "intruso@example.test",
        },
        headers=auth(make_token(TEST_ORG_ALFA)),
    )
    assert response.status_code == 422


def test_pdf_ingestion_creates_page_citations(integration_client: TestClient, make_token) -> None:
    pdf_bytes = build_pdf(
        [
            "Manual de la instalacion. Esta pagina describe el alcance general.",
            "Procedimiento de seguridad del panel electrico y verificacion de tension.",
        ]
    )
    response = integration_client.post(
        "/v1/documents/pdf",
        data={"document_id": "manual-pdf"},
        files={"file": ("manual.pdf", pdf_bytes, "application/pdf")},
        headers=auth(make_token(TEST_ORG_ALFA)),
    )
    assert response.status_code == 201, response.text
    assert response.json()["pages"] == 2

    query = integration_client.post(
        "/v1/chat",
        json={"message": "¿Qué dice el procedimiento de seguridad del panel eléctrico?"},
        headers=auth(make_token(TEST_ORG_ALFA)),
    )
    assert query.status_code == 200, query.text
    citations = query.json()["citations"]
    assert citations
    assert citations[0]["document_id"] == "manual-pdf"
    assert citations[0]["page"] == 2


def test_pdf_ingestion_rejects_non_pdf(integration_client: TestClient, make_token) -> None:
    response = integration_client.post(
        "/v1/documents/pdf",
        data={"document_id": "manual-txt"},
        files={"file": ("manual.txt", b"no soy un pdf", "text/plain")},
        headers=auth(make_token(TEST_ORG_ALFA)),
    )
    assert response.status_code == 415


def test_invalid_document_id_is_rejected(integration_client: TestClient, make_token) -> None:
    response = integration_client.post(
        "/v1/documents",
        json={"document_id": "../etc/passwd", "pages": [{"page": 1, "text": "texto"}]},
        headers=auth(make_token(TEST_ORG_ALFA)),
    )
    assert response.status_code == 422
