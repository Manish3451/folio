/**
 * Every route (CONTRACTS "Frontend routes"):
 *   public  /  /product  /use-cases  /pricing  /docs        (PublicLayout)
 *           /signup  /login  /forgot  /reset                 (AuthLayout)
 *   app     /app/onboarding                                  (AppGate only, no sidebar)
 *           /app  /app/upload  /app/pipeline  /app/documents/:id  /app/review[/:id]  /app/cases[/:id]
 *           /app/ask  /app/schemas[/:docType]  /app/rules  /app/evals  /app/analytics
 *           /app/integrations  /app/settings                 (AppGate + AppShell)
 */
import { Link, Route, Routes } from "react-router";
import { AppGate } from "./layouts/AppGate";
import { AppShell } from "./layouts/AppShell";
import { AuthLayout, PublicLayout } from "./layouts/PublicLayout";
import Analytics from "./pages/app/Analytics";
import Ask from "./pages/app/Ask";
import CaseView from "./pages/app/CaseView";
import Cases from "./pages/app/Cases";
import DocumentView from "./pages/app/DocumentView";
import Evals from "./pages/app/Evals";
import Inbox from "./pages/app/Inbox";
import Integrations from "./pages/app/Integrations";
import Onboarding from "./pages/app/Onboarding";
import Pipeline from "./pages/app/Pipeline";
import Review from "./pages/app/Review";
import Rules from "./pages/app/Rules";
import Schemas from "./pages/app/Schemas";
import Settings from "./pages/app/Settings";
import Upload from "./pages/app/Upload";
import { Forgot, Login, Reset, Signup } from "./pages/public/Auth";
import Docs from "./pages/public/Docs";
import Landing from "./pages/public/Landing";
import Pricing from "./pages/public/Pricing";
import Product from "./pages/public/Product";
import UseCases from "./pages/public/UseCases";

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
  );
}
