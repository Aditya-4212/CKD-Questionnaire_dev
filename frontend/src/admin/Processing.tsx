import { useEffect, useState } from "react";
import type { Callback, Json, PageProps } from "../types";
import { api, del } from "../shared/api";
import { Button, Empty, LanguageTag, Loading, Notice, PageHeader, useAction } from "../shared/ui";
import { go } from "../shared/nav";

const KINDS: Record<string, Json> = {
  upload: { label: "PDF upload", icon: "⬆" },
  questionnaire: { label: "Questionnaire generation", icon: "✎" },
  evidence: { label: "Evidence extraction", icon: "❝" },
};
const STATUS: Record<string, Json> = {
  done: { label: "done", dot: "bg-emerald-600 text-white", badge: "bg-emerald-100 text-emerald-800", mark: "✓" },
  running: { label: "running", dot: "bg-blue-600 text-white animate-pulse", badge: "bg-blue-100 text-blue-800", mark: "…" },
  error: { label: "problem", dot: "bg-red-600 text-white", badge: "bg-red-100 text-red-800", mark: "!" },
  stopped: { label: "stopped", dot: "bg-amber-500 text-white", badge: "bg-amber-100 text-amber-900", mark: "■" },
};
// Colour the outcome cells of a step's table.
const OUTCOME: Record<string, Json> = {
  kept: "bg-emerald-100 text-emerald-800", reused: "bg-blue-100 text-blue-800", send: "bg-emerald-100 text-emerald-800",
  rejected: "bg-red-100 text-red-800", skip: "bg-slate-100 text-slate-600", skipped: "bg-slate-100 text-slate-600",
};
const ROWS = 6;
// Columns holding sentences get room, so a table never squeezes them into a few words per line.
const WIDE: Record<string, Json> = { Question: "min-w-80", Quote: "min-w-80", "Start of the text": "min-w-80", Why: "min-w-56",
  "Terms found": "min-w-48", Note: "min-w-48" };

const ago = (iso: Json) => {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(iso).toLocaleDateString();
};
const duration = (ms: Json) => (ms == null ? "" : ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`);
const StatusBadge = ({ status }: { status: Json }) => {
  const s = STATUS[status] || STATUS.done;
  return <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${s.badge}`}>{s.label}</span>;
};

/** A long text (prompt, page text, Gemini's reply) folded behind a button, with Copy. */
function LongText({ label, text }: { label: Json; text: Json }) {
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  return (
    <div className="rounded-lg border border-slate-200">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open}
        className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-sm font-medium text-slate-700 hover:bg-slate-50">
        <span>{open ? "▾" : "▸"} {label}</span>
      </button>
      {open && (
        <div className="border-t border-slate-200">
          <div className="flex justify-end px-2 pt-2">
            <Button kind="plain" className="!py-1 text-xs" onClick={() => navigator.clipboard?.writeText(text).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500); })}>
              {copied ? "Copied" : "Copy"}
            </Button>
          </div>
          <pre className="max-h-96 overflow-auto px-3 pb-3 text-xs leading-5 whitespace-pre-wrap text-slate-800">{text}</pre>
        </div>
      )}
    </div>
  );
}

/** Keep/reject results as a list: outcome, the sentence itself, then page · type · reason underneath. */
function ResultList({ table, rows }: { table: Json; rows: Json }) {
  const col = (name: Json) => table.columns.indexOf(name);
  const main = col("Question") >= 0 ? col("Question") : col("Quote");
  const result = col("Result"), why = col("Why");
  const extra = table.columns.map((_c: Json, i: Json) => i).filter((i: Json) => ![main, result, why, col("#")].includes(i));
  return (
    <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200">
      {rows.map((row: Json, r: Json) => (
        <li key={r} className="flex gap-3 px-3 py-2">
          <span className={`h-fit shrink-0 rounded px-1.5 py-0.5 text-xs font-semibold ${OUTCOME[row[result]] || "bg-slate-100"}`}>{row[result]}</span>
          <div className="min-w-0 text-sm">
            <p lang={table.lang} className="text-slate-900">{row[main]}</p>
            <p className="mt-0.5 text-xs text-slate-500">
              {extra.map((i: Json) => `${table.columns[i]} ${row[i]}`).join(" · ")}
              {why >= 0 && row[why] && <> · <span className={row[result] === "rejected" ? "font-medium text-red-700" : "text-slate-600"}>{row[why]}</span></>}
            </p>
          </div>
        </li>
      ))}
    </ul>
  );
}

function StepTable({ table }: { table: Json }) {
  const [all, setAll] = useState(false);
  const outcomeCols = table.columns.map((c: Json, i: Json) => (["Result", "Decision"].includes(c) ? i : -1)).filter((i: Json) => i >= 0);
  const rows = all ? table.rows : table.rows.slice(0, table.layout === "list" ? 15 : ROWS);
  const limit = table.layout === "list" ? 15 : ROWS;
  return (
    <div>
      {table.layout === "list" ? <ResultList table={table} rows={rows} /> : (
      <div className="overflow-x-auto rounded-lg border border-slate-200">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 text-xs text-slate-600">
            <tr>{table.columns.map((c: Json) => <th key={c} className="px-3 py-2 font-semibold whitespace-nowrap">{c}</th>)}</tr>
          </thead>
          <tbody>
            {rows.map((row: Json, r: Json) => (
              <tr key={r} className="border-t border-slate-100 align-top">
                {row.map((cell: Json, i: Json) => (
                  <td key={i} lang={table.lang && i === 1 ? table.lang : undefined}
                    className={`px-3 py-1.5 ${typeof cell === "number" ? "tabular-nums" : ""} ${WIDE[table.columns[i]] || ""}`}>
                    {outcomeCols.includes(i)
                      ? <span className={`rounded px-1.5 py-0.5 text-xs font-semibold ${OUTCOME[cell] || "bg-slate-100"}`}>{cell}</span>
                      : cell}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>)}
      <div className="mt-1 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
        <span>{table.note}</span>
        {table.rows.length > limit && (
          <button type="button" className="font-medium text-blue-700 hover:underline" onClick={() => setAll(!all)}>
            {all ? "Show fewer rows" : `Show all ${table.rows.length} rows`}
          </button>
        )}
      </div>
    </div>
  );
}

function Step({ n, step, last, open, onToggle }: { n: Json; step: Json; last: Json; open: Json; onToggle: Callback }) {
  const s = STATUS[step.status] || STATUS.done;
  const hasDetails = step.table?.rows?.length || step.texts?.length;
  return (
    <li className="relative flex gap-3 pb-5">
      {!last && <span aria-hidden className="absolute top-8 bottom-0 left-[15px] w-px bg-slate-200" />}
      <span className={`z-10 flex size-8 shrink-0 items-center justify-center rounded-full text-sm font-bold ${s.dot}`}
        title={s.label}>{step.status === "done" ? n : s.mark}</span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h3 className="font-semibold text-slate-900">{step.title}</h3>
          <span className="text-xs text-slate-500">{step.status === "running" ? "in progress" : duration(step.ms)}</span>
        </div>
        {step.summary && <p className={`text-sm ${step.status === "error" ? "text-red-700" : "text-slate-700"}`}>{step.summary}</p>}
        {step.stats?.length > 0 && (
          <dl className="mt-2 flex flex-wrap gap-2">
            {step.stats.map(([k, v]: Json) => (
              <div key={k} className="rounded-lg bg-slate-50 px-2.5 py-1 text-xs ring-1 ring-slate-200">
                <dt className="text-slate-500">{k}</dt><dd className="font-semibold text-slate-800">{String(v)}</dd>
              </div>
            ))}
          </dl>
        )}
        {hasDetails ? (
          <button type="button" onClick={onToggle} aria-expanded={open} className="mt-2 text-sm font-medium text-blue-700 hover:underline">
            {open ? "Hide details" : `Show details${step.table?.rows?.length ? ` (${step.table.rows.length} ${step.table.rows.length === 1 ? "row" : "rows"})` : ""}`}
          </button>
        ) : null}
        {open && hasDetails && (
          <div className="mt-2 space-y-2">
            {step.table?.rows?.length > 0 && <StepTable table={step.table} />}
            {step.texts?.map((t: Json) => <LongText key={t.label} {...t} />)}
          </div>
        )}
      </div>
    </li>
  );
}

function RunDetail({ id, onLoaded }: { id: Json; onLoaded: Callback }) {
  const [run, setRun] = useState<Json>(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<Json>({});
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined, alive = true;
    const load = () => api(`/admin/runs/${id}`).then((r) => {
      if (!alive) return;
      setRun(r); setError(""); onLoaded?.(r);
      if (r.status === "running") timer = setTimeout(load, 2000); // watch it live
    }).catch((e) => alive && setError(e.message));
    setRun(null); setOpen({}); load();
    return () => { alive = false; clearTimeout(timer); };
  }, [id]);
  if (!run) return <Loading error={error} />;
  const kind = KINDS[run.kind] || { label: run.kind, icon: "•" };
  const allOpen = run.steps.length > 0 && run.steps.every((_: Json, i: Json) => open[i]);
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs sm:p-5">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-4">
        <div className="min-w-0">
          <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">{kind.icon} {kind.label} · run {run.id}</p>
          <h2 className="mt-0.5 text-lg font-semibold">{run.document_title || "Untitled document"}</h2>
          <p className="mt-1 flex flex-wrap items-center gap-2 text-sm text-slate-600">
            <StatusBadge status={run.status} /> <LanguageTag code={run.language} label={run.language_label} />
            <span>{new Date(run.started_at).toLocaleString()}</span>
            {run.seconds != null && <span>· took {run.seconds} s</span>}
            <span>· {run.steps.length} steps</span>
          </p>
          {run.summary && <p className={`mt-2 text-sm ${run.status === "error" ? "text-red-700" : "text-slate-700"}`}>{run.summary}</p>}
        </div>
        <div className="flex flex-wrap gap-2">
          {run.result?.questionnaire_id && <Button onClick={() => go("questions", { qn: run.result.questionnaire_id })}>Review these questions →</Button>}
          {run.steps.some((s: Json) => s.table?.rows?.length || s.texts?.length) && (
            <Button kind="plain" onClick={() => setOpen(allOpen ? {} : Object.fromEntries(run.steps.map((_: Json, i: Json) => [i, true])))}>
              {allOpen ? "Collapse all" : "Expand all"}
            </Button>
          )}
        </div>
      </div>
      <ol>
        {run.steps.map((s: Json, i: Json) => (
          <Step key={i} n={i + 1} step={s} last={i === run.steps.length - 1} open={Boolean(open[i])}
            onToggle={() => setOpen({ ...open, [i]: !open[i] })} />
        ))}
      </ol>
      {run.status === "running" && <p className="text-sm text-blue-700">Still running: this page updates by itself.</p>}
    </section>
  );
}

export default function Processing({ params = {} }: Partial<PageProps>) {
  const [runs, setRuns] = useState<Json>(null);
  const [error, setError] = useState("");
  const [kind, setKind] = useState(params.kind || "");
  const [docFilter, setDocFilter] = useState(params.doc || "");
  const [selected, setSelected] = useState(params.run ? Number(params.run) : null);
  const { message, busy, run } = useAction();

  const load = () => api("/admin/runs").then((list) => { setRuns(list); setError(""); }).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);
  // Refresh the list while something is running (a generation in another tab, an extraction in the background).
  useEffect(() => {
    if (!runs?.some((r: Json) => r.status === "running")) return;
    const timer = setTimeout(load, 2000);
    return () => clearTimeout(timer);
  }, [runs]);

  if (!runs) return <Loading error={error} />;
  const docs: [string, string][] = [...new Map<string, string>(runs.filter((r: Json) => r.document_id).map((r: Json) => [String(r.document_id), r.document_title])).entries()];
  const shown = runs.filter((r: Json) => (!kind || r.kind === kind) && (!docFilter || String(r.document_id) === String(docFilter)));
  const current = selected ?? shown[0]?.id;
  const pick = (id: Json) => {
    setSelected(id);
    history.replaceState(null, "", `#processing?run=${id}`); // remember it without reloading the page
    if (innerWidth < 1024) setTimeout(() => document.getElementById("run-detail")?.scrollIntoView({ behavior: "smooth" }), 50);
  };
  const clear = () => confirm("Delete the recorded history of steps? Documents, questions and answers are not touched.")
    && run("clear", async () => { await del("/admin/runs"); setSelected(null); await load(); }, "History cleared.");

  return (
    <>
      <PageHeader step="Behind the scenes" title="Processing steps"
        actions={runs.length > 0 && <Button kind="plain" busy={busy === "clear"} onClick={clear}>Clear history</Button>}>
        Every PDF upload, questionnaire generation and evidence extraction, step by step: the text taken from each page,
        which pages were chosen and why, exactly what was sent to Gemini, what came back, and why each suggestion was kept
        or rejected. Open <b>Show details</b> on a step for its table, the full prompt or Gemini's raw reply.
      </PageHeader>
      <Notice message={message} />
      {runs.length === 0 ? (
        <Empty>Nothing recorded yet. Upload a PDF or generate a questionnaire on the Documents page, then come back here.</Empty>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[20rem_minmax(0,1fr)]">
          <div className="space-y-2">
            <div className="grid grid-cols-2 gap-2 lg:grid-cols-1">
              <select aria-label="Kind of run" value={kind} onChange={(e) => setKind(e.target.value)}>
                <option value="">All kinds</option>
                {Object.entries<Json>(KINDS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
              </select>
              <select aria-label="Document" value={docFilter} onChange={(e) => setDocFilter(e.target.value)}>
                <option value="">All documents</option>
                {docs.map(([id, title]) => <option key={id} value={id}>{title}</option>)}
              </select>
            </div>
            {shown.length === 0 && <Empty>No runs match.</Empty>}
            <ul className="space-y-2 lg:max-h-[calc(100vh-16rem)] lg:overflow-y-auto lg:pr-1">
              {shown.map((r: Json) => {
                const k = KINDS[r.kind] || { label: r.kind, icon: "•" };
                return (
                  <li key={r.id}>
                    <button type="button" onClick={() => pick(r.id)} aria-current={r.id === current}
                      className={`w-full rounded-xl border p-3 text-left ${r.id === current ? "border-blue-500 bg-blue-50 ring-2 ring-blue-100" : "border-slate-200 bg-white hover:border-slate-300"}`}>
                      <span className="flex items-center justify-between gap-2 text-xs text-slate-500">
                        <span className="font-semibold">{k.icon} {k.label}</span><StatusBadge status={r.status} />
                      </span>
                      <span className="mt-1 block truncate font-medium text-slate-900">{r.document_title || "Untitled document"}</span>
                      <span className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
                        <LanguageTag code={r.language} label={r.language_label} />
                        {ago(r.started_at)}{r.seconds != null && ` · ${r.seconds} s`} · {r.step_count} steps
                      </span>
                      {r.summary && <span className="mt-1 line-clamp-2 block text-xs text-slate-600">{r.summary}</span>}
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
          <div id="run-detail" className="min-w-0">
            {current ? <RunDetail id={current} onLoaded={(r: Json) => {
              // keep the list's copy in step with the live detail
              setRuns((list: Json) => list && list.map((x: Json) => (x.id === r.id && x.status !== r.status ? { ...x, status: r.status, summary: r.summary, seconds: r.seconds, step_count: r.steps.length } : x)));
            }} /> : <Empty>Choose a run on the left.</Empty>}
          </div>
        </div>
      )}
    </>
  );
}
