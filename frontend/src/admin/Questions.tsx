import { useState } from "react";
import type { Callback, Json, PageProps } from "../types";
import { post, put } from "../shared/api";
import { Badge, Button, Card, Empty, EvidenceBox, Field, LanguageTag, Loading, Modal, Notice, PageCheck, PageHeader, useAction, useData } from "../shared/ui";

const TYPES: Record<string, Json> = { yes_no: "Yes / No", number: "Number", single_choice: "Multiple choice (one answer)", scale: "Rating scale" };
const DEFAULT_SCALE = ["Strongly disagree", "Disagree", "Neutral", "Agree", "Strongly agree"];

/** "Yes" and "No" in the question's language (the same words respondents see). */
const yesNoWords = (meta: Json, language: Json): string[] => {
  const w = meta.ui?.[language || "en"] || meta.ui?.en || {};
  return [w.yes || "Yes", w.no || "No"];
};
/** True when the options are just Yes and No (in the question's language or English): saved as a Yes/No question. */
const isPlainYesNo = (options: string[], meta: Json, language: Json) => {
  const clean = options.map((o) => o.trim().toLowerCase()).filter(Boolean);
  const [yes, no] = yesNoWords(meta, language).map((x) => x.toLowerCase());
  return clean.length === 2 && ((clean[0] === yes && clean[1] === no) || (clean[0] === "yes" && clean[1] === "no"));
};

export function QuestionForm({ meta, variables, initial, onSave, onCancel, busy }: { meta: Json; variables: Json; initial: Json; onSave: Callback; onCancel: Callback; busy: Json }) {
  const [form, setForm] = useState({ ...initial, options: initial.options || [] });
  // "choices" covers Yes/No and multiple choice: it starts as Yes / No and the researcher can add options.
  const startKind = ["yes_no", "single_choice", undefined, null, ""].includes(initial.response_type) ? "choices" : initial.response_type;
  const [kind, setKind] = useState<string>(startKind);
  const [choiceOptions, setChoiceOptions] = useState<string[]>(
    initial.response_type === "single_choice" && (initial.options || []).length ? initial.options : yesNoWords(meta, initial.language));
  const [optionText, setOptionText] = useState(initial.response_type === "scale" ? (initial.options || []).join("\n") : "");
  const setType = (e: Json) => {
    const type = e.target.value;
    // Offer a standard agreement scale the first time a rating scale is chosen.
    if (type === "scale" && !optionText.trim()) setOptionText(DEFAULT_SCALE.join("\n"));
    setKind(type);
  };
  const plainYesNo = kind === "choices" && isPlainYesNo(choiceOptions, meta, form.language);
  const setLanguage = (e: Json) => {
    const language = e.target.value;
    // Untouched Yes / No follow the language of the question.
    if (isPlainYesNo(choiceOptions, meta, form.language)) setChoiceOptions(yesNoWords(meta, language));
    setForm({ ...form, language });
  };
  const setOption = (i: number, value: string) => setChoiceOptions(choiceOptions.map((o, j) => (j === i ? value : o)));
  const evidence = useData("/admin/evidence");
  const set = (key: Json) => (e: Json) => setForm({ ...form, [key]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const submit = (e: Json) => {
    e.preventDefault();
    let response_type = kind, options: string[] = [];
    if (kind === "choices") {
      const picked = choiceOptions.map((o) => o.trim()).filter(Boolean);
      // Just Yes and No stays a Yes/No question; any extra or changed option makes it multiple choice.
      if (isPlainYesNo(picked, meta, form.language)) response_type = "yes_no";
      else { response_type = "single_choice"; options = picked; }
    } else if (kind === "scale") options = optionText.split("\n").map((o: Json) => o.trim()).filter(Boolean);
    onSave({ ...form, response_type, options, variable_id: Number(form.variable_id), evidence_id: form.evidence_id ? Number(form.evidence_id) : null });
  };
  const check = (key: Json, label: Json) => (
    <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form[key]} onChange={set(key)} /> {label}</label>
  );
  return (
    <Card title={form.id ? "Edit question (will need approval again)" : "Write a question"}>
      <form onSubmit={submit} className="space-y-2">
        <Field label="Question"><textarea rows={2} lang={form.language || "en"} value={form.text} onChange={set("text")} required minLength={5} /></Field>
        <div className="grid gap-2 sm:grid-cols-2">
          <Field label="Language the question is written in">
            <select value={form.language || "en"} onChange={setLanguage}>
              {Object.entries<Json>(meta.languages).map(([code, l]) => <option key={code} value={code}>{l.label}</option>)}
            </select>
          </Field>
          {(form.language || "en") !== "en" && (
            <Field label="English meaning (for reviewers only; never shown to respondents)">
              <input value={form.text_en || ""} onChange={set("text_en")} />
            </Field>
          )}
        </div>
        <div className="grid gap-2 sm:grid-cols-3">
          <Field label="Respondent group">
            <select value={form.respondent_group} onChange={set("respondent_group")}>
              {Object.entries<Json>(meta.groups).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </Field>
          <Field label="Variable (approved)">
            <select value={form.variable_id} onChange={set("variable_id")} required>
              <option value="">Choose…</option>
              {variables.map((v: Json) => <option key={v.id} value={v.id}>{v.name}</option>)}
            </select>
          </Field>
          <Field label="Response type">
            <select value={kind} onChange={setType}>
              <option value="choices">Yes / No (+ your options)</option>
              <option value="number">Number (delays, counts, rates)</option>
              <option value="scale">Rating scale (e.g. 1–5)</option>
            </select>
          </Field>
        </div>
        {kind === "choices" && (
          <div className="text-sm">
            <span className="mb-1 block font-medium text-slate-700">
              Answer options {plainYesNo ? "(Yes / No)" : `(multiple choice, one answer: ${choiceOptions.filter((o) => o.trim()).length} options)`}
            </span>
            <div className="space-y-1.5">
              {choiceOptions.map((o, i) => (
                <div key={i} className="flex items-center gap-2">
                  <span className="w-5 text-right text-xs text-slate-400">{i + 1}</span>
                  <input lang={form.language || "en"} className="flex-1" value={o} onChange={(e) => setOption(i, e.target.value)}
                    placeholder="Option text" aria-label={`Answer option ${i + 1}`} required={i < 2} />
                  {choiceOptions.length > 2 && (
                    <button type="button" className="rounded px-2 py-1 text-slate-500 hover:bg-red-50 hover:text-red-700"
                      aria-label={`Remove option ${i + 1}`} onClick={() => setChoiceOptions(choiceOptions.filter((_, j) => j !== i))}>✕</button>
                  )}
                </div>
              ))}
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              {choiceOptions.length < 12 && <Button kind="plain" className="!py-1 text-xs" onClick={() => setChoiceOptions([...choiceOptions, ""])}>+ Add option</Button>}
              {!plainYesNo && <Button kind="plain" className="!py-1 text-xs" onClick={() => setChoiceOptions(yesNoWords(meta, form.language))}>Back to just Yes / No</Button>}
              <span className="text-xs text-slate-500">Up to 12. Add “Other” if the list may not cover everyone.</span>
            </div>
          </div>
        )}
        {kind === "scale" && (
          <Field label="Scale points, lowest to highest, one per line (3–10). Answers are stored as 1, 2, 3…">
            <textarea rows={Math.max(3, optionText.split("\n").length)} value={optionText} onChange={(e) => setOptionText(e.target.value)} required />
          </Field>
        )}
        {kind === "number" && <p className="text-sm text-slate-700"><span className="font-medium">Answer:</span> a box where the respondent's number is typed.</p>}
        {/* The extra answers sit with the options, so what is shown here is exactly what the form and the phone show. */}
        <div className="text-sm">
          <span className="mb-1 block font-medium text-slate-700">Extra answers (shown after the options above when ticked)</span>
          <div className="flex flex-wrap gap-2">
            {([["allow_dont_know", meta.ui?.[form.language || "en"]?.dont_know || "Don't know"],
               ["allow_na", meta.ui?.[form.language || "en"]?.na || "Not applicable"]] as const).map(([key, label]) => (
              <label key={key} className={`flex items-center gap-2 rounded-lg border border-dashed px-3 py-1.5 ${form[key] ? "border-blue-400 bg-blue-50" : "border-slate-300"}`}>
                <input type="checkbox" checked={Boolean(form[key])} onChange={set(key)} />
                <span lang={form.language || "en"}>{label}</span>
                <span className="text-xs text-slate-500">{form[key] ? "shown" : "not shown"}</span>
              </label>
            ))}
          </div>
        </div>
        <Field label="Purpose"><input value={form.purpose} onChange={set("purpose")} /></Field>
        <Field label="Supporting evidence">
          <select value={form.evidence_id || ""} onChange={set("evidence_id")}>
            <option value="">None (researcher-written)</option>
            {evidence.data?.filter((e: Json) => e.document_status !== "superseded" || e.id === form.evidence_id)
              .map((e: Json) => <option key={e.id} value={e.id}>{e.document.slice(0, 30)} p.{e.printed_page || e.page}: {e.quote.slice(0, 70)}</option>)}
          </select>
        </Field>
        {plainYesNo && <div className="flex flex-wrap gap-4">{check("reverse_scored", "“No” is the favourable answer")}</div>}
        <div className="flex gap-2">
          <Button type="submit" busy={busy}>Save</Button>
          <Button kind="plain" onClick={onCancel}>Cancel</Button>
        </div>
      </form>
    </Card>
  );
}


/** One step of a question's review checklist: a numbered circle that turns into a tick when done. */
function Step({ n, done, children, action }: { n: Json; done: Json; children: Json; action?: Json }) {
  return (
    <li className={`flex min-w-0 flex-1 items-start gap-2 rounded-lg border p-2 text-sm ${done ? "border-emerald-200 bg-emerald-50" : "border-amber-200 bg-amber-50"}`}>
      <span className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${done ? "bg-emerald-600 text-white" : "bg-white text-amber-800 ring-1 ring-amber-300"}`}>
        {done ? "✓" : n}
      </span>
      <span className="min-w-0 flex-1">
        <span className={done ? "text-emerald-900" : "text-amber-900"}>{children}</span>
        {!done && action && <span className="mt-1 block">{action}</span>}
      </span>
    </li>
  );
}

function QuestionCard({ q, meta, selected, onToggle, onApprove, onReject, onEdit, onRegenerate, onApproveVariable, reload, busy }: { q: Json; meta: Json; selected: Json; onToggle: Callback; onApprove: Callback; onReject: Callback; onEdit: Callback; onRegenerate: Callback; onApproveVariable: Callback; reload: Callback; busy: Json }) {
  const varDone = q.variable_status === "approved";
  const approved = q.status === "approved";
  const rejected = q.status === "rejected";
  return (
    <article className={`rounded-xl border bg-white p-4 shadow-sm ${selected ? "border-blue-500 ring-2 ring-blue-200" : "border-slate-200"} ${rejected ? "opacity-70" : ""}`}>
      <label className="flex cursor-pointer items-start gap-3">
        <input type="checkbox" className="mt-1.5 h-4 w-4" checked={selected} onChange={onToggle} aria-label={`Select ${q.code}`} />
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-1.5 text-xs font-medium text-slate-500">
            <span>{q.code} · {meta.groups[q.respondent_group]} · {q.domain} · {q.origin === "ai" ? "AI draft" : "written by researcher"}</span>
            <span className={`rounded px-1.5 py-0.5 font-semibold ${q.focus === "UACR" ? "bg-blue-100 text-blue-900" : "bg-sky-100 text-sky-900"}`}>{q.focus === "UACR" ? "UACR" : "General CKD"}</span>
            <LanguageTag code={q.language} label={q.language_label} />
          </span>
          <span lang={q.language || "en"} className="mt-0.5 block text-base font-medium text-slate-900">{q.text}</span>
          {q.text_en && <span className="mt-0.5 block text-sm text-slate-600"><span className="font-semibold">English meaning:</span> {q.text_en}</span>}
        </span>
        <Badge value={q.status} />
      </label>

      <div className="ml-7 mt-2 space-y-2">
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="rounded bg-slate-100 px-2 py-0.5 text-slate-700">{TYPES[q.response_type] || q.response_type}</span>
          {(q.options || []).map((o: Json, i: Json) => (
            <span key={o} className="rounded border border-slate-200 px-2 py-0.5 text-slate-700">{q.response_type === "scale" ? `${i + 1} · ` : ""}{o}</span>
          ))}
          {q.response_type === "yes_no" && <><span className="rounded border border-slate-200 px-2 py-0.5">Yes</span><span className="rounded border border-slate-200 px-2 py-0.5">No</span></>}
          {!rejected && ["yes_no", "single_choice"].includes(q.response_type) && (
            <button type="button" onClick={onEdit} className="rounded border border-dashed border-blue-300 px-2 py-0.5 font-medium text-blue-700 hover:bg-blue-50">+ Add option</button>
          )}
          {q.allow_dont_know && <span className="rounded border border-dashed border-slate-300 px-2 py-0.5 text-slate-500">Don't know</span>}
          {q.allow_na && <span className="rounded border border-dashed border-slate-300 px-2 py-0.5 text-slate-500">Not applicable</span>}
        </div>
        {q.purpose && <p className="text-sm text-slate-600">Why ask: {q.purpose}</p>}

        {q.evidence ? (
          <div>
            <EvidenceBox evidence={q.evidence} />
            {!rejected && <PageCheck key={`${q.evidence.id}-${q.evidence.page_confirmed}`} evidence={q.evidence} onSaved={reload} />}
            <p className="mt-1 text-xs text-slate-500">Does the quote support this exact question, not just the topic?</p>
          </div>
        ) : (
          <p className="rounded bg-slate-50 p-2 text-xs text-slate-600">Written by the researcher, with no document quote attached.</p>
        )}

        {!rejected && (
          <ol className="flex flex-col gap-2 sm:flex-row">
            <Step n="1" done={varDone}
              action={<Button kind="plain" className="!py-1 text-xs" busy={busy === `v${q.variable_id}`} onClick={onApproveVariable}>Approve variable</Button>}>
              Variable <b className="break-all">{q.variable}</b> {varDone ? "approved" : "needs approval"}
            </Step>
            <Step n="2" done={approved}
              action={<Button className="!py-1 text-xs" busy={busy === `a${q.id}`} onClick={onApprove}>{varDone ? "Approve question" : "Approve question + variable"}</Button>}>
              Question {approved ? "approved" : "not approved yet"}
            </Step>
          </ol>
        )}
        {q.issues.includes("superseded_source") && (
          <p className="rounded bg-red-50 p-2 text-xs text-red-800">This quote comes from a superseded edition. Edit the question to cite the current edition, or reject it.</p>
        )}

        <div className="flex flex-wrap gap-2 pt-1">
          {approved && <span className="self-center text-xs text-emerald-700">Approved. Undo by rejecting or editing.</span>}
          {!rejected && <Button kind="danger" className="!py-1 text-xs" onClick={onReject}>Reject</Button>}
          {rejected && <Button kind="plain" className="!py-1 text-xs" busy={busy === `a${q.id}`} onClick={onApprove}>Restore and approve</Button>}
          <Button kind="plain" className="!py-1 text-xs" onClick={onEdit}>Edit wording / options</Button>
          {q.evidence && <Button kind="plain" className="!py-1 text-xs" busy={busy === `r${q.id}`} onClick={onRegenerate}>Rewrite with AI</Button>}
        </div>
      </div>
    </article>
  );
}

const TABS: [key: string, label: string, test: (q: Json) => boolean][] = [
  ["review", "Needs review", (q: Json) => q.status === "draft"],
  ["approved", "Approved", (q: Json) => q.status === "approved"],
  ["rejected", "Rejected", (q: Json) => q.status === "rejected"],
  ["all", "All", () => true],
];

export default function Questions({ meta, params = {}, onChange = () => {} }: PageProps) {
  const questions = useData("/admin/questions");
  const variables = useData("/admin/variables");
  const evidence = useData("/admin/evidence");
  const questionnaires = useData("/admin/questionnaires");
  const { message, busy, run } = useAction();
  const [group, setGroup] = useState("ckd_patient");
  const [per, setPer] = useState(2);
  const [picked, setPicked] = useState<Json[]>([]);
  const [scope, setScope] = useState(params.qn ? `qn:${params.qn}` : "all");
  const [tab, setTab] = useState("review");
  const [filter, setFilter] = useState({ group: "", text: "", focus: "", language: "" });
  const [form, setForm] = useState<Json>(null);
  const [selected, setSelected] = useState<Json[]>([]);
  const [alsoVariables, setAlsoVariables] = useState(true);
  const [target, setTarget] = useState("");
  const [confirmApprove, setConfirmApprove] = useState(false);
  if (!questions.data || !variables.data || !evidence.data || !questionnaires.data)
    return <Loading error={questions.error || variables.error || evidence.error || questionnaires.error} />;

  const approvedVars = variables.data.filter((v: Json) => v.status === "approved");
  const eligibleApproved = approvedVars.filter((v: Json) => (v.evidence_ids || []).length > 0);
  const toggle = (list: Json, setList: Json, id: Json) => setList(list.includes(id) ? list.filter((x: Json) => x !== id) : [...list, id]);
  const reloadAll = async () => { await Promise.all([questions.reload(), variables.reload(), questionnaires.reload()]); onChange(); };

  // Scope: all questions, one questionnaire (in its order), or questions not yet in any questionnaire.
  const inAny = new Set(questionnaires.data.flatMap((x: Json) => x.question_ids));
  const current = scope.startsWith("qn:") ? questionnaires.data.find((x: Json) => String(x.id) === scope.slice(3)) : null;
  let scoped = questions.data;
  if (current) {
    const byId = new Map(questions.data.map((q: Json) => [q.id, q]));
    scoped = current.question_ids.map((id: Json) => byId.get(id)).filter(Boolean);
  } else if (scope === "loose") scoped = questions.data.filter((q: Json) => !inAny.has(q.id));
  const text = filter.text.trim().toLowerCase();
  scoped = scoped.filter((q: Json) => (!filter.group || q.respondent_group === filter.group) && (!filter.focus || q.focus === filter.focus)
    && (!filter.language || (q.language || "en") === filter.language)
    && (!text || `${q.code} ${q.text} ${q.text_en || ""} ${q.variable}`.toLowerCase().includes(text)));
  const shown = scoped.filter((TABS.find((t) => t[0] === tab) ?? TABS[TABS.length - 1])[2]);

  const active = scoped.filter((q: Json) => q.status !== "rejected");
  const ready = active.filter((q: Json) => q.issues.length === 0).length;
  const count = (issue: Json) => active.filter((q: Json) => q.issues.includes(issue)).length;
  const selectedQs = questions.data.filter((q: Json) => selected.includes(q.id));
  // Selected questions whose source page nobody has checked: approving them is approving without review.
  const uncheckedSel = selectedQs.filter((q: Json) => q.status !== "rejected" && q.issues.includes("page_not_checked"));
  const pendingVars = [...new Set(selectedQs.filter((q: Json) => q.variable_status !== "approved" && q.status !== "rejected").map((q: Json) => q.variable))];

  const setStatus = (ids: Json, status: Json, key = "status", approveVariables = true) =>
    run(key, async () => {
      const r = await post("/admin/questions/status", { ids, status, approve_variables: approveVariables });
      setSelected((s) => s.filter((x) => !ids.includes(x)));
      await reloadAll();
      return r;
    }, (r) => `${r.updated} question(s) marked ${status}.` + (r.variables_approved?.length ? ` Also approved variable(s): ${r.variables_approved.join(", ")}.` : ""));
  const approveVariable = (q: Json) =>
    run(`v${q.variable_id}`, async () => {
      const v = variables.data.find((x: Json) => x.id === q.variable_id);
      await put(`/admin/variables/${v.id}`, { ...v, status: "approved" });
      await reloadAll();
    }, `Variable ${q.variable} approved.`);
  const addToQuestionnaire = () =>
    run("add", async () => {
      const qn = questionnaires.data.find((x: Json) => String(x.id) === target);
      const fits = selectedQs.filter((q: Json) => q.respondent_group === qn.respondent_group && (q.language || "en") === (qn.language || "en") && q.status !== "rejected");
      const ids = [...new Set([...qn.question_ids, ...fits.map((q: Json) => q.id)])];
      await put(`/admin/questionnaires/${qn.id}`, { ...qn, question_ids: ids });
      await reloadAll();
      const skipped = selectedQs.length - fits.length;
      return `${fits.length} question(s) added to “${qn.title}”.` + (skipped ? ` ${skipped} skipped (rejected, a different respondent group, or a different language).` : "");
    }, (m) => m);
  const generate = () =>
    run("generate", async () => {
      const r = await post("/admin/questions/generate", { variable_ids: picked, respondent_group: group, per_variable: Number(per) });
      await questions.reload();
      return r;
    }, (r) => `${r.added} draft questions created; ${r.rejected} discarded (invalid evidence or duplicate).` +
      (r.variables_without_evidence.length ? ` No evidence yet for: ${r.variables_without_evidence.join(", ")}.` : ""));
  const save = (body: Json) =>
    run("save", async () => {
      body.id ? await put(`/admin/questions/${body.id}`, body) : await post("/admin/questions", body);
      setForm(null);
      await reloadAll();
    }, "Question saved. Edited questions need approval again.");
  const blank = { text: "", variable_id: "", respondent_group: current?.respondent_group || group, evidence_id: "", purpose: "", response_type: "yes_no", options: [],
    allow_dont_know: true, allow_na: false, reverse_scored: false, language: current?.language || filter.language || "en", text_en: "" };

  return (
    <>
      <PageHeader step="Step 2 · Review" title="Review questions" />
      <Card>
        <p className="text-sm text-slate-700">Each question needs three ticks before it can be published:
          <b> 1</b> its variable approved, <b>2</b> its source page checked against the PDF, <b>3</b> the question approved.
          Work through <b>Needs review</b> until it is empty, then go to <b>3. Publish</b>.</p>
        <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-[2fr_1fr_1fr_1fr_1fr]">
          <Field label="Show questions from">
            <select value={scope} onChange={(e) => { setScope(e.target.value); setSelected([]); }}>
              <option value="all">All questions ({questions.data.length})</option>
              {questionnaires.data.map((x: Json) => <option key={x.id} value={`qn:${x.id}`}>Questionnaire: {x.title} ({x.question_ids.length})</option>)}
              <option value="loose">Not in any questionnaire ({questions.data.filter((q: Json) => !inAny.has(q.id)).length})</option>
            </select>
          </Field>
          <Field label="Respondent group">
            <select value={filter.group} onChange={(e) => setFilter({ ...filter, group: e.target.value })}>
              <option value="">All groups</option>
              {Object.entries<Json>(meta.groups).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </Field>
          <Field label="Topic">
            <select value={filter.focus} onChange={(e) => setFilter({ ...filter, focus: e.target.value })}>
              <option value="">UACR and CKD</option>
              <option value="UACR">UACR only</option>
              <option value="CKD">General CKD only</option>
            </select>
          </Field>
          <Field label="Language">
            <select value={filter.language} onChange={(e) => setFilter({ ...filter, language: e.target.value })}>
              <option value="">All languages</option>
              {Object.entries<Json>(meta.languages).map(([code, l]) => <option key={code} value={code}>{l.label}</option>)}
            </select>
          </Field>
          <Field label="Search">
            <input value={filter.text} onChange={(e) => setFilter({ ...filter, text: e.target.value })} placeholder="Code, words, variable" />
          </Field>
        </div>
        {active.length > 0 && (
          <div className="mt-3">
            <div className="flex justify-between text-sm"><span><b>{ready}</b> of {active.length} ready to publish</span>
              {current && current.ready && <a className="font-medium text-blue-700 underline" href="#questionnaires">Go to Publish →</a>}</div>
            <div className="mt-1 h-2 overflow-hidden rounded-full bg-slate-200"><div className="h-full bg-emerald-500 transition-all" style={{ width: `${(100 * ready) / active.length}%` }} /></div>
            <p className="mt-1 text-xs text-slate-600">Topic mix: {active.filter((q: Json) => q.focus === "UACR").length} UACR · {active.filter((q: Json) => q.focus !== "UACR").length} general CKD.</p>
            <p className="mt-1 text-xs text-slate-600">Still to do: {count("variable_not_approved")} variable approval(s) · {count("page_not_checked")} page check(s) · {count("not_approved")} question approval(s){count("superseded_source") ? ` · ${count("superseded_source")} superseded source(s)` : ""}</p>
          </div>
        )}
      </Card>

      {message && <div className="sticky top-0 z-20"><Notice message={message} /></div>}
      {form && <QuestionForm key={form.id || "new"} meta={meta} variables={approvedVars} initial={form} onSave={save}
        onCancel={() => setForm(null)} busy={busy === "save"} />}

      <div className="flex flex-wrap items-center gap-2">
        <div role="tablist" className="flex flex-wrap gap-1 rounded-lg bg-slate-100 p-1">
          {TABS.map(([key, label, test]) => (
            <button key={key} role="tab" aria-selected={tab === key} onClick={() => { setTab(key); setSelected([]); }}
              className={`rounded-md px-3 py-1.5 text-sm ${tab === key ? "bg-white font-semibold text-blue-900 shadow-sm" : "text-slate-600 hover:text-slate-900"}`}>
              {label} <span className="ml-1 rounded-full bg-slate-200 px-1.5 text-xs">{scoped.filter(test).length}</span>
            </button>
          ))}
        </div>
        <label className="ml-1 flex items-center gap-2 text-sm">
          <input type="checkbox" checked={shown.length > 0 && shown.every((q: Json) => selected.includes(q.id))}
            onChange={(e) => setSelected(e.target.checked ? shown.map((q: Json) => q.id) : [])} />
          Select all {shown.length} shown
        </label>
        <span className="flex-1" />
        <Button kind="plain" onClick={() => { setForm(blank); scrollTo(0, 0); }}>Write a question</Button>
      </div>

      {shown.length === 0 && (
        <Empty>{tab === "review" && scoped.length ? "Nothing left to review here. Check the Approved tab, then go to 3. Publish."
          : questions.data.length ? "No questions match this view." : "No questions yet. Go to 1. Upload & Generate and generate a patient questionnaire from a document."}</Empty>
      )}
      <div className="space-y-3">
        {shown.map((q: Json) => (
          <QuestionCard key={q.id} q={q} meta={meta} busy={busy} reload={reloadAll}
            selected={selected.includes(q.id)} onToggle={() => toggle(selected, setSelected, q.id)}
            onApprove={() => setStatus([q.id], "approved", `a${q.id}`)}
            onReject={() => setStatus([q.id], "rejected", `x${q.id}`)}
            onApproveVariable={() => approveVariable(q)}
            onEdit={() => { setForm(q); scrollTo(0, 0); }}
            onRegenerate={() => run(`r${q.id}`, async () => { await post(`/admin/questions/${q.id}/regenerate`); await reloadAll(); }, "Question rewritten by AI. Review it again.")} />
        ))}
      </div>

      {confirmApprove && (
        <Modal title="Approve without reviewing?" onClose={() => setConfirmApprove(false)}>
          <div className="space-y-3 text-sm">
            <p className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-amber-900">
              ⚠ You are approving <b>{uncheckedSel.length}</b> of {selected.length} selected question(s) without checking their source page against the PDF.
              {pendingVars.length > 0 && alsoVariables && <> Their {pendingVars.length} suggested variable(s) will be approved too.</>}
            </p>
            <p className="text-slate-600">Their source pages will stay marked "not checked". You can still publish them: the Publish page will warn you again
              and mark the version "not fully reviewed".</p>
            <div className="flex gap-2">
              <Button kind="danger" busy={busy === "status"} onClick={() => { setConfirmApprove(false); setStatus(selected, "approved", "status", alsoVariables); }}>
                Approve without review</Button>
              <Button kind="plain" onClick={() => setConfirmApprove(false)}>Cancel</Button>
            </div>
          </div>
        </Modal>
      )}
      {selected.length > 0 && (
        <div className="sticky bottom-0 z-10 -mx-4 flex flex-wrap items-center gap-2 border-t border-slate-200 bg-white/95 px-4 py-3 shadow-[0_-4px_12px_rgba(0,0,0,0.06)] backdrop-blur">
          <b className="text-sm">{selected.length} selected</b>
          <Button busy={busy === "status"} onClick={() => (uncheckedSel.length ? setConfirmApprove(true) : setStatus(selected, "approved", "status", alsoVariables))}>Approve {selected.length}</Button>
          {pendingVars.length > 0 && (
            <label className="flex items-center gap-1 text-xs text-slate-700" title={pendingVars.join(", ")}>
              <input type="checkbox" checked={alsoVariables} onChange={(e) => setAlsoVariables(e.target.checked)} />
              also approve their {pendingVars.length} suggested variable(s)
            </label>
          )}
          <Button kind="danger" busy={busy === "status"} onClick={() => setStatus(selected, "rejected")}>Reject {selected.length}</Button>
          <span className="mx-1 h-6 w-px bg-slate-200" />
          <select className="!w-auto !py-1.5 text-sm" value={target} onChange={(e) => setTarget(e.target.value)} aria-label="Questionnaire to add to">
            <option value="">Add to questionnaire…</option>
            {questionnaires.data.map((x: Json) => <option key={x.id} value={x.id}>{x.title} ({meta.groups[x.respondent_group]})</option>)}
          </select>
          <Button kind="plain" disabled={!target} busy={busy === "add"} onClick={addToQuestionnaire}>Add</Button>
          <span className="flex-1" />
          <Button kind="plain" onClick={() => setSelected([])}>Clear selection</Button>
        </div>
      )}

      <details className="rounded-xl border border-slate-200 bg-white p-4">
        <summary className="cursor-pointer font-semibold">Advanced: generate more questions from approved variables</summary>
        <p className="my-2 text-sm text-slate-600">Not needed for the main document-to-questionnaire workflow. Use it for extra questions about variables you have already approved.</p>
        {eligibleApproved.length === 0 ? <p className="my-2 rounded-lg bg-amber-50 p-3 text-sm text-amber-800">No approved variables have linked evidence yet. Open Variables, link supporting passages to a variable, and approve it first.</p> : (
          <>
            <div className="grid gap-1 sm:grid-cols-2">
              {eligibleApproved.map((v: Json) => (
                <label key={v.id} className="flex items-start gap-2 text-sm">
                  <input type="checkbox" className="mt-0.5" checked={picked.includes(v.id)} onChange={() => toggle(picked, setPicked, v.id)} />
                  <span className="min-w-0"><b className="break-all">{v.name}</b><span className="block text-xs text-slate-600">{v.definition}</span><span className="block text-xs text-slate-500">{v.evidence_ids.length} linked source citation(s)</span></span>
                </label>
              ))}
            </div>
            <div className="mt-3 flex flex-wrap items-end gap-2">
              <Field label="For">
                <select value={group} onChange={(e) => setGroup(e.target.value)}>
                  {Object.entries<Json>(meta.groups).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
              </Field>
              <Field label="Per variable">
                <select value={per} onChange={(e) => setPer(Number(e.target.value))}>{[1, 2, 3, 4, 5].map((n) => <option key={n}>{n}</option>)}</select>
              </Field>
              <Button onClick={generate} busy={busy === "generate"} disabled={!picked.length}>Generate</Button>
            </div>
          </>
        )}
      </details>
    </>
  );
}
