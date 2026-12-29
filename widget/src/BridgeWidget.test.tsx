import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { BridgeWidget } from "./BridgeWidget";
import type { ChatMode, ChatResponse } from "./types";

const BASE_PROPS = {
  apiBaseUrl: "http://api.test",
  token: "test-token",
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function rpcResponse(): ChatResponse {
  return {
    mode: "rpc_query",
    reply: "Hay 3 órdenes abiertas.",
    citations: [],
    metrics: [{ label: "Abiertas", value: "3", detail: "en la lista" }],
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("BridgeWidget", () => {
  it("muestra el título y el historial inicial", () => {
    render(
      <BridgeWidget
        {...BASE_PROPS}
        title="BridgeMind"
        initialMessages={[
          { id: "m1", role: "assistant", text: "Hola", mode: "direct" },
          { id: "m2", role: "user", text: "¿Qué puedes hacer?" },
        ]}
      />,
    );

    expect(screen.getByRole("heading", { name: "BridgeMind" })).toBeInTheDocument();
    expect(screen.getByText("Hola")).toBeInTheDocument();
    expect(screen.getByText("¿Qué puedes hacer?")).toBeInTheDocument();
    expect(screen.getByTestId("mode-badge")).toHaveTextContent("Directo");
  });

  it("muestra el estado vacío cuando no hay historial", () => {
    render(<BridgeWidget {...BASE_PROPS} />);
    expect(screen.getByText("Haz una pregunta para empezar.")).toBeInTheDocument();
  });

  it("envía el mensaje con el token en la cabecera y pinta métricas", async () => {
    const fetchMock = vi.fn(
      async (_input: RequestInfo | URL, _init?: RequestInit) => jsonResponse(rpcResponse()),
    );
    const user = userEvent.setup();

    render(<BridgeWidget {...BASE_PROPS} fetcher={fetchMock} />);
    await user.type(screen.getByLabelText("Pregunta"), "¿Cuántas órdenes abiertas hay?");
    await user.click(screen.getByRole("button", { name: "Enviar" }));

    expect(await screen.findByText("Hay 3 órdenes abiertas.")).toBeInTheDocument();
    expect(screen.getByTestId("mode-badge")).toHaveTextContent("Datos");
    expect(screen.getByRole("list", { name: "Métricas" })).toBeInTheDocument();
    expect(screen.getByText("Abiertas")).toBeInTheDocument();
    expect(screen.getByText("3")).toBeInTheDocument();
    expect(screen.getByText("en la lista")).toBeInTheDocument();

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] ?? [];
    expect(url).toBe("http://api.test/v1/chat");
    expect(init?.method).toBe("POST");
    const headers = new Headers(init?.headers);
    expect(headers.get("Authorization")).toBe("Bearer test-token");
    expect(headers.get("Content-Type")).toBe("application/json");
    expect(JSON.parse(String(init?.body))).toEqual({
      message: "¿Cuántas órdenes abiertas hay?",
      conversation_id: expect.any(String),
    });
  });

  it("reutiliza el conversation_id entre turnos y adopta el de la respuesta", async () => {
    let call = 0;
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => {
      call += 1;
      return jsonResponse({ ...rpcResponse(), conversation_id: `srv-${call}` });
    });
    const user = userEvent.setup();

    render(<BridgeWidget {...BASE_PROPS} fetcher={fetchMock} />);
    await user.type(screen.getByLabelText("Pregunta"), "¿Cuántas órdenes hay?");
    await user.click(screen.getByRole("button", { name: "Enviar" }));
    await screen.findByText("Hay 3 órdenes abiertas.");
    await user.type(screen.getByLabelText("Pregunta"), "¿Y las cerradas?");
    await user.click(screen.getByRole("button", { name: "Enviar" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));

    const firstBody = JSON.parse(String(fetchMock.mock.calls[0]?.[1]?.body));
    const secondBody = JSON.parse(String(fetchMock.mock.calls[1]?.[1]?.body));
    expect(firstBody.conversation_id).toBeTruthy();
    expect(secondBody.conversation_id).toBe("srv-1");
  });

  it("permite reintentar un mensaje fallido sin reescribirlo", async () => {
    let call = 0;
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => {
      call += 1;
      return call === 1
        ? jsonResponse({ detail: "base de datos no disponible" }, 503)
        : jsonResponse(rpcResponse());
    });
    const user = userEvent.setup();

    render(<BridgeWidget {...BASE_PROPS} fetcher={fetchMock} />);
    await user.type(screen.getByLabelText("Pregunta"), "¿Cuántas órdenes hay?");
    await user.click(screen.getByRole("button", { name: "Enviar" }));

    const retry = await screen.findByRole("button", { name: "Reintentar" });
    await user.click(retry);

    expect(await screen.findByText("Hay 3 órdenes abiertas.")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(2);
    const retryBody = JSON.parse(String(fetchMock.mock.calls[1]?.[1]?.body));
    expect(retryBody.message).toBe("¿Cuántas órdenes hay?");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("muestra las citas como texto no interactivo si no hay callback", async () => {
    const response: ChatResponse = {
      mode: "rag",
      reply: "Según el manual, la revisión es mensual.",
      citations: [
        {
          document_id: "manual-alfa",
          page: 1,
          score: 0.9,
          snippet: "La revisión mensual del filtro…",
        },
        {
          document_id: "manual-alfa",
          page: 1,
          score: 0.8,
          snippet: "Otro fragmento de la misma página…",
        },
      ],
      metrics: [],
    };
    const fetchMock = vi.fn(async () => jsonResponse(response));
    const user = userEvent.setup();

    render(<BridgeWidget {...BASE_PROPS} fetcher={fetchMock} />);
    await user.type(screen.getByLabelText("Pregunta"), "¿Qué dice el manual?");
    await user.click(screen.getByRole("button", { name: "Enviar" }));

    expect(await screen.findAllByText("manual-alfa · p. 1")).toHaveLength(2);
    expect(screen.queryByRole("button", { name: /Ver cita/ })).not.toBeInTheDocument();
    expect(screen.getByText("La revisión mensual del filtro…")).toBeInTheDocument();
  });

  it("expone el historial como región viva para lectores de pantalla", () => {
    render(<BridgeWidget {...BASE_PROPS} />);
    const log = screen.getByRole("log", { name: "Historial de la conversación" });
    expect(log).toHaveAttribute("aria-live", "polite");
  });

  it("renderiza citas clicables y las entrega al callback", async () => {
    const onCitationClick = vi.fn();
    const response: ChatResponse = {
      mode: "rag",
      reply: "Según el manual, la revisión es mensual.",
      citations: [
        {
          document_id: "manual-alfa",
          page: 2,
          score: 0.91,
          snippet: "La revisión mensual del filtro…",
        },
      ],
      metrics: [],
    };
    const fetchMock = vi.fn(async () => jsonResponse(response));
    const user = userEvent.setup();

    render(
      <BridgeWidget
        {...BASE_PROPS}
        fetcher={fetchMock}
        onCitationClick={onCitationClick}
      />,
    );
    await user.type(screen.getByLabelText("Pregunta"), "¿Qué dice el manual?");
    await user.click(screen.getByRole("button", { name: "Enviar" }));

    const citationButton = await screen.findByRole("button", {
      name: "Ver cita manual-alfa, página 2",
    });
    expect(citationButton).toHaveTextContent("manual-alfa · p. 2");
    await user.click(citationButton);
    expect(onCitationClick).toHaveBeenCalledTimes(1);
    expect(onCitationClick).toHaveBeenCalledWith(
      expect.objectContaining({ document_id: "manual-alfa", page: 2 }),
    );
  });

  it("muestra el error del servidor y conserva el historial", async () => {
    const fetchMock = vi.fn(async () =>
      jsonResponse({ detail: "base de datos no disponible" }, 503),
    );
    const user = userEvent.setup();

    render(<BridgeWidget {...BASE_PROPS} fetcher={fetchMock} />);
    await user.type(screen.getByLabelText("Pregunta"), "¿Cuántas órdenes hay?");
    await user.click(screen.getByRole("button", { name: "Enviar" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "base de datos no disponible",
    );
    expect(screen.getByText("¿Cuántas órdenes hay?")).toBeInTheDocument();
    expect(screen.queryByTestId("mode-badge")).not.toBeInTheDocument();
  });

  it("no envía mensajes vacíos", async () => {
    const fetchMock = vi.fn(async () => jsonResponse(rpcResponse()));
    const user = userEvent.setup();

    render(<BridgeWidget {...BASE_PROPS} fetcher={fetchMock} />);
    const send = screen.getByRole("button", { name: "Enviar" });
    expect(send).toBeDisabled();
    await user.type(screen.getByLabelText("Pregunta"), "   ");
    expect(send).toBeDisabled();
    await user.click(send);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  const modeCases: Array<[ChatMode, string]> = [
    ["direct", "Directo"],
    ["clarify", "Aclaración"],
    ["rag", "Documentos"],
    ["rpc_query", "Datos"],
  ];

  for (const [mode, label] of modeCases) {
    it(`muestra el indicador de modo ${mode}`, () => {
      render(
        <BridgeWidget
          {...BASE_PROPS}
          initialMessages={[
            { id: `m-${mode}`, role: "assistant", text: "respuesta", mode },
          ]}
        />,
      );
      expect(screen.getByTestId("mode-badge")).toHaveTextContent(label);
    });
  }
});
