import { useState } from "react";
import type { Callback, Json, StepProps } from "../types";
import { post, put } from "../shared/api";
import { Button, Notice, useAction } from "../shared/ui";
import { openStudy } from "./Studio";

const WHO = [["patient", "Patients"], ["health_worker", "Health workers"], ["community_member", "General public"]];

export function StepHeader({ title, children }: { title: Json; children?: Json }) {
  return (
    <div className="mb-5">
      <h2 className="text-xl font-semibold">{title}</h2>
      {children && <p className="mt-1 text-slate-600">{children}</p>}
    </div>
  );
}

function Understanding({ u, stale, busy, onAgain }: { u: Json; stale: Json; busy: Json; onAgain: Callback }) {
  const byTheme: Record<string, Json> = {};
  (u.variables || []).forEach((v: Json) => (byTheme[v.theme] = [...(byTheme[v.theme] || []), v]));
  return (
    <section className="mt-6 rounded-2xl border border-slate-200 bg-white p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-semibold">What the app understood</h3>
        <button type="button" className="text-sm text-blue-700 hover:underline disabled:opacity-50" disabled={busy} onClick={onAgain}>Ask again</button>
      </div>
      {stale && <p className="mt-2 rounded-lg bg-amber-50 p-2 text-sm text-amber-900">You changed the topic. Press <b>Update</b> so the app understands the new wording.</p>}
      <p className="mt-2 text-slate-800">{u.summary}</p>
      {u.relationship && <p className="mt-2 text-slate-700"><span className="font-medium">How they connect: </span>{u.relationship}</p>}
      <h4 className="mt-5 text-sm font-semibold text-slate-500">Key ideas</h4>
      <ul className="mt-2 grid gap-2 sm:grid-cols-2">
        {(u.concepts || []).map((c: Json) => (
          <li key={c.name} className="rounded-lg bg-slate-50 p-3 text-sm"><span className="font-medium">{c.name}</span><span className="block text-slate-600">{c.explanation}</span></li>
        ))}
      </ul>
      <h4 className="mt-5 text-sm font-semibold text-slate-500">What the questions could measure</h4>
      <div className="mt-2 space-y-3">
        {Object.entries<Json>(byTheme).map(([theme, vars]) => (
          <div key={theme}>
            <p className="text-sm font-medium text-slate-800">{theme}</p>
            <ul className="mt-1 flex flex-wrap gap-1.5">
              {vars.map((v: Json) => <li key={v.name} title={v.description} className="rounded-full border border-slate-200 px-2.5 py-1 text-sm text-slate-700">{v.label}</li>)}
            </ul>
          </div>
        ))}
      </div>
    </section>
  );
}

export default function TopicStep({ study, setStudy, next }: Partial<StepProps>) {
  const [form, setForm] = useState({
    topic: study?.topic || "", focus: study?.focus || "", context: study?.context || "",
    respondent_group: study?.respondent_group === "ckd_patient" ? "patient" : study?.respondent_group || "patient",
  });
  const [more, setMore] = useState(Boolean(study?.context));
  const { message, busy, run } = useAction();
  const set = (k: Json) => (e: Json) => setForm({ ...form, [k]: e.target.value });
  const changed = study && (form.topic !== study.topic || form.focus !== study.focus || form.context !== study.context
    || (form.respondent_group !== study.respondent_group && !(study.respondent_group === "ckd_patient" && form.respondent_group === "patient")));

  const [created, setCreated] = useState<Json>(null); // a new study saved, but not yet understood (e.g. Gemini busy)
  const save = (e: Json) => {
    e?.preventDefault();
    run("save", async () => {
      let s = study || created;
      if (!s) setCreated((s = await post("/admin/studies", form)));
      else if (changed || created) s = await put(`/admin/studies/${s.id}`, form);
      s = await post(`/admin/studies/${s.id}/understand`, {});
      if (study) setStudy?.(s);
      else openStudy(s.id, "topic");
    });
  };
  const again = () => run("again", async () => setStudy?.(await post(`/admin/studies/${study.id}/understand`, { fresh: true })));

  return (
    <div className="max-w-3xl">
      <StepHeader title={study ? "Research topic" : "What is your research about?"}>
        {study ? null : "The app uses this to understand your study and write relevant questions."}
      </StepHeader>
      <form onSubmit={save} className="space-y-4 rounded-2xl border border-slate-200 bg-white p-5">
        <label className="block">
          <span className="mb-1 block font-medium">Research area</span>
          <input value={form.topic} onChange={set("topic")} required minLength={2} placeholder="e.g. Chronic Kidney Disease (CKD)" />
        </label>
        <label className="block">
          <span className="mb-1 block font-medium">Specific focus <span className="font-normal text-slate-400">(optional)</span></span>
          <input value={form.focus} onChange={set("focus")} placeholder="e.g. Urine Albumin-to-Creatinine Ratio (UACR) testing" />
        </label>
        <fieldset>
          <legend className="mb-1 font-medium">Who will answer?</legend>
          <div className="flex flex-wrap gap-2">
            {WHO.map(([k, label]) => (
              <button key={k} type="button" aria-pressed={form.respondent_group === k} onClick={() => setForm({ ...form, respondent_group: k })}
                className={`rounded-lg border px-3 py-2 text-sm ${form.respondent_group === k ? "border-blue-600 bg-blue-50 font-medium text-blue-800" : "border-slate-300 bg-white hover:bg-slate-50"}`}>{label}</button>
            ))}
          </div>
        </fieldset>
        {more ? (
          <label className="block">
            <span className="mb-1 block font-medium">More context <span className="font-normal text-slate-400">(optional)</span></span>
            <textarea rows={3} value={form.context} onChange={set("context")} placeholder="Place, people, what you want to find out…" />
          </label>
        ) : (
          <button type="button" className="text-sm text-blue-700 hover:underline" onClick={() => setMore(true)}>+ Add more context</button>
        )}
        <Notice message={message} />
        <div className="flex flex-wrap items-center gap-3">
          {(!study || changed || !study.understood || !study.understanding_current) && (
            <Button type="submit" className="!px-4 !py-2.5" busy={busy === "save"}>{study?.understood ? "Update" : "Understand my topic"}</Button>
          )}
          {busy === "save" && <span className="text-sm text-slate-500">Reading your topic… this takes a few seconds.</span>}
        </div>
      </form>
      {study?.understood && <Understanding u={study.understanding} stale={changed || !study.understanding_current} busy={Boolean(busy)} onAgain={again} />}
      {study?.understood && !changed && study.understanding_current && (
        <div className="mt-5 flex flex-wrap gap-3">
          <Button className="!px-4 !py-2.5" onClick={() => next?.("documents")}>Next: add documents →</Button>
          <Button kind="plain" className="!px-4 !py-2.5" onClick={() => next?.("generate")}>Skip documents</Button>
        </div>
      )}
    </div>
  );
}
