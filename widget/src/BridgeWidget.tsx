import { useEffect, useId, useRef, useState } from "react";
import type { FormEvent } from "react";

import { sendChat } from "./api";
import type { BridgeWidgetProps, ChatMessage, ChatMode } from "./types";

const MODE_LABELS: Record<ChatMode, string> = {
  direct: "Directo",
  clarify: "Aclaración",
  rag: "Documentos",
  rpc_query: "Datos",
};

const NETWORK_ERROR_MESSAGE =
  "No se pudo conectar con el servicio. Revisa tu conexión e inténtalo de nuevo.";

function createConversationId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `conv-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

/**
 * Chat embebible: historial local, indicador de modo, citas clicables y
 * tarjetas de métricas. La identidad viaja en el token; el widget nunca la
 * envía en el cuerpo de la petición.
 */
export function BridgeWidget({
  apiBaseUrl,
  token,
  title = "BridgeMind",
  subtitle = "Consultas seguras sobre tus datos y documentos",
  placeholder = "Escribe tu pregunta…",
  initialMessages = [],
  conversationId: initialConversationId = null,
  onCitationClick,
  fetcher,
}: BridgeWidgetProps) {
  const inputId = useId();
  const listRef = useRef<HTMLOListElement>(null);
  const messageSeq = useRef(0);
  const [messages, setMessages] = useState<ChatMessage[]>(initialMessages);
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [conversationId, setConversationId] = useState<string | null>(initialConversationId);

  function nextMessageId(): string {
    messageSeq.current += 1;
    return `bm-message-${messageSeq.current}`;
  }

  useEffect(() => {
    const list = listRef.current;
    if (list) {
      list.scrollTop = list.scrollHeight;
    }
  }, [messages, pending]);

  async function requestReply(text: string, userMessageId: string) {
    setPending(true);
    setError(null);
    setMessages((current) =>
      current.map((message) =>
        message.id === userMessageId ? { ...message, failed: false } : message,
      ),
    );
    const activeConversationId = conversationId ?? createConversationId();
    if (!conversationId) {
      setConversationId(activeConversationId);
    }
    try {
      const response = await sendChat({
        apiBaseUrl,
        token,
        message: text,
        conversationId: activeConversationId,
        fetcher,
      });
      if (response.conversation_id) {
        setConversationId(response.conversation_id);
      }
      setMessages((current) => [
        ...current,
        {
          id: nextMessageId(),
          role: "assistant",
          text: response.reply,
          mode: response.mode,
          citations: response.citations,
          metrics: response.metrics,
        },
      ]);
    } catch (failure) {
      setMessages((current) =>
        current.map((message) =>
          message.id === userMessageId ? { ...message, failed: true } : message,
        ),
      );
      setError(
        failure instanceof TypeError
          ? NETWORK_ERROR_MESSAGE
          : failure instanceof Error
            ? failure.message
            : "No se pudo obtener respuesta del servicio",
      );
    } finally {
      setPending(false);
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = draft.trim();
    if (!text || pending) {
      return;
    }
    const userMessageId = nextMessageId();
    setMessages((current) => [
      ...current,
      { id: userMessageId, role: "user", text },
    ]);
    setDraft("");
    await requestReply(text, userMessageId);
  }

  return (
    <section className="bm-widget" aria-label={title}>
      <header className="bm-header">
        <div>
          <h2 className="bm-title">{title}</h2>
          <p className="bm-subtitle">{subtitle}</p>
        </div>
        <span className="bm-status" aria-hidden="true" />
      </header>

      <ol
        ref={listRef}
        className="bm-messages"
        role="log"
        aria-live="polite"
        aria-relevant="additions"
        aria-busy={pending}
        aria-label="Historial de la conversación"
      >
        {messages.length === 0 && (
          <li className="bm-empty">Haz una pregunta para empezar.</li>
        )}
        {messages.map((message) => (
          <li
            key={message.id}
            className={`bm-message bm-message--${message.role}${
              message.failed ? " bm-message--failed" : ""
            }`}
          >
            {message.role === "assistant" && message.mode && (
              <span className="bm-mode" data-testid="mode-badge">
                {MODE_LABELS[message.mode]}
              </span>
            )}
            <p className="bm-text">{message.text}</p>

            {message.role === "user" && message.failed && (
              <button
                type="button"
                className="bm-retry"
                onClick={() => void requestReply(message.text, message.id)}
                disabled={pending}
              >
                Reintentar
              </button>
            )}

            {message.citations && message.citations.length > 0 && (
              <>
                <ul className="bm-citations" aria-label="Citas">
                  {message.citations.map((citation, index) => (
                    <li key={`${citation.document_id}-${citation.page}-${index}`}>
                      {onCitationClick ? (
                        <button
                          type="button"
                          className="bm-citation"
                          aria-label={`Ver cita ${citation.document_id}, página ${citation.page}`}
                          title={citation.snippet}
                          onClick={() => onCitationClick(citation)}
                        >
                          {citation.document_id} · p. {citation.page}
                        </button>
                      ) : (
                        <span
                          className="bm-citation bm-citation--static"
                          title={citation.snippet}
                        >
                          {citation.document_id} · p. {citation.page}
                        </span>
                      )}
                    </li>
                  ))}
                </ul>
                {message.citations[0]?.snippet && (
                  <p className="bm-snippet">{message.citations[0].snippet}</p>
                )}
              </>
            )}

            {message.metrics && message.metrics.length > 0 && (
              <ul className="bm-metrics" aria-label="Métricas">
                {message.metrics.map((metric, index) => (
                  <li className="bm-metric" key={`${metric.label}-${index}`}>
                    <span className="bm-metric__label">{metric.label}</span>
                    <strong className="bm-metric__value">{metric.value}</strong>
                    {metric.detail && (
                      <small className="bm-metric__detail">{metric.detail}</small>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ol>

      <span className="bm-visually-hidden" role="status">
        {pending ? "Enviando mensaje…" : ""}
      </span>

      {error && (
        <p className="bm-error" role="alert">
          {error}
        </p>
      )}

      <form className="bm-form" onSubmit={handleSubmit}>
        <label className="bm-visually-hidden" htmlFor={inputId}>
          Pregunta
        </label>
        <input
          id={inputId}
          className="bm-input"
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          placeholder={placeholder}
          autoComplete="off"
          maxLength={4000}
        />
        <button
          type="submit"
          className="bm-send"
          disabled={pending || draft.trim() === ""}
        >
          {pending ? "Enviando…" : "Enviar"}
        </button>
      </form>
    </section>
  );
}
