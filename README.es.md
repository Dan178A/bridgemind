<p align="center">
  <img src="./assets/banner.svg" alt="BridgeMind Banner" width="100%" />
</p>

<p align="center">
  <a href="https://github.com/Dan178A/bridgemind/actions/workflows/ci.yml"><img src="https://github.com/Dan178A/bridgemind/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/license-MIT-22D3EE?style=flat-square" alt="MIT License" /></a>
  <img src="https://img.shields.io/badge/FastAPI-Python_3.12-22D3EE?style=flat-square&logo=fastapi&logoColor=0A0907" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Qdrant-Vector_RAG-0D161A?style=flat-square&logo=qdrant&logoColor=22D3EE" alt="Qdrant" />
  <img src="https://img.shields.io/badge/PostgreSQL_17-RLS_%2B_RPC-0D161A?style=flat-square&logo=postgresql&logoColor=22D3EE" alt="Postgres" />
  <img src="https://img.shields.io/badge/React_19-Widget-0D161A?style=flat-square&logo=react&logoColor=22D3EE" alt="React" />
</p>

<p align="center"><strong>El LLM nunca escribe SQL libre.</strong> Las preguntas en lenguaje natural se convierten en llamadas RPC de PostgreSQL con lista blanca bajo RLS forzada, o en fragmentos documentales con citas de página exactas desde Qdrant.</p>

<p align="center"><a href="README.md">English</a></p>

---

## ¿Qué es BridgeMind?

Las empresas quieren consultar sus bases de datos y manuales internos en lenguaje natural, pero permitir que un LLM escriba SQL libre abre la puerta a inyecciones, errores de esquema y fugas de datos entre clientes o departamentos.

**BridgeMind** es un *router de intenciones*: separa las preguntas documentales (RAG en Qdrant con citas de página verificables) de las consultas estructuradas, que se ejecutan **únicamente a través de funciones RPC pre-autorizadas** en PostgreSQL bajo el contexto de sesión del usuario. Las consultas estructuradas nunca contienen SQL escrito por un modelo: el planificador elige una intención y, como mucho, argumentos tipados que el servidor valida contra una lista blanca cerrada.

> **Qué es real hoy.** Esta versión incluye un núcleo completamente determinista: router léxico de intenciones, embeddings por feature hashing (256-d, sin descargar modelos) y narración extractiva. **No requiere ni incluye un LLM externo**. Es una ventaja — pruebas reproducibles, coste cero de inferencia, funciona sin red — y el despachador con lista blanca es la frontera donde encaja después un planificador LLM opcional (ver [Roadmap](#roadmap)).

## ¿Por qué BridgeMind?

| | Agente text-to-SQL típico | BridgeMind |
| --- | --- | --- |
| El LLM genera SQL | Sí — una inyección de prompt puede llegar a la base | **No** — solo funciones `assistant.rpc_*` de la lista blanca con parámetros vinculados |
| Aislamiento entre organizaciones | Lo que haga el prompt o el ORM | **RLS forzada** sobre el `org_id` del token y `set_config(..., is_local)` por transacción |
| Respuestas documentales | Texto libre, fuentes opcionales | **Citas de página** (`document_id` + página exacta) con umbral de relevancia |
| Funciona sin LLM / sin red | No | **Sí** — determinista por defecto |
| Identidad desde el cuerpo | A menudo se acepta | **Rechazada con 422**; la identidad sale solo del token firmado |

## Arquitectura

```mermaid
flowchart TD
  W[Widget React 19] -->|POST /v1/chat + token Bearer| API[FastAPI]
  API --> AUTH[Identidad de sesión desde token HS256]
  AUTH --> RTR{Router de intenciones\ndirect · clarify · rag · rpc_query}
  RTR -->|direct / clarify| API
  RTR -->|rag| Q[(Qdrant\nfiltro org_id + puntuación mínima)]
  RTR -->|rpc_query| DISP[Despachador RPC\nlista blanca cerrada + Pydantic estricto]
  DISP -->|set_config local\nuna transacción por llamada| PG[(PostgreSQL 17\nRLS forzada + assistant.rpc_*)]
  Q --> SYN[Narración extractiva\ncitas: document_id + página]
  PG --> SYN
  SYN --> W
```

Más detalle en [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

### Capacidades

- **Router determinista** (`direct | clarify | rag | rpc_query`), sin red ni modelo externo; si la consulta mezcla datos y documentos, pide aclaración.
- **Zero-SQL libre:** toda consulta estructurada pasa por `app/rpc_dispatcher.py` — lista blanca cerrada, nombre de función usado solo como clave de diccionario, argumentos Pydantic estrictos (`extra="forbid"`).
- **Identidad en servidor:** `user_id` y `org_id` salen solo del token firmado (HS256, `SESSION_SECRET`); los cuerpos de la API rechazan esos campos con `422`.
- **Aislamiento de conexión:** cada llamada RPC usa una transacción propia con `set_config(..., is_local => true)` y `statement_timeout`; el contexto no se filtra entre usuarios concurrentes del pool.
- **RLS real en PostgreSQL 17:** `ops.work_order` con `ENABLE` + `FORCE ROW LEVEL SECURITY`, política sobre `app.current_org_id`, rol `bridge_app` con `NOSUPERUSER NOBYPASSRLS` y permisos mínimos.
- **RAG con citas verificables:** ingesta por páginas, payload con `org_id` + `document_id` + `page`, `point_id` por organización, umbral de relevancia y limpieza de fragmentos obsoletos al re-ingestar.
- **Embeddings deterministas** por feature hashing (256-d, normalizados L2); sin descargar modelos.
- **Widget React 19 embebible:** historial, indicador de modo, citas clicables/estáticas, tarjetas de métricas, reintento tras fallo, `conversation_id` y accesibilidad de región viva.

---

## Inicio rápido

Requisitos: Docker, Python 3.12+, [uv](https://docs.astral.sh/uv/), Node 24 y pnpm 9.

### Un solo comando (recomendado)

```bash
# bash / WSL / macOS / Linux
bash scripts/demo.sh

# Windows PowerShell
.\scripts\demo.ps1
```

El script copia `.env.example` a `.env` (valores de desarrollo que funcionan tal cual), levanta PostgreSQL 17, Qdrant y la API en contenedores, emite un token de sesión para la organización de ejemplo, ingesta un manual de muestra y arranca el widget en <http://localhost:3105>.

Prueba en el widget:

- `¿Cuántas órdenes hay por estado?` → modo **Datos**, tarjetas de métricas
- `Lista las últimas 5 órdenes abiertas` → modo **Datos**, lista
- `¿Qué dice el manual sobre el panel eléctrico?` → modo **Documentos**, cita `manual-bomba · p. 2`
- `Necesito información` → modo **Aclaración**

### Pasos manuales

```bash
# 1. Configuración local (los valores de desarrollo funcionan tal cual)
cp .env.example .env

# 2. Levantar PostgreSQL 17, Qdrant y la API (puertos loopback 5433, 6333, 8185)
docker compose up -d --build --wait

# 3. Dependencias de la API, rol y esquema (idempotente)
cd app
uv sync
uv run python -m db_bootstrap

# 4. Emitir un token de sesión para una organización de ejemplo
uv run python -m cli issue-token --user ana@example.test \
  --org 11111111-1111-4111-8111-111111111111

# 5. Ingestar el manual de ejemplo (para el RAG)
curl -s http://localhost:8185/v1/documents \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"document_id":"manual-bomba","pages":[{"page":1,"text":"Manual de mantenimiento de la bomba de agua. La revisión mensual del filtro evita paradas no planificadas."},{"page":2,"text":"Procedimiento de seguridad del panel eléctrico. Antes de abrir el panel, desconecta la alimentación y verifica la ausencia de tensión."}]}'

# 6. Arrancar el widget (en otra terminal, desde la raíz del repo)
cd widget
pnpm install
VITE_API_BASE_URL=http://localhost:8185 VITE_SESSION_TOKEN="<token>" pnpm dev
# PowerShell: crea widget/.env.local con esas dos líneas y ejecuta `pnpm dev`
```

Widget de demo: <http://localhost:3105>. Documentación interactiva de la API: <http://localhost:8185/docs>.

> Para ejecutar la API en el host en lugar de en un contenedor: `docker compose up -d postgres qdrant` y después `cd app && uv run uvicorn main:app --port 8185`. Los valores por defecto de `.env` ya apuntan a `localhost:5433` / `localhost:6333`.
>
> Los scripts de `docker/postgres-init/` solo se ejecutan con el volumen vacío. Tras cambiar `sql/*.sql`, ejecuta `cd app && uv run python -m db_bootstrap` o `docker compose down -v && docker compose up -d`.

---

## API

Todas las rutas `/v1` requieren `Authorization: Bearer <token>`. Sin `SESSION_SECRET` válido fallan cerradas con `503`.

| Método | Ruta | Descripción |
| --- | --- | --- |
| `GET` | `/health` | Estado y componentes configurados (`session`, `database`, `qdrant`). |
| `POST` | `/v1/chat` | `{ "message": "...", "conversation_id"?: "..." }` → `{ mode, reply, citations, metrics, conversation_id }`. |
| `POST` | `/v1/documents` | Ingesta por páginas: `{ document_id, pages: [{ page, text }] }`. |
| `POST` | `/v1/documents/pdf` | Ingesta multipart (`file`, `document_id`) con extracción de texto PDF. |

Ejemplo de consulta estructurada:

```bash
curl -s http://localhost:8185/v1/chat \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"message":"¿Cuántas órdenes hay por estado?"}' | python -m json.tool
```

```json
{
  "mode": "rpc_query",
  "reply": "Hay 3 órdenes abiertas, 1 orden en curso y 2 órdenes cerradas.",
  "citations": [],
  "metrics": [
    { "label": "Abiertas", "value": "3", "detail": null },
    { "label": "En curso", "value": "1", "detail": null },
    { "label": "Cerradas", "value": "2", "detail": null }
  ],
  "conversation_id": null
}
```

Una pregunta documental (`"¿Qué dice el manual sobre el panel eléctrico?"`) devuelve `mode: "rag"` y `citations` con `document_id`, `page`, `score` y `snippet`.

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
5. **RAG filtrado:** `KnowledgeBase.search` exige `org_id` y aplica un `Filter` obligatorio; los `point_id` incluyen `org_id`; se descartan resultados por debajo de `MIN_SEARCH_SCORE` (0.3) y se revalida el `org_id` del payload tras recuperar.
6. **Ingesta acotada:** la ingesta JSON y PDF aplica topes de páginas, caracteres por página y totales; los cuerpos por encima del límite reciben `413` antes de parsearse; los PDF deben empezar por `%PDF-` y se procesan fuera del event loop.
7. **Tokens:** HS256 con `SESSION_SECRET` de al menos 32 caracteres; vigencia configurable; claims obligatorios (`exp`, `nbf`, `sub`, `org_id`). Los valores `CHANGE_ME` se rechazan al arrancar.
8. **Puertos locales:** `docker-compose.yml` publica PostgreSQL, Qdrant y la API solo en `127.0.0.1`.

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

```bash
cd app

# Lint, formato y typecheck
uv run ruff check .
uv run ruff format --check .
uv run pyright

# Tests unitarios (los de integración se omiten de forma visible sin las variables)
uv run pytest -ra

# Tests de integración contra PostgreSQL 17 y Qdrant reales
export BRIDEMIND_TEST_ADMIN_URL="postgresql://bridge_owner:<POSTGRES_PASSWORD>@localhost:5433/bridgemind"
export BRIDEMIND_TEST_APP_URL="postgresql://bridge_app:<DB_PASSWORD>@localhost:5433/bridgemind"
export QDRANT_URL="http://localhost:6333"
uv run pytest -ra
```

> `pytest` lee solo variables de entorno del proceso, no el `.env` raíz: expórtalas en tu shell (PowerShell: `$env:BRIDEMIND_TEST_ADMIN_URL="..."`) o ejecuta antes el script de demo y usa los valores de `.env`.

La suite cubre, entre otros: clasificación del router (incluido `clarify`, «últimas N órdenes» y resúmenes multi-estado), función desconocida, argumentos extra, tipos incorrectos, inyección rechazada, identidad imposible desde el cuerpo, aislamiento RLS entre Alfa y Beta, concurrencia de pool sin fugas, aislamiento RAG por organización, mismo `document_id` en dos organizaciones sin colisión, limpieza de fragmentos obsoletos al re-ingestar, umbral de relevancia, citas con documento y página, y extracción PDF.

```bash
cd widget
pnpm lint
pnpm typecheck
pnpm test
pnpm build
```

### Integración continua

`.github/workflows/ci.yml` define dos jobs en `ubuntu-latest`:

- **api:** `uv sync --frozen`, `ruff`, `pyright` y `pytest` con servicios `postgres:17-alpine` y `qdrant/qdrant:v1.21.0`; antes de los tests crea `bridge_app` y aplica `sql/*.sql`.
- **widget:** `pnpm install --frozen-lockfile`, lint, typecheck, tests y build.

---

## Configuración

Todas las variables se leen de `.env` o del entorno. `.env.example` trae valores de **desarrollo** que funcionan tal cual; reemplázalos en cualquier despliegue compartido o de producción.

| Variable | Descripción |
| --- | --- |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_PORT` | Credenciales y puerto del contenedor de PostgreSQL (5433 en el host). |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` | Conexión de la API con el rol `bridge_app`. `DB_PASSWORD` debe coincidir con la contraseña que usa compose para crear el rol. |
| `DB_URL` | Cadena completa; tiene prioridad sobre las cinco anteriores. |
| `QDRANT_URL`, `QDRANT_API_KEY`, `QDRANT_COLLECTION`, `QDRANT_PORT` | Con Qdrant en 6333; `QDRANT_URL` vacío desactiva el RAG. |
| `SESSION_SECRET` | Secreto HS256 de al menos 32 caracteres. Sin él, `/v1` responde `503`; un valor corto o `CHANGE_ME` falla al arrancar. |
| `SESSION_TTL_HOURS` | Vigencia de los tokens emitidos por `python -m cli issue-token`. |
| `CORS_ALLOW_ORIGINS` | Orígenes del widget separados por comas (vacío = sin CORS). |
| `BRIDGE_APP_PASSWORD`, `POSTGRES_HOST`, `BRIDEMIND_ADMIN_URL` | Overrides opcionales que lee `python -m db_bootstrap`. |
| `BRIDEMIND_TEST_ADMIN_URL`, `BRIDEMIND_TEST_APP_URL` | Solo tests de integración: rol administrador y rol de aplicación. |
| `VITE_API_BASE_URL`, `VITE_SESSION_TOKEN` | Widget (`widget/.env.local` o entorno del proceso; Vite no lee el `.env` raíz). |

---

## Supuestos y limitaciones

- El router y la síntesis son **deterministas y extractivos**: no hay dependencia de un proveedor de IA ni de red. Las respuestas RAG citan fragmentos literales; un planificador LLM opcional está en el roadmap.
- Los embeddings son *feature hashing* léxico, no semántico: sirven para demostrar el flujo completo sin descargar modelos; un despliegue real puede sustituirlos por un modelo de embeddings manteniendo el mismo contrato.
- La extracción PDF lee texto embebido; no hace OCR de documentos escaneados.
- La emisión de tokens es responsabilidad de un emisor de confianza (`python -m cli` o un servicio de sesiones); el proyecto no incluye registro de usuarios ni proveedor de identidad.
- Los tokens de sesión no se pueden revocar individualmente; usa vigencias cortas en producción y termina TLS delante de la API.
- La colección de Qdrant se crea de forma perezosa en la primera ingesta o búsqueda.

---

## Roadmap

- [ ] Planificador LLM opcional (`IntentPlanner`: OpenAI / Anthropic / Ollama) que solo devuelva `{mode, function, arguments}` validado por el mismo despachador
- [ ] Suite/benchmark de prompt injection frente a un baseline text-to-SQL ingenuo
- [ ] Embeddings semánticos tras el contrato actual de `KnowledgeBase`
- [ ] Reglas del router en inglés e i18n del widget por props
- [ ] Más funciones RPC de la lista blanca y una segunda tabla de demo
- [ ] Log de auditoría de accesos RPC/RAG
- [ ] Demo alojada y paquete npm del widget

¿Tienes una idea? Abre una [discusión](https://github.com/Dan178A/bridgemind/discussions) o un issue — los issues para empezar están etiquetados `good first issue`.

---

## Contribuir

Lee [CONTRIBUTING.md](CONTRIBUTING.md) y [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md). Para problemas de seguridad: sigue [SECURITY.md](SECURITY.md) (reporte privado, no issues públicos).

## Licencia

[MIT](LICENSE)
