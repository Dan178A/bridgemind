"""Router de intenciones determinista, sin red ni modelo externo.

Clasifica cada mensaje en `direct | clarify | rag | rpc_query` con reglas
léxicas explícitas sobre texto normalizado (minúsculas, sin acentos). Si una
consulta mezcla datos operativos y documentos, o no hay señal suficiente, el
router pide aclaración en lugar de adivinar. La integración con un modelo
externo es opcional por diseño: nada aquí depende de ella y las pruebas
unitarias solo ejercitan estas reglas.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from embeddings import normalize_text

Mode = Literal["direct", "clarify", "rag", "rpc_query"]

MAX_LIST_LIMIT = 100
DEFAULT_LIST_LIMIT = 10

_GREETING = re.compile(r"^(hola|buenas|buenos dias|buenas tardes|buenas noches|hey|saludos)\b")
_HELP = re.compile(
    r"\b(que puedes hacer|en que puedes ayudar|ayuda|como funcionas|para que sirves|"
    r"que sabes hacer|opciones)\b"
)
_THANKS = re.compile(r"\b(gracias|muchas gracias)\b")
_RPC_HEALTH = re.compile(
    r"\b(salud|estado|diagnostico|diagnostico de)\b.*\b(sesion|conexion|base de datos)\b"
)
_RPC_SUMMARY = re.compile(
    r"(\bcuant[ao]s?\b.*\b(ordenes|orden|tickets|trabajos|registros)\b"
    r"|\b(resumen|conteo|total)\b.*\b(ordenes|tickets|trabajos|estado|estados)\b"
    r"|\bpor estado\b)"
)
_RPC_LIST = re.compile(
    r"\b(lista|listar|listado|muestra|muestrame|dame|ensename)\b.*"
    r"\b(ordenes|tickets|trabajos|registros)\b"
    r"|\b(ordenes|tickets|trabajos)\b.*\b(recientes|ultimas|ultimos|abiertas|"
    r"cerradas|en curso)\b"
    r"|\b(ultimas|ultimos|recientes|primeras|primeros)\s+\d{1,3}\s+"
    r"(ordenes|tickets|trabajos|registros)\b"
)
_RPC_GENERIC = re.compile(r"\b(ordenes|tickets|ordenes de trabajo|registros operativos)\b")
_RAG = re.compile(
    r"\b(manual|manuales|documento|documentos|politica|politicas|procedimiento|"
    r"procedimientos|norma|normativa|guia|guias|especificacion|especificaciones|"
    r"ficha tecnica|fichas tecnicas|instructivo|instructivos|segun|pagina|paginas|"
    r"seccion|secciones)\b"
)
_LIMIT = re.compile(
    r"\b(\d{1,3})\s+(?:ordenes|tickets|trabajos|registros|ultimas|ultimos|recientes)\b"
)
_LIMIT_ALT = re.compile(r"\b(?:ultimas|ultimos|recientes)\s+(\d{1,3})\b")

_DIRECT_HELP_REPLY = (
    "Puedo responder de tres formas: consultas estructuradas sobre órdenes de "
    "trabajo (siempre bajo tu organización), búsquedas en los documentos internos "
    "con citas de página, y respuestas directas sobre cómo funciono."
)
_CLARIFY_EMPTY_REPLY = "¿Puedes darme un poco más de detalle sobre lo que necesitas?"
_CLARIFY_MIXED_REPLY = (
    "Puedo resolverlo de dos maneras: una consulta estructurada sobre las órdenes "
    "de trabajo o una búsqueda en los documentos internos. ¿Cuál prefieres?"
)
_CLARIFY_OPERATIONAL_REPLY = (
    "Puedo resumir las órdenes de trabajo por estado o listar las más recientes. ¿Qué prefieres?"
)
_CLARIFY_UNKNOWN_REPLY = (
    "No tengo claro si tu pregunta es sobre documentos internos o sobre datos "
    "operativos. ¿Puedes concretarla?"
)


@dataclass(frozen=True)
class RpcInvocation:
    """Función de la lista blanca y argumentos ya normalizados por el router."""

    function: str
    arguments: dict[str, object] = field(default_factory=dict)
    focus_status: str | None = None


@dataclass(frozen=True)
class Route:
    """Decisión del router con la respuesta directa o la llamada RPC planificada."""

    mode: Mode
    reason: str
    reply: str | None = None
    rpc: RpcInvocation | None = None


class IntentRouter:
    """Clasificador puro: misma entrada, misma salida, sin efectos externos."""

    def route(self, message: str) -> Route:
        normalized = " ".join(normalize_text(message).split())
        if len(normalized) < 3:
            return Route(
                mode="clarify", reason="mensaje vacío o demasiado corto", reply=_CLARIFY_EMPTY_REPLY
            )

        has_rpc_health = bool(_RPC_HEALTH.search(normalized))
        has_rpc_summary = bool(_RPC_SUMMARY.search(normalized))
        has_rpc_list = bool(_RPC_LIST.search(normalized))
        has_rpc_generic = bool(_RPC_GENERIC.search(normalized))
        has_rag = bool(_RAG.search(normalized))

        if (has_rpc_health or has_rpc_summary or has_rpc_list or has_rpc_generic) and has_rag:
            return Route(
                mode="clarify",
                reason="consulta mixta de datos y documentos",
                reply=_CLARIFY_MIXED_REPLY,
            )

        if has_rpc_health or has_rpc_summary or has_rpc_list or has_rpc_generic:
            invocation = self._plan_rpc(
                normalized,
                health=has_rpc_health,
                summary=has_rpc_summary,
                listing=has_rpc_list,
            )
            if invocation is None:
                return Route(
                    mode="clarify",
                    reason="intención operativa sin plan concreto",
                    reply=_CLARIFY_OPERATIONAL_REPLY,
                )
            return Route(mode="rpc_query", reason="consulta operativa", rpc=invocation)

        if has_rag:
            return Route(mode="rag", reason="consulta documental")

        if _GREETING.search(normalized) or _THANKS.search(normalized):
            return Route(
                mode="direct",
                reason="saludo o cortesía",
                reply=(
                    "Hola. Soy BridgeMind: puedo consultar las órdenes de trabajo de tu "
                    "organización y buscar en tus documentos con citas de página."
                ),
            )
        if _HELP.search(normalized):
            return Route(mode="direct", reason="ayuda", reply=_DIRECT_HELP_REPLY)

        return Route(mode="clarify", reason="sin señal suficiente", reply=_CLARIFY_UNKNOWN_REPLY)

    def _plan_rpc(
        self,
        normalized: str,
        *,
        health: bool,
        summary: bool,
        listing: bool,
    ) -> RpcInvocation | None:
        if health:
            return RpcInvocation(function="rpc_health_summary")
        status = _detect_status(normalized)
        if summary:
            return RpcInvocation(function="rpc_summary_by_status", focus_status=status)
        if listing:
            return RpcInvocation(
                function="rpc_list_work_orders",
                arguments={"limit": _detect_limit(normalized), "status": status},
                focus_status=status,
            )
        return None


def _detect_statuses(normalized: str) -> list[str]:
    statuses: list[str] = []
    if "abiert" in normalized:
        statuses.append("open")
    if "cerrad" in normalized:
        statuses.append("closed")
    if "en curso" in normalized or "progreso" in normalized:
        statuses.append("in_progress")
    return statuses


def _detect_status(normalized: str) -> str | None:
    """Devuelve el estado solo si la consulta menciona exactamente uno."""
    statuses = _detect_statuses(normalized)
    return statuses[0] if len(statuses) == 1 else None


def _detect_limit(normalized: str) -> int:
    match = _LIMIT.search(normalized) or _LIMIT_ALT.search(normalized)
    if match is None:
        return DEFAULT_LIST_LIMIT
    return min(max(int(match.group(1)), 1), MAX_LIST_LIMIT)
