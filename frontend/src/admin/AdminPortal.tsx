import { lazy, Suspense, useEffect, useState } from "react";
import type { ComponentType, ReactNode } from "react";
import type { Json } from "../types";
import { api } from "../shared/api";
import { Loading, useData } from "../shared/ui";
import { activeJobs, useJobs } from "../shared/jobs";
import Dashboard from "./Dashboard";
import Documents from "./Documents";
import Evidence from "./Evidence";
import Variables from "./Variables";
import Questions from "./Questions";
import Questionnaires from "./Questionnaires";
import Fieldwork from "./Fieldwork";
import Responses from "./Responses";
import Analysis from "./Analysis";
// Loaded only when opened: the map library is large and field workers never need it.
const MapPage = lazy(() => import("./MapPage"));
import Activity from "./Activity";
import Studies from "../studio/Studio";

// Grouped by workflow stage. The number after a label is how many things on that page need attention.
type Page = ComponentType<any>;
type Counts = Json;
type Item = [key: string, label: string, Page: Page, count?: (d: Counts) => number];
const GROUPS: [group: string, items: Item[]][] = [
  ["Overview", [["dashboard", "Dashboard", Dashboard]]],
  ["Research studies", [["studies", "Studies", Studies]]],
  ["Sources", [
    ["documents", "Documents", Documents, (d) => d.documents_working],
    ["evidence", "Evidence", Evidence, (d) => d.evidence_unchecked],
    ["variables", "Variables", Variables, (d) => d.variables_pending],
  ]],
  ["Review", [
    ["questions", "Review questions", Questions, (d) => d.questions_blocked],
  ]],
  ["Publish", [["questionnaires", "Publish", Questionnaires, (d) => d.questionnaires_ready]]],
  ["Collect", [
    ["fieldwork", "Fieldwork & links", Fieldwork],
    ["responses", "Responses", Responses, (d) => d.surveys_draft],
  ]],
  ["Results", [["analysis", "Analysis & export", Analysis], ["map", "Interview map", MapPage]]],
  ["Behind the scenes", [["processing", "Processing & history", Activity, (d) => d.runs_running]]],
];
const PAGES: Record<string, { label: string; Page: Page; count?: (d: Counts) => number }> = Object.fromEntries(GROUPS.flatMap(([, items]) => items.map(([key, label, Page, count]) => [key, { label, Page, count }])));

// Hash routes: "#questions" or "#questions?qn=3" (open a page with a filter already applied).
// Studies: "#studies", "#new" (a new study) and "#study/12/review" (one study at one step) all open Studies.
const parseHash = () => {
  const [path, query = ""] = location.hash.slice(1).split("?");
  const params = Object.fromEntries(new URLSearchParams(query));
  const [name, id, step] = path.split("/");
  if (name === "study" && id) return { page: "studies", params: { ...params, study: id, step } };
  if (name === "new") return { page: "studies", params: { ...params, new: "1" } };
  // Generation history is a tab of "Processing & history" (old #history links still work).
  if (name === "history") return { page: "processing", params: { ...params, tab: "history" } };
  return { page: PAGES[name] ? name : "dashboard", params };
};

/** Uploads and generations still running, shown on every page so switching pages never hides them. */
function JobsBar({ page, serverWorking }: { page: string; serverWorking: number }) {
  const jobs = useJobs();
  const { uploads, generations } = activeJobs(jobs);
  const finished = jobs.result && page !== "documents";
  if (!uploads.length && !generations.length && !finished && !(serverWorking && page !== "documents")) return null;
  const parts: string[] = [];
  if (uploads.length) {
    const now = uploads.find((u) => u.state !== "waiting") || uploads[0];
    const pct = now.state === "sending" ? ` ${Math.round(now.progress * 100)}%` : now.state === "reading" ? " · reading the text" : "";
    parts.push(`Uploading “${now.name}”${pct}${uploads.length > 1 ? ` (+${uploads.length - 1} waiting)` : ""}`);
  }
  for (const g of generations) parts.push(`Generating a questionnaire from “${g.title}”`);
  if (!parts.length && serverWorking) parts.push(`${serverWorking} document${serverWorking === 1 ? " is" : "s are"} being worked on`);
  return (
    <div role="status" className="fixed inset-x-0 bottom-0 z-40 flex justify-center p-3 lg:left-60">
      <div className={`flex max-w-3xl flex-wrap items-center gap-3 rounded-xl px-4 py-2.5 text-sm shadow-lg ${
        finished && !parts.length ? (jobs.result.failed ? "bg-red-700 text-white" : "bg-emerald-700 text-white") : "bg-slate-900 text-white"}`}>
        {parts.length ? <>
          <span className="inline-block size-2 animate-pulse rounded-full bg-sky-300" aria-hidden />
          <span className="min-w-0">{parts.join(" · ")}</span>
        </> : <span>{jobs.result.failed ? `Could not generate from “${jobs.result.document}”.` : `✓ ${jobs.result.added} questions generated from “${jobs.result.document}”.`}</span>}
        {page !== "documents" && <a href="#documents" className="rounded-lg bg-white/15 px-2.5 py-1 font-medium hover:bg-white/25">Open Documents</a>}
      </div>
    </div>
  );
}

export default function AdminPortal({ topBar, loginRequired, onOpenField }:
  { topBar: (right?: ReactNode) => ReactNode; loginRequired: boolean; onOpenField?: () => void }) {
  const [route, setRoute] = useState(parseHash);
  const [counts, setCounts] = useState<Json>(null);
  const [menu, setMenu] = useState(false);
  const { page, params } = route;
  const meta = useData("/admin/meta");

  const refreshCounts = () => api("/admin/dashboard").then(setCounts).catch(() => {});
  const jobs = useJobs();
  useEffect(() => { refreshCounts(); }, [jobs.changes]);
  // While the server is still working on documents (e.g. after a reload), keep the badge up to date.
  useEffect(() => {
    if (!counts?.documents_working) return;
    const timer = setInterval(refreshCounts, 4000);
    return () => clearInterval(timer);
  }, [counts?.documents_working]);
  useEffect(() => {
    const change = () => { setRoute(parseHash()); setMenu(false); refreshCounts(); };
    addEventListener("hashchange", change);
    refreshCounts();
    return () => removeEventListener("hashchange", change);
  }, []);

  const { Page } = PAGES[page];
  const nav = (
    <nav aria-label="Admin pages" className="space-y-4 text-sm">
      {GROUPS.map(([group, items]) => (
        <div key={group}>
          <p className="mb-1 px-3 text-[11px] font-semibold tracking-wider text-slate-500 uppercase">{group}</p>
          {items.map(([key, label, , count]) => {
            const n = counts && count ? count(counts) : 0;
            return (
              <a key={key} href={`#${key}`} aria-current={key === page ? "page" : undefined}
                className={`flex items-center justify-between rounded-lg px-3 py-2 ${key === page ? "bg-blue-50 font-semibold text-blue-900" : "text-slate-700 hover:bg-slate-100"}`}>
                {label}
                {n > 0 && <span className="rounded-full bg-amber-100 px-2 text-xs font-semibold text-amber-900">{n}</span>}
              </a>
            );
          })}
        </div>
      ))}
      {onOpenField && (
        <div className="border-t border-slate-200 pt-3">
          <button type="button" onClick={onOpenField}
            className="flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-slate-700 hover:bg-slate-100">
            Field survey portal <span aria-hidden>→</span>
          </button>
        </div>
      )}
    </nav>
  );

  const menuButton = (
    <button type="button" className="rounded-lg border border-white/30 px-3 py-1.5 text-sm lg:hidden" onClick={() => setMenu(!menu)} aria-expanded={menu}>
      ☰<span className="ml-1 hidden sm:inline">{PAGES[page].label}</span>
    </button>
  );

  return (
    <div className="min-h-screen">
      {topBar(menuButton)}
      {/* Full width at every size and zoom level: the sidebar stays at the left edge, the page uses the rest. */}
      <div className="flex min-h-[calc(100vh-58px)] w-full">
        <div className="hidden w-60 shrink-0 border-r border-slate-200 bg-white lg:block">
          <aside className="sticky top-[58px] max-h-[calc(100vh-58px)] overflow-y-auto p-3">{nav}</aside>
        </div>
        {menu && (
          <div className="fixed inset-0 z-40 bg-slate-900/40 lg:hidden" onClick={() => setMenu(false)}>
            <aside className="h-full w-72 overflow-y-auto bg-white p-3 shadow-xl" onClick={(e) => e.stopPropagation()}>{nav}</aside>
          </div>
        )}
        <main className="min-w-0 flex-1 space-y-4 p-4 pb-24 sm:p-6 sm:pb-24">
          {meta.data
            ? <Suspense fallback={<Loading />}>
                <Page key={location.hash} meta={{ ...meta.data, login_required: loginRequired }} reloadMeta={meta.reload}
                  params={params} onChange={refreshCounts} onOpenField={onOpenField} />
              </Suspense>
            : <Loading error={meta.error} />}
          <JobsBar page={page} serverWorking={counts?.documents_working || 0} />
        </main>
      </div>
    </div>
  );
}
