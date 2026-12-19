import { useEffect, useState } from "react";
import type { Callback, Json, PageProps } from "../types";
import { api, download, post } from "../shared/api";
import { Button, Empty, LanguageTag, Loading, Notice, PageHeader, safeFileName, useAction } from "../shared/ui";
import { go } from "../shared/nav";

const TYPES: Record<string, Json> = { yes_no: "Yes/No", number: "Number", single_choice: "Multiple choice", scale: "Rating scale" };
const OUTCOME: Record<string, Json> = {
  kept: ["kept", "bg-emerald-100 text-emerald-800"],
  reused: ["kept (same as before)", "bg-blue-100 text-blue-800"],
  rejected: ["rejected by the checks", "bg-red-100 text-red-800"],
};
const REVIEW: Record<string, Json> = {
  draft: "bg-amber-100 text-amber-900", approved: "bg-green-100 text-green-800", rejected: "bg-red-100 text-red-800",
};
const FILTERS = {
  "": "All suggestions",
  kept: "Kept by the app",
  rejected: "Rejected by the checks",
  unused: "Rejected and not used yet",
  you_rejected: "Rejected by you in review",
  approved: "Approved by you",
};
const matches = (i: Json, f: Json) => !f
  || (f === "kept" && i.outcome !== "rejected")
  || (f === "rejected" && i.outcome === "rejected")
  || (f === "unused" && i.outcome === "rejected" && !i.question_id)
  || (f === "you_rejected" && i.question_status === "rejected")
  || (f === "approved" && i.question_status === "approved");

function Suggestion({ item, onUse, busy, used }: { item: Json; onUse: Callback; busy: Json; used: Json }) {
  const [source, setSource] = useState(false);
  const [label, colour] = OUTCOME[item.outcome] || [item.outcome, "bg-slate-100"];
  return (
    <li className="px-4 py-3">
      <div className="flex flex-wrap items-center gap-1.5 text-xs">
        <span className="text-slate-400 tabular-nums">#{item.position}</span>
        <span className={`rounded px-1.5 py-0.5 font-semibold ${colour}`}>{label}</span>
        {item.question_code && (
          <span className={`rounded px-1.5 py-0.5 font-semibold ${REVIEW[item.question_status] || "bg-slate-100"}`}>
            {item.question_code} · {item.question_status === "rejected" ? "rejected by you" : item.question_status}
          </span>
        )}
        {item.question_id === null && item.outcome !== "rejected" && <span className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-600">question deleted</span>}
      </div>
      <p lang={item.language} className="mt-1 font-medium text-slate-900">{item.text}</p>
      {item.text_en && <p className="text-sm text-slate-600">{item.text_en}</p>}
      {item.options?.length > 0 && (
        <div className="mt-1 flex flex-wrap gap-1">
          {item.options.map((o: Json, i: Json) => <span key={i} lang={item.language} className="rounded border border-slate-200 px-1.5 py-0.5 text-xs text-slate-700">{item.response_type === "scale" ? `${i + 1} · ` : ""}{o}</span>)}
        </div>
      )}
      <p className="mt-1 text-xs text-slate-500">
        {TYPES[item.response_type] || item.response_type} · page {item.page} · {item.domain}
        {item.reason && <> · <span className={item.outcome === "rejected" ? "font-medium text-red-700" : ""}>{item.reason}</span></>}
        {" · "}<button type="button" className="font-medium text-blue-700 hover:underline" onClick={() => setSource(!source)}>{source ? "hide source" : "source quote"}</button>
      </p>
      {source && <blockquote className="mt-1 border-l-4 border-blue-300 bg-slate-50 px-3 py-1.5 text-sm text-slate-700">“{item.quote}” <span className="text-xs text-slate-500">(PDF page {item.page})</span></blockquote>}
      {item.outcome === "rejected" && !item.question_id && (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <Button kind="plain" className="!py-1 text-xs" busy={busy} onClick={onUse}>Use this question</Button>
          <span className="text-xs text-slate-500">Saves it as a draft question to review like any other.</span>
        </div>
      )}
      {used && <p className="mt-1 text-xs text-emerald-800">{used}</p>}
    </li>
  );
}

function Generation({ gen, filter, open, onToggle, onUse, busy, used }: { gen: Json; filter: Json; open: Json; onToggle: Callback; onUse: Callback; busy: Json; used: Json }) {
  const kept = gen.items.filter((i: Json) => i.outcome !== "rejected").length;
  const shown = gen.items.filter((i: Json) => matches(i, filter));
  return (
    <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-2 bg-slate-50 px-4 py-3">
        <button type="button" onClick={onToggle} aria-expanded={open} className="min-w-0 text-left">
          <span className="font-semibold">{open ? "▾" : "▸"} Generation {gen.number}</span>
          <span className="ml-2 inline-flex flex-wrap items-center gap-1.5 text-sm text-slate-600">
            <LanguageTag code={gen.language} label={gen.language_label} always />
            {new Date(gen.created_at).toLocaleString()}
            {gen.fresh && <span className="rounded bg-sky-100 px-1.5 text-xs font-semibold text-sky-900">new suggestions</span>}
            {gen.status === "error" && <span className="rounded bg-red-100 px-1.5 text-xs font-semibold text-red-800">nothing saved</span>}
            <span>· {gen.items.length} suggested: <b className="text-emerald-800">{kept} kept</b>, <b className="text-red-700">{gen.items.length - kept} rejected</b></span>
          </span>
        </button>
        <div className="flex flex-wrap gap-2">
          {gen.questionnaire_id && <Button kind="plain" className="!py-1 text-xs" onClick={() => go("questions", { qn: gen.questionnaire_id })}>Open its questions</Button>}
          {gen.run_id && <Button kind="plain" className="!py-1 text-xs" onClick={() => go("processing", { run: gen.run_id })}>See every step</Button>}
        </div>
      </div>
      {open && (shown.length ? (
        <ul className="divide-y divide-slate-100">
          {shown.map((i: Json) => <Suggestion key={i.id} item={i} busy={busy === `use${i.id}`} used={used[i.id]} onUse={() => onUse(i, gen)} />)}
        </ul>
      ) : <Empty>No suggestions in this generation match the filter.</Empty>)}
    </section>
  );
}

function DocumentHistory({ documentId }: { documentId: Json }) {
  const [data, setData] = useState<Json>(null);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState("");
  const [language, setLanguage] = useState("");
  const [text, setText] = useState("");
  const [open, setOpen] = useState<Json>({});
  const [used, setUsed] = useState<Json>({});
  const { message, busy, run } = useAction();
  const load = () => api(`/admin/history/${documentId}`).then((d) => {
    setData(d); setError("");
    setOpen((o: Json) => (Object.keys(o).length ? o : { [d.generations[0]?.run_id]: true })); // newest open
  }).catch((e) => setError(e.message));
  useEffect(() => { setData(null); setOpen({}); load(); }, [documentId]);
  if (!data) return <Loading error={error} />;

  const use = (item: Json, gen: Json) => run(`use${item.id}`, async () => {
    let r;
    try { // add it to the questionnaire of its generation when it fits (same language)
      r = gen.questionnaire_id ? await post(`/admin/history/items/${item.id}/use`, { questionnaire_id: gen.questionnaire_id }) : null;
    } catch { r = null; }
    r = r || await post(`/admin/history/items/${item.id}/use`, {});
    setUsed({ ...used, [item.id]: `Saved as ${r.code} (draft${r.language !== item.language ? ", English" : ""})`
      + (r.added_to ? ` and added to “${r.added_to}”.` : ". Add it to a questionnaire from Review questions.")
      + (r.note ? ` ${r.note}` : "") });
    await load();
  });
  const words = text.trim().toLowerCase();
  const gens = data.generations
    .filter((g: Json) => !language || g.language === language)
    .map((g: Json) => ({ ...g, items: g.items.filter((i: Json) => !words || `${i.text} ${i.text_en} ${i.variable_name}`.toLowerCase().includes(words)) }));
  const languages: [string, string][] = [...new Map<string, string>(data.generations.map((g: Json) => [g.language, g.language_label])).entries()];
  const allOpen = gens.every((g: Json) => open[g.run_id]);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="text-lg font-semibold">{data.document_title}</h2>
          <p className="text-sm text-slate-600">{data.generations.length} generations · {data.generations.reduce((n: Json, g: Json) => n + g.items.length, 0)} suggestions stored
            {!data.document_exists && " · the PDF itself has been deleted"}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button kind="plain" onClick={() => setOpen(allOpen ? {} : Object.fromEntries(gens.map((g: Json) => [g.run_id, true])))}>{allOpen ? "Collapse all" : "Expand all"}</Button>
          <Button kind="plain" busy={busy === "xlsx"} onClick={() => run("xlsx", () => download(`/admin/history-export?document_id=${documentId}`, `${safeFileName(data.document_title, "document")}_all_suggestions.xlsx`))}>Download (Excel)</Button>
        </div>
      </div>
      <div className="grid gap-2 sm:grid-cols-[1fr_1fr_1.4fr]">
        <select aria-label="Show" value={filter} onChange={(e) => setFilter(e.target.value)}>
          {Object.entries<Json>(FILTERS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <select aria-label="Language" value={language} onChange={(e) => setLanguage(e.target.value)}>
          <option value="">All languages</option>
          {languages.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <input aria-label="Search" value={text} onChange={(e) => setText(e.target.value)} placeholder="Search words, English meaning, variable" />
      </div>
      <Notice message={message} />
      {gens.map((g: Json) => (
        <Generation key={g.run_id} gen={g} filter={filter} open={Boolean(open[g.run_id])} busy={busy} used={used}
          onToggle={() => setOpen({ ...open, [g.run_id]: !open[g.run_id] })} onUse={use} />
      ))}
    </div>
  );
}

export default function History({ meta, params = {} }: PageProps) {
  const [docs, setDocs] = useState<Json>(null);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState(params.doc ? Number(params.doc) : null);
  const { busy, run } = useAction();
  useEffect(() => { api("/admin/history").then(setDocs).catch((e) => setError(e.message)); }, []);
  if (!docs) return <Loading error={error} />;
  const current = selected ?? docs[0]?.document_id;
  const pick = (id: Json) => {
    setSelected(id);
    history.replaceState(null, "", `#history?doc=${id}`);
    if (innerWidth < 1024) setTimeout(() => document.getElementById("doc-history")?.scrollIntoView({ behavior: "smooth" }), 50);
  };
  return (
    <>
      <PageHeader step="Step 2 · Review" title="Generation history"
        actions={docs.length > 0 && <Button kind="plain" busy={busy === "all"} onClick={() => run("all", () => download("/admin/history-export", "all_generated_questions.xlsx"))}>Download everything (Excel)</Button>}>
        Every question Gemini has suggested from each PDF, in every generation, kept or not. Each one shows what the
        app's checks decided and why, and your review decision if it was saved. Bring back a question that was missed
        with <b>Use this question</b>. To get different suggestions from the same PDF, tick <b>Ask for new suggestions</b> beside
        Generate on the Documents page.
      </PageHeader>
      {docs.length === 0 ? (
        <Empty>Nothing yet. Generate a patient questionnaire from a PDF on the Documents page; every suggestion will be kept here.</Empty>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[18rem_minmax(0,1fr)]">
          <ul className="space-y-2 lg:max-h-[calc(100vh-14rem)] lg:overflow-y-auto lg:pr-1">
            {docs.map((d: Json) => (
              <li key={d.document_id}>
                <button type="button" onClick={() => pick(d.document_id)} aria-current={d.document_id === current}
                  className={`w-full rounded-xl border p-3 text-left ${d.document_id === current ? "border-blue-500 bg-blue-50 ring-2 ring-blue-100" : "border-slate-200 bg-white hover:border-slate-300"}`}>
                  <span className="block font-medium text-slate-900">{d.document_title}</span>
                  <span className="mt-1 block text-xs text-slate-600">{d.runs} {d.runs === 1 ? "generation" : "generations"} · {d.suggestions} suggestions</span>
                  <span className="mt-0.5 block text-xs"><b className="text-emerald-800">{d.kept} kept</b> · <b className="text-red-700">{d.rejected} rejected</b></span>
                  <span className="mt-1 flex flex-wrap gap-1">{d.languages.map((l: Json) => <LanguageTag key={l} code={l} label={meta?.languages?.[l]?.label || l} always />)}</span>
                </button>
              </li>
            ))}
          </ul>
          <div id="doc-history" className="min-w-0">{current ? <DocumentHistory documentId={current} /> : null}</div>
        </div>
      )}
    </>
  );
}
