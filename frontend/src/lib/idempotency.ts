/**
 * An Idempotency-Key per file, so a retried upload (double click, flaky network) is recognised by the server
 * and returns the same document instead of queuing it twice.
 *
 *   key = "up-" + hash(name + size + lastModified)      same file picked again ─▶ same key ─▶ same document_id
 *
 * FNV-1a is a tiny, fast, non-cryptographic hash: good enough to tell files apart, and it runs synchronously
 * (crypto.subtle.digest is async and would need the whole file read first).
 */
function fnv1a(text: string, seed: number): number {
  let h = seed >>> 0;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return h >>> 0;
}

export function uploadKey(file: Pick<File, "name" | "size" | "lastModified">): string {
  const text = `${file.name}\u0000${file.size}\u0000${file.lastModified}`;
  const a = fnv1a(text, 0x811c9dc5).toString(16).padStart(8, "0");
  const b = fnv1a(text, 0x01000193 ^ 0x9e3779b9).toString(16).padStart(8, "0");
  return `up-${a}${b}`;
}

export const ACCEPTED_TYPES = ["application/pdf", "image/png", "image/jpeg"];
export const ACCEPTED_EXT = /\.(pdf|png|jpe?g)$/i;
export const MAX_BYTES = 50 * 1024 * 1024;

/** Quick check before upload; the server checks again by magic bytes. Returns a reason or null. */
export function rejectReason(file: Pick<File, "name" | "size" | "type">): string | null {
  if (!ACCEPTED_TYPES.includes(file.type) && !ACCEPTED_EXT.test(file.name)) return "only PDF, PNG, JPEG";
  if (file.size === 0) return "the file is empty";
  if (file.size > MAX_BYTES) return "larger than 50 MB";
  return null;
}
