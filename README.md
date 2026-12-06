<p align="center">
  <img src="./assets/banner.svg" alt="BridgeMind Banner" width="100%" />
</p>

<p align="center">
  <img src="https://img.shields.io/badge/FastAPI-Python_3.12-22D3EE?style=flat-square&logo=fastapi&logoColor=0A0907" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Qdrant-Vector_RAG-0D161A?style=flat-square&logo=qdrant&logoColor=22D3EE" alt="Qdrant" />
  <img src="https://img.shields.io/badge/PostgreSQL-RPC_Whitelist-0D161A?style=flat-square&logo=postgresql&logoColor=22D3EE" alt="Postgres" />
  <img src="https://img.shields.io/badge/React-19_Widget-0D161A?style=flat-square&logo=react&logoColor=22D3EE" alt="React" />
</p>

---

### El problema
Las empresas quieren consultar sus bases de datos y manuales internos en lenguaje natural, pero permitir que un LLM escriba SQL libre abre la puerta a inyecciones, errores de esquema y fugas de datos entre clientes o departamentos.

### Qué resuelve BridgeMind
**BridgeMind** actúa como un **router de intenciones seguro**: separa las preguntas documentales (RAG en Qdrant con citas de página verificables) de las consultas estructuradas, que se ejecutan únicamente a través de **funciones RPC pre-autorizadas** en PostgreSQL bajo el contexto de sesión del usuario.

---

## Arquitectura

```mermaid
flowchart TD
  W[Widget React] -->|POST /v1/chat| API[FastAPI Router]
  API --> RTR{Intent Router}
  RTR -->|rag| Q[(Qdrant por org_id)]
  RTR -->|rpc_query| DISP[RPC Dispatcher + Pydantic Whitelist]
  DISP -->|SET LOCAL app.current_user_id| PG[(PostgreSQL 17 - rpc_*)]
  Q --> SYN[Síntesis con citas]
  PG --> SYN
  SYN --> W
```

### Capacidades clave
- **Zero-SQL del LLM:** El modelo solo elige una intención y parámetros validados con Pydantic v2.
- **Identidad en servidor:** `user_id` y `org_id` provienen de la sesión autenticada, nunca del prompt.
- **RAG con trazabilidad:** Cada respuesta documental incluye documento fuente y página recuperada.

---

## Estructura del proyecto

```text
bridgemind/
├─ app/                  # Router FastAPI, despachador RPC y cliente Qdrant
├─ sql/                  # Funciones rpc_* con RLS en PostgreSQL 17
├─ widget/               # Chat embebible en React 19 + TypeScript
├─ assets/               # Identidad visual
└─ docker-compose.yml    # PostgreSQL 17 + Qdrant
```

## Inicio rápido

```bash
# 1. Levantar Postgres + Qdrant
docker compose up -d

# 2. Iniciar API FastAPI
cd app && uvicorn main:app --reload --port 8000

# 3. Iniciar Widget React
cd widget && pnpm install && pnpm dev
```
