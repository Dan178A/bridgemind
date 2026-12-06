from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="BridgeMind API", version="0.1.0")


class ChatRequest(BaseModel):
    message: str
    conversation_id: str | None = None


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "bridgemind-api"}


@app.post("/v1/chat")
def chat(req: ChatRequest) -> dict[str, str]:
    # TODO: Conectar intent_router -> (rag_qdrant | rpc_dispatcher)
    return {"mode": "stub", "reply": f"Recibido: {req.message}"}
