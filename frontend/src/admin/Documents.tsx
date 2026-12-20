import { useEffect, useRef, useState } from "react";
import type { Callback, Json, PageProps } from "../types";
import { api, del, download, openPdf, patch, post } from "../shared/api";
import { cancelUpload, clearUploads, dismissResult, generateFrom, startUploads, uploadReport, useJobs } from "../shared/jobs";
import { OcrOption } from "../shared/OcrOption";
import { go } from "../shared/nav";
import { takeFiles } from "../shared/handoff";
import { Badge, Button, Card, Empty, EvidenceBox, Field, Loading, Menu, Notice, PageCheck, PageHeader, useAction, useData } from "../shared/ui";

const mb = (bytes: Json) => (bytes >= 1024 ** 3 ? `${(bytes / 1024 ** 3).toFixed(2)} GB` : `${(bytes / 1024 ** 2).toFixed(1)} MB`);

/** Each uploaded file, step by step: upload → text read → topic pages found → ready to generate. */
function Pipeline({ items, docs, onCancel, onGenerate, isGenerating, onClear }: { items: Json; docs: Json; onCancel: Callback; onGenerate: Callback; isGenerating: (d: Json) => boolean; onClear: Callback }) {
  if (!items.length) return null;
  return (
    <Card title="Just uploaded" actions={items.every((i: Json) => ["done", "failed"].includes(i.state)) && <Button kind="plain" className="!py-1 text-xs" onClick={onClear}>Clear</Button>}>
      <ul className="space-y-3">
        {items.map((it: Json) => {
          const d = it.state === "done" ? docs.find((x: Json) => x.filename === it.name) : null;
          const step = (done: Json, label: Json, warn?: Json) => (
            <li className={`flex items-center gap-1.5 ${done ? (warn ? "text-amber-700" : "text-emerald-700") : "text-slate-400"}`}>
              <span aria-hidden>{done ? (warn ? "!" : "✓") : "○"}</span>{label}
            </li>
          );
          return (
            <li key={it.key} className="rounded-lg border border-slate-200 p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="min-w-0 truncate font-medium">{it.name} <span className="text-sm font-normal text-slate-500">{mb(it.size)}</span></span>
                {["waiting", "sending"].includes(it.state) && <Button kind="plain" className="!px-2 !py-1 text-xs" onClick={() => onCancel(it.key)}>Cancel</Button>}
              </div>
              {it.state === "failed" ? <p className="mt-1 text-sm text-red-700">{it.note}</p> : (
                <>
                  {["waiting", "sending", "reading"].includes(it.state) && (
                    <div className="mt-2 h-1.5 overflow-hidden rounded bg-slate-100">
                      <div className={`h-full bg-blue-600 transition-all ${it.state === "reading" ? "animate-pulse" : ""}`}
                        style={{ width: `${it.state === "waiting" ? 0 : it.state === "sending" ? it.progress * 100 : 100}%` }} />
                    </div>
                  )}
                  <ol className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm">
                    {step(["reading", "done"].includes(it.state), it.state === "sending" ? `Uploading ${Math.round(it.progress * 100)}%` : "Uploaded")}
                    {step(Boolean(d), d ? `Text read: ${d.page_count} pages` : "Read the text", d?.status === "needs_ocr")}
                    {step(Boolean(d), d ? `${d.relevant_pages} pages about the topic` : "Find pages about the topic", d && !d.relevant_pages)}
                    {step(Boolean(d) && d.status !== "needs_ocr", d?.status === "needs_ocr" ? "No text: needs OCR" : "Ready")}
                  </ol>
                  {it.note && it.state === "done" && it.note !== "Added" && <p className="mt-1 text-sm text-slate-600">{it.note}</p>}
                  {d && d.status !== "needs_ocr" && (
                    <div className="mt-2 flex flex-wrap gap-2">
                      <Button className="!py-1.5 text-sm" busy={isGenerating(d)} onClick={() => onGenerate(d)}>Generate questionnaire</Button>
                      <Button kind="plain" className="!py-1.5 text-sm" onClick={() => go("processing", { doc: d.id })}>See every step</Button>
                    </div>
                  )}
                </>
              )}
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

const report = (results: Json) => uploadReport(results);

function EvidenceList({ doc, onChange }: { doc: Json; onChange: Callback }) {
  const { data, error, reload } = useData(`/admin/evidence?document_id=${doc.id}`);
  const { message, run } = useAction();
  const [page, setPage] = useState<Json>(null);
  if (!data) return <Loading error={error} />;
  return (
    <div className="mt-3 space-y-2">
      <Notice message={message} />
      {data.length === 0 && <Empty>No evidence yet.</Empty>}
      {data.map((e: Json) => (
        <div key={e.id} className="rounded-lg border border-slate-200 p-2">
          <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
            <span className="text-sm"><Badge value="info" label={e.domain} /> {e.summary}</span>
            <span className="flex gap-2">
              <Button kind="plain" onClick={() => run("page", async () => setPage(await api(`/admin/documents/${doc.id}/pages/${e.page}`)))}>
                Page {e.page} text
              </Button>
              <Button kind="danger" onClick={() => run("del", async () => { await del(`/admin/evidence/${e.id}`); await reload(); onChange(); })}>
                Remove
              </Button>
            </span>
          </div>
          <EvidenceBox evidence={e} />
          <PageCheck key={`${e.id}-${e.page_confirmed}`} evidence={e} onSaved={reload} />
          {page?.number === e.page && (
            <div className="mt-2">
              <Button kind="plain" onClick={() => setPage(null)}>Close page text</Button>
              <pre className="mt-1 max-h-80 overflow-auto whitespace-pre-wrap rounded bg-slate-100 p-2 text-xs">{page.text}</pre>
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

export default function Documents({ meta, onChange = () => {} }: PageProps) {
  const { data, error, reload } = useData("/admin/documents");
  const { message, busy, run } = useAction();
  const [folder, setFolder] = useState("");
  const [open, setOpen] = useState<Json>(null);
  const [edit, setEdit] = useState<Json>(null);
  const input = useRef<Json>(null);
  const set = (key: Json) => (e: Json) => setEdit({ ...edit, [key]: e.target.value });
  const [langs, setLangs] = useState<Json>({}); // questionnaire language chosen for each document
  const [folderOpen, setFolderOpen] = useState(false);
  const [drag, setDrag] = useState(false);
  const [find, setFind] = useState("");
  // Uploads and generations live in the app-wide jobs store, so they keep going (and show) across page switches.
  const jobs = useJobs();
  const uploads = jobs.uploads;
  const generated = jobs.result;
  const [selected, setSelected] = useState<Json[]>([]);
  const isGenerating = (d: Json) => jobs.generations[d.id]?.state === "running" || Boolean(d.generating);
  const running = data?.some((d: Json) => d.status === "analysing" || d.generating);
  useEffect(() => { if (jobs.changes) { reload(); onChange(); } }, [jobs.changes]);

  useEffect(() => {  // files chosen on the Dashboard: upload them here (once the list is loaded), where the steps show
    if (!data) return;
    const files = takeFiles();
    if (files.length) send(files);
  }, [Boolean(data)]);
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(reload, 3000);
    return () => clearInterval(timer);
  }, [running, reload]);

  if (!data) return <Loading error={error} />;

  const send = (files: Json) => {
    if (!startUploads(files)) run("upload", async () => { throw new Error("Choose PDF files."); });
  };
  const remove = async (d: Json) => {
    const use = await api(`/admin/documents/${d.id}/usage`);
    if (use.locked_questions) throw new Error(`“${d.title}” cannot be deleted: ${use.locked_questions} of its questions are in a published questionnaire or already have answers. Use Edit details → “Superseded” instead.`);
    const parts = [use.evidence && `${use.evidence} evidence passages`, use.questions && `${use.questions} draft questions made from it`].filter(Boolean);
    const also = use.questionnaires.length ? `\nThose questions will also be removed from: ${use.questionnaires.join(", ")}.` : "";
    if (!confirm(`Delete “${d.title}”${parts.length ? ` and its ${parts.join(" and ")}` : ""}?${also}\n\nThis cannot be undone. Your original PDF file on your computer is not touched.`)) return null;
    const r = await del(`/admin/documents/${d.id}?force=${use.questions > 0}`);
    setSelected((s) => s.filter((id) => id !== d.id));
    return r;
  };
  const deleteOne = (d: Json) => run(`del-${d.id}`, async () => {
    const r = await remove(d);
    await reload();
    onChange();
    return r;
  }, (r) => r && `Deleted “${d.title}”${r.questions_deleted ? ` with ${r.questions_deleted} questions` : ""}.`);
  const deleteSelected = () => run("del-many", async () => {
    const docs = data.filter((d: Json) => selected.includes(d.id));
    const blocked = [];
    let deleted = 0;
    const use = await Promise.all(docs.map((d: Json) => api(`/admin/documents/${d.id}/usage`)));
    const questions = use.reduce((n, u) => n + (u.locked_questions ? 0 : u.questions), 0);
    if (!confirm(`Delete ${docs.length} document${docs.length === 1 ? "" : "s"}${questions ? ` and the ${questions} draft questions made from them` : ""}? This cannot be undone.`)) return null;
    for (const [i, d] of docs.entries()) {
      if (use[i].locked_questions || d.status === "analysing") { blocked.push(d.title); continue; }
      await del(`/admin/documents/${d.id}?force=true`);
      deleted += 1;
    }
    setSelected([]);
    await reload();
    onChange();
    return { deleted, blocked };
  }, (r) => r && `${r.deleted} deleted.${r.blocked.length ? ` Not deleted (published questions, answers, or extraction running): ${r.blocked.join(", ")}.` : ""}`);
  const stop = (d: Json) => run(`stop-${d.id}`, async () => { await post(`/admin/documents/${d.id}/stop`); await reload(); },
    "Stopping. The part being analysed now finishes first, so this can take up to a minute.");
  const clearEvidence = (d: Json) => confirm(`Remove the extracted evidence of “${d.title}”? Passages that questions cite are kept.`) &&
    run(`clear-${d.id}`, async () => { const r = await del(`/admin/documents/${d.id}/evidence`); await reload(); onChange(); return r; },
      (r) => `${r.deleted} evidence passages removed${r.kept ? `, ${r.kept} kept because questions cite them` : ""}.`);
  const upload = (e: Json) => { send(e.target.files); e.target.value = ""; };
  // Runs in the jobs store: switching pages does not stop it or lose its result (shown in the banner above).
  const generate = (d: Json, isFresh = false) => {
    void generateFrom(d, langs[d.id] || "en", isFresh).then(() => { if (location.hash.startsWith("#documents")) scrollTo(0, 0); });
    reload();  // the server now reports it as generating
  };
  const extract = (d: Json) => run(`analyse-${d.id}`, async () => {
    await post(`/admin/documents/${d.id}/analyse`);
    await reload();
  }, "Evidence extraction started. It runs in the background; this page updates by itself.");
  const q = find.trim().toLowerCase();
  const shown = data.filter((d: Json) => !q || `${d.title} ${d.issuer} ${d.publication_year} ${d.filename}`.toLowerCase().includes(q));
  const blocked = (d: Json) => d.status === "needs_ocr" || d.canonical_status === "superseded";

  return (
    <>
      <PageHeader title="Documents">Upload guideline PDFs. Each one is read page by page; then generate a questionnaire from it.</PageHeader>
      {generated && (
        <div role="status" className={`flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl border px-4 py-3 ${generated.failed ? "border-red-200 bg-red-50" : "border-emerald-200 bg-emerald-50"}`}>
          <p className={`min-w-0 flex-1 text-sm ${generated.failed ? "text-red-900" : "text-emerald-950"}`}>
            {generated.failed ? <><b>Could not generate from “{generated.document}”.</b> {generated.message}</>
              : <><b>✓ {generated.added} {generated.added === 1 ? "question" : "questions"} in {generated.language_label || "English"}</b> from “{generated.document}”
                {generated.rejected > 0 && <span className="text-emerald-800"> · {generated.rejected} left out</span>}</>}
          </p>
          <div className="flex flex-wrap gap-2">
            {!generated.failed && generated.added > 0 && <Button onClick={() => go("questions", { qn: generated.questionnaire_id })}>Review questions →</Button>}
            {!generated.failed && generated.rejected > 0 && <Button kind="plain" onClick={() => go("history", { doc: generated.document_id })}>Why left out</Button>}
            <Button kind="plain" onClick={() => go("processing", generated.run_id ? { run: generated.run_id } : { kind: "questionnaire" })}>See every step</Button>
            <button type="button" aria-label="Dismiss" className="px-2 text-lg text-slate-500 hover:text-slate-800" onClick={dismissResult}>×</button>
          </div>
        </div>
      )}
      <input ref={input} type="file" accept="application/pdf" multiple hidden onChange={upload} />
      <div onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); send(e.dataTransfer.files); }}
        className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border-2 border-dashed px-4 py-4 ${drag ? "border-blue-600 bg-blue-50" : "border-slate-300 bg-white"}`}>
        <span className="text-sm text-slate-600">Drag PDFs here, or</span>
        <span className="flex flex-wrap items-center gap-3">
          <OcrOption meta={meta} />
          <button type="button" className="text-sm text-slate-500 hover:underline" onClick={() => setFolderOpen(!folderOpen)}>Import a folder</button>
          <Button onClick={() => input.current.click()} busy={uploads.some((u) => ["waiting", "sending"].includes(u.state))}>Choose PDFs</Button>
        </span>
      </div>
      {folderOpen && (
        <form onSubmit={(e) => { e.preventDefault(); run("folder", async () => { const r = await post("/admin/documents/import-folder", { path: folder }); await reload(); onChange(); return r; }, report); }}
          className="flex gap-2">
          <input value={folder} onChange={(e) => setFolder(e.target.value)} placeholder="Folder on this computer, e.g. C:\\Guidelines" aria-label="Folder path" required />
          <Button type="submit" kind="plain" className="whitespace-nowrap" busy={busy === "folder"}>Import</Button>
        </form>
      )}
      <Notice message={message} />
      {jobs.uploadReport && !uploads.some((u) => ["waiting", "sending", "reading"].includes(u.state)) && <Notice message={{ text: jobs.uploadReport }} />}
      <Pipeline items={uploads} docs={data} onCancel={cancelUpload} isGenerating={isGenerating} onClear={clearUploads} onGenerate={(d: Json) => generate(d)} />

      {data.length === 0 ? <Empty>No documents yet.</Empty> : (
        <Card>
          <div className="mb-3 flex flex-wrap items-center gap-3">
            <h2 className="mr-auto font-semibold">{data.length} {data.length === 1 ? "document" : "documents"}</h2>
            {data.length > 3 && <input className="!w-64" value={find} onChange={(e) => setFind(e.target.value)} placeholder="Search" aria-label="Search documents" />}
            {selected.length > 0 && <>
              <Button kind="danger" busy={busy === "del-many"} onClick={deleteSelected}>Delete {selected.length} selected</Button>
              <Button kind="plain" onClick={() => setSelected([])}>Clear</Button>
            </>}
          </div>
          <ul className="divide-y divide-slate-100">
            {shown.map((d: Json) => (
              <li key={d.id} className="py-3">
                {edit?.id === d.id ? (
                  <div className="space-y-2">
                    <Field label="Title"><input value={edit.title} onChange={set("title")} /></Field>
                    <Field label="Official source URL"><input value={edit.source_url} onChange={set("source_url")} /></Field>
                    <div className="grid gap-2 sm:grid-cols-2">
                      <Field label="Issuing organisation"><input value={edit.issuer} onChange={set("issuer")} placeholder="e.g. NHM, MoHFW" /></Field>
                      <Field label="Jurisdiction"><input value={edit.jurisdiction} onChange={set("jurisdiction")} placeholder="e.g. India, Telangana" /></Field>
                      <Field label="Year / version"><input value={edit.publication_year} onChange={set("publication_year")} placeholder="e.g. 2025-26" /></Field>
                      <Field label="Edition"><input value={edit.edition} onChange={set("edition")} placeholder="e.g. 2nd edition" /></Field>
                      <Field label="Edition status">
                        <select value={edit.canonical_status} onChange={set("canonical_status")}>
                          <option value="current">Current edition</option>
                          <option value="superseded">Superseded by a newer edition</option>
                        </select>
                      </Field>
                      {edit.canonical_status === "superseded" && (
                        <Field label="Replaced by (optional)">
                          <select value={edit.superseded_by ?? ""} onChange={(e) => setEdit({ ...edit, superseded_by: e.target.value ? Number(e.target.value) : null })}>
                            <option value="">Not in the app</option>
                            {data.filter((o: Json) => o.id !== d.id && o.canonical_status !== "superseded").map((o: Json) => <option key={o.id} value={o.id}>{o.title}</option>)}
                          </select>
                        </Field>
                      )}
                    </div>
                    <div className="flex gap-2">
                      <Button onClick={() => run("edit", async () => { await patch(`/admin/documents/${d.id}`, edit); setEdit(null); await reload(); })}>Save</Button>
                      <Button kind="plain" onClick={() => setEdit(null)}>Cancel</Button>
                    </div>
                  </div>
                ) : (
                  <div className="flex flex-wrap items-start gap-3">
                    <input type="checkbox" className="mt-1.5" aria-label={`Select ${d.title}`} checked={selected.includes(d.id)}
                      onChange={(e) => setSelected((s) => (e.target.checked ? [...s, d.id] : s.filter((id) => id !== d.id)))} />
                    <div className="min-w-0 flex-1">
                      <p className="font-medium break-words">{d.title}{" "}
                        {d.status !== "extracted" && d.status !== "analysed" && <Badge value={d.status} label={d.status === "needs_ocr" ? "no text: needs OCR" : undefined} />}
                        {d.canonical_status === "superseded" && <> <Badge value="superseded" label="superseded edition" /></>}
                      </p>
                      <p className="text-sm text-slate-600">
                        {d.page_count} {d.page_count === 1 ? "page" : "pages"} · {d.relevant_pages} about the topic
                        {d.evidence_count > 0 && ` · ${d.evidence_count} evidence`}
                        {[d.issuer, d.publication_year].filter(Boolean).length > 0 && ` · ${[d.issuer, d.publication_year].filter(Boolean).join(", ")}`}
                      </p>
                      {(d.status === "analysing" || d.status === "error") && d.message && <p className="text-sm text-slate-600">{d.message}</p>}
                      {isGenerating(d) && (
                        <p className="mt-1 flex items-center gap-2 text-sm text-blue-800">
                          <span className="inline-block size-2 animate-pulse rounded-full bg-blue-600" aria-hidden />
                          Generating a questionnaire{d.generating ? ` · ${d.generating.step}` : ""}…
                          <button type="button" className="underline" onClick={() => go("processing", d.generating ? { run: d.generating.run_id } : { kind: "questionnaire" })}>watch the steps</button>
                        </p>
                      )}
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <select aria-label="Questionnaire language" title="Questions are written directly in this language"
                        className="!w-auto !py-1.5 text-sm" value={langs[d.id] || "en"} disabled={blocked(d)}
                        onChange={(e) => setLangs({ ...langs, [d.id]: e.target.value })}>
                        {Object.entries<Json>(meta.languages).map(([code, l]) => <option key={code} value={code}>{l.name}</option>)}
                      </select>
                      <Button busy={isGenerating(d)} disabled={blocked(d)} onClick={() => generate(d)}>Generate questionnaire</Button>
                      <Menu items={[
                        { label: "Read scanned pages with OCR", hidden: d.status !== "needs_ocr" || !meta.ocr?.available,
                          onClick: () => run(`ocr-${d.id}`, async () => { const r = await post<Json>(`/admin/documents/${d.id}/ocr`); await reload(); onChange(); return r; },
                            (r: Json) => `${r.read} scanned page(s) read with OCR. The document is ready.`) },
                        { label: "Generate with new suggestions", onClick: () => generate(d, true), disabled: blocked(d) || isGenerating(d) },
                        d.status === "analysing" ? { label: "Stop evidence extraction", onClick: () => stop(d) }
                          : { label: d.evidence_count ? "Extract more evidence" : "Extract evidence", onClick: () => extract(d), disabled: blocked(d) },
                        { label: `${open === d.id ? "Hide" : "Show"} evidence (${d.evidence_count})`, onClick: () => setOpen(open === d.id ? null : d.id) },
                        { label: "Edit source details", onClick: () => setEdit({ id: d.id, title: d.title, source_url: d.source_url, issuer: d.issuer,
                          publication_year: d.publication_year, edition: d.edition, jurisdiction: d.jurisdiction,
                          canonical_status: d.canonical_status, superseded_by: d.superseded_by }) },
                        { label: "Open PDF", onClick: () => run(`open-${d.id}`, () => openPdf(d.id, 1)) },
                        { label: "Download PDF", onClick: () => run(`dl-${d.id}`, () => download(`/admin/documents/${d.id}/file`, d.filename)) },
                        { label: "Questions generated from it", onClick: () => go("history", { doc: d.id }) },
                        { label: "Processing steps", onClick: () => go("processing", { doc: d.id }) },
                        { label: "Clear evidence", onClick: () => clearEvidence(d), hidden: !d.evidence_count || d.status === "analysing" },
                        { label: "Delete", onClick: () => deleteOne(d), danger: true, disabled: d.status === "analysing" },
                      ]} />
                    </div>
                  </div>
                )}
                {open === d.id && <EvidenceList key={d.evidence_count} doc={d} onChange={reload} />}
              </li>
            ))}
          </ul>
        </Card>
      )}
    </>
  );
}
