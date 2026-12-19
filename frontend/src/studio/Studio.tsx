import { useEffect, useState } from "react";
import type { Json, PageProps } from "../types";
import { api } from "../shared/api";
import { Loading } from "../shared/ui";
import TopicStep from "./TopicStep";
import DocumentsStep from "./DocumentsStep";
import GenerateStep from "./GenerateStep";
import ReviewStep from "./ReviewStep";
import PublishStep from "./PublishStep";

export const STEPS = [
  ["topic", "Topic"],
  ["documents", "Documents"],
  ["generate", "Generate"],
  ["review", "Review"],
  ["publish", "Publish & collect"],
];

export const openStudy = (id: Json, step = "topic") => { location.hash = `study/${id}/${step}`; scrollTo(0, 0); };

function Home() {
  const [studies, setStudies] = useState<Json>(null);
  const [error, setError] = useState("");
  useEffect(() => { api("/admin/studies").then(setStudies).catch((e) => setError(e.message)); }, []);
  const resume = (s: Json) => openStudy(s.id, s.published ? "publish" : s.questions ? "review" : s.understood ? "documents" : "topic");
  return (
    <div className="max-w-5xl py-2 sm:py-4">
      <section className="max-w-2xl">
        <h1 className="text-3xl font-bold tracking-tight text-slate-900 sm:text-4xl">Create research questionnaires in minutes.</h1>
        <p className="mt-3 text-lg text-slate-600">Enter your research topic, upload relevant documents and generate questions tailored to your study.</p>
        <a href="#new" className="mt-6 inline-block rounded-xl bg-blue-700 px-5 py-3 font-semibold text-white hover:bg-blue-800">Start a new study</a>
      </section>
      <ol className="mt-10 grid gap-3 text-sm text-slate-600 sm:grid-cols-5">
        {["Enter your topic", "Add documents (optional)", "Generate questions", "Review and edit", "Publish and collect"].map((t, i) => (
          <li key={t} className="flex items-center gap-2"><span className="flex size-6 items-center justify-center rounded-full bg-slate-200 text-xs font-semibold text-slate-700">{i + 1}</span>{t}</li>
        ))}
      </ol>
      <section className="mt-12">
        <h2 className="mb-3 text-lg font-semibold">Your studies</h2>
        {!studies ? <Loading error={error} /> : studies.length === 0 ? (
          <p className="text-slate-500">No studies yet.</p>
        ) : (
          <ul className="grid gap-3 sm:grid-cols-2">
            {studies.map((s: Json) => (
              <li key={s.id}>
                <button type="button" onClick={() => resume(s)}
                  className="w-full rounded-xl border border-slate-200 bg-white p-4 text-left hover:border-blue-500 hover:shadow-sm">
                  <span className="block font-semibold text-slate-900">{s.title}</span>
                  <span className="mt-1 block text-sm text-slate-600">{s.who} · {s.questions} {s.questions === 1 ? "question" : "questions"} · {s.documents} {s.documents === 1 ? "document" : "documents"}</span>
                  <span className={`mt-2 inline-block rounded-full px-2 py-0.5 text-xs font-medium ${s.published ? "bg-green-100 text-green-800" : "bg-slate-100 text-slate-700"}`}>
                    {s.published ? `Published · ${s.responses} ${s.responses === 1 ? "response" : "responses"}` : s.questions ? "Draft" : "Not generated yet"}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

function Stepper({ study, step }: { study: Json; step: Json }) {
  const done: Record<string, Json> = { topic: study.understood, documents: study.documents > 0, generate: study.questions > 0,
    review: study.questions > 0, publish: study.published > 0 };
  return (
    <nav aria-label="Steps" className="overflow-x-auto">
      <ol className="flex min-w-max gap-1">
        {STEPS.map(([key, label], i) => {
          const current = key === step;
          return (
            <li key={key}>
              <a href={`#study/${study.id}/${key}`} aria-current={current ? "step" : undefined}
                className={`flex items-center gap-2 rounded-lg px-3 py-2 text-sm ${current ? "bg-blue-50 font-semibold text-blue-800" : "text-slate-600 hover:bg-slate-100"}`}>
                <span className={`flex size-6 items-center justify-center rounded-full text-xs font-semibold ${done[key] ? "bg-green-600 text-white" : current ? "bg-blue-700 text-white" : "bg-slate-200 text-slate-700"}`}>
                  {done[key] ? "✓" : i + 1}
                </span>
                {label}{key === "documents" && <span className="text-xs font-normal text-slate-400">optional</span>}
              </a>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

function StudyPage({ id, step, meta }: { id: Json; step: Json; meta: Json }) {
  const [study, setStudy] = useState<Json>(null);
  const [error, setError] = useState("");
  const reload = () => api(`/admin/studies/${id}`).then(setStudy).catch((e) => setError(e.message));
  useEffect(() => { setStudy(null); reload(); }, [id]);
  if (!study) return <Loading error={error} />;
  const props = { study, setStudy, reload, meta, next: (s: Json) => openStudy(study.id, s) };
  return (
    <div className="max-w-5xl pb-10">
      <div className="pb-4">
        <a href="#studies" className="text-sm text-slate-500 hover:text-slate-800">← All studies</a>
        <h1 className="mt-1 text-2xl font-bold tracking-tight">{study.title}</h1>
      </div>
      <Stepper study={study} step={step} />
      <div className="mt-6">
        {step === "topic" && <TopicStep {...props} />}
        {step === "documents" && <DocumentsStep {...props} />}
        {step === "generate" && <GenerateStep {...props} />}
        {step === "review" && <ReviewStep {...props} />}
        {step === "publish" && <PublishStep {...props} />}
      </div>
    </div>
  );
}

/** The Studies page of the main app: the list, a new study, or one study's five steps.
 *  Addresses: #studies · #new · #study/12/review (the main app passes them in as params). */
export default function Studies({ meta, params = {} }: PageProps) {
  if (params.study) {
    const step = STEPS.some(([k]) => k === params.step) ? params.step : "topic";
    return <StudyPage id={Number(params.study)} step={step} meta={meta} />;
  }
  if (params.new) return <div className="max-w-3xl"><TopicStep meta={meta} /></div>;
  return <Home />;
}
