import { useState } from "react";
import { useAuth } from "./context/AuthContext.jsx";
import AuthBar from "./components/AuthBar.jsx";
import Workspace from "./components/Workspace.jsx";
import DocumentsTab from "./components/DocumentsTab.jsx";
import AuditTab from "./components/AuditTab.jsx";
import EvalTab from "./components/EvalTab.jsx";
import { Banner, Spinner, cx } from "./components/ui.jsx";
import { SHOW_DEMO } from "./lib/demo.js";

const TABS = [
  { id: "workspace", label: "Agentic Workspace" },
  { id: "docs", label: "Knowledge Base" },
  { id: "audit", label: "Security Audit Log" },
  { id: "eval", label: "Evaluation Benchmark" },
];

export default function App() {
  const { user, booting } = useAuth();
  const [tab, setTab] = useState("workspace");

  return (
    <div className="min-h-screen bg-grid">
      <AuthBar />
      <main className="mx-auto max-w-[1400px] px-5 py-5">
        {booting ? (
          <div className="flex items-center gap-2 py-20 text-sm text-zinc-500"><Spinner /> Restoring session...</div>
        ) : !user ? (
          <div className="mx-auto mt-16 max-w-xl">
            <Banner tone="zinc" title="Sign in to continue">
              Every request is authenticated and scoped to your tenant, role and department.
              {SHOW_DEMO
                ? " Use the local demo account buttons above to switch identities instantly."
                : " Enter your credentials above."}
            </Banner>
          </div>
        ) : (
          <>
            <nav className="mb-5 flex gap-1 overflow-x-auto border-b border-zinc-800">
              {TABS.map((t) => (
                <button
                  key={t.id}
                  onClick={() => setTab(t.id)}
                  className={cx(
                    "whitespace-nowrap border-b-2 px-4 py-2.5 text-sm font-medium transition",
                    tab === t.id ? "border-emerald-400 text-emerald-300" : "border-transparent text-zinc-500 hover:text-zinc-300",
                  )}
                >
                  {t.label}
                </button>
              ))}
            </nav>
            {/* key={user_id}: switching identity remounts the tab so nothing from the previous
                user's session (answers, evidence, tables) can linger on screen. */}
            {tab === "workspace" && <Workspace key={user.user_id} />}
            {tab === "docs" && <DocumentsTab key={user.user_id} />}
            {tab === "audit" && <AuditTab key={user.user_id} />}
            {tab === "eval" && <EvalTab key={user.user_id} />}
          </>
        )}
      </main>
    </div>
  );
}
