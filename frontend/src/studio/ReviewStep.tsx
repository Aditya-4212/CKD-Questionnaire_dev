import { useState } from "react";
import type { Callback, Json, StepProps } from "../types";
import { del, post, put } from "../shared/api";
import { AnswerPreview, Button, Modal, Notice, useAction } from "../shared/ui";
import { StepHeader } from "./TopicStep";

const TYPES: Record<string, Json> = { yes_no: "Yes / No", number: "Number", single_choice: "Choice", scale: "Rating scale" };

function Editor({ value, onSave, onCancel, study, questionId, busy, language }: { value: Json; onSave: Callback; onCancel: Callback; study: Json; questionId?: Json; busy: Json; language: Json }) {
  const [q, setQ] = useState({ text: value.text, response_type: value.response_type, options: value.options || [], text_en: value.text_en || "" });
  const [note, setNote] = useState("");
  const [suggestion, setSuggestion] = useState<Json>(null);
  const { message, busy: aiBusy, run } = useAction();
  const needsOptions = q.response_type === "single_choice" || q.response_type === "scale";
  const suggest = () => run("ai", async () => setSuggestion(await post(`/admin/studies/${study.id}/questions/${questionId}/rewrite`, { note })));
  return (
    <div className="space-y-3">
      <textarea rows={2} lang={language} value={q.text} onChange={(e) => setQ({ ...q, text: e.target.value })} aria-label="Question" />
      <div className="flex flex-wrap items-center gap-2">
        <select className="!w-44" value={q.response_type} aria-label="Answer type"
          onChange={(e) => setQ({ ...q, response_type: e.target.value, options: ["single_choice", "scale"].includes(e.target.value) && !q.options.length ? ["", ""] : q.options })}>
          {Object.entries<Json>(TYPES).map(([k, t]) => <option key={k} value={k}>{t}</option>)}
        </select>
      </div>
      {needsOptions && (
        <div className="space-y-2">
          {q.options.map((o: Json, i: Json) => (
            <div key={i} className="flex gap-2">
              <input lang={language} value={o} aria-label={`Option ${i + 1}`} placeholder={`Option ${i + 1}`} onChange={(e) => setQ({ ...q, options: q.options.map((x: Json, j: Json) => (j === i ? e.target.value : x)) })} />
              <Button kind="plain" aria-label="Remove option" onClick={() => setQ({ ...q, options: q.options.filter((_: Json, j: Json) => j !== i) })}>×</Button>
            </div>
          ))}
          <button type="button" className="text-sm text-blue-700 hover:underline" onClick={() => setQ({ ...q, options: [...q.options, ""] })}>+ Add option</button>
        </div>
      )}
      {language !== "en" && <input value={q.text_en} onChange={(e) => setQ({ ...q, text_en: e.target.value })} placeholder="English meaning (for the research team)" aria-label="English meaning" />}
      {questionId && (
        <div className="rounded-lg bg-slate-50 p-3">
          <div className="flex flex-wrap gap-2">
            <input className="!w-auto flex-1" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Optional: how to change it, e.g. simpler, about cost" aria-label="How to rewrite" />
            <Button kind="plain" busy={aiBusy === "ai"} onClick={suggest}>Rewrite with AI</Button>
          </div>
          {suggestion && (
            <div className="mt-2 rounded-lg border border-blue-200 bg-white p-3 text-sm">
              <p lang={language}>{suggestion.text}</p>
              {suggestion.text_en && <p className="text-slate-500">{suggestion.text_en}</p>}
              <div className="mt-2 flex gap-2">
                <Button className="!py-1 text-xs" onClick={() => { setQ({ ...q, text: suggestion.text, text_en: suggestion.text_en || q.text_en }); setSuggestion(null); }}>Use this</Button>
                <Button kind="plain" className="!py-1 text-xs" onClick={() => setSuggestion(null)}>Discard</Button>
              </div>
            </div>
          )}
          <Notice message={message} />
        </div>
      )}
      <div className="flex gap-2">
        <Button busy={busy} onClick={() => onSave({ ...q, options: needsOptions ? q.options.map((o: Json) => o.trim()).filter(Boolean) : [] })}>Save</Button>
        <Button kind="plain" onClick={onCancel}>Cancel</Button>
      </div>
    </div>
  );
}

function QuestionCard({ n, q, total, study, setStudy, language, onMove }: { n: Json; q: Json; total: Json; study: Json; setStudy: Callback; language: Json; onMove: Callback }) {
  const [editing, setEditing] = useState(false);
  const [source, setSource] = useState(false);
  const { message, busy, run } = useAction();
  const save = (body: Json) => run("save", async () => { setStudy(await put(`/admin/studies/${study.id}/questions/${q.id}`, body)); setEditing(false); });
  const remove = () => confirm("Delete this question?") && run("del", async () => setStudy(await del(`/admin/studies/${study.id}/questions/${q.id}`)));
  return (
    <li className="rounded-2xl border border-slate-200 bg-white p-4">
      <div className="flex gap-3">
        <span className="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-full bg-slate-100 text-sm font-semibold text-slate-700">{n}</span>
        <div className="min-w-0 flex-1">
          {editing ? <Editor value={q} study={study} questionId={q.id} language={language} busy={busy === "save"} onSave={save} onCancel={() => setEditing(false)} /> : (
            <>
              <p lang={language} className="text-base text-slate-900">{q.text}</p>
              {q.text_en && <p className="text-sm text-slate-500">{q.text_en}</p>}
              <p className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-slate-500">
                <span className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-700">{TYPES[q.response_type]}</span>
                {q.options.length > 0 && <span>{q.options.join(" · ")}</span>}
                <span>{q.theme}</span>
                {q.why && <span title={q.why} className="max-w-md truncate">· {q.why}</span>}
                {q.source && <button type="button" className="text-blue-700 hover:underline" onClick={() => setSource(!source)}>· Source: {q.source.document}, p. {q.source.page}</button>}
              </p>
              {source && q.source && <blockquote className="mt-2 border-l-4 border-slate-300 pl-3 text-sm text-slate-700">“{q.source.quote}”</blockquote>}
            </>
          )}
          <Notice message={message} />
        </div>
        {!editing && (
          <div className="flex shrink-0 flex-col items-end gap-1 sm:flex-row sm:items-start">
            <button type="button" className="rounded-lg px-2 py-1 text-sm text-blue-700 hover:bg-blue-50" onClick={() => setEditing(true)}>Edit</button>
            <span className="flex">
              <button type="button" aria-label="Move up" disabled={n === 1} className="rounded-lg px-2 py-1 text-slate-500 hover:bg-slate-100 disabled:opacity-30" onClick={() => onMove(-1)}>↑</button>
              <button type="button" aria-label="Move down" disabled={n === total} className="rounded-lg px-2 py-1 text-slate-500 hover:bg-slate-100 disabled:opacity-30" onClick={() => onMove(1)}>↓</button>
              <button type="button" aria-label="Delete" className="rounded-lg px-2 py-1 text-red-600 hover:bg-red-50" onClick={remove}>✕</button>
            </span>
          </div>
        )}
      </div>
    </li>
  );
}

export default function ReviewStep({ study, setStudy, meta, next }: StepProps) {
  const qn = study.questionnaire;
  const [adding, setAdding] = useState(false);
  const [preview, setPreview] = useState(false);
  const [details, setDetails] = useState(false);
  const [form, setForm] = useState({ title: qn?.title || "", consent_text: qn?.consent_text || "" });
  const [banner, setBanner] = useState(() => JSON.parse(sessionStorage.getItem(`generated-${study.id}`) || "null"));
  const { message, busy, run } = useAction();
  if (!qn || qn.questions.length === 0) {
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center">
        <p className="text-slate-600">No questions yet.</p>
        <Button className="mt-3" onClick={() => next("generate")}>Generate questions</Button>
      </div>
    );
  }
  const language = qn.language;
  const ids = qn.questions.map((q: Json) => q.id);
  const move = (i: Json, d: Json) => run("move", async () => {
    const order = [...ids];
    [order[i], order[i + d]] = [order[i + d], order[i]];
    setStudy(await put(`/admin/studies/${study.id}/order`, { question_ids: order }));
  });
  const add = (body: Json) => run("add", async () => { setStudy(await post(`/admin/studies/${study.id}/questions`, body)); setAdding(false); });
  const saveDetails = () => run("details", async () => { setStudy(await put(`/admin/studies/${study.id}/details`, form)); setDetails(false); });
  const dismiss = () => { sessionStorage.removeItem(`generated-${study.id}`); setBanner(null); };

  return (
    <div>
      <StepHeader title="Review the questions">Edit, add, delete or reorder. Nothing is shown to anyone until you publish.</StepHeader>
      {banner && (
        <div className="mb-4 flex flex-wrap items-center gap-3 rounded-xl border border-green-200 bg-green-50 px-4 py-3 text-sm text-green-900">
          <span className="flex-1">✓ {banner.added} questions ready.{banner.rejected > 0 && ` ${banner.rejected} were left out (repeats or unclear).`}</span>
          {banner.run_id && <a href={`#processing?run=${banner.run_id}`} className="font-medium underline">See how they were made</a>}
          <button type="button" aria-label="Dismiss" onClick={dismiss} className="text-lg leading-none">×</button>
        </div>
      )}
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <h3 lang={language} className="mr-auto text-lg font-semibold">{qn.title}</h3>
        <span className="text-sm text-slate-500">{qn.questions.length} questions · {qn.language_label}</span>
        <Button kind="plain" onClick={() => setPreview(true)}>Preview</Button>
        <Button kind="plain" onClick={() => { setForm({ title: qn.title, consent_text: qn.consent_text }); setDetails(!details); }}>Title & consent</Button>
        <Button kind="plain" onClick={() => next("generate")}>Regenerate</Button>
      </div>
      {details && (
        <div className="mb-4 space-y-3 rounded-2xl border border-slate-200 bg-white p-4">
          <label className="block text-sm"><span className="mb-1 block font-medium">Title</span><input lang={language} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></label>
          <label className="block text-sm"><span className="mb-1 block font-medium">Consent statement (read to each person before the questions)</span>
            <textarea rows={4} lang={language} value={form.consent_text} onChange={(e) => setForm({ ...form, consent_text: e.target.value })} /></label>
          <Button busy={busy === "details"} onClick={saveDetails}>Save</Button>
        </div>
      )}
      <Notice message={message} />
      <ol className="space-y-3">
        {qn.questions.map((q: Json, i: Json) => <QuestionCard key={q.id} n={i + 1} q={q} total={ids.length} study={study} setStudy={setStudy} language={language} onMove={(d: Json) => move(i, d)} />)}
      </ol>
      <div className="mt-3 rounded-2xl border border-dashed border-slate-300 bg-white p-4">
        {adding ? <Editor value={{ text: "", response_type: "yes_no", options: [] }} study={study} language={language} busy={busy === "add"} onSave={add} onCancel={() => setAdding(false)} />
          : <button type="button" className="text-sm font-medium text-blue-700 hover:underline" onClick={() => setAdding(true)}>+ Add a question</button>}
      </div>
      <div className="mt-6"><Button className="!px-4 !py-2.5" onClick={() => next("publish")}>Next: publish →</Button></div>
      {preview && (
        <Modal title={`${qn.title}: as a participant sees it`} onClose={() => setPreview(false)}>
          <p lang={language} className="mb-4 rounded-lg bg-blue-50 p-3 text-sm whitespace-pre-wrap">{qn.consent_text}</p>
          <ol className="space-y-4">
            {qn.questions.map((q: Json, i: Json) => (
              <li key={q.id}><p lang={language} className="mb-2 font-medium">{i + 1}. {q.text}</p><AnswerPreview q={q} words={meta.ui?.[language]} /></li>
            ))}
          </ol>
        </Modal>
      )}
    </div>
  );
}
