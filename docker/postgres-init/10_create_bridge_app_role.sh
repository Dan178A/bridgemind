#!/bin/sh
# Inicialización de la imagen PostgreSQL para BridgeMind (solo volumen vacío).
#
# Crea el rol de aplicación bridge_app: puede conectarse, no es superusuario,
# no omite RLS, no crea roles ni bases y no hereda privilegios. La contraseña
# llega por la variable de entorno BRIDGE_APP_PASSWORD (nunca se escribe en
# el repositorio). Si el rol ya existe, no se modifica.
#
# El cuerpo corre en un subshell para no alterar las opciones del shell que
# lo invoca (la imagen "carga" (source) o ejecuta el script según su modo).
(
    set -eu

    : "${BRIDGE_APP_PASSWORD:?BRIDGE_APP_PASSWORD es obligatorio para crear el rol bridge_app}"
    : "${POSTGRES_USER:?POSTGRES_USER es obligatorio}"
    : "${POSTGRES_DB:?POSTGRES_DB es obligatorio}"

    psql_admin() {
        psql --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
            --no-psqlrc --set=ON_ERROR_STOP=1 "$@"
    }

    existe="$(psql_admin --tuples-only --no-align --command \
        "SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'bridge_app'")"

    if [ "$existe" = "1" ]; then
        echo "bridgemind-init: el rol bridge_app ya existe; no se recrea"
    else
        echo "bridgemind-init: creando el rol bridge_app"
        psql_admin --set="app_password=$BRIDGE_APP_PASSWORD" <<'SQL'
CREATE ROLE bridge_app
    LOGIN
    NOSUPERUSER
    NOCREATEDB
    NOCREATEROLE
    NOREPLICATION
    NOBYPASSRLS
    NOINHERIT
    PASSWORD :'app_password';
SQL
    fi
)
