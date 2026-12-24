/**
 * The signed-in frame from the mockup:
 *
 *   ┌ side ────────┬ top: org name · org switcher ······ search · avatar ┐
 *   │ Work         │                                                     │
 *   │  Documents 9 │   <Outlet/>  (the page)                             │
 *   │  Pipeline 2  │                                                     │
 *   │ Configure …  │                                                     │
 *   └──────────────┴─────────────────────────────────────────────────────┘
 * Counts are live: documents total and in-flight from /v1/documents, open reviews, cases.
 */
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate, useSearchParams } from "react-router";
import { useCases } from "../api/hooks/cases";
import { useDocumentCounts } from "../api/hooks/documents";
import { useReviewCount } from "../api/hooks/review";
import { useAuth } from "../auth/context";
import { useCurrent } from "../auth/current";
import { formatCount, humanize } from "../lib/format";

interface NavItem {
  to: string;
  label: string;
  count?: number;
  end?: boolean;
}

function initials(name: string, email: string): string {
  const source = name.trim() || email.split("@")[0] || "?";
  const parts = source.split(/[\s._-]+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "") + (parts[1]?.[0] ?? "")).toUpperCase() || "?";
}

function Side() {
  const counts = useDocumentCounts();
  const review = useReviewCount();
  const cases = useCases();
  const { membership, role } = useCurrent();
  const location = useLocation();
  const groups: [string, NavItem[]][] = [
    [
      "Work",
      [
        { to: "/app", label: "Documents", count: counts.data?.all, end: true },
        { to: "/app/upload", label: "Upload" },
        { to: "/app/pipeline", label: "Pipeline", count: counts.data?.processing },
        { to: "/app/review", label: "Review queue", count: review.data },
        { to: "/app/cases", label: "Cases", count: cases.data?.length },
        { to: "/app/ask", label: "Ask" },
      ],
    ],
    [
      "Configure",
      [
        { to: "/app/schemas", label: "Schemas" },
        { to: "/app/rules", label: "Verification rules" },
      ],
    ],
    [
      "Measure",
      [
        { to: "/app/evals", label: "Evaluations" },
        { to: "/app/analytics", label: "Analytics" },
      ],
    ],
    [
      "Admin",
      [
        { to: "/app/integrations", label: "API keys and webhooks" },
        { to: "/app/settings", label: "Settings" },
      ],
    ],
  ];
  // A document page belongs to "Documents" in the sidebar, as in the mockup.
  const onDocument = location.pathname.startsWith("/app/documents/");
  return (
    <aside className="side" aria-label="App">
      <Link className="mark" to="/app">
        Folio
      </Link>
      {groups.map(([group, items]) => (
        <nav key={group} aria-label={group} style={{ display: "contents" }}>
          <h2>{group}</h2>
          {items.map((it) => (
            <NavLink
              key={it.to}
              to={it.to}
              end={it.end}
              className="item"
              aria-current={it.to === "/app" && onDocument ? "page" : undefined}
            >
              <span>{it.label}</span>
              {it.count ? <span className="count">{formatCount(it.count)}</span> : null}
            </NavLink>
          ))}
        </nav>
      ))}
      <p className="foot">
        {role ? `${humanize(role, true)}` : ""}
        {membership ? ` · ${membership.org.region}` : ""}
      </p>
    </aside>
  );
}

function AvatarMenu() {
  const { me, role } = useCurrent();
  const auth = useAuth();
  const nav = useNavigate();
  const [open, setOpen] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (!wrap.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <div className="menu-wrap" ref={wrap}>
      <button
        type="button"
        className="avatar"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Account menu for ${me.user.name || me.user.email}`}
        onClick={() => setOpen((o) => !o)}
      >
        {initials(me.user.name, me.user.email)}
      </button>
      {open ? (
        <div className="stock menu" role="menu">
          <div className="who">
            <strong>{me.user.name || me.user.email}</strong>
            <span className="sub">{me.user.email}</span>
            {role ? <span className="sub">{humanize(role, true)}</span> : null}
          </div>
          <Link role="menuitem" to="/app/settings" onClick={() => setOpen(false)}>
            Settings
          </Link>
          <button
            role="menuitem"
            type="button"
            onClick={async () => {
              setOpen(false);
              await auth.signOut();
              nav("/login", { replace: true });
            }}
          >
            Sign out
          </button>
        </div>
      ) : null}
    </div>
  );
}

function Top() {
  const { me, membership, switchOrg } = useCurrent();
  const nav = useNavigate();
  const location = useLocation();
  const [params] = useSearchParams();
  const onInbox = location.pathname === "/app";
  const [q, setQ] = useState(onInbox ? (params.get("q") ?? "") : "");

  useEffect(() => {
    if (onInbox) setQ(params.get("q") ?? "");
  }, [onInbox, params]);

  function search(e: FormEvent) {
    e.preventDefault();
    const next = new URLSearchParams(onInbox ? params : undefined);
    if (q.trim()) next.set("q", q.trim());
    else next.delete("q");
    const qs = next.toString();
    nav(qs ? `/app?${qs}` : "/app");
  }

  return (
    <header className="top">
      <span className="org">
        {membership?.org.name ?? "No organisation"} {membership ? <span>{membership.org.plan} plan</span> : null}
      </span>
      {me.memberships.length > 1 ? (
        <>
          <label className="visually-hidden" htmlFor="org-switch">
            Switch organisation
          </label>
          <select
            id="org-switch"
            className="org-switch"
            value={me.current_org_id ?? ""}
            onChange={(e) => void switchOrg(e.target.value)}
          >
            {me.memberships.map((m) => (
              <option key={m.org.id} value={m.org.id}>
                {m.org.name} ({m.role})
              </option>
            ))}
          </select>
        </>
      ) : null}
      <span className="grow" />
      <form role="search" onSubmit={search}>
        <label className="visually-hidden" htmlFor="q">
          Search documents
        </label>
        <input
          id="q"
          className="search"
          type="search"
          placeholder="Search documents, vendors, claim numbers"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
      </form>
      <AvatarMenu />
    </header>
  );
}

export function AppShell() {
  return (
    <div className="app-root">
      <a className="visually-hidden" href="#content">
        Skip to content
      </a>
      <div className="shell">
        <Side />
        <div className="main">
          <Top />
          <main className="content" id="content">
            <Outlet />
          </main>
        </div>
      </div>
    </div>
  );
}
