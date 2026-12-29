/** Contrato HTTP de la API de BridgeMind (mantener en sintonía con `app/main.py`). */

export type ChatMode = "direct" | "clarify" | "rag" | "rpc_query";

export interface Citation {
  document_id: string;
  page: number;
  score: number;
  snippet: string;
}

export interface Metric {
  label: string;
  value: string;
  detail?: string | null;
}

export interface ChatResponse {
  mode: ChatMode;
  reply: string;
  citations: Citation[];
  metrics: Metric[];
  conversation_id?: string | null;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  text: string;
  mode?: ChatMode;
  citations?: Citation[];
  metrics?: Metric[];
  /** Mensaje de usuario cuya petición falló; se puede reintentar. */
  failed?: boolean;
}

export interface BridgeWidgetProps {
  /** URL base de la API, por ejemplo `http://localhost:8185`. */
  apiBaseUrl: string;
  /** Token de sesión emitido por el backend; nunca se pide al usuario final. */
  token: string;
  title?: string;
  subtitle?: string;
  placeholder?: string;
  initialMessages?: ChatMessage[];
  /** Identificador de conversación inicial; si falta se genera uno en el primer envío. */
  conversationId?: string | null;
  onCitationClick?: (citation: Citation) => void;
  /** Inyectable en pruebas; por defecto usa `fetch` global. */
  fetcher?: typeof fetch | undefined;
}
