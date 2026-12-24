import { useEffect } from "react";

/** Sets the browser tab title: "Documents | Folio". */
export function useTitle(title: string): void {
  useEffect(() => {
    document.title = `${title} | Folio`;
  }, [title]);
}
