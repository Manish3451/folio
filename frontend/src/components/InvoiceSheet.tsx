/**
 * A made-up invoice drawn in CSS for the public pages (the mockup's invoice_sheet()). [data-ev] marks a value's
 * evidence box; "on" ones show their label. It illustrates the idea; the app itself shows real page images.
 */
interface Line {
  d: string;
  q: string;
  u: string;
  a: string;
}

const DEFAULT_LINES: Line[] = [
  { d: "A4 paper, 80 gsm, box of 5", q: "40", u: "6.50", a: "260.00" },
  { d: "Toner cartridge TK-88", q: "6", u: "84.00", a: "504.00" },
  { d: "Task chair, grey", q: "4", u: "189.00", a: "756.00" },
  { d: "Delivery", q: "1", u: "45.00", a: "45.00" },
];

type EvKey = "vendor" | "taxid" | "number" | "date" | "buyer" | "l2" | "sub" | "tax" | "total";

export function InvoiceSheet({ on = [], failTotal = false }: { on?: EvKey[]; failTotal?: boolean }) {
  const ev = (k: EvKey, label: string) => ({ "data-ev": label, ...(on.includes(k) ? { "data-on": "" } : {}) });
  return (
    <div className="sheet stock" role="img" aria-label="Sample invoice KOS-20431 from Kestrel Office Supply, made up">
      <p className="vname" {...ev("vendor", "vendor")}>
        Kestrel Office Supply
      </p>
      <div className="muted">14 Larchmont Way, Unit 3, Example City</div>
      <div className="muted">
        Tax ID{" "}
        <span className="fig" {...ev("taxid", "tax id")}>
          EX-55-0192
        </span>
      </div>
      <div className="gap" />
      <div className="row">
        <span>Invoice</span>
        <span className="fig" {...ev("number", "invoice no.")}>
          KOS-20431
        </span>
      </div>
      <div className="row">
        <span>Issued</span>
        <span className="fig" {...ev("date", "issue date")}>
          02 Dec 2026
        </span>
      </div>
      <div className="row">
        <span>Due</span>
        <span className="fig">01 Jan 2027</span>
      </div>
      <div className="row">
        <span>Bill to</span>
        <span {...ev("buyer", "buyer")}>Harbor &amp; Pine Distribution</span>
      </div>
      <div className="gap" />
      {DEFAULT_LINES.map((l, i) => (
        <div className="row" key={l.d}>
          <span>{l.d}</span>
          <span className="fig">
            {l.q} x {l.u}
          </span>
          <span className="fig" {...(i === 2 ? ev("l2", "line 3") : {})}>
            {l.a}
          </span>
        </div>
      ))}
      <div className="row">
        <span>Subtotal</span>
        <span className="fig" {...ev("sub", "subtotal")}>
          1,565.00
        </span>
      </div>
      <div className="row">
        <span>Tax 8%</span>
        <span className="fig" {...ev("tax", "tax")}>
          125.20
        </span>
      </div>
      <div className="row total">
        <span>Total due (USD)</span>
        <span className={`fig${failTotal ? " fail" : ""}`} {...ev("total", "total")}>
          1,690.20
        </span>
      </div>
      <div className="stampline">Pay within 30 days to account ending 4471. SAMPLE DOCUMENT, made up.</div>
    </div>
  );
}
