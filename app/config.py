"""Configuración de la API a partir de variables de entorno y del archivo `.env`.

Ninguna credencial tiene valor por defecto: lo que falta queda en `None` y el
componente correspondiente se declara no disponible (o la API falla al
arrancar si la configuración es inválida) en lugar de inventar un secreto.
"""

from __future__ import annotations

from pathlib import Path

from psycopg.conninfo import make_conninfo
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = REPO_ROOT / ".env"
SQL_DIR = REPO_ROOT / "sql"

MIN_SESSION_SECRET_LENGTH = 32
DB_CONNECT_TIMEOUT_SECONDS = 5
PLACEHOLDER_VALUE = "CHANGE_ME"


def _vacio_a_none(value: object) -> object:
    """Trata las variables definidas pero vacías como no definidas."""
    if isinstance(value, str) and not value.strip():
        return None
    return value


class Settings(BaseSettings):
    """Variables de entorno (ver `.env.example` para el significado de cada una)."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    # Identidad: secreto con el que se firman y verifican los tokens de sesión.
    session_secret: SecretStr | None = None
    session_ttl_hours: int = Field(default=8, ge=1, le=168)

    # PostgreSQL: credenciales del rol de aplicación bridge_app.
    db_host: str = "localhost"
    db_port: int = Field(default=5433, ge=1, le=65535)
    db_name: str = "bridgemind"
    db_user: str = "bridge_app"
    db_password: SecretStr | None = None
    # Alternativa de una sola cadena (tiene prioridad sobre DB_HOST/PORT/...).
    db_url: SecretStr | None = None

    # Qdrant.
    qdrant_url: str | None = None
    qdrant_api_key: SecretStr | None = None
    qdrant_collection: str = Field(default="bridgemind_docs", min_length=1, max_length=255)

    # CORS para el widget embebido: lista separada por comas (vacía = sin CORS).
    cors_allow_origins: str = ""

    @field_validator(
        "session_secret",
        "db_password",
        "db_url",
        "qdrant_url",
        "qdrant_api_key",
        mode="before",
    )
    @classmethod
    def _normalizar_opcionales(cls, value: object) -> object:
        return _vacio_a_none(value)

    @field_validator("session_secret")
    @classmethod
    def _validar_secreto_de_sesion(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return value
        raw = value.get_secret_value()
        if PLACEHOLDER_VALUE in raw:
            raise ValueError(
                "SESSION_SECRET conserva el valor CHANGE_ME: reemplázalo por un secreto "
                f"aleatorio de al menos {MIN_SESSION_SECRET_LENGTH} caracteres"
            )
        if len(raw) < MIN_SESSION_SECRET_LENGTH:
            raise ValueError(
                f"SESSION_SECRET debe tener al menos {MIN_SESSION_SECRET_LENGTH} caracteres"
            )
        return value

    @field_validator("db_password", "db_url")
    @classmethod
    def _rechazar_placeholder_db(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and PLACEHOLDER_VALUE in value.get_secret_value():
            raise ValueError(
                "la credencial de PostgreSQL conserva el valor CHANGE_ME: "
                "reemplázala por una contraseña propia"
            )
        return value

    @property
    def db_configured(self) -> bool:
        """Indica si hay credenciales para conectar a PostgreSQL."""
        return self.db_url is not None or self.db_password is not None

    @property
    def qdrant_configured(self) -> bool:
        """Indica si hay una URL para conectar a Qdrant."""
        return self.qdrant_url is not None

    @property
    def cors_origins(self) -> list[str]:
        """Orígenes permitidos para el widget, o lista vacía si no se configura."""
        return [origin.strip() for origin in self.cors_allow_origins.split(",") if origin.strip()]

    def db_conninfo(self) -> str:
        """Cadena de conexión libpq del rol de aplicación bridge_app."""
        if self.db_url is not None:
            return self.db_url.get_secret_value()
        if self.db_password is None:
            raise RuntimeError("DB_PASSWORD no está configurado")
        return make_conninfo(
            host=self.db_host,
            port=self.db_port,
            dbname=self.db_name,
            user=self.db_user,
            password=self.db_password.get_secret_value(),
            connect_timeout=DB_CONNECT_TIMEOUT_SECONDS,
        )
