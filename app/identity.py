"""Identidad de sesión resuelta en servidor.

La API nunca acepta `user_id` ni `org_id` desde la petición: se obtienen del
token de sesión que presenta el cliente (cabecera `Authorization: Bearer`) y
cuya firma, algoritmo y vigencia se verifican aquí con `SESSION_SECRET`.
Sin secreto configurado no se verifica ningún token: las rutas protegidas
fallan cerradas.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import jwt
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from config import Settings

SESSION_ALGORITHM = "HS256"
CLAIM_USER = "sub"
CLAIM_ORG = "org_id"
REQUIRED_CLAIMS: tuple[str, ...] = ("exp", "nbf", CLAIM_USER, CLAIM_ORG)
USER_ID_PATTERN = r"^[A-Za-z0-9._@:-]+$"


class SessionIdentity(BaseModel):
    """Identidad verificada que la API inyecta en cada operación."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    user_id: str = Field(min_length=1, max_length=128, pattern=USER_ID_PATTERN)
    org_id: UUID


class IdentityNotConfiguredError(Exception):
    """No hay secreto de sesión configurado: no se puede verificar ninguna identidad."""


class InvalidSessionError(Exception):
    """El token de sesión falta, es inválido o está expirado."""


@dataclass(frozen=True)
class SessionManager:
    """Emite y verifica tokens de sesión firmados (HS256)."""

    secret: str | None
    ttl: timedelta
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)

    @classmethod
    def from_settings(cls, settings: Settings) -> SessionManager:
        secret = settings.session_secret
        return cls(
            secret=None if secret is None else secret.get_secret_value(),
            ttl=timedelta(hours=settings.session_ttl_hours),
        )

    def issue(self, user_id: str, org_id: UUID, ttl: timedelta | None = None) -> str:
        """Emite un token para una identidad válida; solo lo usa el emisor de sesiones."""
        if self.secret is None:
            raise IdentityNotConfiguredError("SESSION_SECRET no está configurado")
        identity = SessionIdentity(user_id=user_id, org_id=org_id)
        now = self.clock()
        expires = now + (self.ttl if ttl is None else ttl)
        return jwt.encode(
            {
                "iat": int(now.timestamp()),
                "nbf": int(now.timestamp()),
                "exp": int(expires.timestamp()),
                CLAIM_USER: identity.user_id,
                CLAIM_ORG: str(identity.org_id),
            },
            self.secret,
            algorithm=SESSION_ALGORITHM,
        )

    def verify(self, token: str | None) -> SessionIdentity:
        """Verifica firma, algoritmo, vigencia y claims obligatorios de un token."""
        if self.secret is None:
            raise IdentityNotConfiguredError("SESSION_SECRET no está configurado")
        if not token:
            raise InvalidSessionError("token de sesión ausente")
        try:
            claims: Any = jwt.decode(
                token,
                self.secret,
                algorithms=[SESSION_ALGORITHM],
                options={"require": list(REQUIRED_CLAIMS)},
            )
        except jwt.PyJWTError as exc:
            raise InvalidSessionError("token de sesión inválido o expirado") from exc
        try:
            return SessionIdentity(user_id=claims[CLAIM_USER], org_id=claims[CLAIM_ORG])
        except (KeyError, TypeError, ValidationError) as exc:
            raise InvalidSessionError("token de sesión sin identidad válida") from exc
