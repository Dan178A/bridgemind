"""Pruebas de emisión y verificación de tokens de sesión."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
import pytest
from pydantic import SecretStr, ValidationError

from config import Settings
from identity import (
    IdentityNotConfiguredError,
    InvalidSessionError,
    SessionIdentity,
    SessionManager,
)

SECRET = "unit-test-secret-0123456789-abcdefghijkl"
ORG = UUID("11111111-1111-4111-8111-111111111111")


def test_issue_and_verify_roundtrip() -> None:
    manager = SessionManager(secret=SECRET, ttl=timedelta(hours=1))
    token = manager.issue("ana@example.test", ORG)
    identity = manager.verify(token)
    assert identity.user_id == "ana@example.test"
    assert identity.org_id == ORG


def test_verify_without_secret_fails_closed() -> None:
    manager = SessionManager(secret=None, ttl=timedelta(hours=1))
    with pytest.raises(IdentityNotConfiguredError):
        manager.issue("ana@example.test", ORG)
    with pytest.raises(IdentityNotConfiguredError):
        manager.verify("cualquier.valor")


def test_verify_rejects_wrong_signature() -> None:
    issuer = SessionManager(secret=SECRET, ttl=timedelta(hours=1))
    verifier = SessionManager(secret=SECRET + "-otro", ttl=timedelta(hours=1))
    with pytest.raises(InvalidSessionError):
        verifier.verify(issuer.issue("ana@example.test", ORG))


def test_verify_rejects_expired_token() -> None:
    manager = SessionManager(secret=SECRET, ttl=timedelta(hours=1))
    token = manager.issue("ana@example.test", ORG, ttl=timedelta(seconds=-10))
    with pytest.raises(InvalidSessionError):
        manager.verify(token)


def test_verify_rejects_missing_or_invalid_claims() -> None:
    manager = SessionManager(secret=SECRET, ttl=timedelta(hours=1))
    now = datetime.now(UTC)
    base_claims = {
        "iat": int(now.timestamp()),
        "nbf": int(now.timestamp()),
        "exp": int((now + timedelta(hours=1)).timestamp()),
    }
    missing_org = jwt.encode({**base_claims, "sub": "ana"}, SECRET, algorithm="HS256")
    bad_org = jwt.encode(
        {**base_claims, "sub": "ana", "org_id": "no-es-uuid"}, SECRET, algorithm="HS256"
    )
    bad_user = jwt.encode(
        {**base_claims, "sub": "ana con espacios", "org_id": str(ORG)},
        SECRET,
        algorithm="HS256",
    )
    for token in (missing_org, bad_org, bad_user):
        with pytest.raises(InvalidSessionError):
            manager.verify(token)


def test_verify_rejects_missing_token() -> None:
    manager = SessionManager(secret=SECRET, ttl=timedelta(hours=1))
    with pytest.raises(InvalidSessionError):
        manager.verify(None)
    with pytest.raises(InvalidSessionError):
        manager.verify("   ")


def test_session_identity_is_strict() -> None:
    with pytest.raises(ValidationError):
        SessionIdentity.model_validate({"user_id": "ana", "org_id": str(ORG), "extra": 1})
    with pytest.raises(ValidationError):
        SessionIdentity.model_validate({"user_id": "", "org_id": str(ORG)})


def test_settings_require_long_session_secret() -> None:
    with pytest.raises(ValidationError):
        Settings(session_secret=SecretStr("corto"), db_password=None, db_url=None, qdrant_url=None)


def test_settings_from_environment_secret() -> None:
    settings = Settings(
        session_secret=SecretStr(SECRET),
        db_password=None,
        db_url=None,
        qdrant_url=None,
    )
    manager = SessionManager.from_settings(settings)
    assert manager.secret == SECRET
