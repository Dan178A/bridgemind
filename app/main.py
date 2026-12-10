"""API HTTP de BridgeMind.

Resuelve la identidad de sesión en servidor (token firmado), enruta cada
mensaje con el router determinista y ejecuta solo las funciones RPC de la
lista blanca o búsquedas filtradas por organización en Qdrant. Los modelos de
petición prohíben campos extra: `user_id` y `org_id` nunca se aceptan desde el
cuerpo ni desde los argumentos del modelo.
"""

from __future__ import annotations

import io
import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field

from config import Settings
from identity import (
    IdentityNotConfiguredError,
    InvalidSessionError,
    SessionIdentity,
    SessionManager,
)
from intent_router import IntentRouter, Mode
from knowledge import (
    InvalidDocumentError,
    KnowledgeBase,
    KnowledgeUnavailableError,
    MissingOrganizationError,
    Page,
)
from narration import narrate_documents, narrate_rpc
from rpc_dispatcher import (
    InvalidRpcArgumentsError,
    RpcDispatcher,
    RpcExecutionError,
    RpcUnavailableError,
)

SERVICE_NAME = "bridgemind-api"
SERVICE_VERSION = "0.3.0"
MAX_PDF_BYTES = 20 * 1024 * 1024
DOCUMENT_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$"

logger = logging.getLogger("bridgemind.api")


# ---------------------------------------------------------------------------
# Modelos HTTP
# ---------------------------------------------------------------------------


class ChatRequest(BaseModel):
    """Petición de chat: sin identidad ni organización (salen del token)."""

    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    message: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = Field(default=None, max_length=128)


class Citation(BaseModel):
    """Cita verificable de un fragmento documental."""

    document_id: str
    page: int = Field(ge=1)
    score: float
    snippet: str


class Metric(BaseModel):
    """Tarjeta de métrica estructurada para el widget."""

    label: str
    value: str
    detail: str | None = None


class ChatResponse(BaseModel):
    """Respuesta única para los cuatro modos del router."""

    mode: Mode
    reply: str
    citations: list[Citation] = Field(default_factory=list)
    metrics: list[Metric] = Field(default_factory=list)
    conversation_id: str | None = None


class DocumentPage(BaseModel):
    """Página con texto ya extraído."""

    model_config = ConfigDict(extra="forbid", strict=True)

    page: int = Field(ge=1, le=100_000)
    text: str = Field(min_length=1, max_length=200_000)


class DocumentIngestRequest(BaseModel):
    """Ingesta por páginas; la organización sale de la sesión, no del cuerpo."""

    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    document_id: str = Field(pattern=DOCUMENT_ID_PATTERN)
    pages: list[DocumentPage] = Field(min_length=1, max_length=500)


class DocumentIngestResponse(BaseModel):
    """Resultado de una ingesta aceptada."""

    document_id: str
    pages: int
    chunks: int
    collection: str


class HealthResponse(BaseModel):
    """Estado de configuración de los componentes."""

    status: Literal["ok"] = "ok"
    service: str = SERVICE_NAME
    version: str = SERVICE_VERSION
    components: dict[str, str]


# ---------------------------------------------------------------------------
# Servicios y dependencias
# ---------------------------------------------------------------------------


@dataclass
class AppServices:
    """Servicios vivos de la aplicación, creados en el ciclo de vida."""

    settings: Settings
    sessions: SessionManager
    router: IntentRouter
    dispatcher: RpcDispatcher | None
    knowledge: KnowledgeBase | None


def get_services(request: Request) -> AppServices:
    services = getattr(request.app.state, "services", None)
    if not isinstance(services, AppServices):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="servicios de la API no inicializados",
        )
    return services


def get_identity(
    services: Annotated[AppServices, Depends(get_services)],
    authorization: Annotated[str | None, Header()] = None,
) -> SessionIdentity:
    """Verifica el token Bearer; sin secreto configurado falla cerrado con 503."""
    if services.sessions.secret is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="SESSION_SECRET no está configurado",
        )
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="falta el token de sesión",
            headers={"WWW-Authenticate": "Bearer"},
        )
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="esquema de autorización no válido",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        return services.sessions.verify(token.strip())
    except IdentityNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="SESSION_SECRET no está configurado",
        ) from exc
    except InvalidSessionError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="token de sesión inválido o expirado",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


# ---------------------------------------------------------------------------
# Aplicación
# ---------------------------------------------------------------------------


def create_app(settings: Settings | None = None) -> FastAPI:
    """Fábrica de la aplicación; los tests inyectan una configuración aislada."""
    resolved = settings if settings is not None else Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        dispatcher: RpcDispatcher | None = None
        if resolved.db_configured:
            dispatcher = RpcDispatcher(resolved.db_conninfo())
            dispatcher.start()
        knowledge: KnowledgeBase | None = None
        if resolved.qdrant_configured and resolved.qdrant_url is not None:
            knowledge = KnowledgeBase(
                url=resolved.qdrant_url,
                collection=resolved.qdrant_collection,
                api_key=(
                    None
                    if resolved.qdrant_api_key is None
                    else resolved.qdrant_api_key.get_secret_value()
                ),
            )
        app.state.services = AppServices(
            settings=resolved,
            sessions=SessionManager.from_settings(resolved),
            router=IntentRouter(),
            dispatcher=dispatcher,
            knowledge=knowledge,
        )
        try:
            yield
        finally:
            if dispatcher is not None:
                dispatcher.close()
            if knowledge is not None:
                knowledge.close()

    app = FastAPI(
        title="BridgeMind API",
        version=SERVICE_VERSION,
        summary="Copiloto seguro: router de intenciones, RLS y RAG con citas.",
        lifespan=lifespan,
    )
    if resolved.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=resolved.cors_origins,
            allow_methods=["GET", "POST"],
            allow_headers=["Authorization", "Content-Type"],
        )

    @app.get("/health", response_model=HealthResponse)
    def health(services: Annotated[AppServices, Depends(get_services)]) -> HealthResponse:
        return HealthResponse(
            components={
                "session": "configured" if services.sessions.secret else "unconfigured",
                "database": "configured" if services.dispatcher else "unconfigured",
                "qdrant": "configured" if services.knowledge else "unconfigured",
            }
        )

    @app.post("/v1/chat", response_model=ChatResponse)
    def chat(
        payload: ChatRequest,
        identity: Annotated[SessionIdentity, Depends(get_identity)],
        services: Annotated[AppServices, Depends(get_services)],
    ) -> ChatResponse:
        route = services.router.route(payload.message)

        if route.mode == "direct":
            return ChatResponse(
                mode="direct",
                reply=route.reply or "Estoy aquí para ayudarte.",
                conversation_id=payload.conversation_id,
            )

        if route.mode == "clarify":
            return ChatResponse(
                mode="clarify",
                reply=route.reply or "¿Puedes concretar tu pregunta?",
                conversation_id=payload.conversation_id,
            )

        if route.mode == "rpc_query":
            invocation = route.rpc
            if invocation is None:
                return ChatResponse(
                    mode="clarify",
                    reply="¿Quieres un resumen por estado o una lista de las más recientes?",
                    conversation_id=payload.conversation_id,
                )
            if services.dispatcher is None:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="PostgreSQL no está configurado",
                )
            try:
                result = services.dispatcher.call(
                    invocation.function,
                    dict(invocation.arguments),
                    identity,
                )
            except InvalidRpcArgumentsError as exc:
                logger.warning("argumentos RPC inválidos planificados: %s", exc.function)
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="el plan de consulta generado no es válido",
                ) from exc
            except RpcUnavailableError as exc:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="base de datos no disponible",
                ) from exc
            except RpcExecutionError as exc:
                logger.warning("fallo RPC %s sqlstate=%s", exc.function, exc.sqlstate)
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="la consulta estructurada falló",
                ) from exc
            narration = narrate_rpc(result.function, result.value, invocation.focus_status)
            return ChatResponse(
                mode="rpc_query",
                reply=narration.reply,
                citations=[
                    Citation(
                        document_id=item.document_id,
                        page=item.page,
                        score=item.score,
                        snippet=item.snippet,
                    )
                    for item in narration.citations
                ],
                metrics=[
                    Metric(label=item.label, value=item.value, detail=item.detail)
                    for item in narration.metrics
                ],
                conversation_id=payload.conversation_id,
            )

        # RAG
        if services.knowledge is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Qdrant no está configurado",
            )
        try:
            chunks = services.knowledge.search(identity.org_id, payload.message)
        except MissingOrganizationError as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="la sesión no tiene organización",
            ) from exc
        except KnowledgeUnavailableError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Qdrant no está disponible",
            ) from exc
        narration = narrate_documents(payload.message, chunks)
        return ChatResponse(
            mode="rag",
            reply=narration.reply,
            citations=[
                Citation(
                    document_id=item.document_id,
                    page=item.page,
                    score=item.score,
                    snippet=item.snippet,
                )
                for item in narration.citations
            ],
            metrics=[
                Metric(label=item.label, value=item.value, detail=item.detail)
                for item in narration.metrics
            ],
            conversation_id=payload.conversation_id,
        )

    @app.post(
        "/v1/documents", status_code=status.HTTP_201_CREATED, response_model=DocumentIngestResponse
    )
    def ingest_document(
        payload: DocumentIngestRequest,
        identity: Annotated[SessionIdentity, Depends(get_identity)],
        services: Annotated[AppServices, Depends(get_services)],
    ) -> DocumentIngestResponse:
        knowledge = services.knowledge
        if knowledge is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Qdrant no está configurado",
            )
        pages = [Page(number=item.page, text=item.text) for item in payload.pages]
        try:
            result = knowledge.ingest_pages(identity.org_id, payload.document_id, pages)
        except MissingOrganizationError as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="la sesión no tiene organización",
            ) from exc
        except InvalidDocumentError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(exc),
            ) from exc
        except KnowledgeUnavailableError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Qdrant no está disponible",
            ) from exc
        return DocumentIngestResponse(
            document_id=result.document_id,
            pages=result.pages,
            chunks=result.chunks,
            collection=result.collection,
        )

    @app.post(
        "/v1/documents/pdf",
        status_code=status.HTTP_201_CREATED,
        response_model=DocumentIngestResponse,
    )
    async def ingest_pdf(
        document_id: Annotated[str, Form(pattern=DOCUMENT_ID_PATTERN)],
        file: Annotated[UploadFile, File()],
        identity: Annotated[SessionIdentity, Depends(get_identity)],
        services: Annotated[AppServices, Depends(get_services)],
    ) -> DocumentIngestResponse:
        knowledge = services.knowledge
        if knowledge is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Qdrant no está configurado",
            )
        content_type = (file.content_type or "").lower()
        filename = (file.filename or "").lower()
        if content_type != "application/pdf" and not filename.endswith(".pdf"):
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail="se esperaba un archivo PDF",
            )
        contents = await file.read(MAX_PDF_BYTES + 1)
        if len(contents) > MAX_PDF_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="el PDF supera el límite de 20 MB",
            )

        pages = _extract_pdf_pages(contents)
        try:
            result = knowledge.ingest_pages(identity.org_id, document_id, pages)
        except MissingOrganizationError as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="la sesión no tiene organización",
            ) from exc
        except InvalidDocumentError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(exc),
            ) from exc
        except KnowledgeUnavailableError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Qdrant no está disponible",
            ) from exc
        return DocumentIngestResponse(
            document_id=result.document_id,
            pages=result.pages,
            chunks=result.chunks,
            collection=result.collection,
        )

    return app


def _extract_pdf_pages(contents: bytes) -> list[Page]:
    """Extrae texto por página; el soporte PDF es opcional pero probado."""
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - dependencia incluida en pyproject
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="la extracción PDF no está instalada en este despliegue",
        ) from exc
    try:
        reader = PdfReader(io.BytesIO(contents))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="el PDF está cifrado y no se puede leer",
                ) from exc
        pages = [
            Page(number=index, text=(pdf_page.extract_text() or ""))
            for index, pdf_page in enumerate(reader.pages, start=1)
        ]
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="el PDF no se pudo interpretar",
        ) from exc
    pages = [page for page in pages if page.text.strip()]
    if not pages:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="el PDF no contiene texto extraíble",
        )
    return pages


app = create_app()
