import { createContext, useContext } from "react";

export type ToastTone = "good" | "bad" | "plain";
export type Notify = (message: string, tone?: ToastTone) => void;

export const ToastContext = createContext<Notify>(() => undefined);

/** notify("Saved as v4", "good") shows a short message bottom right for 5 s. */
export function useToast(): Notify {
  return useContext(ToastContext);
}
