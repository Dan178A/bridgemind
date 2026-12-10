<p align="center">
  <img src="./assets/banner.svg" alt="BridgeMind Banner" width="100%" />
</p>

<p align="center">
  <img src="https://img.shields.io/badge/FastAPI-Python_3.12-22D3EE?style=flat-square&logo=fastapi&logoColor=0A0907" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Qdrant-Vector_RAG-0D161A?style=flat-square&logo=qdrant&logoColor=22D3EE" alt="Qdrant" />
  <img src="https://img.shields.io/badge/PostgreSQL_17-RLS_%2B_RPC-0D161A?style=flat-square&logo=postgresql&logoColor=22D3EE" alt="Postgres" />
  <img src="https://img.shields.io/badge/React_19-Widget-0D161A?style=flat-square&logo=react&logoColor=22D3EE" alt="React" />
  <a href="https://github.com/Dan178A/bridgemind/actions/workflows/ci.yml"><img src="https://github.com/Dan178A/bridgemind/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
</p>

---

### El problema
Las empresas quieren consultar sus bases de datos y manuales internos en lenguaje natural, pero permitir que un LLM escriba SQL libre abre la puerta a inyecciones, errores de esquema y fugas de datos entre clientes o departamentos.

### Qué resuelve BridgeMind
**BridgeMind** es un copiloto conversacional que actúa como **router de intenciones seguro**: separa las preguntas documentales (RAG en Qdrant con citas de página verificables) de las consultas estructuradas, que se ejecutan únicamente a través de **funciones RPC pre-autorizadas** en PostgreSQL bajo el contexto de sesión del usuario. El modelo nunca genera SQL: elige una intención y, como mucho, argumentos tipados que el servidor valida contra una lista blanca cerrada.

---

## Arquitectura

```mermaid
flowchart TD
  W[Widget React] -->|POST /v1/chat + Bearer token| API[FastAPI]
  API --> AUTH[Identidad desde token firmado]
  AUTH --> RTR{Router de intenciones\n determinista}
  RTR -->|direct| API
  RTR -->|clarify| API
  RTR -->|rag| Q[(Qdrant\n filtro org_id obligatorio)]
  RTR -->|rpc_query| DISP[Despachador RPC\n lista blanca + Pydantic estricto]
  DISP -->|set_config local\ntransacción propia| PG[(PostgreSQL 17\n RLS forzada + rpc_*)]
  Q --> SYN[Síntesis con citas\ndocument_id + página]
  PG --> SYN
  SYN --> W
```

### Capacidades implementadas

- **Router determinista** (`direct | clarify | rag | rpc_query`) sin red ni modelo externo; si la consulta mezcla datos y documentos, pide aclaración.
- **Zero-SQL del modelo:** toda consulta estructurada pasa por `app/rpc_dispatcher.py`, con diccionario cerrado, nombres usados solo como clave y argumentos validados con Pydantic (`extra="forbid"`, modo estricto).
- **Identidad en servidor:** `user_id` y `org_id` salen del token firmado (HS256, `SESSION_SECRET`); los cuerpos de la API rechazan esos campos con `422`.
- **Aislamiento de conexión:** cada llamada RPC usa una transacción propia y `set_config(..., is_local => true)`; el contexto desaparece al terminar y no se filtra entre llamadas concurrentes que comparten pool.
- **RLS real en PostgreSQL 17:** `ops.work_order` con `ENABLE` + `FORCE ROW LEVEL SECURITY`, política por `app.current_org_id`, rol `bridge_app` sin `SUPERUSER`, `BYPASSRLS` ni propiedad, y permisos mínimos.
- **RAG con citas verificables:** ingesta por páginas, payload con `org_id`, `document_id`, `page` y texto; búsqueda siempre filtrada por organización y respuestas con documento y página exactos.
- **Embeddings deterministas** por feature hashing (256 dimensiones, normalizados); no se descarga ningún modelo.
- **Widget React 19** embebible: historial, indicador de modo, citas clicables y tarjetas de métricas, con tests de accesibilidad.

---

## Estructura del proyecto

```text
bridgemind/
├─ app/
│  ├─ main.py             # FastAPI: /health, /v1/chat, ingesta JSON y PDF
│  ├─ config.py           # Configuración por entorno (.env, sin secretos por defecto)
│  ├─ identity.py         # Emisión y verificación de tokens de sesión
│  ├─ intent_router.py    # Router determinista de intenciones
│  ├─ rpc_dispatcher.py   # Lista blanca RPC, validación estricta y SET LOCAL
│  ├─ knowledge.py        # Chunking por páginas e ingesta/búsqueda en Qdrant
│  ├─ embeddings.py       # Feature hashing determinista
│  ├─ narration.py        # Respuestas y métricas sin modelo externo
│  ├─ db_bootstrap.py     # Rol bridge_app + aplicación idempotente de sql/
│  ├─ cli.py              # python -m cli issue-token
│  └─ tests/              # pytest + httpx: unitarios e integración real
├─ sql/
│  ├─ 001_rpc_whitelist.sql
│  └─ 002_seed_demo.sql   # Dos organizaciones sintéticas
├─ widget/                # React 19 + TypeScript + Vite (librería embebible)
├─ docker/                # Inicialización de PostgreSQL
├─ assets/                # Identidad visual
├─ docker-compose.yml     # PostgreSQL 17 (5433) + Qdrant (6333)
└─ .github/workflows/ci.yml
```

---

## Inicio rápido

Requisitos: Docker, Python 3.12+, [uv](https://docs.astral.sh/uv/), Node 24 y pnpm 9.

```bash
# 1. Configuración local (sin credenciales en el repositorio)
cp .env.example .env
# Edita .env y reemplaza cada CHANGE_ME (por ejemplo: openssl rand -hex 24)

# 2. Levantar PostgreSQL 17 y Qdrant
docker compose up -d

# 3. Dependencias de la API (Python 3.12, lockfile incluido)
cd app
uv sync

# 4. Crear el rol bridge_app y aplicar el esquema si el volumen no es nuevo
uv run python -m db_bootstrap

# 5. Emitir un token de sesión para una de las organizaciones de ejemplo
uv run python -m cli issue-token --user ana@example.test \
  --org 11111111-1111-4111-8111-111111111111

# 6. Arrancar la API (puerto 8185, no 8000)
uv run uvicorn main:app --port 8185

# 7. En otra terminal, arrancar el widget (puerto 3105)
cd ../widget
pnpm install
VITE_API_BASE_URL=http://localhost:8185 \
VITE_SESSION_TOKEN="<token del paso 5>" \
pnpm dev
```

El widget de demo queda en <http://localhost:3105>. La API expone su documentación interactiva en <http://localhost:8185/docs>.

> Los scripts de `docker/postgres-init/` solo se ejecutan con el volumen vacío. Tras cambiar `sql/*.sql`, usa `docker compose down -v && docker compose up -d` o aplica los cambios con `cd app && uv run python -m db_bootstrap`.

---

## API

Todas las rutas `/v1` requieren `Authorization: Bearer <token>`; sin `SESSION_SECRET` válido fallan cerradas con `503`.

| Método | Ruta | Descripción |
| --- | --- | --- |
| `GET` | `/health` | Estado y componentes configurados (`session`, `database`, `qdrant`). |
| `POST` | `/v1/chat` | `{ "message": "...", "conversation_id"?: "..." }` → `{ mode, reply, citations, metrics }`. |
| `POST` | `/v1/documents` | Ingesta por páginas: `{ document_id, pages: [{ page, text }] }`. |
| `POST` | `/v1/documents/pdf` | Ingesta multipart (`file`, `document_id`) con extracción de texto PDF. |

Ejemplo de consulta estructurada:

```bash
TOKEN="<token>"
curl -s http://localhost:8185/v1/chat \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"message":"¿Cuántas órdenes hay por estado?"}' | jq
```

```json
{
  "mode": "rpc_query",
  "reply": "Hay 3 abiertas, 1 en curso y 2 cerradas.",
  "citations": [],
  "metrics": [
    { "label": "Abiertas", "value": "3", "detail": null },
    { "label": "En curso", "value": "1", "detail": null },
    { "label": "Cerradas", "value": "2", "detail": null }
  ]
}
```

Ejemplo de ingesta documental:

```bash
curl -s http://localhost:8185/v1/documents \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "document_id": "manual-bomba",
    "pages": [
      {"page": 1, "text": "La revisión mensual del filtro evita paradas."},
      {"page": 2, "text": "Desconecta la alimentación antes de abrir el panel."}
    ]
  }'
```

Después, una pregunta documental (`"¿Qué dice el manual sobre el panel eléctrico?"`) devuelve `mode: "rag"` y `citations` con `document_id` y `page`.

### Modos del router

| Modo | Cuándo | Respuesta |
| --- | --- | --- |
| `direct` | Saludos, ayuda, cortesías | Respuesta fija del propio servicio. |
| `clarify` | Ambigüedad, mensaje demasiado corto o mezcla de datos y documentos | Pregunta de aclaración con opciones. |
| `rpc_query` | Conteos, resúmenes, listas de órdenes de trabajo | Función `assistant.rpc_*` de la lista blanca. |
| `rag` | Manuales, políticas, procedimientos, documentos | Fragmentos de Qdrant con citas de página. |

---

## Modelo de seguridad

1. **Lista blanca cerrada:** solo `rpc_health_summary`, `rpc_summary_by_status` y `rpc_list_work_orders`. Cualquier otro nombre se rechaza antes de abrir conexión.
2. **Sin identidad del cliente:** `ChatRequest` y `DocumentIngestRequest` prohíben campos extra; `user_id`/`org_id` se inyectan desde el token verificado.
3. **Contexto transaccional:** cada llamada usa `SELECT set_config('app.current_org_id', ..., true)` y `statement_timeout` dentro de su propia transacción.
4. **RLS forzada:** sin contexto de sesión la comparación con `NULL` oculta todas las filas; `bridge_app` no puede omitir RLS ni escribir en `ops.work_order`.
5. **RAG filtrado:** `KnowledgeBase.search` exige `org_id` y aplica un `Filter` obligatorio; el payload nunca se consulta sin organización.
6. **Tokens:** HS256 con `SESSION_SECRET` de al menos 32 caracteres, vigencia configurable y claims obligatorios (`exp`, `nbf`, `sub`, `org_id`).

---

## Datos sintéticos

`sql/002_seed_demo.sql` crea dos organizaciones ficticias con distribuciones distintas de órdenes de trabajo:

| Organización | UUID | Abiertas | En curso | Cerradas |
| --- | --- | --- | --- | --- |
| Alfa | `11111111-1111-4111-8111-111111111111` | 3 | 1 | 2 |
| Beta | `22222222-2222-4222-8222-222222222222` | 2 | 2 | 1 |

Sirven para comprobar de un vistazo el aislamiento RLS y RAG entre organizaciones.

---

## Pruebas y calidad

### API

```bash
cd app

# Lint y formato
uv run ruff check .
uv run ruff format --check .

# Typecheck
uv run pyright

# Tests unitarios e integración real si defines las URLs
export BRIDEMIND_TEST_ADMIN_URL="postgresql://bridge_owner:<password>@localhost:5433/bridgemind"
export BRIDEMIND_TEST_APP_URL="postgresql://bridge_app:<password>@localhost:5433/bridgemind"
export QDRANT_URL="http://localhost:6333"
uv run pytest -ra
```

La suite cubre, entre otros: clasificación del router (incluido `clarify`), función desconocida, argumentos extra, tipos incorrectos, inyección rechazada, identidad imposible desde el cuerpo, aislamiento RLS de `rpc_summary_by_status` entre Alfa y Beta, concurrencia sin fugas de contexto, aislamiento RAG por organización, citas con documento y página, y extracción PDF. Los tests de integración se omiten de forma visible si faltan las variables; en CI siempre se ejecutan.

### Widget

```bash
cd widget
pnpm lint
pnpm typecheck
pnpm test
pnpm build
```

### Integración continua

`.github/workflows/ci.yml` define dos jobs en `ubuntu-latest`:

- **api:** `uv sync --frozen`, `ruff`, `pyright` y `pytest` con servicios `postgres:17-alpine` y `qdrant/qdrant`; antes de los tests crea `bridge_app` y aplica `sql/*.sql`.
- **widget:** `pnpm install --frozen-lockfile`, lint, typecheck, tests y build.

---

## Configuración

Todas las variables se leen de `.env` o del entorno. No hay credenciales ni secretos con valores por defecto.

| Variable | Descripción |
| --- | --- |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_PORT` | Credenciales y puerto del contenedor de PostgreSQL (5433 en el host). |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` | Conexión de la API con el rol `bridge_app`. |
| `DB_URL` | Alternativa de cadena completa; tiene prioridad sobre las cinco anteriores. |
| `QDRANT_URL`, `QDRANT_API_KEY`, `QDRANT_COLLECTION`, `QDRANT_PORT` | Con Qdrant en 6333; `QDRANT_URL` vacío desactiva el RAG. |
| `SESSION_SECRET` | Secreto HS256 de al menos 32 caracteres. Sin él, `/v1` responde `503`. |
| `SESSION_TTL_HOURS` | Vigencia de los tokens emitidos por `python -m cli issue-token`. |
| `CORS_ALLOW_ORIGINS` | Orígenes del widget separados por comas (vacío = sin CORS). |
| `BRIDEMIND_TEST_ADMIN_URL`, `BRIDEMIND_TEST_APP_URL` | Solo tests de integración: rol administrador y rol de aplicación. |

---

## Supuestos y limitaciones

- El router y la síntesis son **deterministas y extractivos**: no hay dependencia de un proveedor de IA ni de red. Las respuestas RAG citan fragmentos literales; no parafrasean con un LLM.
- Los embeddings son *feature hashing* léxico, no semántico: sirven para demostrar el flujo completo sin descargar modelos; un despliegue real puede sustituirlos por un modelo de embeddings manteniendo el mismo contrato.
- La extracción PDF lee texto embebido; no hace OCR de documentos escaneados.
- La emisión de tokens es responsabilidad de un emisor de confianza (`python -m cli` o un servicio de sesiones); el proyecto no incluye registro de usuarios ni proveedor de identidad.
- La colección de Qdrant se crea de forma perezosa en la primera ingesta o búsqueda.
