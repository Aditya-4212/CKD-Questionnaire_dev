import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import type { FieldQuestion, FieldQuestionnaire } from "../types";
import { api, post } from "../shared/api";
import { Button, Card, optionLabel, Field, Loading, Notice, useAction } from "../shared/ui";

const EN: Record<string, string> = {
  yes: "Yes", no: "No", dont_know: "Don't know", na: "Not applicable", before_begin: "Before you begin",
  agree: "I have read the information above and voluntarily agree to participate.", area_type: "Area type",
  area_not_recorded: "Prefer not to say", rural: "Rural", urban: "Urban", tribal: "Tribal",
  must_agree: "You must agree to participate before submitting answers. If you do not agree, choose “I do not agree to participate” below.",
  comment: "Additional comment (optional). Do not include your name, phone number or address.",
  submit: "Submit response", decline: "I do not agree to participate",
  footer: "Participation is voluntary. Do not enter identifying information in comment fields.",
  questions_n: "{n} questions", remain: "Please answer all questions. {n} question(s) remain.",
  consent_first: "Please read the consent statement and confirm that you agree before submitting.",
  thanks: "Thank you", declined_body: "You chose not to participate. No survey answers were collected.",
  received: "Response received", received_body: "Thank you for participating. Your anonymous response code is:",
  keep_code: "Keep this code if the research team asks you about your submission.",
};

interface SubmitResult {
  consent_declined?: boolean;
  submitted?: boolean;
  respondent_code: string;
}

export default function PublicSurvey({ token }: { token: string }) {
  const [form, setForm] = useState<FieldQuestionnaire | null>(null);
  const [error, setError] = useState("");
  const [answers, setAnswers] = useState<Record<number, string>>({});
  const [setting, setSetting] = useState("not_recorded");
  const [consent, setConsent] = useState(false);
  const [observation, setObservation] = useState("");
  const [result, setResult] = useState<SubmitResult | null>(null);
  const { message, busy, run } = useAction();

  useEffect(() => {
    api<FieldQuestionnaire>(`/public/forms/${encodeURIComponent(token)}`)
      .then(setForm)
      .catch((e: Error) => setError(e.message));
  }, [token]);

  // The app's own words in the questionnaire's language (sent by the server; English if missing).
  const t = (key: string, n?: number) => (form?.ui?.[key] ?? EN[key]).replace("{n}", String(n ?? ""));
  const setAnswer = (id: number, value: string) => setAnswers((old) => ({ ...old, [id]: value }));
  const submit = () => run("submit", async () => {
    if (!consent) throw new Error(t("consent_first"));
    const missing = form!.questions.filter((q) => answers[q.id] === undefined || answers[q.id] === "");
    if (missing.length) throw new Error(t("remain", missing.length));
    const response = await post<SubmitResult>(`/public/forms/${encodeURIComponent(token)}/submit`, {
      consent_given: true, setting, answers, observation,
    });
    setResult(response);
  }, null);
  const decline = () => run("decline", async () => {
    const response = await post<SubmitResult>(`/public/forms/${encodeURIComponent(token)}/submit`, { consent_given: false });
    setResult(response);
  }, null);

  if (error) return <main className="mx-auto mt-10 max-w-xl p-4"><Card title="Form unavailable"><p className="text-sm text-red-700">{error}</p><p className="mt-2 text-sm text-slate-600">Ask the research team for a current form link.</p></Card></main>;
  if (!form) return <main className="mx-auto mt-10 max-w-xl p-4"><Loading /></main>;
  const lang = form.language || "en";
  if (result?.consent_declined) return <main lang={lang} className="mx-auto mt-10 max-w-xl p-4"><Card title={t("thanks")}><p className="text-sm">{t("declined_body")}</p></Card></main>;
  if (result?.submitted) return <main lang={lang} className="mx-auto mt-10 max-w-xl p-4"><Card title={t("received")}><p className="text-sm">{t("received_body")}</p><p className="my-3 font-mono text-xl font-semibold">{result.respondent_code}</p><p className="text-sm text-slate-600">{t("keep_code")}</p></Card></main>;

  const Option = ({ q, value, children }: { q: FieldQuestion; value: string; children?: ReactNode }) => (
    <button type="button" aria-pressed={answers[q.id] === value}
      onClick={() => setAnswer(q.id, value)}
      className={`min-h-11 rounded-lg border px-3 py-2 text-sm font-medium ${answers[q.id] === value ? "border-blue-700 bg-blue-700 text-white" : "border-slate-300 bg-white"}`}>
      {children}
    </button>
  );

  return (
    <main lang={lang} className="mx-auto max-w-xl space-y-4 p-4">
      <header className="flex items-center gap-3 rounded-xl bg-blue-800 p-4 text-white">
        <img src="/logo.png" alt="Sri Sathya Sai Institute of Higher Learning logo" className="size-14 shrink-0 rounded-full bg-white p-0.5" />
        <div>
          <p className="text-xs uppercase tracking-wide text-blue-100">Research survey</p>
          <h1 className="mt-1 text-xl font-bold">{form.title}</h1>
          <p className="mt-1 text-sm text-blue-100">{t("questions_n", form.questions.length)}</p>
        </div>
      </header>
      <Card title={t("before_begin")}>
        <p className="whitespace-pre-wrap text-sm leading-6">{form.consent_text}</p>
        <label className="mt-4 flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-1" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
          <span>{t("agree")}</span>
        </label>
        <Field label={t("area_type")} className="mt-3">
          <select value={setting} onChange={(e) => setSetting(e.target.value)}>
            <option value="not_recorded">{t("area_not_recorded")}</option>
            <option value="rural">{t("rural")}</option><option value="urban">{t("urban")}</option><option value="tribal">{t("tribal")}</option>
          </select>
        </Field>
      </Card>
      {!consent && <p className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">{t("must_agree")}</p>}
      {form.questions.map((q, index) => (
        <Card key={q.id}>
          <p className="mb-3 text-sm font-medium">{index + 1}. {q.text}</p>
          {q.response_type === "number" && <input type="number" inputMode="decimal" min="0" step="any" aria-label={q.text}
            value={["dont_know", "na"].includes(answers[q.id]) ? "" : answers[q.id] ?? ""} onChange={(e) => setAnswer(q.id, e.target.value)} />}
          <div className={`flex gap-2 ${q.response_type === "single_choice" ? "flex-col" : "flex-wrap"}`}>
            {q.response_type === "yes_no" && <><Option q={q} value="yes">{t("yes")}</Option><Option q={q} value="no">{t("no")}</Option></>}
            {["single_choice", "scale"].includes(q.response_type) && (q.options || []).map((_: string, i: number) => (
              <Option key={i} q={q} value={String(i + 1)}>{optionLabel(q, i)}</Option>
            ))}
            {q.allow_dont_know && <Option q={q} value="dont_know">{t("dont_know")}</Option>}
            {q.allow_na && <Option q={q} value="na">{t("na")}</Option>}
          </div>
        </Card>
      ))}
      <Card>
        <Field label={t("comment")}>
          <textarea rows={3} maxLength={2000} value={observation} onChange={(e) => setObservation(e.target.value)} />
        </Field>
      </Card>
      <Notice message={message} />
      <Button className="w-full !py-3" busy={busy === "submit"} disabled={!consent} onClick={submit}>{t("submit")}</Button>
      <Button kind="plain" className="w-full" busy={busy === "decline"} disabled={consent} onClick={decline}>{t("decline")}</Button>
      <p className="text-center text-xs text-slate-500">{t("footer")}</p>
    </main>
  );
}
