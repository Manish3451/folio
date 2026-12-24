/**
 * Upload single files, or a case (POST /v1/cases first, then each file into /v1/cases/{id}/documents).
 *
 *   pick / drop files ─▶ quick type+size check ─▶ POST multipart, Idempotency-Key = uploadKey(file)
 *                                                    ─▶ 202 queued | duplicate | same key as before
 * Files go one at a time so the rows fill in order and a slow network is not flooded.
 */
import { useRef, useState, type DragEvent } from "react";
import { Link } from "react-router";
import { errorMessage } from "../../api/client";
import { useCreateCase } from "../../api/hooks/cases";
import { useUpload } from "../../api/hooks/documents";
import type { CaseKind } from "../../api/types";
import { useCurrent } from "../../auth/current";
import { Button, Field, PageHead, Panel, Tag, type Tone } from "../../components/ui";
import { formatBytes } from "../../lib/format";
import { rejectReason, uploadKey } from "../../lib/idempotency";
import { useTitle } from "../../lib/useTitle";

type RowState = "waiting" | "uploading" | "queued" | "duplicate" | "replay" | "rejected" | "error";

interface Row {
  key: string;
  name: string;
  size: number;
  state: RowState;
  note: string;
  documentId?: string;
}

const TAG: Record<RowState, { text: string; tone: Tone }> = {
  waiting: { text: "waiting", tone: "soft" },
  uploading: { text: "uploading", tone: "" },
  queued: { text: "queued", tone: "" },
  duplicate: { text: "duplicate", tone: "soft" },
  replay: { text: "already sent", tone: "soft" },
  rejected: { text: "not accepted", tone: "fail" },
  error: { text: "failed", tone: "fail" },
};

export default function Upload() {
  useTitle("Upload");
  const { can } = useCurrent();
  const upload = useUpload();
  const createCase = useCreateCase();
  const input = useRef<HTMLInputElement>(null);
  const [kind, setKind] = useState<"single" | "case">("single");
  const [caseKind, setCaseKind] = useState<CaseKind>("insurance_claim");
  const [caseName, setCaseName] = useState("");
  const [caseId, setCaseId] = useState<string | null>(null);
  const [rows, setRows] = useState<Row[]>([]);
  const [over, setOver] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const allowed = can("reviewer");

  const patch = (key: string, p: Partial<Row>) => setRows((all) => all.map((r) => (r.key === key ? { ...r, ...p } : r)));

  async function send(files: File[]) {
    if (!files.length || busy) return;
    setProblem(null);
    if (kind === "case" && !caseId && !caseName.trim()) {
      setProblem("Give the case a name first.");
      return;
    }
    setBusy(true);
    const batch: (Row & { file: File })[] = files.map((file) => ({
      key: `${uploadKey(file)}-${Math.random().toString(36).slice(2, 7)}`,
      name: file.name,
      size: file.size,
      state: "waiting",
      note: formatBytes(file.size),
      file,
    }));
    setRows((all) => [...batch.map(({ file: _file, ...r }) => r), ...all]);
    try {
      let targetCase: string | undefined;
      if (kind === "case") {
        targetCase = caseId ?? (await createCase.mutateAsync({ kind: caseKind, title: caseName.trim() })).id;
        setCaseId(targetCase);
      }
      for (const row of batch) {
        const bad = rejectReason(row.file);
        if (bad) {
          patch(row.key, { state: "rejected", note: bad });
          continue;
        }
        patch(row.key, { state: "uploading" });
        try {
          const res = await upload.mutateAsync({ file: row.file, idempotencyKey: uploadKey(row.file), caseId: targetCase });
          if (res.idempotent_replay) patch(row.key, { state: "replay", note: "same file and key as an earlier upload: nothing new queued", documentId: res.document_id });
          else if (res.duplicate) patch(row.key, { state: "duplicate", note: "already uploaded: same content", documentId: res.duplicate_of ?? res.document_id });
          else patch(row.key, { state: "queued", note: formatBytes(row.size), documentId: res.document_id });
        } catch (err) {
          const msg = errorMessage(err);
          const status = (err as { status?: number }).status;
          patch(row.key, { state: status === 415 || status === 413 ? "rejected" : "error", note: msg });
        }
      }
    } catch (err) {
      setProblem(`Could not create the case: ${errorMessage(err)}`);
      setRows((all) => all.map((r) => (batch.some((b) => b.key === r.key) && r.state === "waiting" ? { ...r, state: "error", note: "case was not created" } : r)));
    } finally {
      setBusy(false);
    }
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setOver(false);
    if (allowed) void send(Array.from(e.dataTransfer.files));
  }

  const lastName = rows[0]?.name ?? "invoice.pdf";
  const origin = window.location.origin;
  const curl =
    kind === "case"
      ? `curl -X POST ${origin}/v1/cases -H "Authorization: Bearer $FOLIO_KEY" \\
  -H "Content-Type: application/json" -d '{"kind": "${caseKind}", "title": "${caseName.trim() || "CLM-2026-0418"}"}'
curl -X POST ${origin}/v1/cases/${caseId ?? "<case_id>"}/documents -H "Authorization: Bearer $FOLIO_KEY" \\
  -H "Idempotency-Key: <one per file>" -F file=@${lastName}
202 {"document_id": "…", "status": "queued"}`
      : `curl -X POST ${origin}/v1/documents -H "Authorization: Bearer $FOLIO_KEY" \\
  -H "Idempotency-Key: <one per file>" -F file=@${lastName}
202 {"document_id": "…", "status": "queued"}`;

  return (
    <>
      <PageHead title="Upload" sub="PDF, PNG or JPEG, up to 50 MB each. You get a document id at once; reading happens in the background." />
      {!allowed ? (
        <p className="reason" role="note">
          Your role is viewer: you can read everything but not upload. Ask an admin for the reviewer role.
        </p>
      ) : null}
      <div className="grid-main">
        <section className="panel" aria-labelledby="up-kind">
          <header>
            <h2 id="up-kind">What are you uploading?</h2>
            <span className="grow" />
            <div className="groove" role="radiogroup" aria-label="Upload kind">
              <label>
                <input type="radio" name="kind" checked={kind === "single"} onChange={() => setKind("single")} />
                Single documents
              </label>
              <label>
                <input type="radio" name="kind" checked={kind === "case"} onChange={() => setKind("case")} />A case
              </label>
            </div>
          </header>
          <div className="body form">
            {kind === "case" ? (
              <div className="grid2">
                <Field label="Case type" hint="Documents in a case are checked against each other.">
                  <select value={caseKind} disabled={!!caseId} onChange={(e) => setCaseKind(e.target.value as CaseKind)}>
                    <option value="insurance_claim">Insurance claim</option>
                    <option value="invoice_batch">Invoice batch</option>
                  </select>
                </Field>
                <Field
                  label="Case name"
                  hint={
                    caseId ? (
                      <>
                        Files go into this case. <Link to={`/app/cases/${caseId}`}>Open the case</Link> ·{" "}
                        <button type="button" className="linklike" onClick={() => { setCaseId(null); setCaseName(""); }}>
                          start another case
                        </button>
                      </>
                    ) : (
                      "The case is made with the first file."
                    )
                  }
                >
                  <input value={caseName} disabled={!!caseId} maxLength={300} onChange={(e) => setCaseName(e.target.value)} placeholder="e.g. CLM-2026-0418, burst pipe" />
                </Field>
              </div>
            ) : null}
            <div
              className="drop"
              data-over={over}
              onDragOver={(e) => {
                e.preventDefault();
                setOver(true);
              }}
              onDragLeave={() => setOver(false)}
              onDrop={onDrop}
            >
              <strong>Drop files here</strong>
              <span>or</span>
              <Button disabled={!allowed} busy={busy} onClick={() => input.current?.click()}>
                Choose files
              </Button>
              <input
                ref={input}
                type="file"
                multiple
                accept="application/pdf,image/png,image/jpeg,.pdf,.png,.jpg,.jpeg"
                className="visually-hidden"
                tabIndex={-1}
                aria-hidden="true"
                onChange={(e) => {
                  void send(Array.from(e.target.files ?? []));
                  e.target.value = "";
                }}
              />
              <span>Duplicates are spotted by content, so uploading twice is safe.</span>
            </div>
            {problem ? (
              <p className="error-text" role="alert">
                {problem}
              </p>
            ) : null}
          </div>
        </section>
        <Panel title="This upload">
          {rows.length === 0 ? (
            <div className="state">
              <span>Files you add appear here with their document id.</span>
            </div>
          ) : (
            <table className="table" aria-live="polite">
              <tbody>
                {rows.map((r) => (
                  <tr key={r.key}>
                    <td>
                      {r.documentId ? <Link to={`/app/documents/${r.documentId}`}>{r.name}</Link> : r.name}
                      <span className="sub">{r.note}</span>
                    </td>
                    <td>
                      <Tag tone={TAG[r.state].tone}>{TAG[r.state].text}</Tag>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Panel>
      </div>
      <Panel title="The same from the API">
        <div className="body">
          <pre className="code">{curl}</pre>
        </div>
      </Panel>
    </>
  );
}
