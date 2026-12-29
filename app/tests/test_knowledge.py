"""Pruebas del chunking por páginas y del aislamiento RAG por organización."""

from __future__ import annotations

from uuid import UUID

import pytest

from knowledge import (
    InvalidDocumentError,
    KnowledgeBase,
    MissingOrganizationError,
    Page,
    chunk_pages,
    split_text,
    validate_document_id,
)

ORG_A = UUID("11111111-1111-4111-8111-111111111111")
ORG_B = UUID("22222222-2222-4222-8222-222222222222")

DOC_A = [
    Page(
        number=1,
        text=(
            "Manual de mantenimiento de la bomba de agua. La revisión mensual del "
            "filtro y del nivel de aceite evita paradas no planificadas."
        ),
    ),
    Page(
        number=2,
        text=(
            "Procedimiento de seguridad del panel eléctrico. Antes de abrir el panel, "
            "desconecta la alimentación y verifica la ausencia de tensión."
        ),
    ),
]

DOC_B = [
    Page(
        number=1,
        text=(
            "Manual de mantenimiento del compresor. El cambio de aceite se realiza "
            "cada trimestre según el fabricante."
        ),
    ),
    Page(
        number=2,
        text=(
            "Política de compras: las órdenes de compra se aprueban por el "
            "responsable de cada departamento."
        ),
    ),
]


def test_document_id_validation() -> None:
    assert validate_document_id("manual-bomba_2026.pdf") == "manual-bomba_2026.pdf"
    for invalid in ("", "../etc/passwd", "con espacio", "a" * 129, "' OR 1=1"):
        with pytest.raises(InvalidDocumentError):
            validate_document_id(invalid)


def test_chunk_pages_keeps_page_numbers() -> None:
    chunks = chunk_pages("doc-a", DOC_A)
    assert {chunk.page for chunk in chunks} == {1, 2}
    assert all(chunk.document_id == "doc-a" for chunk in chunks)
    assert len({chunk.point_id for chunk in chunks}) == len(chunks)


def test_chunk_pages_is_deterministic() -> None:
    assert chunk_pages("doc-a", DOC_A) == chunk_pages("doc-a", DOC_A)


def test_chunk_pages_rejects_duplicate_pages() -> None:
    with pytest.raises(InvalidDocumentError):
        chunk_pages("doc-a", [Page(1, "uno"), Page(1, "otra vez")])


def test_split_text_respects_max_and_overlap() -> None:
    text = " ".join(f"palabra{index}" for index in range(400))
    pieces = split_text(text, max_chars=300)
    assert len(pieces) > 1
    assert all(len(piece) <= 300 for piece in pieces)
    assert "palabra0" in pieces[0]


def test_ingest_and_search_are_isolated_by_org(knowledge: KnowledgeBase) -> None:
    knowledge.ingest_pages(ORG_A, "doc-alfa", DOC_A)
    knowledge.ingest_pages(ORG_B, "doc-beta", DOC_B)

    results_a = knowledge.search(ORG_A, "revisión mensual de la bomba de agua")
    assert results_a
    assert {result.document_id for result in results_a} == {"doc-alfa"}
    assert results_a[0].page == 1

    results_b = knowledge.search(ORG_B, "revisión mensual de la bomba de agua")
    assert results_b
    assert {result.document_id for result in results_b} == {"doc-beta"}
    assert results_b[0].page == 1


def test_search_returns_exact_page(knowledge: KnowledgeBase) -> None:
    knowledge.ingest_pages(ORG_A, "doc-alfa", DOC_A)
    results = knowledge.search(ORG_A, "panel eléctrico y ausencia de tensión", limit=1)
    assert len(results) == 1
    assert results[0].document_id == "doc-alfa"
    assert results[0].page == 2


def test_search_without_org_is_rejected(knowledge: KnowledgeBase) -> None:
    with pytest.raises(MissingOrganizationError):
        knowledge.search(None, "cualquier consulta")
    with pytest.raises(MissingOrganizationError):
        knowledge.ingest_pages(None, "doc", DOC_A)


def test_count_filters_by_org(knowledge: KnowledgeBase) -> None:
    knowledge.ingest_pages(ORG_A, "doc-alfa", DOC_A)
    knowledge.ingest_pages(ORG_B, "doc-beta", DOC_B)
    assert knowledge.count(ORG_A) == 2
    assert knowledge.count(ORG_B) == 2
    assert knowledge.count(UUID("33333333-3333-4333-8333-333333333333")) == 0


def test_search_limit_validation(knowledge: KnowledgeBase) -> None:
    knowledge.ingest_pages(ORG_A, "doc-alfa", DOC_A)
    with pytest.raises(ValueError, match="limit"):
        knowledge.search(ORG_A, "bomba", limit=0)
    with pytest.raises(ValueError, match="limit"):
        knowledge.search(ORG_A, "bomba", limit=100)
    with pytest.raises(ValueError, match="vacía"):
        knowledge.search(ORG_A, "   ")
    with pytest.raises(ValueError, match="min_score"):
        knowledge.search(ORG_A, "bomba", min_score=1.5)


def test_same_document_id_in_two_orgs_does_not_collide(knowledge: KnowledgeBase) -> None:
    """Regresión: el point_id incluye org_id; la org B no pisa el documento de la A."""
    knowledge.ingest_pages(ORG_A, "manual-compartido", DOC_A)
    knowledge.ingest_pages(ORG_B, "manual-compartido", DOC_B)

    assert knowledge.count(ORG_A) == 2
    assert knowledge.count(ORG_B) == 2

    results_a = knowledge.search(ORG_A, "revisión mensual de la bomba de agua")
    assert results_a
    assert results_a[0].document_id == "manual-compartido"
    assert "bomba" in results_a[0].text.lower()

    results_b = knowledge.search(ORG_B, "cambio de aceite del compresor")
    assert results_b
    assert results_b[0].document_id == "manual-compartido"
    assert "compresor" in results_b[0].text.lower()

    ids_a = {chunk.point_id for chunk in chunk_pages("manual-compartido", DOC_A, org_id=ORG_A)}
    ids_b = {chunk.point_id for chunk in chunk_pages("manual-compartido", DOC_B, org_id=ORG_B)}
    assert ids_a.isdisjoint(ids_b)


def test_reingest_shorter_document_removes_stale_chunks(knowledge: KnowledgeBase) -> None:
    knowledge.ingest_pages(ORG_A, "doc-alfa", DOC_A)
    assert knowledge.count(ORG_A) == 2

    knowledge.ingest_pages(ORG_A, "doc-alfa", [DOC_A[0]])
    assert knowledge.count(ORG_A) == 1
    results = knowledge.search(ORG_A, "panel eléctrico y ausencia de tensión")
    assert all(result.page != 2 for result in results)
    assert all("panel" not in result.text.lower() for result in results)


def test_search_discards_irrelevant_or_empty_queries(knowledge: KnowledgeBase) -> None:
    knowledge.ingest_pages(ORG_A, "doc-alfa", DOC_A)
    assert knowledge.search(ORG_A, "receta de paella valenciana con marisco") == []
    assert knowledge.search(ORG_A, "...") == []
    assert knowledge.search(ORG_A, "bomba de agua", min_score=0.0)
