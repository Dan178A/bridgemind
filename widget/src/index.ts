import { BridgeWidget } from "./BridgeWidget";
import "./styles.css";

export { BridgeWidget } from "./BridgeWidget";
export { ChatApiError, sendChat } from "./api";
export type {
  BridgeWidgetProps,
  ChatMessage,
  ChatMode,
  ChatResponse,
  Citation,
  Metric,
} from "./types";

export default BridgeWidget;
