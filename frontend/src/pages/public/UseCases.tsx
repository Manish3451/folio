import { Link } from "react-router";
import { InvoiceSheet } from "../../components/InvoiceSheet";
import { Tag } from "../../components/ui";
import { useTitle } from "../../lib/useTitle";

export default function UseCases() {
  useTitle("Use cases");
  return (
    <>
      <section className="page-head container">
        <h1>Invoices first, then claims.</h1>
        <p className="lead">Templates you can edit. Both run the same loop.</p>
      </section>
      <section className="section" id="invoices" style={{ paddingTop: "var(--space-xl)" }}>
        <div className="container split">
          <div>
            <h2>Accounts payable</h2>
            <p className="lead">Vendor, invoice number, dates, line items, tax and total, with these checks:</p>
            <ul className="ruled">
              <li>
                <strong>Arithmetic</strong>
                <span>lines add up to the subtotal; subtotal plus tax is the total</span>
                <Tag>blocking</Tag>
              </li>
              <li>
                <strong>Duplicates</strong>
                <span>same vendor and number seen before</span>
                <Tag>blocking</Tag>
              </li>
              <li>
                <strong>Dates</strong>
                <span>not in the future; due on or after issue</span>
                <Tag>warning</Tag>
              </li>
              <li>
                <strong>Vendor</strong>
                <span>on your approved vendor list</span>
                <Tag>blocking</Tag>
              </li>
            </ul>
          </div>
          <InvoiceSheet on={["vendor", "sub", "total"]} />
        </div>
      </section>
      <section className="section desk" id="claims">
        <div className="container split">
          <div>
            <h2>Insurance claims</h2>
            <p className="lead">A case holds the claim form, the policy, repair invoices, a medical report and photos.</p>
            <ul className="ruled">
              <li>
                <strong>Same policy</strong>
                <span>policy number matches across documents</span>
                <Tag>blocking</Tag>
              </li>
              <li>
                <strong>In period</strong>
                <span>incident date inside the policy period</span>
                <Tag>blocking</Tag>
              </li>
              <li>
                <strong>Amounts</strong>
                <span>claimed amount equals the invoices</span>
                <Tag>blocking</Tag>
              </li>
              <li>
                <strong>Coverage</strong>
                <span>answered from the policy text, with the page cited</span>
                <Tag>needs a person</Tag>
              </li>
            </ul>
          </div>
          <div className="stock flag">
            <h3>Case CLM-2026-0418</h3>
            <p>Burst pipe, kitchen. 9 documents. Made up.</p>
            <ol>
              <li>Policy number HP-88213-B on all documents</li>
              <li>
                Claimed <span className="fig">6,450.00</span>, invoices add up to <span className="fig">6,980.00</span>
              </li>
              <li>Sent to review: amounts differ</li>
            </ol>
            <p style={{ marginTop: "var(--space-md)" }}>
              <Link to="/signup">Try it with your own case</Link>
            </p>
          </div>
        </div>
      </section>
    </>
  );
}
