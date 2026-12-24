/**
 * Every route (CONTRACTS "Frontend routes"):
 *   public  /  /product  /use-cases  /pricing  /docs        (PublicLayout)
 *           /signup  /login  /forgot  /reset                 (AuthLayout)
 *   app     /app/onboarding                                  (AppGate only, no sidebar)
 *           /app  /app/upload  /app/pipeline  /app/documents/:id  /app/review[/:id]  /app/cases[/:id]
 *           /app/ask  /app/schemas[/:docType]  /app/rules  /app/evals  /app/analytics
 *           /app/integrations  /app/settings                 (AppGate + AppShell)
 */
import { lazy, Suspense } from "react";
import { Link, Route, Routes } from "react-router";
import { AppGate } from "./layouts/AppGate";
import { AppShell } from "./layouts/AppShell";
import { AuthLayout, PublicLayout } from "./layouts/PublicLayout";
import { Forgot, Login, Reset, Signup } from "./pages/public/Auth";
import Docs from "./pages/public/Docs";
import Landing from "./pages/public/Landing";
import Pricing from "./pages/public/Pricing";
import Product from "./pages/public/Product";
import UseCases from "./pages/public/UseCases";
import { Spinner } from "./components/ui";

// App pages load on first visit, so the public site stays small (Recharts only loads with Analytics).
const Analytics = lazy(() => import("./pages/app/Analytics"));
const Ask = lazy(() => import("./pages/app/Ask"));
const CaseView = lazy(() => import("./pages/app/CaseView"));
const Cases = lazy(() => import("./pages/app/Cases"));
const DocumentView = lazy(() => import("./pages/app/DocumentView"));
const Evals = lazy(() => import("./pages/app/Evals"));
const Inbox = lazy(() => import("./pages/app/Inbox"));
const Integrations = lazy(() => import("./pages/app/Integrations"));
const Onboarding = lazy(() => import("./pages/app/Onboarding"));
const Pipeline = lazy(() => import("./pages/app/Pipeline"));
const Review = lazy(() => import("./pages/app/Review"));
const Rules = lazy(() => import("./pages/app/Rules"));
const Schemas = lazy(() => import("./pages/app/Schemas"));
const Settings = lazy(() => import("./pages/app/Settings"));
const Upload = lazy(() => import("./pages/app/Upload"));

function NotFound({ inApp = false }: { inApp?: boolean }) {
  return (
    <div className={inApp ? "panel" : "container page-head"}>
      <div className="state">
        <strong>Page not found</strong>
        <span>There is nothing at this address.</span>
        <Link className="btn btn--card sm" to={inApp ? "/app" : "/"}>
          {inApp ? "Back to documents" : "Back to the start"}
        </Link>
      </div>
    </div>
  );
}

export function App() {
  return (
    <Suspense
      fallback={
        <div style={{ padding: "var(--space-xl)" }}>
          <Spinner />
        </div>
      }
    >
      <Routes>
        <Route element={<PublicLayout />}>
          <Route index element={<Landing />} />
          <Route path="product" element={<Product />} />
          <Route path="use-cases" element={<UseCases />} />
          <Route path="pricing" element={<Pricing />} />
          <Route path="docs" element={<Docs />} />
          <Route path="*" element={<NotFound />} />
        </Route>
        <Route element={<AuthLayout />}>
          <Route path="signup" element={<Signup />} />
          <Route path="login" element={<Login />} />
          <Route path="forgot" element={<Forgot />} />
          <Route path="reset" element={<Reset />} />
        </Route>
        <Route path="app" element={<AppGate />}>
          <Route path="onboarding" element={<Onboarding />} />
          <Route element={<AppShell />}>
            <Route index element={<Inbox />} />
            <Route path="upload" element={<Upload />} />
            <Route path="pipeline" element={<Pipeline />} />
            <Route path="documents/:id" element={<DocumentView />} />
            <Route path="review" element={<Review />} />
            <Route path="review/:id" element={<Review />} />
            <Route path="cases" element={<Cases />} />
            <Route path="cases/:id" element={<CaseView />} />
            <Route path="ask" element={<Ask />} />
            <Route path="schemas" element={<Schemas />} />
            <Route path="schemas/:docType" element={<Schemas />} />
            <Route path="rules" element={<Rules />} />
            <Route path="evals" element={<Evals />} />
            <Route path="analytics" element={<Analytics />} />
            <Route path="integrations" element={<Integrations />} />
            <Route path="settings" element={<Settings />} />
            <Route path="*" element={<NotFound inApp />} />
          </Route>
        </Route>
      </Routes>
    </Suspense>
  );
}
