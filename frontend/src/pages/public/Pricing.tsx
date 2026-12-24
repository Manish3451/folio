import { Link } from "react-router";
import { useTitle } from "../../lib/useTitle";

export default function Pricing() {
  useTitle("Pricing");
  return (
    <>
      <section className="page-head container">
        <h1>Pay for pages, not seats.</h1>
        <p className="lead">Sample prices. Nothing here is decided.</p>
      </section>
      <section className="container" style={{ paddingBottom: "var(--space-3xl)" }}>
        <div className="tiers">
          <article className="stock">
            <h2>Local</h2>
            <p className="price">
              $0 <small>forever</small>
            </p>
            <ul>
              <li>Free path: text and OCR</li>
              <li>Rules and review queue</li>
              <li>One user</li>
            </ul>
            <Link className="btn btn--card" to="/signup">
              Start free
            </Link>
          </article>
          <article className="stock chosen">
            <h2>Team</h2>
            <p className="price">
              $0.04 <small>per page, sample</small>
            </p>
            <ul>
              <li>Vision model on poor pages</li>
              <li>Hybrid search and ask</li>
              <li>Up to 20 users, webhooks</li>
            </ul>
            <Link className="btn btn--ink" to="/signup">
              Start a team trial
            </Link>
          </article>
          <article className="stock">
            <h2>Enterprise</h2>
            <p className="price">
              Talk <small>to us</small>
            </p>
            <ul>
              <li>Your own model keys</li>
              <li>Data region, SSO later</li>
              <li>Eval reports on your documents</li>
            </ul>
            <Link className="btn btn--card" to="/signup">
              Contact
            </Link>
          </article>
        </div>
        <p className="note" style={{ marginTop: "var(--space-xl)" }}>
          Prices are sample tiers while the product is being built; no plan is charged today.
        </p>
      </section>
    </>
  );
}
