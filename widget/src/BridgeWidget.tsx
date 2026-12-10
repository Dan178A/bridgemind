import { useId, useState } from "react";
import type { FormEvent } from "react";

import { sendChat } from "./api";
import type { BridgeWidgetProps, ChatMessage, ChatMode } from "./types";

const MODE_LABELS: Record<ChatMode, string> = {
  direct: "Directo",
  clarify: "Aclaración",
  rag: "Documentos",
  rpc_query: "Datos",
};

let messageCounter = 0;

function nextMessageId(): string {
  messageCounter += 1;
  return `bm-message-${messageCounter}`;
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
  onCitationClick,
  fetcher,
}: BridgeWidgetProps) {
  const inputId = useId();
  const [messages, setMessages] = useState<ChatMessage[]>(initialMessages);
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = draft.trim();
    if (!text || pending) {
      return;
    }
    setMessages((current) => [
      ...current,
      { id: nextMessageId(), role: "user", text },
    ]);
    setDraft("");
    setPending(true);
    setError(null);
    try {
      const response = await sendChat({ apiBaseUrl, token, message: text, fetcher });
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
      setError(
        failure instanceof Error
          ? failure.message
          : "No se pudo obtener respuesta del servicio",
      );
    } finally {
      setPending(false);
    }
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

      <ol className="bm-messages" aria-label="Historial de la conversación">
        {messages.length === 0 && (
          <li className="bm-empty">Haz una pregunta para empezar.</li>
        )}
        {messages.map((message) => (
          <li
            key={message.id}
            className={`bm-message bm-message--${message.role}`}
          >
            {message.role === "assistant" && message.mode && (
              <span className="bm-mode" data-testid="mode-badge">
                {MODE_LABELS[message.mode]}
              </span>
            )}
            <p className="bm-text">{message.text}</p>

            {message.citations && message.citations.length > 0 && (
              <ul className="bm-citations" aria-label="Citas">
                {message.citations.map((citation) => (
                  <li key={`${citation.document_id}-${citation.page}`}>
                    <button
                      type="button"
                      className="bm-citation"
                      aria-label={`Ver cita ${citation.document_id}, página ${citation.page}`}
                      onClick={() => onCitationClick?.(citation)}
                    >
                      {citation.document_id} · p. {citation.page}
                    </button>
                  </li>
                ))}
              </ul>
            )}

            {message.metrics && message.metrics.length > 0 && (
              <ul className="bm-metrics" aria-label="Métricas">
                {message.metrics.map((metric) => (
                  <li className="bm-metric" key={metric.label}>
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
          disabled={pending}
          autoComplete="off"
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
