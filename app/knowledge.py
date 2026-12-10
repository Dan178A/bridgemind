"""Base de conocimiento vectorial en Qdrant.

La ingesta trocea por páginas (nunca mezcla páginas) y guarda en cada punto el
`org_id`, el `document_id`, la página y el texto. Toda búsqueda exige `org_id`
y lo aplica como filtro obligatorio: sin organización se rechaza la consulta,
y el filtro impide devolver fragmentos de otra organización.
"""

from __future__ import annotations

import re
import threading
import uuid
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from qdrant_client import QdrantClient, models

from embeddings import EMBEDDING_DIMENSION, embed_text

DEFAULT_COLLECTION = "bridgemind_docs"
DEFAULT_CHUNK_CHARS = 900
CHUNK_OVERLAP_CHARS = 150
MAX_SEARCH_LIMIT = 20
_UPSERT_BATCH_SIZE = 64
_POINT_NAMESPACE = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")
_DOCUMENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")


class InvalidDocumentError(ValueError):
    """El documento o sus páginas no cumplen el contrato de ingesta."""


class MissingOrganizationError(ValueError):
    """Se intentó buscar o ingerir sin organización."""


class KnowledgeUnavailableError(RuntimeError):
    """No se pudo hablar con el servidor Qdrant."""


@dataclass(frozen=True)
class Page:
    """Una página del documento con su número (1-based)."""

    number: int
    text: str


@dataclass(frozen=True)
class Chunk:
    """Fragmento listo para indexar, con su página exacta."""

    document_id: str
    page: int
    index: int
    text: str
    point_id: str


@dataclass(frozen=True)
class RetrievedChunk:
    """Fragmento recuperado con su puntuación de similitud."""

    document_id: str
    page: int
    text: str
    score: float


@dataclass(frozen=True)
class IngestResult:
    """Resumen de una ingesta aceptada."""

    document_id: str
    pages: int
    chunks: int
    collection: str


def validate_document_id(document_id: str) -> str:
    """Acepta solo identificadores simples, sin rutas ni SQL."""
    if not _DOCUMENT_ID_PATTERN.fullmatch(document_id):
        raise InvalidDocumentError(
            "document_id debe empezar por letra o dígito y usar solo letras, "
            "dígitos, punto, guion, guion bajo o dos puntos (máx. 128)"
        )
    return document_id


def validate_pages(pages: list[Page]) -> list[Page]:
    """Valida numeración positiva, sin duplicados y con texto no vacío."""
    if not pages:
        raise InvalidDocumentError("el documento necesita al menos una página")
    seen: set[int] = set()
    normalized: list[Page] = []
    for page in pages:
        if page.number < 1:
            raise InvalidDocumentError("los números de página empiezan en 1")
        if page.number in seen:
            raise InvalidDocumentError(f"página duplicada: {page.number}")
        seen.add(page.number)
        normalized.append(page)
    return sorted(normalized, key=lambda item: item.number)


def split_text(text: str, max_chars: int = DEFAULT_CHUNK_CHARS) -> list[str]:
    """Divide texto largo respetando límites de frase o párrafo con solapamiento."""
    if max_chars < 100:
        raise ValueError("max_chars debe ser al menos 100")
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    overlap = min(CHUNK_OVERLAP_CHARS, max_chars // 3)
    boundaries = ("\n\n", "\n", ". ", "; ", " ")
    pieces: list[str] = []
    start = 0
    length = len(cleaned)
    while start < length:
        end = min(start + max_chars, length)
        if end < length:
            window = cleaned[start:end]
            minimum = max_chars // 2
            cut = -1
            for boundary in boundaries:
                position = window.rfind(boundary, minimum)
                if position > cut:
                    cut = position + len(boundary)
            if cut > 0:
                end = start + cut
        piece = cleaned[start:end].strip()
        if piece:
            pieces.append(piece)
        if end >= length:
            break
        start = max(end - overlap, start + 1)
    return pieces


def chunk_pages(
    document_id: str,
    pages: list[Page],
    max_chars: int = DEFAULT_CHUNK_CHARS,
) -> list[Chunk]:
    """Trocea cada página por separado conservando su número exacto."""
    validate_document_id(document_id)
    chunks: list[Chunk] = []
    for page in validate_pages(pages):
        for index, text in enumerate(split_text(page.text, max_chars=max_chars)):
            point_id = uuid.uuid5(
                _POINT_NAMESPACE, f"bridgemind:{document_id}:{page.number}:{index}"
            )
            chunks.append(
                Chunk(
                    document_id=document_id,
                    page=page.number,
                    index=index,
                    text=text,
                    point_id=str(point_id),
                )
            )
    return chunks


class KnowledgeBase:
    """Cliente Qdrant con ingesta por páginas y búsqueda siempre filtrada."""

    def __init__(
        self,
        url: str | None = None,
        collection: str = DEFAULT_COLLECTION,
        api_key: str | None = None,
    ) -> None:
        if not collection:
            raise ValueError("la colección no puede estar vacía")
        self._collection = collection
        self._remote = bool(url) and url != ":memory:"
        if self._remote:
            self._client = QdrantClient(url=url, api_key=api_key, timeout=10)
        else:
            self._client = QdrantClient(location=":memory:")
        self._ready = False
        self._lock = threading.Lock()

    @property
    def collection(self) -> str:
        return self._collection

    @property
    def remote(self) -> bool:
        return self._remote

    def ensure_collection(self) -> None:
        """Crea la colección si no existe; seguro ante llamadas repetidas."""
        if self._ready:
            return
        with self._lock:
            if self._ready:
                return
            try:
                exists = self._client.collection_exists(self._collection)
                if not exists:
                    self._client.create_collection(
                        collection_name=self._collection,
                        vectors_config=models.VectorParams(
                            size=EMBEDDING_DIMENSION,
                            distance=models.Distance.COSINE,
                        ),
                    )
            except Exception as exc:  # pragma: no cover - depende del servidor
                raise KnowledgeUnavailableError("no se pudo preparar la colección") from exc
            self._ready = True

    def ingest_pages(
        self, org_id: UUID | None, document_id: str, pages: list[Page]
    ) -> IngestResult:
        """Indexa un documento completo; requiere organización explícita."""
        if org_id is None:
            raise MissingOrganizationError("org_id es obligatorio para ingerir")
        validate_document_id(document_id)
        chunks = chunk_pages(document_id, pages)
        if not chunks:
            raise InvalidDocumentError("el documento no contiene texto indexable")
        self.ensure_collection()
        points = [
            models.PointStruct(
                id=chunk.point_id,
                vector=embed_text(chunk.text),
                payload={
                    "org_id": str(org_id),
                    "document_id": chunk.document_id,
                    "page": chunk.page,
                    "chunk_index": chunk.index,
                    "text": chunk.text,
                },
            )
            for chunk in chunks
        ]
        try:
            for start in range(0, len(points), _UPSERT_BATCH_SIZE):
                self._client.upsert(
                    collection_name=self._collection,
                    points=points[start : start + _UPSERT_BATCH_SIZE],
                    wait=True,
                )
        except Exception as exc:
            raise KnowledgeUnavailableError("no se pudo indexar el documento") from exc
        return IngestResult(
            document_id=document_id,
            pages=len({chunk.page for chunk in chunks}),
            chunks=len(chunks),
            collection=self._collection,
        )

    def search(
        self,
        org_id: UUID | None,
        query: str,
        limit: int = 4,
    ) -> list[RetrievedChunk]:
        """Recupera fragmentos de una sola organización; sin org_id se rechaza."""
        if org_id is None:
            raise MissingOrganizationError("org_id es obligatorio para buscar")
        if not query.strip():
            raise ValueError("la consulta no puede estar vacía")
        if not 1 <= limit <= MAX_SEARCH_LIMIT:
            raise ValueError(f"limit debe estar entre 1 y {MAX_SEARCH_LIMIT}")
        self.ensure_collection()
        query_filter = models.Filter(
            must=[
                models.FieldCondition(
                    key="org_id",
                    match=models.MatchValue(value=str(org_id)),
                )
            ]
        )
        try:
            response = self._client.query_points(
                collection_name=self._collection,
                query=embed_text(query),
                query_filter=query_filter,
                limit=limit,
                with_payload=True,
                with_vectors=False,
            )
        except Exception as exc:
            raise KnowledgeUnavailableError("no se pudo consultar la colección") from exc

        results: list[RetrievedChunk] = []
        for point in response.points:
            parsed = _parse_payload(point.payload)
            if parsed is None:
                continue
            document_id, page, text = parsed
            results.append(
                RetrievedChunk(
                    document_id=document_id,
                    page=page,
                    text=text,
                    score=float(point.score),
                )
            )
        return results

    def count(self, org_id: UUID | None) -> int:
        """Número de fragmentos de una organización (diagnóstico y pruebas)."""
        if org_id is None:
            raise MissingOrganizationError("org_id es obligatorio para contar")
        self.ensure_collection()
        try:
            result = self._client.count(
                collection_name=self._collection,
                count_filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="org_id",
                            match=models.MatchValue(value=str(org_id)),
                        )
                    ]
                ),
                exact=True,
            )
        except Exception as exc:
            raise KnowledgeUnavailableError("no se pudo contar la colección") from exc
        return int(result.count)

    def delete_collection(self) -> None:
        """Elimina la colección completa (limpieza de pruebas y entornos efímeros)."""
        self._ready = False
        try:
            self._client.delete_collection(self._collection)
        except Exception as exc:
            raise KnowledgeUnavailableError("no se pudo eliminar la colección") from exc

    def close(self) -> None:
        self._client.close()


def _parse_payload(payload: dict[str, Any] | None) -> tuple[str, int, str] | None:
    """Descarta puntos malformados en lugar de propagar payloads inesperados."""
    if not payload:
        return None
    document_id = payload.get("document_id")
    page = payload.get("page")
    text = payload.get("text")
    if not isinstance(document_id, str) or not isinstance(text, str):
        return None
    if not isinstance(page, int) or page < 1:
        return None
    return document_id, page, text
