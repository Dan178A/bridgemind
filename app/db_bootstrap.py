"""Preparación de PostgreSQL para desarrollo, CI y pruebas de integración.

Crea el rol de aplicación `bridge_app` (LOGIN, sin SUPERUSER ni BYPASSRLS) y
aplica en orden los scripts `sql/*.sql`. Es idempotente: puede ejecutarse
varias veces contra la misma base.

Ejemplos:
    # Rol + migraciones en la base configurada por POSTGRES_* / .env
    python -m db_bootstrap

    # Solo rol, usando la contraseña del rol de aplicación
    python -m db_bootstrap --create-role --app-password "$DB_PASSWORD"

    # Solo migraciones contra una URL explícita
    python -m db_bootstrap --apply-sql --admin-url "$BRIDEMIND_TEST_ADMIN_URL"
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Any, LiteralString, cast

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from config import ENV_FILE, SQL_DIR

APPLICATION_ROLE = "bridge_app"
ROLE_ATTRIBUTES = "LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT"


def ensure_application_role(
    admin_conninfo: str, password: str, role: str = APPLICATION_ROLE
) -> bool:
    """Crea el rol si falta o sincroniza su contraseña; devuelve si lo creó."""
    with psycopg.connect(admin_conninfo, autocommit=True) as conn:
        exists = conn.execute(
            "SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = %s", (role,)
        ).fetchone()
        if exists is not None:
            conn.execute(
                sql.SQL("ALTER ROLE {} {} PASSWORD {}").format(
                    sql.Identifier(role),
                    sql.SQL(ROLE_ATTRIBUTES),
                    sql.Literal(password),
                )
            )
            return False
        conn.execute(
            sql.SQL("CREATE ROLE {} {} PASSWORD {}").format(
                sql.Identifier(role),
                sql.SQL(ROLE_ATTRIBUTES),
                sql.Literal(password),
            )
        )
        return True


def apply_sql_files(conninfo: str, sql_dir: Path | str = SQL_DIR) -> list[str]:
    """Aplica los scripts SQL en orden lexicográfico y devuelve los aplicados."""
    directory = Path(sql_dir)
    files = sorted(directory.glob("*.sql"))
    if not files:
        raise FileNotFoundError(f"no hay scripts SQL en {directory}")
    applied: list[str] = []
    with psycopg.connect(conninfo, autocommit=True) as conn:
        for path in files:
            for statement in split_sql_statements(path.read_text(encoding="utf-8")):
                conn.execute(cast(LiteralString, statement))
            applied.append(path.name)
    return applied


def split_sql_statements(script: str) -> list[str]:
    """Divide un script en sentencias respetando comillas, comentarios y `$$`."""
    statements: list[str] = []
    buffer: list[str] = []
    index = 0
    length = len(script)
    dollar_tag: str | None = None
    in_single = False
    in_double = False
    in_line_comment = False
    in_block_comment = False

    while index < length:
        char = script[index]
        pair = script[index : index + 2]

        if in_line_comment:
            buffer.append(char)
            if char == "\n":
                in_line_comment = False
            index += 1
            continue
        if in_block_comment:
            buffer.append(char)
            if pair == "*/":
                buffer.append("/")
                in_block_comment = False
                index += 2
                continue
            index += 1
            continue
        if dollar_tag is not None:
            if script.startswith(dollar_tag, index):
                buffer.append(dollar_tag)
                index += len(dollar_tag)
                dollar_tag = None
                continue
            buffer.append(char)
            index += 1
            continue
        if in_single:
            buffer.append(char)
            if char == "'":
                if pair == "''":
                    buffer.append("'")
                    index += 2
                    continue
                in_single = False
            index += 1
            continue
        if in_double:
            buffer.append(char)
            if char == '"':
                if pair == '""':
                    buffer.append('"')
                    index += 2
                    continue
                in_double = False
            index += 1
            continue

        if pair == "--":
            buffer.append(pair)
            in_line_comment = True
            index += 2
            continue
        if pair == "/*":
            buffer.append(pair)
            in_block_comment = True
            index += 2
            continue
        if char == "'":
            buffer.append(char)
            in_single = True
            index += 1
            continue
        if char == '"':
            buffer.append(char)
            in_double = True
            index += 1
            continue
        if char == "$":
            end = script.find("$", index + 1)
            if end != -1:
                tag = script[index : end + 1]
                if all(part.isalnum() or part == "_" for part in tag[1:-1]):
                    buffer.append(tag)
                    dollar_tag = tag
                    index = end + 1
                    continue
        if char == ";":
            statement = "".join(buffer).strip()
            if statement:
                statements.append(statement)
            buffer = []
            index += 1
            continue
        buffer.append(char)
        index += 1

    trailing = "".join(buffer).strip()
    if trailing:
        statements.append(trailing)
    return statements


def create_database(admin_conninfo: str, database: str) -> str:
    """Crea una base vacía y devuelve su conninfo con las mismas credenciales."""
    parsed = conninfo_to_dict(admin_conninfo)
    maintenance = make_conninfo(**cast(dict[str, Any], {**parsed, "dbname": "postgres"}))
    with psycopg.connect(maintenance, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
    parsed["dbname"] = database
    return make_conninfo(**cast(dict[str, Any], parsed))


def drop_database(admin_conninfo: str, database: str) -> None:
    """Elimina una base de pruebas si existe (fuerza desconexiones)."""
    parsed = conninfo_to_dict(admin_conninfo)
    maintenance = make_conninfo(**cast(dict[str, Any], {**parsed, "dbname": "postgres"}))
    with psycopg.connect(maintenance, autocommit=True) as conn:
        conn.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(database))
        )


def load_env_file(path: Path = ENV_FILE) -> None:
    """Carga `.env` como valores por defecto (sin pisar variables ya exportadas)."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _resolve_admin_url(parser: argparse.ArgumentParser) -> str:
    url = os.environ.get("BRIDEMIND_TEST_ADMIN_URL") or os.environ.get("BRIDEMIND_ADMIN_URL")
    if url:
        return url
    password = os.environ.get("POSTGRES_PASSWORD")
    if not password:
        parser.error("define BRIDEMIND_TEST_ADMIN_URL/BRIDEMIND_ADMIN_URL o POSTGRES_PASSWORD")
    return make_conninfo(
        host=os.environ.get("POSTGRES_HOST", "localhost"),
        port=int(os.environ.get("POSTGRES_PORT", "5433")),
        dbname=os.environ.get("POSTGRES_DB", "bridgemind"),
        user=os.environ.get("POSTGRES_USER", "bridge_owner"),
        password=password,
    )


def _resolve_app_password(parser: argparse.ArgumentParser, app_url: str | None) -> str:
    password = os.environ.get("BRIDGE_APP_PASSWORD") or os.environ.get("DB_PASSWORD")
    if password:
        return password
    if app_url:
        parsed = conninfo_to_dict(app_url)
        candidate = parsed.get("password")
        if isinstance(candidate, str) and candidate:
            return candidate
    parser.error("indica --app-password, BRIDGE_APP_PASSWORD/DB_PASSWORD o --app-url")
    raise AssertionError("inalcanzable")


def main(argv: list[str] | None = None) -> int:
    # Cargar .env antes de construir el parser: los valores por defecto de
    # argparse (p. ej. --app-url) deben ver las variables del archivo.
    load_env_file()
    parser = argparse.ArgumentParser(prog="python -m db_bootstrap", description=__doc__)
    parser.add_argument("--admin-url", default=None)
    parser.add_argument("--app-url", default=os.environ.get("BRIDEMIND_TEST_APP_URL"))
    parser.add_argument("--app-password", default=None)
    parser.add_argument("--create-role", action="store_true")
    parser.add_argument("--apply-sql", action="store_true")
    args = parser.parse_args(argv)

    admin_url = args.admin_url or _resolve_admin_url(parser)
    do_role = args.create_role or not args.apply_sql
    do_sql = args.apply_sql or not args.create_role

    if do_role:
        password = args.app_password or _resolve_app_password(parser, args.app_url)
        created = ensure_application_role(admin_url, password)
        print(f"rol {APPLICATION_ROLE}: {'creado' if created else 'actualizado'}")
    if do_sql:
        applied = apply_sql_files(admin_url)
        print(f"scripts aplicados: {', '.join(applied)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
