import { useEffect, useState } from "react";
import type { Json, StepProps } from "../types";
import { post } from "../shared/api";
import { Button, Notice, useAction } from "../shared/ui";
import { StepHeader } from "./TopicStep";

const PROGRESS = ["Reading your topic and documents…", "Writing the questions…", "Checking for repeats and clear wording…",
  "Almost done…"];

export default function GenerateStep({ study, setStudy, meta, next }: StepProps) {
  const existing = study.questionnaire?.questions?.length || 0;
  const [opts, setOpts] = useState({ count: 15, language: study.language || "en", answer_format: "yes_no", fresh: existing > 0 });
  const [more, setMore] = useState(false);
  const [tick, setTick] = useState(0);
  const { message, busy, run } = useAction();
  useEffect(() => {
    if (busy !== "gen") return setTick(0);
    const timer = setInterval(() => setTick((t) => Math.min(t + 1, PROGRESS.length - 1)), 6000);
    return () => clearInterval(timer);
  }, [busy]);

  const docs = study.document_list;
  const ready = docs.filter((d: Json) => d.status === "done");
  const reading = docs.filter((d: Json) => ["waiting", "running"].includes(d.status));
  const problems = docs.filter((d: Json) => d.status === "error" || d.problems.length);
  const warn = reading.length > 0 || problems.length > 0;

  const generate = () => run("gen", async () => {
    const r = await post(`/admin/studies/${study.id}/generate`, opts);
    setStudy(r.study);
    sessionStorage.setItem(`generated-${study.id}`, JSON.stringify({ added: r.added, rejected: r.rejected, run_id: r.run_id }));
    next("review");
  });

  const Item = ({ okay, children }: { okay?: Json; children: Json }) => (
    <li className="flex gap-2"><span className={okay ? "text-green-600" : "text-amber-600"}>{okay ? "✓" : "!"}</span><span>{children}</span></li>
  );

  return (
    <div className="max-w-3xl">
      <StepHeader title="Generate the questionnaire">The app writes questions from your topic{docs.length ? " and documents" : ""}.</StepHeader>
      <section className="rounded-2xl border border-slate-200 bg-white p-5">
        <h3 className="mb-2 text-sm font-semibold text-slate-500">What will be used</h3>
        <ul className="space-y-1.5 text-sm">
          <Item okay={study.understood && study.understanding_current}>
            {study.understood && study.understanding_current ? <>Topic: <b>{study.topic}</b>{study.focus && <> – {study.focus}</>}</> : "Topic not understood yet: it will be read first."}
          </Item>
          {docs.length === 0 ? <Item okay>No documents: questions come from the topic only.</Item>
            : <Item okay={ready.length === docs.length}>{ready.length} of {docs.length} {docs.length === 1 ? "document" : "documents"} read{ready.length ? `: ${ready.map((d: Json) => d.title).join(", ")}` : ""}</Item>}
          {reading.map((d: Json) => <Item key={d.id}>“{d.title}” is still being read. Wait, or generate without it.</Item>)}
          {problems.map((d: Json) => <Item key={`p${d.id}`}>“{d.title}”: {d.problems[0] || d.message}</Item>)}
        </ul>
      </section>

      <section className="mt-4 rounded-2xl border border-slate-200 bg-white p-5">
        <div className="flex flex-wrap items-end gap-4">
          <label className="block">
            <span className="mb-1 block text-sm font-medium">Number of questions</span>
            <select className="!w-28" value={opts.count} onChange={(e) => setOpts({ ...opts, count: Number(e.target.value) })}>
              {[5, 10, 15, 20, 25, 30].map((n) => <option key={n}>{n}</option>)}
            </select>
          </label>
          <label className="block">
            <span className="mb-1 block text-sm font-medium">Language</span>
            <select className="!w-56" value={opts.language} onChange={(e) => setOpts({ ...opts, language: e.target.value })}>
              {Object.entries<Json>(meta.languages).map(([k, l]) => <option key={k} value={k}>{l.label}</option>)}
            </select>
          </label>
        </div>
        {more ? (
          <fieldset className="mt-4">
            <legend className="mb-1 text-sm font-medium">Answers</legend>
            <label className="flex items-center gap-2 text-sm"><input type="radio" checked={opts.answer_format === "yes_no"} onChange={() => setOpts({ ...opts, answer_format: "yes_no" })} /> Yes / No (recommended for interviews)</label>
            <label className="mt-1 flex items-center gap-2 text-sm"><input type="radio" checked={opts.answer_format === "mixed"} onChange={() => setOpts({ ...opts, answer_format: "mixed" })} /> Mixed: Yes / No, numbers and choices where needed</label>
          </fieldset>
        ) : (
          <button type="button" className="mt-3 text-sm text-blue-700 hover:underline" onClick={() => setMore(true)}>More options</button>
        )}
        {existing > 0 && (
          <div className="mt-4 rounded-lg bg-amber-50 p-3 text-sm text-amber-900">
            This replaces the {existing} questions you have now.
            <label className="mt-2 flex items-center gap-2"><input type="checkbox" checked={opts.fresh} onChange={(e) => setOpts({ ...opts, fresh: e.target.checked })} /> Write new questions (not the same as last time)</label>
          </div>
        )}
        <Notice message={message} />
        <div className="mt-5 flex flex-wrap items-center gap-3">
          <Button className="!px-5 !py-3 text-base" busy={busy === "gen"} onClick={generate}>{warn ? "Generate anyway" : "Generate questionnaire"}</Button>
          {busy === "gen" && <span className="text-sm text-slate-600" role="status">{PROGRESS[tick]}</span>}
          {existing > 0 && !busy && <Button kind="plain" onClick={() => next("review")}>Keep my questions</Button>}
        </div>
      </section>
    </div>
  );
}
