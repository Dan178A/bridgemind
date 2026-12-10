"""Despachador RPC con lista blanca explícita.

Toda consulta estructurada a PostgreSQL pasa por aquí, con cuatro garantías:

1. **Lista blanca cerrada.** Solo se puede llamar a las funciones de
   `WHITELIST`. El nombre recibido se usa únicamente como clave de ese
   diccionario; jamás se interpola en SQL ni se compone a partir de entrada.
2. **Validación estricta.** Los argumentos se validan con Pydantic en modo
   estricto y con campos extra prohibidos, y viajan al servidor como
   parámetros vinculados.
3. **Identidad desde la sesión.** `user_id` y `org_id` provienen del token
   verificado; no son argumentos de ninguna función.
4. **Aislamiento de conexión.** Cada llamada abre su propia transacción y fija
   el contexto con `set_config(..., is_local => true)` (alcance: la
   transacción). Al terminar, el contexto desaparece y no puede filtrarse a la
   siguiente llamada que reutilice la misma conexión del pool.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Literal

import psycopg
from psycopg import Connection, sql
from psycopg_pool import ConnectionPool, PoolTimeout
from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationError

from identity import SessionIdentity

SESSION_USER_SETTING = "app.current_user_id"
SESSION_ORG_SETTING = "app.current_org_id"
STATEMENT_TIMEOUT_MS = 5000
POOL_WAIT_SECONDS = 5.0
POOL_MAX_SIZE = 10

_SET_SESSION_CONTEXT = (
    "SELECT set_config('app.current_user_id', %s, true),"
    " set_config('app.current_org_id', %s, true),"
    " set_config('statement_timeout', %s, true)"
)

WorkOrderStatus = Literal["open", "in_progress", "closed"]


class RpcError(Exception):
    """Error base del despachador; nunca contiene SQL ni argumentos del modelo."""


class UnknownRpcFunctionError(RpcError, ValueError):
    """El nombre solicitado no pertenece a la lista blanca."""


class InvalidRpcArgumentsError(RpcError, ValueError):
    """Los argumentos no cumplen el contrato de la función."""

    def __init__(self, function: str, errors: Sequence[object]) -> None:
        super().__init__(f"argumentos inválidos para {function}")
        self.function = function
        self.errors = list(errors)


class RpcExecutionError(RpcError):
    """La función RPC falló en PostgreSQL."""

    def __init__(self, function: str, sqlstate: str | None) -> None:
        super().__init__(f"la función {function} falló al ejecutarse")
        self.function = function
        self.sqlstate = sqlstate


class RpcUnavailableError(RpcError):
    """No se pudo obtener una conexión utilizable del pool."""


@dataclass(frozen=True)
class RpcSpec:
    """Contrato de una función RPC autorizada."""

    name: str
    arguments_model: type[BaseModel]
    description: str


class _NoArguments(BaseModel):
    """Funciones sin argumentos: cualquier campo extra se rechaza."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class ListWorkOrdersArguments(BaseModel):
    """Argumentos tipados de `assistant.rpc_list_work_orders`."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    limit: int = Field(default=10, ge=1, le=100)
    status: WorkOrderStatus | None = None


WHITELIST: Mapping[str, RpcSpec] = MappingProxyType(
    {
        "rpc_health_summary": RpcSpec(
            name="rpc_health_summary",
            arguments_model=_NoArguments,
            description="Identidad y organización vistos por la base de datos.",
        ),
        "rpc_summary_by_status": RpcSpec(
            name="rpc_summary_by_status",
            arguments_model=_NoArguments,
            description="Conteo de órdenes de trabajo por estado de la organización de sesión.",
        ),
        "rpc_list_work_orders": RpcSpec(
            name="rpc_list_work_orders",
            arguments_model=ListWorkOrdersArguments,
            description="Órdenes de trabajo recientes de la organización de sesión.",
        ),
    }
)


@dataclass(frozen=True)
class RpcResult:
    """Resultado validado de una llamada RPC."""

    function: str
    value: JsonValue


@dataclass
class RpcDispatcher:
    """Ejecutor de funciones RPC de la lista blanca sobre un pool acotado."""

    conninfo: str
    pool_max_size: int = POOL_MAX_SIZE
    _pool: ConnectionPool = field(init=False, repr=False)
    _started: bool = field(default=False, init=False, repr=False)

    def __post_init__(self) -> None:
        if self.pool_max_size < 1:
            raise ValueError("pool_max_size debe ser positivo")
        self._pool = ConnectionPool(
            self.conninfo,
            min_size=0,
            max_size=self.pool_max_size,
            open=False,
            timeout=POOL_WAIT_SECONDS,
            kwargs={"application_name": "bridgemind-api"},
        )

    @property
    def started(self) -> bool:
        return self._started

    def start(self) -> None:
        """Abre el pool en segundo plano; la app arranca aunque la base no responda."""
        if self._started:
            return
        self._pool.open()
        self._started = True

    def close(self) -> None:
        """Cierra el pool y espera a que terminen las conexiones en uso."""
        if not self._started:
            return
        self._pool.close()
        self._started = False

    def call(
        self,
        function: str,
        arguments: Mapping[str, object] | None,
        identity: SessionIdentity,
    ) -> RpcResult:
        """Valida y ejecuta una función de la lista blanca dentro de su transacción."""
        if not isinstance(function, str) or function not in WHITELIST:
            raise UnknownRpcFunctionError("función RPC no autorizada")
        spec = WHITELIST[function]

        if arguments is not None and not isinstance(arguments, Mapping):
            raise InvalidRpcArgumentsError(
                spec.name, [{"type": "mapping_type", "msg": "se esperaba un objeto"}]
            )
        try:
            validated = spec.arguments_model.model_validate({} if arguments is None else arguments)
        except ValidationError as exc:
            raise InvalidRpcArgumentsError(
                spec.name, exc.errors(include_url=False, include_context=False, include_input=False)
            ) from exc

        field_names = tuple(spec.arguments_model.model_fields)
        values = [getattr(validated, name) for name in field_names]
        statement = sql.SQL("SELECT assistant.{}({})").format(
            sql.Identifier(spec.name),
            sql.SQL(", ").join(sql.Placeholder() for _ in field_names),
        )

        self.start()
        try:
            with self._pool.connection(timeout=POOL_WAIT_SECONDS) as conn, conn.transaction():
                _apply_session_context(conn, identity)
                row = conn.execute(statement, values).fetchone()
        except (PoolTimeout, psycopg.OperationalError) as exc:
            raise RpcUnavailableError("base de datos no disponible") from exc
        except psycopg.Error as exc:
            raise RpcExecutionError(spec.name, exc.sqlstate) from exc

        return RpcResult(function=spec.name, value=None if row is None else row[0])


def _apply_session_context(conn: Connection[Any], identity: SessionIdentity) -> None:
    """Fija el contexto de sesión de forma transaccional (nunca como argumento del modelo)."""
    conn.execute(
        _SET_SESSION_CONTEXT,
        (identity.user_id, str(identity.org_id), f"{STATEMENT_TIMEOUT_MS}ms"),
    )
