/** Public chrome from the mockup: edge-aligned wordmark, four links, one action; a mast footer. */
import { NavLink, Outlet, Link } from "react-router";
import { useAuth } from "../auth/context";

const LINKS = [
  { to: "/product", label: "Product" },
  { to: "/use-cases", label: "Use cases" },
  { to: "/pricing", label: "Pricing" },
  { to: "/docs", label: "Docs" },
];

export function PublicLayout() {
  const { status } = useAuth();
  const signedIn = status === "signed_in";
  return (
    <div className="site-root">
      <a className="visually-hidden" href="#main">
        Skip to content
      </a>
      <header className="container nav">
        <Link className="mark" to="/">
          Folio
        </Link>
        <nav aria-label="Main" style={{ display: "contents" }}>
          {LINKS.map((l) => (
            <NavLink key={l.to} to={l.to}>
              {l.label}
            </NavLink>
          ))}
          {signedIn ? null : <NavLink to="/login">Log in</NavLink>}
        </nav>
        {signedIn ? (
          <Link className="btn btn--card sm" to="/app">
            Open the app
          </Link>
        ) : (
          <Link className="btn btn--card sm" to="/signup">
            Start free
          </Link>
        )}
      </header>
      <main id="main">
        <Outlet />
      </main>
      <footer className="footer">
        <div className="container">
          <p className="mast">Folio</p>
          <nav aria-label="Footer">
            <Link to="/product">Product</Link>
            <Link to="/use-cases">Use cases</Link>
            <Link to="/pricing">Pricing</Link>
            <Link to="/docs">Docs and API</Link>
            <Link to="/login">Log in</Link>
          </nav>
          <p className="note">
            The invoices and cases drawn on these pages are made-up samples. Folio is a working name.
          </p>
        </div>
      </footer>
    </div>
  );
}

/** Auth pages: one card of stock on the desk. */
export function AuthLayout() {
  return (
    <div className="site-root">
      <main className="auth desk" id="main">
        <Outlet />
      </main>
    </div>
  );
}
