#!/bin/sh
# Inicialización de la imagen PostgreSQL para BridgeMind (solo volumen vacío).
#
# Aplica en orden lexicográfico los scripts SQL del directorio /sql
# (esquema operativo, RLS, funciones rpc_* y datos sintéticos de demostración).
# Cada script es idempotente, así que también pueden reaplicarse a mano sobre
# una base existente (ver el README).
(
    set -eu

    for script in /sql/*.sql; do
        if [ -e "$script" ]; then
            echo "bridgemind-init: aplicando $script"
            psql --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
                --no-psqlrc --set=ON_ERROR_STOP=1 --file "$script"
        fi
    done
)
