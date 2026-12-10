"""Pruebas del despachador RPC que no requieren conexión a PostgreSQL.

Verifican la lista blanca cerrada, el rechazo de inyección y la validación
estricta de argumentos antes de tocar el pool.
"""

from __future__ import annotations

from types import MappingProxyType
from uuid import UUID

import pytest
from pydantic import SecretStr

from config import Settings
from identity import SessionIdentity
from rpc_dispatcher import (
    WHITELIST,
    InvalidRpcArgumentsError,
    RpcDispatcher,
    UnknownRpcFunctionError,
)

IDENTITY = SessionIdentity(
    user_id="ana@example.test",
    org_id=UUID("11111111-1111-4111-8111-111111111111"),
)
UNREACHABLE = "postgresql://nadie:secreto@127.0.0.1:1/inexistente?connect_timeout=1"


@pytest.fixture
def dispatcher() -> RpcDispatcher:
    # Sin start(): estas pruebas no deben abrir conexiones.
    return RpcDispatcher(UNREACHABLE, pool_max_size=1)


def test_whitelist_is_closed_and_immutable() -> None:
    assert set(WHITELIST) == {
        "rpc_health_summary",
        "rpc_summary_by_status",
        "rpc_list_work_orders",
    }
    assert isinstance(WHITELIST, MappingProxyType)
    with pytest.raises(TypeError):
        WHITELIST["rpc_libre"] = WHITELIST["rpc_health_summary"]  # type: ignore[index]


@pytest.mark.parametrize(
    "function",
    [
        "rpc_desconocida",
        "rpc_summary_by_status; DROP TABLE ops.work_order",
        "assistant.rpc_summary_by_status",
        "SELECT 1",
        "",
        None,
        42,
    ],
)
def test_unknown_function_is_rejected_before_connecting(
    dispatcher: RpcDispatcher, function: object
) -> None:
    with pytest.raises(UnknownRpcFunctionError):
        dispatcher.call(function, {}, IDENTITY)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "arguments",
    [
        {"org_id": "22222222-2222-4222-8222-222222222222"},
        {"user_id": "otro@example.test"},
        {"limit": 5, "org_id": "22222222-2222-4222-8222-222222222222"},
        {"limit": 5, "status": "open", "sql": "DROP TABLE ops.work_order"},
    ],
)
def test_extra_arguments_are_rejected(
    dispatcher: RpcDispatcher, arguments: dict[str, object]
) -> None:
    with pytest.raises(InvalidRpcArgumentsError):
        dispatcher.call("rpc_list_work_orders", arguments, IDENTITY)


@pytest.mark.parametrize(
    "arguments",
    [
        {"limit": "10"},
        {"limit": 10.5},
        {"limit": True},
        {"limit": 0},
        {"limit": 101},
        {"status": "archived"},
        {"status": "open'; DROP TABLE ops.work_order; --"},
        {"status": 1},
    ],
)
def test_wrong_argument_types_and_values_are_rejected(
    dispatcher: RpcDispatcher, arguments: dict[str, object]
) -> None:
    with pytest.raises(InvalidRpcArgumentsError):
        dispatcher.call("rpc_list_work_orders", arguments, IDENTITY)


def test_arguments_must_be_an_object(dispatcher: RpcDispatcher) -> None:
    with pytest.raises(InvalidRpcArgumentsError):
        dispatcher.call("rpc_summary_by_status", ["org_id"], IDENTITY)  # type: ignore[arg-type]


def test_summary_takes_no_arguments(dispatcher: RpcDispatcher) -> None:
    with pytest.raises(InvalidRpcArgumentsError):
        dispatcher.call(
            "rpc_summary_by_status",
            {"limit": 5},
            IDENTITY,
        )


def test_defaults_apply_when_arguments_are_omitted() -> None:
    from rpc_dispatcher import ListWorkOrdersArguments

    validated = ListWorkOrdersArguments.model_validate({})
    assert validated.limit == 10
    assert validated.status is None


def test_settings_expose_db_conninfo_from_url() -> None:
    settings = Settings(
        session_secret=SecretStr("x" * 40),
        db_password=None,
        db_url=SecretStr("postgresql://bridge_app:secreto@localhost:5433/bridgemind"),
        qdrant_url=None,
    )
    assert settings.db_configured is True
    assert "bridge_app" in settings.db_conninfo()
