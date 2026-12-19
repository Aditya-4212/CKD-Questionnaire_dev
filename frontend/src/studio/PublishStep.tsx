import { useEffect, useState } from "react";
import type { Callback, Json, StepProps } from "../types";
import { api, download, post } from "../shared/api";
import { Button, Loading, Notice, copyText, safeFileName, useAction } from "../shared/ui";
import { StepHeader } from "./TopicStep";
import { Credentials, PasswordInput } from "../shared/password";

function ClinicalReview({ study, setStudy, onPublished }: { study: Json; setStudy: Callback; onPublished: Callback }) {
  const latest = study.latest_version;
  const [form, setForm] = useState({ reviewer: latest?.approved_by || "", confirmed: false, note: "" });
  const { message, busy, run } = useAction();
  const publish = () => run("pub", async () => {
    const r = await post(`/admin/studies/${study.id}/publish`, form);
    setStudy(r.study);
    onPublished(r.link);
  });
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-5">
      <h3 className="font-semibold">{latest ? `Publish your changes as version ${latest.number + 1}` : "Clinical review"}</h3>
      <p className="mt-1 text-sm text-slate-600">Before anyone answers, a clinician should check the {study.questionnaire.questions.length} questions are accurate and safe for participants.</p>
      <div className="mt-4 grid gap-3 sm:max-w-md">
        <label className="block text-sm"><span className="mb-1 block font-medium">Reviewer's name</span>
          <input value={form.reviewer} onChange={(e) => setForm({ ...form, reviewer: e.target.value })} placeholder="e.g. Dr. A. Rao" /></label>
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-0.5" checked={form.confirmed} onChange={(e) => setForm({ ...form, confirmed: e.target.checked })} />
          <span>I have checked these questions for clinical accuracy and participant safety.</span>
        </label>
      </div>
      <Notice message={message} />
      <Button className="mt-4 !px-5 !py-2.5" busy={busy === "pub"} disabled={form.reviewer.trim().length < 2 || !form.confirmed} onClick={publish}>Publish</Button>
    </section>
  );
}

function Workers({ study, data, setData }: { study: Json; data: Json; setData: Callback }) {
  const [form, setForm] = useState<Json>(null);
  const [added, setAdded] = useState<{ username: string; password: string } | null>(null);
  const { message, busy, run } = useAction();
  const toggle = (w: Json) => run(`w${w.id}`, async () => setData(await post(`/admin/studies/${study.id}/access`, { user_id: w.id, has_access: !w.has_access })));
  const add = (e: Json) => {
    e.preventDefault();
    run("add", async () => {
      await post("/admin/field-workers", form);
      let fresh = await api(`/admin/studies/${study.id}/collect`);
      const w = fresh.workers.find((x: Json) => x.username === form.username.trim().toLowerCase());
      if (w) fresh = await post(`/admin/studies/${study.id}/access`, { user_id: w.id, has_access: true });
      setData(fresh);
      setAdded({ username: form.username.trim().toLowerCase(), password: form.password });
      setForm(null);
    }, "Field worker added.");
  };
  const appLink = `${location.origin}/#field`;
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-5">
      <h3 className="font-semibold">Field workers</h3>
      <p className="mt-1 text-sm text-slate-600">They sign in at <button type="button" className="font-mono text-blue-700 hover:underline" onClick={() => copyText(appLink)} title="Copy">{appLink}</button> with their own password.</p>
      {data.workers.length > 0 && (
        <ul className="mt-3 divide-y divide-slate-100">
          {data.workers.filter((w: Json) => w.active).map((w: Json) => (
            <li key={w.id} className="flex items-center justify-between gap-3 py-2 text-sm">
              <span><span className="font-medium">{w.full_name || w.username}</span> <span className="text-slate-500">({w.username}) · {w.submitted} submitted</span></span>
              <label className="flex items-center gap-2"><input type="checkbox" checked={w.has_access} disabled={busy === `w${w.id}`} onChange={() => toggle(w)} /> Can collect</label>
            </li>
          ))}
        </ul>
      )}
      {form ? (
        <form onSubmit={add} className="mt-3 grid gap-2 sm:grid-cols-3">
          <input value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} placeholder="Name" aria-label="Name" />
          <input value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} placeholder="Username" aria-label="Username" required minLength={3} autoCapitalize="none" />
          <PasswordInput label="Password" value={form.password} onChange={(password) => setForm({ ...form, password })} />
          <div className="flex gap-2 sm:col-span-3"><Button type="submit" busy={busy === "add"}>Add</Button><Button kind="plain" onClick={() => setForm(null)}>Cancel</Button></div>
        </form>
      ) : <button type="button" className="mt-3 text-sm font-medium text-blue-700 hover:underline" onClick={() => setForm({ full_name: "", username: "", password: "" })}>+ Add a field worker</button>}
      {added && <Credentials username={added.username} password={added.password} onClose={() => setAdded(null)} />}
      <Notice message={message} />
    </section>
  );
}

export default function PublishStep({ study, setStudy, next }: StepProps) {
  const [data, setData] = useState<Json>(null);
  const [link, setLink] = useState(() => sessionStorage.getItem(`link-${study.id}`) || "");
  const [error, setError] = useState("");
  const { message, busy, run } = useAction();
  const load = () => api(`/admin/studies/${study.id}/collect`).then(setData).catch((e) => setError(e.message));
  useEffect(() => { load(); }, [study.published]);
  const qn = study.questionnaire;
  const remember = (path: Json) => { const url = `${location.origin}${path}`; sessionStorage.setItem(`link-${study.id}`, url); setLink(url); };

  if (!qn || qn.questions.length === 0) {
    return <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center"><p className="text-slate-600">Generate and review your questions first.</p><Button className="mt-3" onClick={() => next("generate")}>Generate questions</Button></div>;
  }
  if (!data) return <Loading error={error} />;
  const v = study.latest_version;
  const needsReview = !v || qn.changed_since_publish;

  return (
    <div className="space-y-4">
      <StepHeader title="Publish and collect responses" />
      {v && (
        <p className="text-sm text-slate-600">Version {v.number} is live · reviewed by {v.approved_by} · {new Date(v.published_at).toLocaleDateString()}
          {qn.changed_since_publish && <span className="text-amber-700"> · you have changes that are not published yet</span>}</p>
      )}
      {needsReview && <ClinicalReview study={study} setStudy={setStudy} onPublished={(path: Json) => { remember(path); load(); }} />}
      {v && (
        <>
          <section className="rounded-2xl border border-slate-200 bg-white p-5">
            <h3 className="font-semibold">Participant link</h3>
            <p className="mt-1 text-sm text-slate-600">Anyone with this link can answer on their phone. No names are collected.</p>
            {link ? (
              <div className="mt-3 flex flex-wrap gap-2">
                <input readOnly value={link} className="!w-auto flex-1 font-mono text-sm" aria-label="Participant link" onFocus={(e) => e.target.select()} />
                <Button onClick={() => copyText(link)}>Copy</Button>
                <a href={link} target="_blank" rel="noreferrer" className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium hover:bg-slate-100">Open</a>
              </div>
            ) : (
              <p className="mt-2 text-sm text-slate-600">{data.link ? `A link is active (${data.link.responses} responses). For security its address is shown only when it is made.` : "No active link."}</p>
            )}
            <div className="mt-3 flex flex-wrap gap-3 text-sm">
              <button type="button" className="text-blue-700 hover:underline disabled:opacity-50" disabled={busy === "link"}
                onClick={() => (!data.link || confirm("Make a new link? The old one will stop working.")) && run("link", async () => { remember((await post(`/admin/studies/${study.id}/link`, {})).link); load(); })}>
                {data.link ? "Make a new link" : "Make a link"}</button>
              <button type="button" className="text-blue-700 hover:underline" onClick={() => run("pdf", () => download(`/admin/versions/${v.id}/form.pdf`, `${safeFileName(qn.title)}_v${v.number}.pdf`))}>Form (PDF)</button>
              <button type="button" className="text-blue-700 hover:underline" onClick={() => run("docx", () => download(`/admin/versions/${v.id}/form.docx`, `${safeFileName(qn.title)}_v${v.number}.docx`))}>Form (Word)</button>
              <button type="button" className="text-blue-700 hover:underline" onClick={() => run("xlsform-x", () => download(`/admin/versions/${v.id}/form.xlsx`, `${safeFileName(qn.title)}_v${v.number}.xlsx`))}>Form (Excel)</button>
              <button type="button" className="text-blue-700 hover:underline" title="XLSForm for ODK Collect: offline interviews on Android phones (see Fieldwork & links)" onClick={() => run("xlsform", () => download(`/admin/versions/${v.id}/xlsform.xlsx`, `${safeFileName(qn.title)}_v${v.number}_ODK.xlsx`))}>ODK form</button>
            </div>
            <Notice message={message} />
          </section>
          <Workers study={study} data={data} setData={setData} />
          <section className="rounded-2xl border border-slate-200 bg-white p-5">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="mr-auto font-semibold">Responses</h3>
              <Button kind="plain" onClick={load}>Refresh</Button>
              <Button kind="plain" disabled={!data.submitted} busy={busy === "xlsx"} onClick={() => run("xlsx", () => download(`/admin/studies/${study.id}/export`, `${safeFileName(study.title, "study")}_responses.xlsx`))}>Download Excel</Button>
              <Button kind="plain" disabled={!data.responses?.length} busy={busy === "filled"} title="Every filled form: one row per interview, one column per question" onClick={() => run("filled", () => download(`/admin/versions/${v.id}/responses.xlsx`, `${safeFileName(qn.title)}_v${v.number}_filled_forms.xlsx`))}>Filled forms (Excel)</Button>
              <a href="#analysis" className="rounded-lg px-3 py-2 text-sm text-blue-700 hover:bg-blue-50">See charts</a>
            </div>
            <p className="mt-1 text-sm text-slate-600"><b className="text-slate-900">{data.submitted}</b> submitted · {data.in_progress} in progress</p>
            {data.responses.length > 0 && (
              <div className="mt-3 overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="text-xs text-slate-500"><tr><th className="py-1.5 pr-3 font-medium">ID</th><th className="pr-3 font-medium">By</th><th className="pr-3 font-medium">Answered</th><th className="pr-3 font-medium">When</th><th className="font-medium">Status</th></tr></thead>
                  <tbody>
                    {data.responses.slice(0, 25).map((r: Json) => (
                      <tr key={r.id} className="border-t border-slate-100">
                        <td className="py-1.5 pr-3 font-mono">{r.code}</td><td className="pr-3">{r.by}</td><td className="pr-3">{r.answered}/{r.total}</td>
                        <td className="pr-3">{new Date(r.when).toLocaleString()}</td>
                        <td><span className={`rounded-full px-2 py-0.5 text-xs ${r.status === "submitted" ? "bg-green-100 text-green-800" : "bg-amber-100 text-amber-900"}`}>{r.status === "submitted" ? "submitted" : "in progress"}</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
