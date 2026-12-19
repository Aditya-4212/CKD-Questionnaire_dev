import { useState } from "react";
import type { Json, PageProps } from "../types";
import { post, put } from "../shared/api";
import { Badge, Button, Card, Empty, Field, Loading, Notice, PageHeader, useAction, useData } from "../shared/ui";

export default function Variables({ meta, reloadMeta, onChange = () => {} }: PageProps) {
  const { data, error, reload } = useData("/admin/variables");
  const evidenceData = useData("/admin/evidence");
  const { message, busy, run } = useAction();
  const [form, setForm] = useState<Json>(null);
  const [domain, setDomain] = useState("");
  const [status, setStatus] = useState("");
  if (!data || !evidenceData.data) return <Loading error={error || evidenceData.error} />;
  const evidenceById = new Map<Json, Json>(evidenceData.data.map((e: Json) => [e.id, e]));

  const blank = { name: "", definition: "", measurement: "", domain_id: meta.domains[0].id, status: "approved", evidence_ids: [] };
  const set = (key: Json) => (e: Json) => setForm({ ...form, [key]: e.target.value });
  const update = (v: Json, status: Json) => run(`v${v.id}`, async () => { await put(`/admin/variables/${v.id}`, { ...v, status }); await reload(); onChange(); });
  const save = (e: Json) => {
    e.preventDefault();
    run("save", async () => {
      const body = { ...form, domain_id: Number(form.domain_id), evidence_ids: form.evidence_ids || [] };
      form.id ? await put(`/admin/variables/${form.id}`, body) : await post("/admin/variables", body);
      setForm(null);
      await reload();
      onChange();
    }, "Variable saved.");
  };

  return (
    <>
      <PageHeader step="Step 1 · Sources" title="Variables">
        What your study measures. AI-suggested variables start as “suggested”; questions that use them cannot be approved until you approve the variable.
      </PageHeader>
      <details className="rounded-xl border border-slate-200 bg-white p-4">
      <summary className="cursor-pointer font-semibold">What are variables and evidence?</summary>
      <div className="mt-3">
        <div className="grid gap-3 sm:grid-cols-2 text-sm">
          <div className="rounded-lg bg-blue-50 p-3">
            <b>Research variable = what you want to measure</b>
            <p className="mt-1">Example: <b>UACR_Test_Availability</b> means whether a person can access a urine albumin-to-creatinine ratio test.</p>
            <p className="mt-1 text-slate-600">A variable is a research concept, not the question itself.</p>
          </div>
          <div className="rounded-lg bg-blue-50 p-3">
            <b>Evidence = what the document says</b>
            <p className="mt-1">Example: a sentence in a guideline saying ACR can be measured using a random or preferably early-morning urine sample.</p>
            <p className="mt-1 text-slate-600">Evidence must show the source document, page and exact quotation.</p>
          </div>
        </div>
        <p className="mt-3 text-sm"><b>How they connect:</b> Document evidence supports a research variable; the variable describes what to measure; a patient question collects the answer.</p>
        <p className="mt-1 text-xs text-slate-500">Approval means the researcher accepts the variable for this study. It does not mean a doctor has clinically validated it.</p>
      </div>
      </details>
      <div className="flex flex-wrap gap-2">
        <Button busy={busy === "suggest"}
          onClick={() => run("suggest", async () => { const r = await post("/admin/variables/suggest"); await reload(); return r; },
            (r) => `${r.added} new suggestions. Review each one below.`)}>
          Suggest from evidence (Gemini)
        </Button>
        <Button kind="plain" onClick={() => setForm(blank)}>Add variable</Button>
        <span className="flex-1" />
        <select className="!w-auto" value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Filter by status">
          <option value="">All statuses ({data.length})</option>
          {["suggested", "approved", "rejected"].map((s) => <option key={s} value={s}>{s[0].toUpperCase() + s.slice(1)} ({data.filter((v: Json) => v.status === s).length})</option>)}
        </select>
      </div>
      <Notice message={message} />
      {form && (
        <Card title={form.id ? "Edit variable" : "New variable"}>
          <form onSubmit={save} className="space-y-2">
            <Field label="Name (e.g. UACR_Test_Availability)"><input value={form.name} onChange={set("name")} required /></Field>
            <Field label="Definition"><textarea rows={2} value={form.definition} onChange={set("definition")} required /></Field>
            <Field label="Measurable interpretation"><textarea rows={2} value={form.measurement} onChange={set("measurement")} required /></Field>
            <Field label="Domain">
              <select value={form.domain_id} onChange={(e) => setForm({ ...form, domain_id: e.target.value, evidence_ids: [] })}>
                {meta.domains.map((d: Json) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </select>
            </Field>
            <div>
              <p className="mb-1 text-sm font-medium text-slate-700">Link supporting evidence (choose the source passages that justify this variable)</p>
              <div className="max-h-52 space-y-2 overflow-auto rounded-lg border border-slate-200 p-2">
                {evidenceData.data.filter((e: Json) => e.domain === meta.domains.find((d: Json) => d.id === Number(form.domain_id))?.name).map((e: Json) => (
                  <label key={e.id} className="flex items-start gap-2 text-xs">
                    <input type="checkbox" className="mt-0.5" checked={(form.evidence_ids || []).includes(e.id)} onChange={(event) => setForm({ ...form, evidence_ids: event.target.checked ? [...(form.evidence_ids || []), e.id] : (form.evidence_ids || []).filter((id: Json) => id !== e.id) })} />
                    <span><b>{e.document}, page {e.page}</b><span className="block text-slate-600">{e.quote}</span></span>
                  </label>
                ))}
                {!evidenceData.data.some((e: Json) => e.domain === meta.domains.find((d: Json) => d.id === Number(form.domain_id))?.name) && <p className="text-xs text-amber-700">No evidence has been extracted for this domain yet. Analyse a source document first.</p>}
              </div>
            </div>
            <div className="flex gap-2">
              <Button type="submit" busy={busy === "save"}>Save</Button>
              <Button kind="plain" onClick={() => setForm(null)}>Cancel</Button>
            </div>
          </form>
        </Card>
      )}
      {data.length === 0 && <Empty>No variables yet.</Empty>}
      {meta.domains.filter((d: Json) => data.some((v: Json) => v.domain_id === d.id && (!status || v.status === status))).map((d: Json) => (
        <Card key={d.id} title={d.name}>
          <div className="space-y-3">
            {data.filter((v: Json) => v.domain_id === d.id && (!status || v.status === status)).map((v: Json) => (
              <div key={v.id} className="border-t border-slate-100 pt-2">
                <p className="font-medium break-all">{v.name} <Badge value={v.status} />{v.origin === "ai" && <span className="text-xs text-slate-500"> AI suggestion</span>}</p>
                <p className="text-sm">{v.definition}</p>
                <p className="text-sm text-slate-600">Measured by: {v.measurement}</p>
                <div className="mt-2 rounded-lg bg-slate-50 p-2">
                  <p className="text-xs font-semibold text-slate-700">Source evidence for this variable</p>
                  {(v.evidence_ids || []).length ? (v.evidence_ids || []).map((id: Json) => {
                    const e = evidenceById.get(id);
                    return e ? <div key={id} className="mt-2"><p className="text-xs text-slate-600">{e.document} · page {e.page} · {e.domain}</p><p className="text-sm">“{e.quote}”</p></div> : null;
                  }) : <p className="mt-1 text-xs text-amber-700">No specific source citation is linked yet. This variable may use domain-level evidence when generating additional questions. Add or link evidence before relying on it.</p>}
                </div>
                <div className="mt-1 flex gap-2">
                  {v.status !== "approved" && <Button onClick={() => update(v, "approved")}>Approve</Button>}
                  {v.status !== "rejected" && <Button kind="danger" onClick={() => update(v, "rejected")}>Reject</Button>}
                  <Button kind="plain" onClick={() => { setForm(v); scrollTo(0, 0); }}>Edit</Button>
                </div>
              </div>
            ))}
          </div>
        </Card>
      ))}
      <Card title="Research domains">
        <p className="mb-3 text-sm text-slate-600">A domain is simply a broad topic used to organise related variables, such as UACR awareness, referral practices or healthcare workforce.</p>
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); run("domain", async () => { await post("/admin/domains", { name: domain }); setDomain(""); await reloadMeta(); }, "Domain added."); }}>
          <input value={domain} onChange={(e) => setDomain(e.target.value)} required minLength={3} />
          <Button type="submit" kind="plain">Add</Button>
        </form>
      </Card>
    </>
  );
}
