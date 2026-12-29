"""Pruebas de la narración determinista de resultados RPC y RAG."""

from __future__ import annotations

from knowledge import RetrievedChunk
from narration import narrate_documents, narrate_rpc


def test_summary_uses_singular_for_one_order() -> None:
    narration = narrate_rpc(
        "rpc_summary_by_status",
        [{"status": "closed", "count": 1}],
        requested_status="closed",
    )
    assert narration.reply == "Hay 1 orden cerrada."
    assert narration.metrics[0].label == "Cerradas"
    assert narration.metrics[0].value == "1"


def test_summary_lists_all_statuses() -> None:
    narration = narrate_rpc(
        "rpc_summary_by_status",
        [
            {"status": "open", "count": 3},
            {"status": "in_progress", "count": 1},
            {"status": "closed", "count": 2},
        ],
    )
    assert narration.reply == "Hay 3 órdenes abiertas, 1 orden en curso y 2 órdenes cerradas."


def test_summary_empty_org() -> None:
    narration = narrate_rpc("rpc_summary_by_status", [])
    assert "No hay órdenes" in narration.reply
    assert narration.metrics == []


def test_list_uses_singular_for_one_order() -> None:
    narration = narrate_rpc(
        "rpc_list_work_orders",
        [{"code": "OT-1", "title": "Revisión", "status": "open"}],
    )
    assert narration.reply.startswith("Esta es la orden más reciente: OT-1")


def test_list_handles_unexpected_shape() -> None:
    narration = narrate_rpc("rpc_list_work_orders", {"no": "es lista"})
    assert "No hay órdenes" in narration.reply


def test_documents_without_chunks() -> None:
    narration = narrate_documents("¿Qué dice el manual?", [])
    assert "No encontré" in narration.reply
    assert narration.citations == []


def test_documents_include_page_citation() -> None:
    chunk = RetrievedChunk(
        document_id="manual-bomba",
        page=2,
        text="Antes de abrir el panel, desconecta la alimentación.",
        score=0.91,
    )
    narration = narrate_documents("¿Qué dice el manual del panel?", [chunk])
    assert narration.citations[0].document_id == "manual-bomba"
    assert narration.citations[0].page == 2
    assert "manual-bomba, página 2" in narration.reply
