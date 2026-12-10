"""Pruebas de los embeddings deterministas por feature hashing."""

from __future__ import annotations

import math

from embeddings import EMBEDDING_DIMENSION, embed_text, normalize_text, tokenize


def test_dimension_and_unit_norm() -> None:
    vector = embed_text("Procedimiento de mantenimiento de la bomba de agua")
    assert len(vector) == EMBEDDING_DIMENSION
    norm = math.sqrt(sum(component * component for component in vector))
    assert norm == 1.0


def test_deterministic_across_calls_and_accents() -> None:
    first = embed_text("Revisión del sistema de bombeo")
    second = embed_text("Revision del sistema de bombeo")
    assert first == second
    assert embed_text("Revisión del sistema de bombeo") == first


def test_empty_text_is_zero_vector() -> None:
    assert embed_text("") == [0.0] * EMBEDDING_DIMENSION
    assert embed_text("... !!!") == [0.0] * EMBEDDING_DIMENSION


def test_different_texts_differ() -> None:
    assert embed_text("mantenimiento de la bomba") != embed_text("política de compras")


def test_normalization_and_tokenization() -> None:
    assert normalize_text("ÓRDENES de Trabajo") == "ordenes de trabajo"
    assert tokenize("OT-1041: revisión, filtro.") == ["ot", "1041", "revision", "filtro"]
