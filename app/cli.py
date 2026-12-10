"""Utilidad de línea de comandos para emitir tokens de sesión.

Uso:
    python -m cli issue-token --user ana@example.test --org <uuid>

Solo la usa un emisor de sesiones de confianza (no el modelo ni el cliente
web); la API únicamente verifica la firma con `SESSION_SECRET`.
"""

from __future__ import annotations

import argparse
from datetime import timedelta
from uuid import UUID

from config import Settings
from identity import IdentityNotConfiguredError, SessionManager


def _issuer() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m cli", description="Utilidades de BridgeMind")
    subparsers = parser.add_subparsers(dest="command", required=True)
    issue = subparsers.add_parser("issue-token", help="Emite un token de sesión firmado")
    issue.add_argument("--user", required=True, help="Identificador de usuario")
    issue.add_argument("--org", required=True, help="UUID de la organización")
    issue.add_argument(
        "--ttl-hours",
        type=int,
        default=None,
        help="Vigencia en horas (por defecto SESSION_TTL_HOURS)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _issuer()
    args = parser.parse_args(argv)
    try:
        org_id = UUID(args.org)
    except ValueError:
        parser.error("--org debe ser un UUID válido")
    if args.ttl_hours is not None and not 1 <= args.ttl_hours <= 168:
        parser.error("--ttl-hours debe estar entre 1 y 168")

    settings = Settings()
    manager = SessionManager.from_settings(settings)
    ttl = None if args.ttl_hours is None else timedelta(hours=args.ttl_hours)
    try:
        token = manager.issue(args.user, org_id, ttl=ttl)
    except IdentityNotConfiguredError:
        print("error: SESSION_SECRET no está configurado", flush=True)
        return 2
    print(token)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
