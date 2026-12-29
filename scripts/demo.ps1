# BridgeMind — demo en un comando (Windows PowerShell).
#
# 1. Crea .env desde .env.example si no existe (valores de desarrollo).
# 2. Levanta PostgreSQL 17, Qdrant y la API en contenedores.
# 3. Emite un token de sesión para la organización de ejemplo Alfa.
# 4. Ingesta un manual de muestra para que el RAG funcione de inmediato.
# 5. Arranca el widget en http://localhost:3105 (Ctrl+C para salir).
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
    Write-Host "creado .env a partir de .env.example (valores solo para desarrollo)"
}

Write-Host "levantando PostgreSQL, Qdrant y API..."
docker compose up -d --build --wait
if ($LASTEXITCODE -ne 0) { throw "docker compose up falló" }

Set-Location app
uv sync
uv run python -m db_bootstrap
$token = (uv run python -m cli issue-token `
    --user ana@example.test `
    --org 11111111-1111-4111-8111-111111111111 | Out-String).Trim()

Set-Location ../widget
@"
VITE_API_BASE_URL=http://localhost:8185
VITE_SESSION_TOKEN=$token
"@ | Set-Content -Encoding ascii .env.local
pnpm install

$body = '{"document_id":"manual-bomba","pages":[{"page":1,"text":"Manual de mantenimiento de la bomba de agua. La revisión mensual del filtro evita paradas no planificadas."},{"page":2,"text":"Procedimiento de seguridad del panel eléctrico. Antes de abrir el panel, desconecta la alimentación y verifica la ausencia de tensión."}]}'
Invoke-RestMethod -Method Post -Uri http://localhost:8185/v1/documents `
    -Headers @{ Authorization = "Bearer $token" } `
    -ContentType "application/json; charset=utf-8" `
    -Body ([System.Text.Encoding]::UTF8.GetBytes($body)) | Out-Null
Write-Host "manual de ejemplo ingerido"

Write-Host "Widget: http://localhost:3105 · API docs: http://localhost:8185/docs"
Write-Host 'Prueba: "¿Cuántas órdenes hay por estado?" y "¿Qué dice el manual sobre el panel eléctrico?"'
pnpm dev
