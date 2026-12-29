"""Narración determinista de resultados RPC y RAG (sin modelo externo).

Convierte el JSON devuelto por las funciones `rpc_*` o por la búsqueda
vectorial en una respuesta en español y en tarjetas de métricas. Al ser
determinista, las pruebas no dependen de ningún proveedor de IA.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from knowledge import RetrievedChunk

STATUS_LABELS: dict[str, str] = {
    "open": "abiertas",
    "in_progress": "en curso",
    "closed": "cerradas",
}
STATUS_LABELS_SINGULAR: dict[str, str] = {
    "open": "abierta",
    "in_progress": "en curso",
    "closed": "cerrada",
}
MAX_SNIPPET_CHARS = 240
MAX_REPLY_EXCERPT_CHARS = 600
MAX_CITED_DOCUMENTS = 6


@dataclass(frozen=True)
class CitationData:
    """Cita verificable: documento y página exacta."""

    document_id: str
    page: int
    score: float
    snippet: str


@dataclass(frozen=True)
class MetricData:
    """Tarjeta de métrica estructurada para el widget."""

    label: str
    value: str
    detail: str | None = None


@dataclass(frozen=True)
class Narration:
    """Respuesta textual con sus citas y métricas."""

    reply: str
    citations: list[CitationData] = field(default_factory=list)
    metrics: list[MetricData] = field(default_factory=list)


def narrate_rpc(function: str, value: Any, requested_status: str | None = None) -> Narration:
    """Narra el resultado de una función de la lista blanca."""
    if function == "rpc_summary_by_status":
        return _narrate_summary(value, requested_status)
    if function == "rpc_list_work_orders":
        return _narrate_list(value)
    if function == "rpc_health_summary":
        return _narrate_health(value)
    return Narration(reply="La consulta se ejecutó correctamente.")


def _narrate_summary(value: Any, requested_status: str | None) -> Narration:
    counts = _counts_by_status(value)
    if not counts:
        return Narration(reply="No hay órdenes de trabajo registradas para esta organización.")

    metrics = [
        MetricData(label=label.capitalize(), value=str(counts[status]), detail=None)
        for status, label in STATUS_LABELS.items()
        if status in counts
    ]
    parts = [_order_phrase(count, status) for status, count in counts.items()]
    if requested_status in STATUS_LABELS and requested_status in counts:
        reply = f"Hay {_order_phrase(counts[requested_status], requested_status)}."
    else:
        reply = f"Hay {_join_spanish(parts)}."
    return Narration(reply=reply, metrics=metrics)


def _narrate_list(value: Any) -> Narration:
    rows = value if isinstance(value, list) else []
    work_orders = [row for row in rows if isinstance(row, dict)]
    if not work_orders:
        return Narration(reply="No hay órdenes de trabajo recientes para esta organización.")

    described = []
    for row in work_orders:
        code = _as_text(row.get("code")) or "sin código"
        title = _as_text(row.get("title")) or "sin título"
        status = _as_text(row.get("status")) or "open"
        label = STATUS_LABELS_SINGULAR.get(status, status)
        described.append(f"{code} ({title}, {label})")
    if len(described) == 1:
        reply = f"Esta es la orden más reciente: {described[0]}."
    else:
        reply = f"Estas son las {len(described)} órdenes más recientes: {_join_spanish(described)}."
    counts: dict[str, int] = {}
    for row in work_orders:
        status = _as_text(row.get("status")) or "open"
        counts[status] = counts.get(status, 0) + 1
    metrics = [MetricData(label="Órdenes mostradas", value=str(len(described)))]
    metrics.extend(
        MetricData(label=label.capitalize(), value=str(counts[status]), detail="en la lista")
        for status, label in STATUS_LABELS.items()
        if status in counts
    )
    return Narration(reply=reply, metrics=metrics)


def _narrate_health(value: Any) -> Narration:
    data = value if isinstance(value, dict) else {}
    user_id = _as_text(data.get("session_user_id")) or "desconocido"
    org_id = _as_text(data.get("session_org_id")) or "desconocida"
    role = _as_text(data.get("db_role")) or "desconocido"
    return Narration(
        reply=(
            "La sesión está verificada: la base de datos ve al usuario "
            f"{user_id} en la organización {org_id} con el rol {role}."
        ),
        metrics=[
            MetricData(label="Usuario", value=user_id),
            MetricData(label="Organización", value=org_id),
        ],
    )


def narrate_documents(query: str, chunks: list[RetrievedChunk]) -> Narration:
    """Síntesis extractiva con citas de documento y página."""
    if not chunks:
        return Narration(
            reply=(
                "No encontré fragmentos relevantes en los documentos de esta "
                "organización para esa consulta."
            )
        )

    citations = [
        CitationData(
            document_id=chunk.document_id,
            page=chunk.page,
            score=round(chunk.score, 4),
            snippet=_truncate(" ".join(chunk.text.split()), MAX_SNIPPET_CHARS),
        )
        for chunk in chunks[:MAX_CITED_DOCUMENTS]
    ]
    excerpt = " ".join(" ".join(chunk.text.split()) for chunk in chunks[:2])
    excerpt = _truncate(excerpt, MAX_REPLY_EXCERPT_CHARS)
    sources = _join_spanish(
        [f"{citation.document_id}, página {citation.page}" for citation in citations[:3]]
    )
    reply = (
        f"Según los documentos recuperados para «{query.strip()}»: {excerpt} Fuentes: {sources}."
    )
    return Narration(reply=reply, citations=citations)


def _order_phrase(count: int, status: str) -> str:
    """Concordancia singular/plural: '1 orden cerrada', '3 órdenes abiertas'."""
    if count == 1:
        return f"1 orden {STATUS_LABELS_SINGULAR[status]}"
    return f"{count} órdenes {STATUS_LABELS[status]}"


def _counts_by_status(value: Any) -> dict[str, int]:
    counts: dict[str, int] = {}
    if not isinstance(value, list):
        return counts
    for row in value:
        if not isinstance(row, dict):
            continue
        status = row.get("status")
        count = row.get("count")
        if isinstance(status, str) and status in STATUS_LABELS and isinstance(count, int):
            counts[status] = count
    return {status: counts[status] for status in STATUS_LABELS if status in counts}


def _as_text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def _join_spanish(parts: list[str]) -> str:
    if not parts:
        return ""
    if len(parts) == 1:
        return parts[0]
    return ", ".join(parts[:-1]) + " y " + parts[-1]
