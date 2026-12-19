import { useRef, useState } from "react";
import type { Callback, Json, PageProps } from "../types";
import { del, download, handOverDevice, patch, post, setFieldWorker } from "../shared/api";
import { Credentials, PasswordInput } from "../shared/password";
import { uploadsInFlight } from "../shared/jobs";
import { Badge, Button, Card, copyText, Empty, Field, Loading, Notice, PageHeader, safeFileName, useAction, useData } from "../shared/ui";

const when = (iso: Json) => (iso ? new Date(iso).toLocaleString() : "");

function PublicLinks({ versions, links, initialVersion, run, busy, onChange }: { versions: Json; links: Json; initialVersion: Json; run: Callback; busy: Json; onChange: Callback }) {
  const [form, setForm] = useState({ version: initialVersion || "", expiry: "30", cap: "" });
  const [created, setCreated] = useState<Json>(null);
  const set = (key: Json) => (e: Json) => setForm({ ...form, [key]: e.target.value });
  const create = () => run("public-link", async () => {
    const body = { expires_in_days: form.expiry ? Number(form.expiry) : null, max_responses: form.cap ? Number(form.cap) : null };
    const result = await post(`/admin/versions/${Number(form.version)}/public-links`, body);
    const label = versions.find((v: Json) => String(v.id) === String(form.version))?.label;
    setCreated({ url: `${location.origin}${result.path}`, label, expires_at: result.expires_at });
    await onChange();
  }, "Participant link created. Copy it now: for security it is shown only once.");

  return (
    <Card title="Public participant links">
      <p className="mb-3 text-sm text-slate-600">
        A link anyone can open to answer a published questionnaire, with no account. A new link for the same version disables the previous one.
      </p>
      <div className="grid items-end gap-2 sm:grid-cols-[2fr_1fr_1fr_auto]">
        <Field label="Published questionnaire">
          <select value={form.version} onChange={set("version")}>
            <option value="">{versions.length ? "Choose a version…" : "Publish a questionnaire first"}</option>
            {versions.map((v: Json) => <option key={v.id} value={v.id}>{v.label}</option>)}
          </select>
        </Field>
        <Field label="Expires after">
          <select value={form.expiry} onChange={set("expiry")}>
            {[["7", "7 days"], ["30", "30 days"], ["90", "90 days"], ["365", "1 year"], ["", "Never"]].map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </Field>
        <Field label="Response limit (optional)">
          <input type="number" min="1" value={form.cap} onChange={set("cap")} placeholder="No limit" />
        </Field>
        <Button disabled={!form.version} busy={busy === "public-link"} onClick={create}>Create link</Button>
      </div>
      {created && (
        <div className="mt-3 rounded-lg border border-blue-300 bg-blue-50 p-3">
          <p className="text-sm font-medium">New link for {created.label}</p>
          <p className="my-1 font-mono text-sm break-all">{created.url}</p>
          <p className="text-xs text-slate-600">{created.expires_at ? `Expires ${when(created.expires_at)}.` : "Does not expire."} Only a fingerprint of the link is stored, so it cannot be shown again: copy it now.</p>
          <div className="mt-2 flex flex-wrap gap-2">
            <Button onClick={() => copyText(created.url)}>Copy link</Button>
            <Button kind="plain" onClick={() => window.open(created.url, "_blank")}>Open form</Button>
            <Button kind="plain" onClick={() => setCreated(null)}>Done</Button>
          </div>
        </div>
      )}
      <div className="mt-4 overflow-x-auto">
        {links.length === 0 ? <Empty>No links yet.</Empty> : (
          <table className="w-full text-left text-sm">
            <thead><tr className="border-b text-slate-600">{["Questionnaire", "Responses", "Expires", "Status", ""].map((h) => <th key={h} className="p-2 font-medium">{h}</th>)}</tr></thead>
            <tbody>
              {links.map((link: Json) => (
                <tr key={link.id} className="border-b border-slate-100">
                  <td className="p-2">{link.title} v{link.version}<span className="block text-xs text-slate-500">created {when(link.created_at)}</span></td>
                  <td className="p-2 tabular-nums">{link.responses}{link.max_responses ? ` / ${link.max_responses}` : ""}</td>
                  <td className="p-2">{link.expires_at ? when(link.expires_at) : "Never"}</td>
                  <td className="p-2"><Badge value={link.active ? "approved" : "draft"} label={link.state || (link.active ? "active" : "inactive")} /></td>
                  <td className="p-2 text-right">
                    {link.active && <Button kind="danger" className="!py-1 text-xs"
                      onClick={() => confirm("Disable this link? Nobody will be able to use it again.") && run("revoke", async () => { await post(`/admin/public-links/${link.id}/revoke`, {}); await onChange(); }, "Link disabled.")}>Disable</Button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </Card>
  );
}

function Worker({ w, versions, loginRequired, fieldLogin, change, onOpenField }: { w: Json; versions: Json; loginRequired: Json; fieldLogin: boolean; change: Callback; onOpenField?: Callback }) {
  const [name, setName] = useState<Json>(null);
  const [reset, setReset] = useState<string | null>(null);  // new password being typed
  const [given, setGiven] = useState<string | null>(null);  // new password to hand over
  const saveReset = async () => {
    const password = reset || "";
    const done = await change(() => patch(`/admin/field-workers/${w.id}`, { password }), "Password changed. Their old logins have ended.");
    if (done) { setGiven(password); setReset(null); }
  };
  const handOver = () => confirm(`Hand this device to ${w.full_name || w.username}?\n\nYou will be signed out of the researcher screens on this device, so the field worker cannot open them. `
    + `${w.username} then signs in with their password. To take the device back, they sign out and you sign in again.`
    + (uploadsInFlight() ? `\n\n${uploadsInFlight()} upload(s) still running will stop.` : "")) && handOverDevice(w.username);
  return (
    <div className="rounded-xl border border-slate-200 p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          {name === null ? (
            <p className="font-semibold">{w.full_name || w.username} <span className="font-normal text-slate-500">({w.username})</span> {!w.active && <Badge value="rejected" label="deactivated" />}</p>
          ) : (
            <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); change(() => patch(`/admin/field-workers/${w.id}`, { full_name: name }), "Name saved."); setName(null); }}>
              <input className="!py-1" value={name} onChange={(e) => setName(e.target.value)} aria-label="Full name" autoFocus />
              <Button type="submit" className="!py-1">Save</Button>
              <Button kind="plain" className="!py-1" onClick={() => setName(null)}>Cancel</Button>
            </form>
          )}
          <p className="text-sm text-slate-600">
            {w.submitted} submitted · {w.drafts} in progress · {w.declined} declined consent{w.last_submission && ` · last ${when(w.last_submission)}`}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {!fieldLogin && w.active && onOpenField && (
            <Button kind="plain" className="!py-1 text-xs" onClick={() => { setFieldWorker(w.id); onOpenField(); }}>Open Field portal as {w.username}</Button>
          )}
          {loginRequired && w.active && (
            <Button kind="plain" className="!py-1 text-xs" title="Sign out of the researcher screens on this device and let this field worker sign in" onClick={handOver}>Hand this device to {w.username}</Button>
          )}
          <Button kind="plain" className="!py-1 text-xs" onClick={() => setName(w.full_name || "")}>Rename</Button>
          {fieldLogin && (
            <Button kind="plain" className="!py-1 text-xs" onClick={() => { setReset(""); setGiven(null); }}>Reset password</Button>
          )}
          <Button kind="danger" className="!py-1 text-xs" onClick={() => change(() => patch(`/admin/field-workers/${w.id}`, { active: !w.active }))}>{w.active ? "Deactivate" : "Reactivate"}</Button>
        </div>
      </div>
      {reset !== null && (
        <form className="mt-3 flex flex-wrap items-end gap-2 rounded-lg bg-slate-50 p-3" onSubmit={(e) => { e.preventDefault(); saveReset(); }}>
          <div className="min-w-64 flex-1"><PasswordInput label={`New password for ${w.username}`} value={reset} onChange={setReset} /></div>
          <Button type="submit">Save password</Button>
          <Button kind="plain" onClick={() => setReset(null)}>Cancel</Button>
        </form>
      )}
      {given && <Credentials username={w.username} password={given} onClose={() => setGiven(null)} />}
      <div className="mt-2 flex flex-wrap items-center gap-2">
        {w.assignments.length === 0 && <span className="text-sm text-amber-800">No questionnaire assigned.</span>}
        {w.assignments.map((a: Json) => (
          <span key={a.id} className="inline-flex items-center rounded-full bg-blue-50 px-3 py-1 text-sm text-blue-900">
            {a.label}
            <button className="ml-2 text-red-700" aria-label={`Remove ${a.label}`} onClick={() => change(() => del(`/admin/assignments/${a.id}`), "Assignment removed.")}>×</button>
          </span>
        ))}
        <select className="!w-auto !py-1 text-sm" value="" aria-label={`Assign a questionnaire to ${w.username}`}
          onChange={(e) => e.target.value && change(() => post("/admin/assignments", { user_id: w.id, version_id: Number(e.target.value) }), "Assigned.")}>
          <option value="">+ Assign…</option>
          {versions.filter((v: Json) => !w.assignments.some((a: Json) => a.version_id === v.id)).map((v: Json) => <option key={v.id} value={v.id}>{v.label}</option>)}
        </select>
      </div>
    </div>
  );
}

/** ODK Collect: the same published questionnaire on Android phones, offline. Import brings the interviews back. */
function OdkCollect({ versions, onImported }: { versions: { id: number; label: string }[]; onImported: () => void }) {
  const status = useData("/admin/odk/status");
  const [version, setVersion] = useState<string>(versions[0] ? String(versions[0].id) : "");
  const [report, setReport] = useState<Json>(null);
  const { message, busy, run } = useAction();
  const file = useRef<HTMLInputElement>(null);
  if (!versions.length) return null;
  const chosen = versions.find((v) => String(v.id) === version);
  const done = (r: Json) => { setReport(r); onImported(); };
  const importFile = (f: File) => run("import", async () => {
    const form = new FormData();
    form.append("file", f);
    done(await post(`/admin/versions/${version}/odk-import`, form));
  });
  return (
    <Card title="ODK Collect (offline interviews on Android phones)">
      <p className="mb-3 text-sm text-slate-600">
        Download the published questionnaire as an XLSForm and upload it to ODK Central (or KoboToolbox). Field workers then
        interview with the free ODK Collect app, without signal, and send when they reach a network. The form has the same
        questions, language, consent statement and answer options, plus area type and the interview’s GPS location.
        Import the submissions here: they appear on Responses and in the analysis like any other interview. Importing the same
        file again adds nothing twice.
      </p>
      <div className="flex flex-wrap items-end gap-2">
        <Field label="Published questionnaire" className="min-w-64 flex-1">
          <select value={version} onChange={(e) => { setVersion(e.target.value); setReport(null); }}>
            {versions.map((v) => <option key={v.id} value={v.id}>{v.label}</option>)}
          </select>
        </Field>
        <Button kind="plain" onClick={() => run("xls", () => download(`/admin/versions/${version}/xlsform.xlsx`, `${safeFileName(chosen?.label.split(" · ")[0])}_ODK.xlsx`))}>Download XLSForm</Button>
        <Button kind="plain" busy={busy === "import"} onClick={() => file.current?.click()}>Import submissions (CSV / JSON)</Button>
        <input ref={file} type="file" accept=".csv,.json" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) importFile(f); e.target.value = ""; }} />
      </div>
      {status.data?.central_configured ? (
        <div className="mt-3 flex flex-wrap items-center gap-2 rounded-lg bg-slate-50 p-3 text-sm">
          <span className="flex-1">ODK Central: <span className="font-mono">{status.data.central_url}</span> · project {status.data.project_id}</span>
          <Button kind="plain" busy={busy === "push"} onClick={() => run("push", () => post(`/admin/versions/${version}/odk-central/publish`),
            (r: Json) => r.unchanged ? "This version is already on ODK Central." : `Form ${r.form_id} is on ODK Central. Field workers can download it in ODK Collect.`)}>Send form to ODK Central</Button>
          <Button busy={busy === "pull"} onClick={() => run("pull", async () => done(await post(`/admin/versions/${version}/odk-central/pull`)))}>Fetch submissions</Button>
        </div>
      ) : (
        <p className="mt-3 text-xs text-slate-500">To send forms and fetch submissions directly, add ODK_CENTRAL_URL, ODK_CENTRAL_EMAIL, ODK_CENTRAL_PASSWORD and ODK_CENTRAL_PROJECT_ID to backend/.env. In ODK Central, export with Submissions → Download → CSV (include metadata).</p>
      )}
      <Notice message={message} />
      {report && (
        <div className="mt-3 rounded-lg border border-slate-200 p-3 text-sm" role="status">
          <p><b>{report.imported}</b> interview(s) imported · <b>{report.refusals}</b> refusal(s) recorded · <b>{report.duplicates}</b> already imported · <b>{report.rejected.length}</b> not imported</p>
          {report.rejected.length > 0 && (
            <ul className="mt-2 list-disc space-y-0.5 pl-5 text-amber-900">
              {report.rejected.slice(0, 20).map((r: Json) => <li key={`${r.row}-${r.instance_id}`}>Row {r.row}{r.instance_id ? ` (${r.instance_id})` : ""}: {r.reason}</li>)}
              {report.rejected.length > 20 && <li>…and {report.rejected.length - 20} more</li>}
            </ul>
          )}
        </div>
      )}
    </Card>
  );
}

export default function Fieldwork({ meta, params = {}, onChange = () => {}, onOpenField }: PageProps) {
  const workers = useData("/admin/field-workers");
  const questionnaires = useData("/admin/questionnaires");
  const publicLinks = useData("/admin/public-links");
  const { message, busy, run } = useAction();
  const [form, setForm] = useState({ username: "", full_name: "", password: "" });
  const [showInactive, setShowInactive] = useState(false);
  const [added, setAdded] = useState<{ username: string; password: string } | null>(null);  // sign-in details to hand over
  if (!workers.data || !questionnaires.data || !publicLinks.data)
    return <Loading error={workers.error || questionnaires.error || publicLinks.error} />;

  const loginRequired = meta.login_required;
  const fieldLogin = meta.field_login_required !== false;  // field workers sign in with their own password
  const versions = questionnaires.data.flatMap((q: Json) => q.versions.map((v: Json) => ({ id: v.id, label: `${v.title} (v${v.number}) · ${v.language_label || "English"}` })));
  const set = (key: Json) => (e: Json) => setForm({ ...form, [key]: e.target.value });
  const change = (fn: Json, done: Json) => run("w", async () => { await fn(); await workers.reload(); onChange(); }, done);
  const create = (e: Json) => {
    e.preventDefault();
    const body = { username: form.username, full_name: form.full_name, ...(form.password ? { password: form.password } : {}) };
    change(async () => {
      await post("/admin/field-workers", body);
      if (form.password) setAdded({ username: form.username.trim().toLowerCase(), password: form.password });
      setForm({ username: "", full_name: "", password: "" });
    }, "Field worker added.");
  };
  const listed = workers.data.filter((w: Json) => showInactive || w.active);

  return (
    <>
      <PageHeader step="Step 4 · Collect" title="Fieldwork & links">
        Share a published questionnaire as a public link, or assign it to field workers who interview respondents.
        Responses from both appear on <a className="text-blue-700 underline" href="#responses">Responses</a> and in the analysis.
      </PageHeader>
      {message && <div className="sticky top-14 z-20"><Notice message={message} /></div>}
      <PublicLinks versions={versions} links={publicLinks.data} initialVersion={params.version} run={run} busy={busy}
        onChange={async () => { await publicLinks.reload(); onChange(); }} />
      <OdkCollect versions={versions} onImported={onChange} />
      <Card title="Field workers" actions={workers.data.some((w: Json) => !w.active) && (
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={showInactive} onChange={(e) => setShowInactive(e.target.checked)} /> show deactivated</label>
      )}>
        <form className={`mb-4 grid items-end gap-2 ${fieldLogin ? "lg:grid-cols-[1fr_1fr_2fr_auto]" : "sm:grid-cols-3"}`} onSubmit={create}>
          <Field label="Username"><input value={form.username} onChange={set("username")} required minLength={3} autoCapitalize="none" placeholder="e.g. asha" /></Field>
          <Field label="Full name"><input value={form.full_name} onChange={set("full_name")} placeholder="e.g. Asha Kumari" /></Field>
          {fieldLogin && <PasswordInput value={form.password} onChange={(password) => setForm({ ...form, password })} />}
          <Button type="submit" busy={busy === "w"}>Add field worker</Button>
        </form>
        {fieldLogin ? <p className="-mt-2 mb-3 text-xs text-slate-500">Field workers sign in at <span className="font-mono">{location.origin}/#field</span> with this username and password. <b>Generate</b> makes an easy-to-read password; you can also type your own (the same one for several workers is allowed).</p>
          : <p className="-mt-2 mb-3 text-xs text-slate-500">Field login is off, so no password is needed. Field workers pick their name in the Field survey portal.</p>}
        {added && <div className="mb-3"><Credentials username={added.username} password={added.password} onClose={() => setAdded(null)} /></div>}
        <div className="space-y-2">
          {listed.length === 0 && <Empty>No field workers yet.</Empty>}
          {listed.map((w: Json) => <Worker key={w.id} w={w} versions={versions} loginRequired={loginRequired} fieldLogin={fieldLogin} change={change} onOpenField={onOpenField} />)}
        </div>
      </Card>
    </>
  );
}
