"""Pruebas de integración del despachador y del aislamiento RLS real.

Requieren PostgreSQL: se omiten de forma visible si faltan las variables
`BRIDEMIND_TEST_ADMIN_URL` y `BRIDEMIND_TEST_APP_URL`.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from typing import cast
from uuid import UUID

import psycopg
import pytest

from identity import SessionIdentity
from rpc_dispatcher import RpcDispatcher
from tests.conftest import TEST_ORG_ALFA, TEST_ORG_BETA

pytestmark = pytest.mark.integration

ALFA_IDENTITY = SessionIdentity(user_id="ana@example.test", org_id=TEST_ORG_ALFA)
BETA_IDENTITY = SessionIdentity(user_id="beto@example.test", org_id=TEST_ORG_BETA)

ALFA_COUNTS = {"open": 3, "in_progress": 1, "closed": 2}
BETA_COUNTS = {"open": 2, "in_progress": 2, "closed": 1}


@pytest.fixture
def dispatcher(pg_databases: tuple[str, str]) -> Iterator[RpcDispatcher]:
    _, app_url = pg_databases
    instance = RpcDispatcher(app_url, pool_max_size=4)
    instance.start()
    try:
        yield instance
    finally:
        instance.close()


def _rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    rows: list[dict[str, object]] = []
    for item in value:
        assert isinstance(item, dict)
        rows.append(cast(dict[str, object], item))
    return rows


def _counts(value: object) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in _rows(value):
        status = row.get("status")
        count = row.get("count")
        if isinstance(status, str) and isinstance(count, int):
            counts[status] = count
    return counts


def test_summary_respects_org_isolation(dispatcher: RpcDispatcher) -> None:
    alfa = dispatcher.call("rpc_summary_by_status", {}, ALFA_IDENTITY)
    beta = dispatcher.call("rpc_summary_by_status", {}, BETA_IDENTITY)
    assert _counts(alfa.value) == ALFA_COUNTS
    assert _counts(beta.value) == BETA_COUNTS


def test_list_respects_org_and_filters(dispatcher: RpcDispatcher) -> None:
    result = dispatcher.call(
        "rpc_list_work_orders", {"limit": 100, "status": "open"}, ALFA_IDENTITY
    )
    alfa_rows = _rows(result.value)
    assert len(alfa_rows) == 3
    assert all(row["status"] == "open" for row in alfa_rows)
    assert {row["code"] for row in alfa_rows} == {"OT-1041", "OT-1042", "OT-1043"}

    beta = dispatcher.call("rpc_list_work_orders", {"limit": 100, "status": "open"}, BETA_IDENTITY)
    beta_rows = _rows(beta.value)
    assert {row["code"] for row in beta_rows} == {"OT-0207", "OT-0211"}


def test_health_reports_session_context(dispatcher: RpcDispatcher) -> None:
    result = dispatcher.call("rpc_health_summary", {}, ALFA_IDENTITY)
    assert isinstance(result.value, dict)
    assert result.value["session_user_id"] == "ana@example.test"
    assert result.value["session_org_id"] == str(TEST_ORG_ALFA)
    assert result.value["db_role"] == "bridge_app"


def test_without_context_rls_denies_every_row(pg_databases: tuple[str, str]) -> None:
    _, app_url = pg_databases
    with psycopg.connect(app_url) as conn:
        count = conn.execute("SELECT count(*) FROM ops.work_order").fetchone()
        assert count is not None
        assert count[0] == 0


def test_local_context_does_not_escape_transaction(pg_databases: tuple[str, str]) -> None:
    _, app_url = pg_databases
    with psycopg.connect(app_url) as conn:
        with conn.transaction():
            conn.execute("SELECT set_config('app.current_org_id', %s, true)", (str(TEST_ORG_ALFA),))
            inside = conn.execute("SELECT count(*) FROM ops.work_order").fetchone()
            assert inside is not None
            assert inside[0] == 6
        outside = conn.execute("SELECT count(*) FROM ops.work_order").fetchone()
        assert outside is not None
        assert outside[0] == 0


def test_bridge_app_has_minimal_privileges(pg_databases: tuple[str, str]) -> None:
    _, app_url = pg_databases
    with psycopg.connect(app_url, autocommit=True) as conn:
        role = conn.execute(
            "SELECT rolsuper, rolbypassrls, rolcreatedb, rolcreaterole, rolcanlogin "
            "FROM pg_roles WHERE rolname = current_user"
        ).fetchone()
        assert role == (False, False, False, False, True)
        privileges = conn.execute(
            "SELECT has_table_privilege(current_user, 'ops.work_order', 'SELECT'), "
            "has_table_privilege(current_user, 'ops.work_order', 'INSERT'), "
            "has_table_privilege(current_user, 'ops.work_order', 'UPDATE'), "
            "has_table_privilege(current_user, 'ops.work_order', 'DELETE')"
        ).fetchone()
        assert privileges == (True, False, False, False)

        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("CREATE TABLE public.intento (id int)")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO ops.work_order (org_id, code, title) VALUES (%s, 'OT-X', 'x')",
                (str(TEST_ORG_ALFA),),
            )


def test_sql_function_rejects_out_of_range_limit(pg_databases: tuple[str, str]) -> None:
    _, app_url = pg_databases
    with (
        psycopg.connect(app_url, autocommit=True) as conn,
        pytest.raises(psycopg.errors.InvalidParameterValue),
    ):
        conn.execute("SELECT assistant.rpc_list_work_orders(500, NULL)")


def test_sql_function_rejects_invalid_status(pg_databases: tuple[str, str]) -> None:
    _, app_url = pg_databases
    with (
        psycopg.connect(app_url, autocommit=True) as conn,
        pytest.raises(psycopg.errors.InvalidParameterValue),
    ):
        conn.execute("SELECT assistant.rpc_list_work_orders(5, 'archived')")


def test_context_does_not_leak_between_concurrent_calls(dispatcher: RpcDispatcher) -> None:
    scenarios = (
        (ALFA_IDENTITY, ALFA_COUNTS),
        (BETA_IDENTITY, BETA_COUNTS),
    )
    rounds = 15
    workers = 8
    barrier = threading.Barrier(workers)
    errors: list[str] = []

    def worker(slot: int) -> None:
        identity, expected = scenarios[slot % len(scenarios)]
        barrier.wait()
        for iteration in range(rounds):
            try:
                result = dispatcher.call("rpc_summary_by_status", {}, identity)
                observed = _counts(result.value)
                if observed != expected:
                    errors.append(f"hilo {slot} iteración {iteration}: {observed} != {expected}")
            except Exception as exc:
                errors.append(f"hilo {slot}: {exc!r}")

    threads = [threading.Thread(target=worker, args=(slot,)) for slot in range(workers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert not any(thread.is_alive() for thread in threads)
    assert errors == []


def test_unknown_org_sees_nothing(dispatcher: RpcDispatcher) -> None:
    identity = SessionIdentity(
        user_id="nadie@example.test",
        org_id=UUID("33333333-3333-4333-8333-333333333333"),
    )
    result = dispatcher.call("rpc_summary_by_status", {}, identity)
    assert result.value == []
