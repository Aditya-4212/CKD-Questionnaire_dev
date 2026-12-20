import { useState } from "react";
import type { Callback, Json, PageProps } from "../types";
import { del, download, post, put } from "../shared/api";
import { AnswerPreview, Badge, Button, Card, copyText, Empty, Field, LanguageTag, Loading, Menu, Modal, Notice, PageHeader, safeFileName, useAction, useData } from "../shared/ui";
import { go } from "../shared/nav";
import { QuestionForm } from "./Questions";

const ISSUE_TEXT: Record<string, Json> = {
  variable_not_approved: "variable not approved",
  page_not_checked: "source page not checked",
  not_approved: "question not approved",
  superseded_source: "cites a superseded edition",
  rejected: "rejected",
};

/** Pick questions for a questionnaire and put them in order. Draft questions can be included; they must be approved before publishing. */
function QuestionPicker({ questions, ids, group, language = "en", onChange }: { questions: Json; ids: Json; group: Json; language?: Json; onChange: Callback }) {
  const [showDrafts, setShowDrafts] = useState(true);
  const byId = new Map(questions.map((q: Json) => [q.id, q]));
  const chosen = ids.map((id: Json) => byId.get(id)).filter(Boolean);
  const pool = questions.filter((q: Json) => q.respondent_group === group && (q.language || "en") === language && q.status !== "rejected" && !ids.includes(q.id)
    && (showDrafts || q.status === "approved"));
  const move = (i: Json, d: Json) => {
    const next = [...ids];
    [next[i], next[i + d]] = [next[i + d], next[i]];
    onChange(next);
  };
  return (
    <div className="grid gap-3 lg:grid-cols-2">
      <div className="rounded-lg border border-slate-200 p-3">
        <h4 className="mb-2 text-sm font-semibold">In this questionnaire ({chosen.length}), in the order asked</h4>
        {chosen.length === 0 && <p className="text-sm text-slate-500">Add questions from the list on the right.</p>}
        <ol className="space-y-1">
          {chosen.map((q: Json, i: Json) => (
            <li key={q.id} className="flex items-start gap-2 rounded bg-slate-50 p-2 text-sm">
              <b className="w-5 shrink-0 text-right">{i + 1}.</b>
              <span className="min-w-0 flex-1"><span lang={q.language}>{q.text}</span>
                {q.text_en && <span className="block text-xs text-slate-600">{q.text_en}</span>}
                <span className="mt-0.5 block text-xs text-slate-500">{q.code} · {q.variable} {q.issues.length > 0 && <span className="text-amber-700">· {q.issues.map((x: Json) => ISSUE_TEXT[x]).join(", ")}</span>}</span>
              </span>
              <span className="flex shrink-0 gap-1">
                <button type="button" className="rounded border px-1.5 disabled:opacity-30" disabled={i === 0} onClick={() => move(i, -1)} aria-label="Move up">↑</button>
                <button type="button" className="rounded border px-1.5 disabled:opacity-30" disabled={i === chosen.length - 1} onClick={() => move(i, 1)} aria-label="Move down">↓</button>
                <button type="button" className="rounded border px-1.5 text-red-700" onClick={() => onChange(ids.filter((x: Json) => x !== q.id))} aria-label="Remove">✕</button>
              </span>
            </li>
          ))}
        </ol>
      </div>
      <div className="rounded-lg border border-slate-200 p-3">
        <div className="mb-2 flex items-center justify-between gap-2">
          <h4 className="text-sm font-semibold">Available questions ({pool.length})</h4>
          <label className="flex items-center gap-1 text-xs"><input type="checkbox" checked={showDrafts} onChange={(e) => setShowDrafts(e.target.checked)} /> include not-yet-approved</label>
        </div>
        {pool.length === 0 && <p className="text-sm text-slate-500">No more questions for this respondent group in this language.</p>}
        <ul className="max-h-96 space-y-1 overflow-y-auto">
          {pool.map((q: Json) => (
            <li key={q.id} className="flex items-start gap-2 p-1 text-sm">
              <button type="button" className="shrink-0 rounded border border-blue-600 px-2 text-blue-700" onClick={() => onChange([...ids, q.id])}>Add</button>
              <span className="min-w-0"><span lang={q.language}>{q.text}</span> <Badge value={q.status} />
                {q.text_en && <span className="block text-xs text-slate-600">{q.text_en}</span>}
                <span className="block text-xs text-slate-500">{q.code} · {q.variable}</span></span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

/** What still stops a clean publish (only shown when something does). */
function Readiness({ qn, onRemoveRejected, busy }: { qn: Json; onRemoveRejected: Callback; busy: Json }) {
  const blocked = qn.readiness.filter((r: Json) => r.issues.length);
  if (!qn.readiness.length || !blocked.length) return null;
  const rejected = qn.readiness.filter((r: Json) => r.issues.includes("rejected"));
  return (
    <details className="mt-3 rounded-lg bg-amber-50 p-3 text-sm text-amber-900">
      <summary className="cursor-pointer font-medium">{blocked.length} of {qn.readiness.length} questions not fully reviewed</summary>
      <ul className="mt-2 space-y-0.5">
        {blocked.map((r: Json) => <li key={r.id}><b>{r.code}</b> {r.text.length > 70 ? `${r.text.slice(0, 70)}…` : r.text}: {r.issues.map((x: Json) => ISSUE_TEXT[x]).join(", ")}</li>)}
      </ul>
      <div className="mt-2 flex flex-wrap gap-2">
        <Button kind="plain" className="!py-1 text-xs" onClick={() => go("questions", { qn: qn.id })}>Review them</Button>
        {rejected.length > 0 && <Button kind="plain" className="!py-1 text-xs" busy={busy} onClick={onRemoveRejected}>Remove the {rejected.length} rejected</Button>}
      </div>
      {qn.can_force && <p className="mt-2 text-xs">You can still publish: the clinical reviewer confirms in the next step.</p>}
    </details>
  );
}

/** One clinical review: who checked the questions, and their confirmation. Warns if some are not fully reviewed. */
function PublishDialog({ qn, onDone, onCancel }: { qn: Json; onDone: Callback; onCancel: Callback }) {
  const open = qn.readiness.filter((r: Json) => r.issues.length);
  const [form, setForm] = useState({ approved_by: qn.versions.at(-1)?.approved_by || "", approval_note: "", confirmed: false });
  const { message, busy, run } = useAction();
  const next = qn.versions.length + 1;
  const submit = (e: Json) => {
    e.preventDefault();
    run("publish", async () => {
      await post(`/admin/questionnaires/${qn.id}/publish`, { approved_by: form.approved_by, approval_note: form.approval_note, skip_review: !qn.ready });
      onDone(next);
    });
  };
  return (
    <Modal title={`Publish “${qn.title}” as version ${next}`} onClose={onCancel}>
      <form onSubmit={submit} className="space-y-3">
        <p className="text-sm text-slate-600">The {qn.question_ids.length} questions are frozen exactly as they are now. Later changes become version {next + 1}.</p>
        {open.length > 0 && (
          <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
            {open.length} of {qn.readiness.length} questions have not been through every review step. The version will be marked “not fully reviewed”.
          </div>
        )}
        <Field label="Clinical reviewer"><input value={form.approved_by} onChange={(e) => setForm({ ...form, approved_by: e.target.value })} required minLength={3} placeholder="e.g. Dr. A. Rao" /></Field>
        <Field label="Note (optional): date, ethics reference"><input value={form.approval_note} onChange={(e) => setForm({ ...form, approval_note: e.target.value })} /></Field>
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-0.5" checked={form.confirmed} onChange={(e) => setForm({ ...form, confirmed: e.target.checked })} required />
          <span>I have checked these questions for clinical accuracy and participant safety.</span>
        </label>
        <Notice message={message} />
        <div className="flex gap-2">
          <Button type="submit" busy={busy} disabled={!form.confirmed || form.approved_by.trim().length < 3}>Publish version {next}</Button>
          <Button kind="plain" onClick={onCancel}>Cancel</Button>
        </div>
      </form>
    </Modal>
  );
}

/** The questionnaire's questions with their answers, each with Edit (and Approve when it needs approval). */
function QuestionList({ questions, busy, onEdit, onApprove }: { questions: Json[]; busy: Json; onEdit: Callback; onApprove: Callback }) {
  if (!questions.length) return null;
  return (
    <details className="mt-3 rounded-lg border border-slate-200 text-sm">
      <summary className="cursor-pointer px-3 py-2 font-medium text-slate-700">Questions ({questions.length}): answers and editing</summary>
      <ol className="divide-y divide-slate-100 border-t border-slate-100">
        {questions.map((x: Json, i: number) => (
          <li key={x.id} className="flex flex-wrap items-start gap-2 px-3 py-2">
            <b className="w-6 shrink-0 text-right text-slate-500">{i + 1}.</b>
            <span className="min-w-0 flex-1">
              <span lang={x.language} className="block">{x.text}</span>
              <span className="mt-1 flex flex-wrap items-center gap-1 text-xs">
                {x.response_type === "yes_no" ? ["Yes", "No"].map((o) => <span key={o} className="rounded border border-slate-200 px-1.5">{o}</span>)
                  : (x.options || []).map((o: Json, n: number) => <span key={n} className="rounded border border-slate-200 px-1.5">{x.response_type === "scale" ? `${n + 1} · ` : ""}{o}</span>)}
                {x.response_type === "number" && <span className="rounded border border-slate-200 px-1.5">Number</span>}
                {x.allow_dont_know && <span className="rounded border border-dashed border-slate-300 px-1.5 text-slate-500">Don't know</span>}
                {x.allow_na && <span className="rounded border border-dashed border-slate-300 px-1.5 text-slate-500">Not applicable</span>}
                {x.status !== "approved" && <Badge value={x.status} label={x.status === "draft" ? "needs approval" : x.status} />}
              </span>
            </span>
            <span className="flex shrink-0 gap-1.5">
              <Button kind="plain" className="!px-2 !py-0.5 text-xs" onClick={() => onEdit(x)}>Edit</Button>
              {x.status === "draft" && <Button className="!px-2 !py-0.5 text-xs" busy={busy === `ap${x.id}`} onClick={() => onApprove(x)}>Approve</Button>}
            </span>
          </li>
        ))}
      </ol>
    </details>
  );
}

/** Edit one question from the Publish page, with the same form as Review questions. */
function EditQuestion({ qn, question, meta, onDone, onClose }: { qn: Json; question: Json; meta: Json; onDone: Callback; onClose: Callback }) {
  const variables = useData("/admin/variables");
  const { message, busy, run } = useAction();
  if (!variables.data) return <Modal title="Edit question" onClose={onClose}><Loading error={variables.error} /></Modal>;
  const variable = variables.data.find((v: Json) => v.id === question.variable_id);
  const approved = variables.data.filter((v: Json) => v.status === "approved");
  return (
    <Modal title={`Edit ${question.code}`} onClose={onClose} wide>
      <div className="space-y-3 p-4">
        <Notice message={message} />
        {variable && variable.status !== "approved" ? (
          <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
            <p>The variable <b className="break-all">{variable.name}</b> that this question measures needs approval before the question can be edited.</p>
            <Button className="mt-2 !py-1 text-xs" busy={busy === "var"} onClick={() => run("var", async () => {
              await put(`/admin/variables/${variable.id}`, { ...variable, status: "approved" }); await variables.reload(); })}>Approve variable</Button>
          </div>
        ) : (
          <QuestionForm meta={meta} variables={approved} initial={question} busy={busy === "save"} onCancel={onClose}
            onSave={(body: Json) => run("save", async () => {
              const r = await put<Json>(`/admin/questionnaires/${qn.id}/questions/${question.id}`, body);
              await onDone(r);
            })} />
        )}
      </div>
    </Modal>
  );
}

/** The participant link of the live version, under the questionnaire's name: copy it or open it. */
function ShareLink({ q, live, busy, onMake, onCopy }: { q: Json; live: Json; busy: Json; onMake: Callback; onCopy: Callback }) {
  const link = q.share_link;
  if (link?.path) {
    const url = `${location.origin}${link.path}`;
    return (
      <div className="mt-2 flex flex-wrap items-center gap-2 text-sm">
        <span className="font-medium text-slate-700">Participant link (v{link.version}):</span>
        <a href={url} target="_blank" rel="noreferrer" className="min-w-0 max-w-full truncate font-mono text-xs text-blue-700 hover:underline sm:max-w-md">{url}</a>
        <Button kind="plain" className="!px-2 !py-0.5 text-xs" onClick={() => onCopy(url)}>Copy</Button>
        {link.expires_at && <span className="text-xs text-slate-500">expires {new Date(link.expires_at).toLocaleDateString()}</span>}
      </div>
    );
  }
  return (
    <div className="mt-2 flex flex-wrap items-center gap-2 text-sm text-slate-600">
      <span>{link?.hidden ? `Version ${link.version} has a link made before this update, which cannot be shown here.` : `Version ${live.number} has no working participant link.`}</span>
      <Button kind="plain" className="!px-2 !py-0.5 text-xs" busy={busy} onClick={onMake}>Make a link</Button>
    </div>
  );
}

const STATUS = (q: Json) => !q.versions.length ? ["Draft", "bg-amber-100 text-amber-900"]
  : q.changed ? [`Live v${q.versions.length} · changes not published`, "bg-blue-100 text-blue-900"]
    : [`Live v${q.versions.length}`, "bg-green-100 text-green-800"];

/** How the respondent will see a questionnaire: consent text, then each question with its answer buttons. */
function Preview({ title, group, consent, questions, language = "en", words, onClose }: { title: Json; group: Json; consent: Json; questions: Json; language?: Json; words: Json; onClose: Callback }) {
  return (
    <Modal title={`Preview: ${title}`} onClose={onClose} wide>
      <p className="mb-3 text-sm text-slate-600">{group} · {questions.length} questions. This is what field workers and public-link participants see.</p>
      <div lang={language} className="mb-4 rounded-lg border border-blue-200 bg-blue-50 p-3 text-sm whitespace-pre-wrap">{consent}</div>
      <ol className="space-y-3">
        {questions.map((q: Json, i: Json) => (
          <li key={q.id} className="rounded-lg border border-slate-200 p-3">
            <p lang={language} className="mb-2 text-sm font-medium">{i + 1}. {q.text}</p>
            {q.text_en && <p className="mb-2 text-xs text-slate-600">English meaning (not shown to respondents): {q.text_en}</p>}
            <AnswerPreview q={q} words={words} />
          </li>
        ))}
      </ol>
    </Modal>
  );
}

export default function Questionnaires({ meta, onChange = () => {} }: PageProps) {
  const list = useData("/admin/questionnaires");
  const questions = useData("/admin/questions");
  const { message, busy, run } = useAction();
  const [form, setForm] = useState<Json>(null);
  const [publishing, setPublishing] = useState<Json>(null);
  const [preview, setPreview] = useState<Json>(null);
  const [show, setShow] = useState("all");
  const [editing, setEditing] = useState<Json>(null);
  if (!list.data || !questions.data) return <Loading error={list.error || questions.error} />;

  const blank = { title: "", respondent_group: "patient" in meta.groups ? "patient" : "doctor", language: "en", consent_text: meta.default_consent, question_ids: [] };
  const reload = async () => { await Promise.all([list.reload(), questions.reload()]); onChange(); };
  const byId = new Map(questions.data.map((q: Json) => [q.id, q]));
  const fileName = (title: Json, label: Json, ext: Json) => `${safeFileName(title)}_${label}.${ext}`;
  const get = (key: Json, path: Json, name: Json) => run(key, () => download(path, name));
  const makeLink = (q: Json, live: Json) => (!q.share_link?.hidden
    || confirm("Make a new participant link?\n\nThe old link stops working, so send the new one to anyone who still needs it."))
    && run(`link${q.id}`, async () => { await post(`/admin/versions/${live.id}/public-links`, { expires_in_days: null }); await reload(); }, "New participant link made.");

  const save = (e: Json) => {
    e.preventDefault();
    run("save", async () => {
      form.id ? await put(`/admin/questionnaires/${form.id}`, form) : await post("/admin/questionnaires", form);
      setForm(null);
      await reload();
    }, "Saved.");
  };
  const removeRejected = (qn: Json) => run(`rm${qn.id}`, async () => {
    const keep = qn.readiness.filter((r: Json) => !r.issues.includes("rejected")).map((r: Json) => r.id);
    await put(`/admin/questionnaires/${qn.id}`, { ...qn, question_ids: keep });
    await reload();
  }, "Rejected questions removed.");
  const duplicate = (qn: Json) => run(`dup${qn.id}`, async () => { await post(`/admin/questionnaires/${qn.id}/duplicate`); await reload(); }, "Copy made. It is a draft.");
  const remove = (qn: Json) => confirm(`Delete the draft “${qn.title}”? Its questions stay in Review questions.`) &&
    run(`del${qn.id}`, async () => { await del(`/admin/questionnaires/${qn.id}`); await reload(); }, "Draft deleted.");
  const draftQuestions = (q: Json) => q.question_ids.map((id: Json) => byId.get(id)).filter(Boolean);
  const approveQuestion = (x: Json) => run(`ap${x.id}`, async () => {
    await post("/admin/questions/status", { ids: [x.id], status: "approved", approve_variables: true });
    await reload();
  }, "Question approved.");
  const edited = async (qn: Json, r: Json) => {
    setEditing(null);
    await reload();
    run("edited", async () => {}, r.replaced
      ? `${r.replaced} is already in a published version, so your changes were saved as a new question, ${r.question.code}, in its place. Approve it, then publish the next version.`
      : `${r.question.code} saved. Approve it${qn.versions.length ? ", then publish the next version" : " before publishing"}.`);
  };
  const counts: Record<string, Json> = { all: list.data.length, draft: list.data.filter((q: Json) => !q.versions.length).length,
    live: list.data.filter((q: Json) => q.versions.length).length, changed: list.data.filter((q: Json) => q.versions.length && q.changed).length };
  const shown = list.data.filter((q: Json) => show === "all" || (show === "draft" ? !q.versions.length : show === "live" ? q.versions.length : q.versions.length && q.changed));

  return (
    <>
      <PageHeader title="Publish questionnaires" actions={<Button onClick={() => { setForm(blank); scrollTo(0, 0); }}>New questionnaire</Button>}>
        Check, download and publish questionnaires. Publishing freezes a version that field workers and participants can answer.
      </PageHeader>
      {preview && <Preview {...preview} onClose={() => setPreview(null)} />}
      {editing && <EditQuestion qn={editing.qn} question={editing.question} meta={meta} onClose={() => setEditing(null)}
        onDone={(r: Json) => edited(editing.qn, r)} />}
      {publishing && <PublishDialog qn={publishing} onCancel={() => setPublishing(null)}
        onDone={async (n: Json) => { setPublishing(null); await reload(); run("ok", async () => {}, `Version ${n} published. Share it with a link or field workers.`); }} />}
      {message && <div className="sticky top-14 z-20"><Notice message={message} /></div>}
      {form && (
        <Card title={form.id ? `Edit “${form.title}”` : "New questionnaire"}>
          <form onSubmit={save} className="space-y-3">
            {form.id && <p className="text-sm text-slate-600">Here you change the title, consent statement and which questions are in it, and their order.
              To change a question's wording or answers, use <b>Edit</b> beside it under <b>Questions: answers and editing</b>.</p>}
            <div className="grid gap-2 sm:grid-cols-3">
              <Field label="Title"><input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} required minLength={3} /></Field>
              <Field label="Language">
                <select value={form.language || "en"} onChange={(e) => setForm({ ...form, language: e.target.value, question_ids: [] })}>
                  {Object.entries<Json>(meta.languages).map(([code, l]) => <option key={code} value={code}>{l.label}</option>)}
                </select>
              </Field>
              <Field label="Who answers">
                <select value={form.respondent_group} onChange={(e) => setForm({ ...form, respondent_group: e.target.value, question_ids: [] })}>
                  {Object.entries<Json>(meta.groups).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
              </Field>
            </div>
            <Field label="Consent statement (read to each person first)">
              <textarea rows={3} lang={form.language || "en"} value={form.consent_text} onChange={(e) => setForm({ ...form, consent_text: e.target.value })} required />
            </Field>
            <QuestionPicker questions={questions.data} ids={form.question_ids} group={form.respondent_group} language={form.language || "en"}
              onChange={(ids: Json) => setForm({ ...form, question_ids: ids })} />
            <div className="flex gap-2">
              <Button type="submit" busy={busy === "save"}>Save</Button>
              <Button kind="plain" onClick={() => setForm(null)}>Cancel</Button>
            </div>
          </form>
        </Card>
      )}
      {list.data.length > 0 && (
        <div role="tablist" className="flex flex-wrap gap-1">
          {[["all", "All"], ["draft", "Drafts"], ["live", "Live"], ["changed", "Changes to publish"]].map(([k, label]) => (
            <button key={k} role="tab" type="button" aria-selected={show === k} onClick={() => setShow(k)}
              className={`rounded-full px-3 py-1.5 text-sm ${show === k ? "bg-blue-700 text-white" : "bg-white text-slate-700 ring-1 ring-slate-200 hover:bg-slate-50"}`}>
              {label} <span className="opacity-70">{counts[k]}</span>
            </button>
          ))}
        </div>
      )}
      {list.data.length === 0 && <Empty>No questionnaires yet. Generate one on Documents or Studies, or press New questionnaire.</Empty>}
      {shown.map((q: Json) => {
        const [status, colour] = STATUS(q);
        const live = q.versions.at(-1);
        const n = q.question_ids.length;
        return (
          <Card key={q.id}>
            <div className="flex flex-wrap items-start gap-3">
              <div className="min-w-0 flex-1">
                <h3 lang={q.language} className="text-lg font-semibold">{q.title}</h3>
                {live && <ShareLink q={q} live={live} busy={busy === `link${q.id}`} onMake={() => makeLink(q, live)}
                  onCopy={(url: string) => run("copy", async () => { if (!(await copyText(url))) throw new Error("Could not copy: select the link and copy it by hand."); }, "Link copied.")} />}
                <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-slate-600">
                  <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${colour}`}>{status}</span>
                  <LanguageTag code={q.language} label={q.language_label} always />
                  <span>{meta.groups[q.respondent_group]}</span>·<span>{n} {n === 1 ? "question" : "questions"}</span>
                  {q.versions.length > 0 && <>·<span>{q.responses} {q.responses === 1 ? "response" : "responses"}</span>·<span>{q.active_links} active {q.active_links === 1 ? "link" : "links"}</span>·<span>{q.field_workers} field {q.field_workers === 1 ? "worker" : "workers"}</span></>}
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                {/* One Preview: the live version, or the draft when it has changes not yet published. */}
                <Button kind="plain" disabled={!n} onClick={() => setPreview(live && !q.changed
                  ? { title: `${live.title} v${live.number}`, group: meta.groups[q.respondent_group], consent: live.consent_text,
                      language: live.language, words: meta.ui?.[live.language], questions: live.questions }
                  : { title: live ? `${q.title} (draft, not yet published)` : q.title, group: meta.groups[q.respondent_group],
                      consent: q.consent_text, language: q.language, words: meta.ui?.[q.language], questions: draftQuestions(q) })}>Preview</Button>
                <Menu label="Download" items={[
                  { label: "Form as PDF (current draft)", disabled: !n, onClick: () => get(`pdf${q.id}`, `/admin/questionnaires/${q.id}/form.pdf`, fileName(q.title, "draft", "pdf")) },
                  { label: "Form as Word (current draft)", disabled: !n, onClick: () => get(`doc${q.id}`, `/admin/questionnaires/${q.id}/form.docx`, fileName(q.title, "draft", "docx")) },
                  { label: `Form as PDF (live v${live?.number})`, hidden: !live, onClick: () => get(`vpdf${q.id}`, `/admin/versions/${live.id}/form.pdf`, fileName(live.title, `v${live.number}`, "pdf")) },
                  { label: `Form as Word (live v${live?.number})`, hidden: !live, onClick: () => get(`vdoc${q.id}`, `/admin/versions/${live.id}/form.docx`, fileName(live.title, `v${live.number}`, "docx")) },
                ]} />
                <Menu items={[
                  { label: "Edit title, consent and question list", onClick: () => { setForm({ ...q }); scrollTo(0, 0); } },
                  { label: "Review its questions", onClick: () => go("questions", { qn: q.id }) },
                  { label: "Open its study", hidden: !q.study_id, onClick: () => { location.hash = `study/${q.study_id}/review`; } },
                  { label: "Duplicate", onClick: () => duplicate(q) },
                  { label: "Delete draft", danger: true, hidden: q.versions.length > 0, onClick: () => remove(q) },
                ]} />
                {(q.changed || !q.versions.length) && (
                  <Button disabled={!n || (!q.ready && !q.can_force)} title={!q.ready && !q.can_force ? "Remove rejected questions and questions citing a superseded edition first" : ""}
                    onClick={() => setPublishing(q)}>{q.versions.length ? `Publish v${q.versions.length + 1}` : "Publish"}</Button>
                )}
              </div>
            </div>
            <QuestionList questions={draftQuestions(q)} busy={busy} onApprove={approveQuestion}
              onEdit={(x: Json) => setEditing({ qn: q, question: x })} />
            <Readiness qn={q} busy={busy === `rm${q.id}`} onRemoveRejected={() => removeRejected(q)} />
            {live && (
              <div className="mt-3 flex flex-wrap items-center gap-3 rounded-lg border border-green-200 bg-green-50 px-3 py-2 text-sm">
                <span className="min-w-0 flex-1 text-green-900">
                  <b>Version {live.number} is live</b> · approved by {live.approved_by} · {new Date(live.published_at).toLocaleDateString()}
                  {!live.reviewed && <span className="ml-2 rounded-full bg-amber-100 px-2 text-xs font-semibold text-amber-900">not fully reviewed</span>}
                </span>
                <Button className="!py-1.5 text-sm" onClick={() => go("fieldwork", { version: live.id })}>Share link · field workers →</Button>
              </div>
            )}
            {q.versions.length > 1 && (
              <details className="mt-2 text-sm">
                <summary className="cursor-pointer text-slate-600">Earlier versions ({q.versions.length - 1})</summary>
                <ul className="mt-2 space-y-1">
                  {[...q.versions].reverse().slice(1).map((v) => (
                    <li key={v.id} className="flex flex-wrap items-center gap-2">
                      <span className="flex-1">Version {v.number} · {v.questions.length} questions · {v.approved_by} · {new Date(v.published_at).toLocaleDateString()}</span>
                      <button type="button" className="text-blue-700 hover:underline" onClick={() => get(`p${v.id}`, `/admin/versions/${v.id}/form.pdf`, fileName(v.title, `v${v.number}`, "pdf"))}>PDF</button>
                      <button type="button" className="text-blue-700 hover:underline" onClick={() => get(`w${v.id}`, `/admin/versions/${v.id}/form.docx`, fileName(v.title, `v${v.number}`, "docx"))}>Word</button>
                      <button type="button" className="text-blue-700 hover:underline" onClick={() => get(`x${v.id}`, `/admin/versions/${v.id}/form.xlsx`, fileName(v.title, `v${v.number}`, "xlsx"))}>Excel</button>
                      <button type="button" className="text-blue-700 hover:underline" onClick={() => get(`f${v.id}`, `/admin/versions/${v.id}/responses.xlsx`, fileName(v.title, `v${v.number}_filled_forms`, "xlsx"))}>Filled forms</button>
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </Card>
        );
      })}
    </>
  );
}
