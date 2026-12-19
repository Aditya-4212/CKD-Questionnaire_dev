import { useState } from "react";
import type { Callback, Json, PageProps } from "../types";
import { api, del, download, openHtml } from "../shared/api";
import { Badge, Button, Card, Empty, Field, Loading, Modal, Notice, PageHeader, Stat, useAction, useData } from "../shared/ui";

const SETTINGS: Record<string, Json> = { rural: "Rural", urban: "Urban", tribal: "Tribal", not_recorded: "Not recorded" };

function Detail({ survey, meta, onClose, onErase }: { survey: Json; meta: Json; onClose: Callback; onErase: Callback }) {
  return (
    <Modal title={`Response ${survey.respondent_code}`} onClose={onClose} wide>
      <dl className="mb-4 grid grid-cols-2 gap-x-4 gap-y-1 text-sm sm:grid-cols-3">
        {[["Questionnaire", survey.questionnaire], ["Collected by", survey.field_worker], ["Status", <Badge key="s" value={survey.status} />],
          ["Respondent group", meta.groups[survey.group]], ["Area type", SETTINGS[survey.setting] || survey.setting],
          ["Consent", survey.consent_method || "–"], ["Language", survey.language_label || "English"],
          ["Last saved", new Date(survey.updated_at).toLocaleString()],
          ["Submitted", survey.submitted_at ? new Date(survey.submitted_at).toLocaleString() : "Not yet"],
          ["Location", survey.location
            ? <a key="loc" className="text-blue-700 underline" target="_blank" rel="noreferrer"
                href={`https://www.openstreetmap.org/?mlat=${survey.location.latitude}&mlon=${survey.location.longitude}#map=16/${survey.location.latitude}/${survey.location.longitude}`}>
                {survey.location.latitude.toFixed(5)}, {survey.location.longitude.toFixed(5)}{survey.location.accuracy != null ? ` (± ${Math.round(survey.location.accuracy)} m)` : ""}
              </a>
            : "Not recorded"]].map(([k, v]) => (
          <div key={k}><dt className="text-xs text-slate-500">{k}</dt><dd className="font-medium">{v}</dd></div>
        ))}
      </dl>
      <ol className="divide-y divide-slate-100 rounded-lg border border-slate-200">
        {survey.answers.map((a: Json) => (
          <li key={a.id} className="flex flex-wrap items-start justify-between gap-2 p-3 text-sm">
            <span className="min-w-0 flex-1">{a.n}. {a.text}{a.text_en && <span className="block text-xs text-slate-600">{a.text_en}</span>}<span className="block text-xs text-slate-500">{a.code}{a.variable ? ` · ${a.variable}` : ""}</span></span>
            <span className={`rounded-lg px-2 py-1 font-medium ${a.label == null ? "bg-amber-50 text-amber-800" : "bg-blue-50 text-blue-900"}`}>{a.label ?? "No answer"}</span>
          </li>
        ))}
      </ol>
      {survey.observations.length > 0 && (
        <div className="mt-3 rounded-lg bg-slate-50 p-3 text-sm"><p className="text-xs font-semibold text-slate-600">Observation / comment</p>{survey.observations.join(" ")}</div>
      )}
      <div className="mt-4 flex flex-wrap justify-end gap-2">
        <Button kind="plain" onClick={() => openHtml(`/admin/surveys/${survey.id}/record.html`).catch((e) => alert((e as Error).message))}>Print record</Button>
        <Button kind="plain" onClick={() => download(`/admin/surveys/${survey.id}/record.xlsx`, `interview_${survey.respondent_code}.xlsx`).catch((e) => alert((e as Error).message))}>Download (Excel)</Button>
        <Button kind="danger" onClick={onErase}>Erase this respondent (consent withdrawn)</Button>
      </div>
    </Modal>
  );
}

export default function Responses({ meta, onChange = () => {} }: PageProps) {
  const surveys = useData("/admin/surveys");
  const { message, busy, run } = useAction();
  const [filter, setFilter] = useState({ status: "", source: "", questionnaire: "", text: "" });
  const [open, setOpen] = useState<Json>(null);
  const [code, setCode] = useState("");
  if (!surveys.data) return <Loading error={surveys.error} />;

  const all = surveys.data;
  const set = (key: Json) => (e: Json) => setFilter({ ...filter, [key]: e.target.value });
  const text = filter.text.trim().toLowerCase();
  const shown = all.filter((s: Json) => (!filter.status || s.status === filter.status)
    && (!filter.source || (filter.source === "public" ? s.collection_mode === "public_link" : s.collection_mode !== "public_link"))
    && (!filter.questionnaire || s.questionnaire === filter.questionnaire)
    && (!text || `${s.respondent_code} ${s.field_worker} ${s.observations.join(" ")}`.toLowerCase().includes(text)));
  const questionnaires: string[] = [...new Set<string>(all.map((s: Json) => s.questionnaire))];

  const erase = (respondentCode: Json) => {
    if (!confirm(`Permanently erase all data for ${respondentCode}? This cannot be undone.`)) return;
    run("erase", async () => {
      await del(`/admin/respondents/${encodeURIComponent(respondentCode)}`);
      setOpen(null);
      setCode("");
      await surveys.reload();
      onChange();
    }, `All data for ${respondentCode} erased.`);
  };

  return (
    <>
      <PageHeader step="Step 4 · Collect" title="Responses"
        actions={<>
          <Button kind="plain" onClick={() => download("/admin/export/excel", "survey_data.xlsx").catch((e) => alert((e as Error).message))}>All responses (Excel)</Button>
          <Button kind="plain" onClick={() => { surveys.reload(); onChange(); }}>Refresh</Button>
        </>}>
        Every survey from field workers and public links. Click a row to read the answers.
      </PageHeader>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat value={all.filter((s: Json) => s.status === "submitted").length} label="Submitted" />
        <Stat value={all.filter((s: Json) => s.status === "draft").length} label="In progress" tone="amber" />
        <Stat value={all.filter((s: Json) => s.collection_mode === "public_link").length} label="Via public link" />
        <Stat value={all.filter((s: Json) => s.collection_mode !== "public_link").length} label="Via field workers" />
      </div>
      <Notice message={message} />
      <Card>
        <div className="mb-3 grid gap-2 sm:grid-cols-4">
          <Field label="Status">
            <select value={filter.status} onChange={set("status")}>
              <option value="">All</option><option value="submitted">Submitted</option><option value="draft">In progress</option>
            </select>
          </Field>
          <Field label="Collected by">
            <select value={filter.source} onChange={set("source")}>
              <option value="">Everyone</option><option value="field">Field workers</option><option value="public">Public links</option>
            </select>
          </Field>
          <Field label="Questionnaire">
            <select value={filter.questionnaire} onChange={set("questionnaire")}>
              <option value="">All</option>
              {questionnaires.map((q) => <option key={q}>{q}</option>)}
            </select>
          </Field>
          <Field label="Search">
            <input value={filter.text} onChange={set("text")} placeholder="Respondent ID, worker, comment" />
          </Field>
        </div>
        {shown.length === 0 ? <Empty>{all.length ? "No responses match these filters." : "No responses yet. Share a link or assign field workers on Fieldwork & links."}</Empty> : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead><tr className="border-b text-slate-600">{["Respondent", "Questionnaire", "Collected by", "Area", "Progress", "Status", "Updated"].map((h) => <th key={h} className="p-2 font-medium">{h}</th>)}</tr></thead>
              <tbody>
                {shown.map((s: Json) => (
                  <tr key={s.id} tabIndex={0} className="cursor-pointer border-b border-slate-100 hover:bg-blue-50 focus:bg-blue-50 focus:outline-none"
                    onClick={() => run(`o${s.id}`, async () => setOpen(await api(`/admin/surveys/${s.id}`)))}
                    onKeyDown={(e) => e.key === "Enter" && e.currentTarget.click()}>
                    <td className="p-2 font-mono font-semibold text-blue-800">{s.respondent_code}</td>
                    <td className="p-2">{s.questionnaire}{s.language !== "en" && <span className="block text-xs text-violet-800">{s.language_label}</span>}</td>
                    <td className="p-2">{s.field_worker}</td>
                    <td className="p-2">{SETTINGS[s.setting] || "–"}</td>
                    <td className="p-2 tabular-nums">
                      {s.answered}/{s.total}
                      <div className="mt-1 h-1.5 w-16 overflow-hidden rounded-full bg-slate-100"><div className="h-full bg-blue-600" style={{ width: `${(100 * s.answered) / Math.max(s.total, 1)}%` }} /></div>
                    </td>
                    <td className="p-2"><Badge value={s.status} label={s.status === "draft" ? "in progress" : s.status} /></td>
                    <td className="p-2 whitespace-nowrap text-slate-600">{new Date(s.updated_at).toLocaleDateString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {busy.startsWith("o") && <p className="mt-2 text-sm text-slate-500">Opening…</p>}
      </Card>
      {open && <Detail survey={open} meta={meta} onClose={() => setOpen(null)} onErase={() => erase(open.respondent_code)} />}
      <Card title="Consent withdrawal">
        <p className="mb-2 text-sm text-slate-600">If a respondent withdraws, erase everything recorded for their anonymous ID. Exports made earlier are not changed.</p>
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); erase(code.trim().toUpperCase()); }}>
          <input value={code} onChange={(e) => setCode(e.target.value)} placeholder="Respondent ID, e.g. R-7F3K9Q" required />
          <Button type="submit" kind="danger" busy={busy === "erase"}>Erase</Button>
        </form>
      </Card>
    </>
  );
}
