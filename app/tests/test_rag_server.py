"""Pruebas RAG contra un servidor Qdrant real (CI y local con QDRANT_URL)."""

from __future__ import annotations

import os
import time
import uuid
from collections.abc import Iterator

import pytest

from knowledge import KnowledgeBase, Page
from tests.conftest import TEST_ORG_ALFA, TEST_ORG_BETA, skip_or_fail

pytestmark = pytest.mark.qdrant_server

DOC_ALFA = [Page(1, "Manual de la bomba de agua. Revision mensual del filtro.")]
DOC_BETA = [Page(1, "Manual del compresor. Cambio de aceite trimestral.")]


def _wait_until_ready(base: KnowledgeBase) -> None:
    deadline = time.monotonic() + 15
    while True:
        try:
            base.ensure_collection()
            return
        except Exception:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.5)


@pytest.fixture(scope="module")
def server_knowledge() -> Iterator[KnowledgeBase]:
    url = os.environ.get("QDRANT_URL")
    if not url:
        skip_or_fail("QDRANT_URL no está definida")
    collection = f"bridgemind_test_{uuid.uuid4().hex[:10]}"
    base = KnowledgeBase(url=url, collection=collection)
    try:
        _wait_until_ready(base)
    except Exception as exc:  # pragma: no cover - servicio caído
        base.close()
        skip_or_fail(f"Qdrant no disponible en {url}: {exc.__class__.__name__}")
    try:
        yield base
    finally:
        try:
            base.delete_collection()
        finally:
            base.close()


def test_server_ingest_and_org_filter(server_knowledge: KnowledgeBase) -> None:
    assert server_knowledge.remote is True
    server_knowledge.ingest_pages(TEST_ORG_ALFA, "doc-alfa", DOC_ALFA)
    server_knowledge.ingest_pages(TEST_ORG_BETA, "doc-beta", DOC_BETA)
    assert server_knowledge.count(TEST_ORG_ALFA) == 1
    assert server_knowledge.count(TEST_ORG_BETA) == 1

    alfa = server_knowledge.search(TEST_ORG_ALFA, "revision mensual del filtro de la bomba")
    assert [result.document_id for result in alfa] == ["doc-alfa"]
    assert alfa[0].page == 1

    beta = server_knowledge.search(TEST_ORG_BETA, "revision mensual del filtro de la bomba")
    assert [result.document_id for result in beta] == ["doc-beta"]


def test_server_search_requires_org(server_knowledge: KnowledgeBase) -> None:
    from knowledge import MissingOrganizationError

    with pytest.raises(MissingOrganizationError):
        server_knowledge.search(None, "bomba")
