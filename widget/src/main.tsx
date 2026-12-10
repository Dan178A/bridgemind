import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import BridgeWidget from "./index";

const apiBaseUrl = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8185";
const token = import.meta.env.VITE_SESSION_TOKEN ?? "";

const rootElement = document.getElementById("root");
if (!rootElement) {
  throw new Error("No se encontró el elemento #root");
}

createRoot(rootElement).render(
  <StrictMode>
    <div className="bm-demo">
      {token ? (
        <BridgeWidget
          apiBaseUrl={apiBaseUrl}
          token={token}
          title="BridgeMind"
          subtitle="Demo del widget embebible"
        />
      ) : (
        <p className="bm-demo-missing">
          Define <code>VITE_SESSION_TOKEN</code> (y opcionalmente{" "}
          <code>VITE_API_BASE_URL</code>) para probar el widget contra la API.
        </p>
      )}
    </div>
  </StrictMode>,
);
