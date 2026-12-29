"""Fixtures compartidas de las pruebas de la API.

Los tests que necesitan servicios reales se anuncian y se omiten de forma
visible si faltan las variables de entorno documentadas en `.env.example`.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable, Iterator
from datetime import timedelta
from typing import NoReturn
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from pydantic import SecretStr

from config import Settings
from db_bootstrap import (
    apply_sql_files,
    create_database,
    drop_database,
    ensure_application_role,
)
from identity import SessionManager
from knowledge import KnowledgeBase
from main import create_app

TEST_SECRET = "test-session-secret-0123456789-abcdefghij"
TEST_ORG_ALFA = UUID("11111111-1111-4111-8111-111111111111")
TEST_ORG_BETA = UUID("22222222-2222-4222-8222-222222222222")
TEST_USER = "ana@example.test"


def skip_or_fail(message: str) -> NoReturn:
    """En CI (BRIDEMIND_REQUIRE_INTEGRATION=1) un test de integración omitido es un fallo."""
    if os.environ.get("BRIDEMIND_REQUIRE_INTEGRATION") == "1":
        pytest.fail(message)
    pytest.skip(message)


@pytest.fixture
def unit_settings() -> Settings:
    """Configuración sin PostgreSQL ni Qdrant: solo identidad y router."""
    return Settings(
        session_secret=SecretStr(TEST_SECRET),
        db_password=None,
        db_url=None,
        qdrant_url=None,
        qdrant_api_key=None,
        cors_allow_origins="",
    )


@pytest.fixture
def unit_client(unit_settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(unit_settings)) as client:
        yield client


@pytest.fixture(scope="session")
def session_manager() -> SessionManager:
    return SessionManager(secret=TEST_SECRET, ttl=timedelta(hours=1))


@pytest.fixture
def make_token(session_manager: SessionManager) -> Callable[..., str]:
    def factory(
        org_id: UUID = TEST_ORG_ALFA,
        user_id: str = TEST_USER,
        ttl: timedelta | None = None,
    ) -> str:
        return session_manager.issue(user_id, org_id, ttl=ttl)

    return factory


@pytest.fixture(scope="session")
def pg_databases() -> Iterator[tuple[str, str]]:
    """Base temporal migrada: (url_admin, url_bridge_app) para los tests de integración."""
    admin_url = os.environ.get("BRIDEMIND_TEST_ADMIN_URL")
    app_url = os.environ.get("BRIDEMIND_TEST_APP_URL")
    if not admin_url or not app_url:
        skip_or_fail("faltan BRIDEMIND_TEST_ADMIN_URL y BRIDEMIND_TEST_APP_URL")

    try:
        with psycopg.connect(admin_url, connect_timeout=3) as conn:
            conn.execute("SELECT 1")
    except psycopg.Error as exc:  # pragma: no cover - entorno sin servicio
        skip_or_fail(f"PostgreSQL no disponible: {exc.__class__.__name__}")

    app_parsed = conninfo_to_dict(app_url)
    app_password = app_parsed.get("password")
    if not isinstance(app_password, str) or not app_password:
        skip_or_fail("BRIDEMIND_TEST_APP_URL debe incluir la contraseña de bridge_app")

    ensure_application_role(admin_url, app_password)
    database = f"bridgemind_test_{uuid.uuid4().hex[:12]}"
    create_database(admin_url, database)
    temp_admin = make_conninfo(**{**conninfo_to_dict(admin_url), "dbname": database})
    temp_app = make_conninfo(**{**app_parsed, "dbname": database})
    try:
        apply_sql_files(temp_admin)
        yield temp_admin, temp_app
    finally:
        drop_database(admin_url, database)


@pytest.fixture
def integration_client(pg_databases: tuple[str, str]) -> Iterator[TestClient]:
    """API completa con PostgreSQL real y Qdrant en memoria aislado por test."""
    _, app_url = pg_databases
    settings = Settings(
        session_secret=SecretStr(TEST_SECRET),
        db_password=None,
        db_url=SecretStr(app_url),
        qdrant_url=":memory:",
        qdrant_api_key=None,
        qdrant_collection=f"test_{uuid.uuid4().hex[:10]}",
        cors_allow_origins="",
    )
    with TestClient(create_app(settings)) as client:
        yield client


@pytest.fixture
def memory_rag_client(unit_settings: Settings) -> Iterator[TestClient]:
    """API con Qdrant en memoria y sin PostgreSQL: ejercita RAG y PDF completos."""
    settings = Settings(
        session_secret=unit_settings.session_secret,
        db_password=None,
        db_url=None,
        qdrant_url=":memory:",
        qdrant_api_key=None,
        qdrant_collection=f"test_{uuid.uuid4().hex[:10]}",
        cors_allow_origins="",
    )
    with TestClient(create_app(settings)) as client:
        yield client


@pytest.fixture
def knowledge() -> Iterator[KnowledgeBase]:
    base = KnowledgeBase(url=":memory:", collection="test_docs")
    try:
        yield base
    finally:
        base.close()
