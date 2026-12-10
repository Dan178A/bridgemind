import type { ChatResponse } from "./types";

export class ChatApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ChatApiError";
    this.status = status;
  }
}

export interface SendChatOptions {
  apiBaseUrl: string;
  token: string;
  message: string;
  conversationId?: string | null;
  signal?: AbortSignal;
  fetcher?: typeof fetch | undefined;
}

/** Envía un mensaje al endpoint de chat y devuelve la respuesta tipada. */
export async function sendChat(options: SendChatOptions): Promise<ChatResponse> {
  const fetchImpl = options.fetcher ?? globalThis.fetch;
  const baseUrl = options.apiBaseUrl.replace(/\/+$/, "");
  const payload: { message: string; conversation_id?: string } = { message: options.message };
  if (options.conversationId) {
    payload.conversation_id = options.conversationId;
  }

  const response = await fetchImpl(`${baseUrl}/v1/chat`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${options.token}`,
    },
    body: JSON.stringify(payload),
    ...(options.signal ? { signal: options.signal } : {}),
  });

  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string" && body.detail) {
        detail = body.detail;
      }
    } catch {
      // Respuesta sin JSON: se conserva el mensaje HTTP.
    }
    throw new ChatApiError(detail, response.status);
  }

  return (await response.json()) as ChatResponse;
}
