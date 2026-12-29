#!/usr/bin/env bash
# BridgeMind — demo en un comando (bash/WSL/macOS/Linux).
#
# 1. Crea .env desde .env.example si no existe (valores de desarrollo).
# 2. Levanta PostgreSQL 17, Qdrant y la API en contenedores.
# 3. Emite un token de sesión para la organización de ejemplo Alfa.
# 4. Ingesta un manual de muestra para que el RAG funcione de inmediato.
# 5. Arranca el widget en http://localhost:3105 (Ctrl+C para salir).
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -f .env ]; then
  cp .env.example .env
  echo "creado .env a partir de .env.example (valores solo para desarrollo)"
fi

echo "levantando PostgreSQL, Qdrant y API…"
docker compose up -d --build --wait

cd app
uv sync
uv run python -m db_bootstrap
TOKEN=$(uv run python -m cli issue-token \
  --user ana@example.test \
  --org 11111111-1111-4111-8111-111111111111)
TOKEN=$(printf '%s' "$TOKEN" | tr -d '\r\n')

cd ../widget
cat > .env.local <<EOF
VITE_API_BASE_URL=http://localhost:8185
VITE_SESSION_TOKEN=$TOKEN
EOF
pnpm install

curl -fsS -X POST http://localhost:8185/v1/documents \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"document_id":"manual-bomba","pages":[{"page":1,"text":"Manual de mantenimiento de la bomba de agua. La revisión mensual del filtro evita paradas no planificadas."},{"page":2,"text":"Procedimiento de seguridad del panel eléctrico. Antes de abrir el panel, desconecta la alimentación y verifica la ausencia de tensión."}]}' \
  > /dev/null
echo "manual de ejemplo ingerido"

echo "Widget: http://localhost:3105 · API docs: http://localhost:8185/docs"
echo 'Prueba: "¿Cuántas órdenes hay por estado?" y "¿Qué dice el manual sobre el panel eléctrico?"'
pnpm dev
