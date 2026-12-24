import { describe, expect, it } from "vitest";
import { rejectReason, uploadKey } from "./idempotency";

const file = { name: "KOS-20431.pdf", size: 48213, lastModified: 1766570000000 };

describe("upload idempotency key", () => {
  it("is the same for the same file, so a retry is recognised", () => {
    expect(uploadKey(file)).toBe(uploadKey({ ...file }));
    expect(uploadKey(file)).toMatch(/^up-[0-9a-f]{16}$/);
  });

  it("changes when name, size or modified time change", () => {
    const k = uploadKey(file);
    expect(uploadKey({ ...file, name: "KOS-20432.pdf" })).not.toBe(k);
    expect(uploadKey({ ...file, size: file.size + 1 })).not.toBe(k);
    expect(uploadKey({ ...file, lastModified: file.lastModified + 1 })).not.toBe(k);
  });
});

describe("rejectReason", () => {
  it("accepts PDF, PNG and JPEG", () => {
    expect(rejectReason({ name: "a.pdf", size: 10, type: "application/pdf" })).toBeNull();
    expect(rejectReason({ name: "IMG_2207.JPEG", size: 10, type: "" })).toBeNull();
  });
  it("says why a file is not accepted", () => {
    expect(rejectReason({ name: "notes.docx", size: 10, type: "application/msword" })).toBe("only PDF, PNG, JPEG");
    expect(rejectReason({ name: "a.pdf", size: 0, type: "application/pdf" })).toBe("the file is empty");
    expect(rejectReason({ name: "a.pdf", size: 60 * 1024 * 1024, type: "application/pdf" })).toBe("larger than 50 MB");
  });
});
