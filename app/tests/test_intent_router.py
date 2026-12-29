"""Pruebas del router de intenciones determinista."""

from __future__ import annotations

import pytest

from intent_router import IntentRouter

ROUTER = IntentRouter()


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Hola", "direct"),
        ("Buenas tardes", "direct"),
        ("Gracias", "direct"),
        ("¿Qué puedes hacer?", "direct"),
        ("¿Cuántas órdenes hay por estado?", "rpc_query"),
        ("Dame un resumen de las órdenes", "rpc_query"),
        ("Lista las órdenes abiertas", "rpc_query"),
        ("Muéstrame las 5 órdenes cerradas", "rpc_query"),
        ("¿Cuál es el estado de la sesión?", "rpc_query"),
        ("Según el manual de mantenimiento, ¿cada cuánto se revisa la bomba?", "rag"),
        ("Busca en el documento de seguridad", "rag"),
        ("¿Qué dice la política de compras?", "rag"),
        ("Necesito información", "clarify"),
        ("¿Cuántas órdenes abiertas hay y qué dice el manual?", "clarify"),
        ("Cuéntame cosas sobre las órdenes", "clarify"),
        ("", "clarify"),
        ("sí", "clarify"),
    ],
)
def test_route_modes(message: str, expected: str) -> None:
    route = ROUTER.route(message)
    assert route.mode == expected
    assert route.reason


def test_summary_plan_detects_status() -> None:
    route = ROUTER.route("¿Cuántas órdenes abiertas hay?")
    assert route.mode == "rpc_query"
    assert route.rpc is not None
    assert route.rpc.function == "rpc_summary_by_status"
    assert route.rpc.focus_status == "open"
    assert route.rpc.arguments == {}


def test_list_plan_uses_limit_and_status() -> None:
    route = ROUTER.route("Muéstrame las 5 órdenes cerradas")
    assert route.rpc is not None
    assert route.rpc.function == "rpc_list_work_orders"
    assert route.rpc.arguments == {"limit": 5, "status": "closed"}


def test_list_plan_clamps_limit() -> None:
    route = ROUTER.route("Dame 500 órdenes recientes")
    assert route.rpc is not None
    assert route.rpc.arguments["limit"] == 100


def test_list_plan_accepts_qualifier_before_count() -> None:
    route = ROUTER.route("Últimas 3 órdenes")
    assert route.mode == "rpc_query"
    assert route.rpc is not None
    assert route.rpc.function == "rpc_list_work_orders"
    assert route.rpc.arguments == {"limit": 3, "status": None}


def test_multi_status_query_does_not_focus_one_status() -> None:
    route = ROUTER.route("¿Cuántas órdenes abiertas y cerradas hay?")
    assert route.mode == "rpc_query"
    assert route.rpc is not None
    assert route.rpc.function == "rpc_summary_by_status"
    assert route.rpc.focus_status is None


def test_health_plan() -> None:
    route = ROUTER.route("¿Cuál es el estado de la sesión?")
    assert route.rpc is not None
    assert route.rpc.function == "rpc_health_summary"


def test_direct_reply_is_deterministic() -> None:
    first = ROUTER.route("Hola")
    second = ROUTER.route("Hola")
    assert first == second
    assert first.reply


def test_clarify_has_actionable_reply() -> None:
    route = ROUTER.route("Necesito información")
    assert route.mode == "clarify"
    assert "documentos" in (route.reply or "").lower()


def test_router_is_stateless_across_calls() -> None:
    assert ROUTER.route("¿Cuántas órdenes por estado?").mode == "rpc_query"
    assert ROUTER.route("Hola").mode == "direct"
    assert ROUTER.route("manual de seguridad").mode == "rag"
