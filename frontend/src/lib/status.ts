import type { CheckStatus, DocumentStatus } from "../api/types";

/** Tag colour per status: green for settled-good, red for anything a person must look at, ink otherwise. */
export function statusTone(s: DocumentStatus): "ok" | "fail" | "" {
  if (s === "done") return "ok";
  if (s === "needs_review" || s === "failed") return "fail";
  return "";
}

export function checkTone(s: CheckStatus): "ok" | "fail" | "warn" {
  return s === "pass" ? "ok" : s === "fail" ? "fail" : "warn";
}

export const STRATEGY_LABEL: Record<string, string> = { text: "plain text", ocr: "OCR", vlm: "vision model" };
