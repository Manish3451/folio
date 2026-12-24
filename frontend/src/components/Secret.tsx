import { useState } from "react";
import { Button } from "./ui";

/** A secret shown exactly once, with a copy button. After this dialog closes, nobody can see it again. */
export function Secret({ value, label }: { value: string; label: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="secret" aria-label={label}>
      <code>{value}</code>
      <Button
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(value);
            setCopied(true);
          } catch {
            setCopied(false);
          }
        }}
      >
        {copied ? "Copied" : "Copy"}
      </Button>
    </div>
  );
}
