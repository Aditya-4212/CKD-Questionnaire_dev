import { useEffect, useRef, useState } from "react";
import type { Callback, Json, StepProps } from "../types";
import { api, del, post, uploadWithProgress } from "../shared/api";
import { Button, Loading, Notice, useAction } from "../shared/ui";
import { StepHeader } from "./TopicStep";

const STATUS: Record<string, Json> = {
  waiting: ["Waiting to be read", "bg-slate-100 text-slate-700"],
  running: ["Reading…", "bg-blue-100 text-blue-800 animate-pulse"],
  done: ["Ready", "bg-green-100 text-green-800"],
  error: ["Problem", "bg-red-100 text-red-800"],
};

function KeyInformation({ d }: { d: Json }) {
  const [quote, setQuote] = useState<Json>(null);
  const i = d.insight || {};
  if (d.status !== "done") return <p className="text-sm text-slate-600">{d.message || "Not read yet."}</p>;
  return (
    <div className="space-y-5 text-sm">
      <p className="text-slate-800">{i.summary}</p>
      {i.findings?.length > 0 && (
        <div>
          <h4 className="mb-2 font-semibold text-slate-500">Key findings</h4>
          <ul className="space-y-2">
            {i.findings.map((f: Json, n: Json) => (
              <li key={n} className="rounded-lg bg-slate-50 p-3">
                <p>{f.finding}</p>
                <p className="mt-1 text-xs text-slate-500">
                  Page {f.page} · {f.verified ? <span className="text-green-700">quote checked on the page</span> : <span className="text-amber-700">quote not found word for word</span>}
                  {" · "}<button type="button" className="text-blue-700 hover:underline" onClick={() => setQuote(quote === n ? null : n)}>{quote === n ? "hide quote" : "show quote"}</button>
                </p>
                {quote === n && <blockquote className="mt-2 border-l-4 border-slate-300 pl-3 text-slate-700">“{f.quote}”</blockquote>}
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="grid gap-5 sm:grid-cols-2">
        {i.concepts?.length > 0 && (
          <div>
            <h4 className="mb-2 font-semibold text-slate-500">Important concepts</h4>
            <ul className="space-y-1.5">{i.concepts.map((c: Json) => <li key={c.name}><span className="font-medium">{c.name}</span> <span className="text-slate-600">– {c.explanation}</span> <span className="text-xs text-slate-400">p. {c.page}</span></li>)}</ul>
          </div>
        )}
        {i.variables?.length > 0 && (
          <div>
            <h4 className="mb-2 font-semibold text-slate-500">Things to measure</h4>
            <ul className="space-y-1.5">{i.variables.map((v: Json) => <li key={v.name}><span className="font-medium">{v.label}</span> <span className="text-slate-600">– {v.description}</span> <span className="text-xs text-slate-400">p. {v.page}</span></li>)}</ul>
          </div>
        )}
      </div>
      {i.sections?.length > 0 && (
        <div>
          <h4 className="mb-2 font-semibold text-slate-500">Most relevant sections</h4>
          <ul className="space-y-1.5">{i.sections.map((x: Json, n: Json) => <li key={n}><span className="text-xs text-slate-400">p. {x.page}</span> <span className="font-medium">{x.title}</span> <span className="text-slate-600">– {x.why}</span></li>)}</ul>
        </div>
      )}
      {i.pages_sent && <p className="text-xs text-slate-500">Read for this: pages {i.pages_sent.join(", ")} (the ones that mention your topic most).</p>}
    </div>
  );
}

function FullText({ studyId, detail, page, setPage }: { studyId: Json; detail: Json; page: Json; setPage: Callback }) {
  const [text, setText] = useState<Json>(null);
  const info = detail.page_list.find((p: Json) => p.number === page);
  useEffect(() => {
    setText(null);
    api(`/admin/studies/${studyId}/documents/${detail.id}/pages/${page}`).then((p) => setText(p.text)).catch((e) => setText(`(${e.message})`));
  }, [page]);
  const pages = detail.page_list.map((p: Json) => p.number);
  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center gap-2 text-sm">
        <Button kind="plain" className="!py-1" disabled={page <= pages[0]} onClick={() => setPage(page - 1)}>←</Button>
        <select aria-label="Page" className="!w-auto" value={page} onChange={(e) => setPage(Number(e.target.value))}>
          {detail.page_list.map((p: Json) => <option key={p.number} value={p.number}>{detail.kind === "PDF" ? "Page" : "Part"} {p.number}{p.label ? ` (printed ${p.label})` : ""}{!p.readable ? " – no text" : p.score ? " ★" : ""}</option>)}
        </select>
        <Button kind="plain" className="!py-1" disabled={page >= pages.at(-1)} onClick={() => setPage(page + 1)}>→</Button>
        {info && <span className="text-slate-500">{info.chars.toLocaleString()} characters</span>}
      </div>
      {info && !info.readable && <p className="mb-2 rounded-lg bg-amber-50 p-2 text-sm text-amber-900">No readable text on this page (it may be an image or a scan). It is not used.</p>}
      <pre className="max-h-[28rem] overflow-auto rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm whitespace-pre-wrap">{text ?? "Loading…"}</pre>
    </div>
  );
}

function DocumentCard({ study, d, open, onToggle, onChanged }: { study: Json; d: Json; open: Json; onToggle: Callback; onChanged: Callback }) {
  const [tab, setTab] = useState("key");
  const [detail, setDetail] = useState<Json>(null);
  const [page, setPage] = useState(1);
  const { message, busy, run } = useAction();
  useEffect(() => {
    if (open) api(`/admin/studies/${study.id}/documents/${d.id}`).then(setDetail).catch(() => {});
  }, [open, d.status]);
  const [label, colour] = STATUS[d.status] || STATUS.waiting;
  const readPage = (n: Json) => { setPage(n); setTab("text"); };
  return (
    <li className="rounded-2xl border border-slate-200 bg-white">
      <button type="button" onClick={onToggle} aria-expanded={open} className="flex w-full flex-wrap items-center gap-3 p-4 text-left">
        <span className="min-w-0 flex-1">
          <span className="block font-semibold">{d.title}</span>
          <span className="text-sm text-slate-600">{d.kind} · {d.pages} {d.kind === "PDF" ? "pages" : "parts"} · {d.relevant_pages} about your topic
            {d.unreadable.length > 0 && <span className="text-amber-700"> · {d.unreadable.length} without text</span>}</span>
        </span>
        <span className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${colour}`}>{label}</span>
        <span aria-hidden className="text-slate-400">{open ? "▴" : "▾"}</span>
      </button>
      {(d.problems.length > 0 || d.status === "error") && (
        <div className="mx-4 mb-3 rounded-lg bg-amber-50 p-3 text-sm text-amber-900">
          {d.problems.map((p: Json) => <p key={p}>{p}</p>)}
          {d.status === "error" && !d.problems.includes(d.message) && <p>{d.message}</p>}
        </div>
      )}
      {open && (
        <div className="border-t border-slate-100 p-4">
          <div role="tablist" className="mb-4 flex gap-1 border-b border-slate-200">
            {[["key", "Key information"], ["relevant", "Relevant pages"], ["text", "Extracted text"]].map(([k, t]) => (
              <button key={k} role="tab" type="button" aria-selected={tab === k} onClick={() => setTab(k)}
                className={`-mb-px border-b-2 px-3 py-2 text-sm ${tab === k ? "border-blue-700 font-semibold text-blue-800" : "border-transparent text-slate-600 hover:text-slate-900"}`}>{t}</button>
            ))}
          </div>
          {tab === "key" && <KeyInformation d={d} />}
          {tab === "relevant" && (!detail ? <Loading /> : detail.relevant.length === 0 ? <p className="text-sm text-slate-600">No page mentions the topic's key words ({detail.words.slice(0, 8).join(", ")}).</p> : (
            <ul className="space-y-2">
              {detail.relevant.map((r: Json) => (
                <li key={r.page} className="rounded-lg bg-slate-50 p-3 text-sm">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-medium">{d.kind === "PDF" ? "Page" : "Part"} {r.page}{r.label ? ` (printed ${r.label})` : ""}</span>
                    <button type="button" className="text-blue-700 hover:underline" onClick={() => readPage(r.page)}>Read page</button>
                  </div>
                  <p className="mt-1 text-slate-700">{r.snippet}</p>
                  <p className="mt-1 flex flex-wrap gap-1">{r.words.map((w: Json) => <span key={w} className="rounded bg-white px-1.5 py-0.5 text-xs text-slate-600 ring-1 ring-slate-200">{w}</span>)}</p>
                </li>
              ))}
            </ul>
          ))}
          {tab === "text" && (detail ? <FullText studyId={study.id} detail={detail} page={page} setPage={setPage} /> : <Loading />)}
          <Notice message={message} />
          <div className="mt-4 flex flex-wrap gap-2">
            <Button kind="plain" className="!py-1.5 text-xs" busy={busy === "again"} disabled={d.status === "running"}
              onClick={() => run("again", async () => { await post(`/admin/studies/${study.id}/documents/${d.id}/read-again`, {}); onChanged(); })}>Read again</Button>
            <Button kind="danger" className="!py-1.5 text-xs" busy={busy === "remove"}
              onClick={() => confirm(`Remove “${d.title}” from this study?`) && run("remove", async () => { await del(`/admin/studies/${study.id}/documents/${d.id}`); onChanged(); })}>Remove</Button>
            {d.run_id && <a href={`#processing?run=${d.run_id}`} className="self-center text-xs text-slate-500 hover:underline">How it was read</a>}
          </div>
        </div>
      )}
    </li>
  );
}

export default function DocumentsStep({ study, reload, next }: StepProps) {
  const [open, setOpen] = useState<Json>(null);
  const [uploads, setUploads] = useState<Json[]>([]);
  const [drag, setDrag] = useState(false);
  const input = useRef<Json>(null);
  const docs = study.document_list;
  const reading = docs.some((d: Json) => ["waiting", "running"].includes(d.status));

  useEffect(() => {  // follow the reading as it happens
    if (!reading) return;
    const timer = setTimeout(reload, 2000);
    return () => clearTimeout(timer);
  }, [study]);

  const add = async (files: Json) => {
    for (const file of files) {
      const id = `${Date.now()}-${file.name}`;
      setUploads((u) => [...u, { id, name: file.name, progress: 0, error: "" }]);
      const update = (patch: Json) => setUploads((u) => u.map((x) => (x.id === id ? { ...x, ...patch } : x)));
      try {
        const { results } = await uploadWithProgress(`/admin/studies/${study.id}/documents`, "files", file, (p) => update({ progress: p })).promise;
        const r = results[0];
        if (r.outcome === "failed") update({ error: r.note });
        else { setUploads((u) => u.filter((x) => x.id !== id)); setOpen(r.document_id); }
      } catch (e) {
        update({ error: (e as Error).message });
      }
      await reload();
    }
  };

  return (
    <div>
      <StepHeader title="Documents (optional)">Upload guidelines, papers or notes. You will see exactly what the app reads from each one.</StepHeader>
      <div onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); add([...e.dataTransfer.files]); }}
        className={`flex flex-col items-center rounded-2xl border-2 border-dashed p-8 text-center ${drag ? "border-blue-500 bg-blue-50" : "border-slate-300 bg-white"}`}>
        <p className="font-medium">Drop files here</p>
        <p className="mt-1 text-sm text-slate-500">PDF, Word (.docx) or text files</p>
        <Button className="mt-3" onClick={() => input.current.click()}>Choose files</Button>
        <input ref={input} type="file" multiple accept=".pdf,.docx,.txt,.md" className="hidden" onChange={(e) => { add(Array.from(e.target.files || [])); e.target.value = ""; }} />
      </div>
      {uploads.length > 0 && (
        <ul className="mt-3 space-y-2">
          {uploads.map((u) => (
            <li key={u.id} className={`rounded-lg p-3 text-sm ${u.error ? "bg-red-50 text-red-800" : "bg-blue-50 text-blue-900"}`}>
              {u.name}: {u.error || (u.progress < 1 ? `uploading ${Math.round(u.progress * 100)}%` : "reading the text…")}
            </li>
          ))}
        </ul>
      )}
      {docs.length > 0 && (
        <ul className="mt-5 space-y-3">
          {docs.map((d: Json) => <DocumentCard key={d.id} study={study} d={d} open={open === d.id} onToggle={() => setOpen(open === d.id ? null : d.id)} onChanged={reload} />)}
        </ul>
      )}
      <div className="mt-6 flex flex-wrap items-center gap-3">
        <Button className="!px-4 !py-2.5" onClick={() => next("generate")}>{docs.length ? "Next: generate questions →" : "Skip: generate without documents →"}</Button>
        {reading && <span className="text-sm text-slate-500">Documents are being read. You can wait, or go on.</span>}
      </div>
    </div>
  );
}
