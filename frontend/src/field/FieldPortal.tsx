import { useEffect, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import type { FieldQuestion, FieldQuestionnaire, FieldSurvey, FieldSurveySummary, GeoLocation, Json, User } from "../types";
import { api, currentPosition, fieldLogout, getFieldToken, getFieldWorker, post, setFieldExpiredHandler, setFieldToken, setFieldWorker } from "../shared/api";
import { Badge, Button, Card, Empty, Field, Loading, Notice, useAction, useData } from "../shared/ui";
import Survey from "./Survey";

/** Optional GPS reading of where the interview takes place. Shown to the field worker only. */
export function LocationPicker({ value, onChange }: { value: GeoLocation | null; onChange: (loc: GeoLocation | null) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const read = async () => {
    setBusy(true);
    setError("");
    try {
      onChange(await currentPosition());
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="rounded-lg border border-slate-200 p-3 text-sm">
      <p className="mb-2 font-medium">Location of the interview <span className="font-normal text-slate-500">(optional)</span></p>
      {value ? (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span>
            <span className="font-mono">{value.latitude.toFixed(5)}, {value.longitude.toFixed(5)}</span>
            {value.accuracy != null && <span className={value.accuracy > 100 ? "text-amber-700" : "text-slate-600"}> · ± {Math.round(value.accuracy)} m{value.accuracy > 100 ? " (weak signal: try again outdoors)" : ""}</span>}
          </span>
          <span className="flex gap-2">
            <Button kind="plain" className="!py-1" busy={busy} onClick={read}>Read again</Button>
            <Button kind="plain" className="!py-1" onClick={() => onChange(null)}>Remove</Button>
          </span>
        </div>
      ) : (
        <Button kind="plain" className="w-full" busy={busy} onClick={read}>Record location (GPS)</Button>
      )}
      {error && <p className="mt-2 text-amber-800">{error}</p>}
      <p className="mt-2 text-xs text-slate-500">Used to map where interviews took place. Skip it if the respondent does not want it recorded.</p>
    </div>
  );
}

function Register({ questionnaire, onStarted, onCancel }:
  { questionnaire: FieldQuestionnaire; onStarted: (surveyId: number) => void; onCancel: () => void }) {
  const [setting, setSetting] = useState("not_recorded");
  const [method, setMethod] = useState("verbal");
  const [location, setLocation] = useState<GeoLocation | null>(null);
  const [declined, setDeclined] = useState("");
  const { message, busy, run } = useAction();

  const record = (consent_given: boolean) =>
    run(consent_given ? "yes" : "no", async () => {
      const r = await post<{ survey_id: number; respondent_code: string }>("/field/surveys", {
        version_id: questionnaire.version_id, setting, consent_method: method, consent_given,
        ...(location && consent_given ? { location } : {}),
      });
      if (consent_given) onStarted(r.survey_id);
      else setDeclined(r.respondent_code);
    });

  if (declined)
    return (
      <Card title="Refusal recorded">
        <p className="mb-3 text-sm">ID {declined}: consent not given. Please thank the person. No questions should be asked.</p>
        <Button onClick={onCancel}>Back to home</Button>
      </Card>
    );
  return (
    <Card title="New respondent">
      <p className="mb-3 text-sm text-slate-600">{questionnaire.title} · {questionnaire.group_label} · {questionnaire.language_label}. An anonymous ID is created automatically.</p>
      <div className="space-y-3">
        <Field label="Area type">
          <select value={setting} onChange={(e) => setSetting(e.target.value)}>
            <option value="not_recorded">Not recorded</option><option value="rural">Rural</option>
            <option value="urban">Urban</option><option value="tribal">Tribal</option>
          </select>
        </Field>
        <LocationPicker value={location} onChange={setLocation} />
        <div className="rounded-lg border border-blue-200 bg-blue-50 p-3">
          <p className="mb-1 text-sm font-semibold">Read this to the respondent:</p>
          <p lang={questionnaire.language || "en"} className="whitespace-pre-wrap">{questionnaire.consent_text}</p>
        </div>
        <Field label="How was consent recorded?">
          <select value={method} onChange={(e) => setMethod(e.target.value)}>
            <option value="verbal">Verbal</option><option value="written">Written (signed form kept separately)</option>
          </select>
        </Field>
        <Notice message={message} />
        <Button className="w-full !py-3" busy={busy === "yes"} onClick={() => record(true)}>Yes, consent given: start survey</Button>
        <Button kind="danger" className="w-full !py-3" busy={busy === "no"} onClick={() => record(false)}>No, consent not given</Button>
        <Button kind="plain" className="w-full" onClick={onCancel}>Cancel</Button>
      </div>
    </Card>
  );
}

/** Field workers sign in with the username and password the researcher gave them. */
function FieldLogin({ onDone }: { onDone: (user: User) => void }) {
  const [form, setForm] = useState({ username: "", password: "" });
  const { message, busy, run } = useAction();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    run("login", async () => {
      const { token, user } = await post<{ token: string; user: User }>("/auth/login", form);
      if (user.role !== "field") throw new Error("This is not a field worker account.");
      setFieldToken(token);
      localStorage.setItem("fieldUser", JSON.stringify(user));
      onDone(user);
    });
  };
  return (
    <Card title="Field worker sign in">
      <form onSubmit={submit} className="space-y-3">
        <Field label="Username"><input value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} autoCapitalize="none" autoComplete="username" required /></Field>
        <Field label="Password"><input type="password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} autoComplete="current-password" required /></Field>
        <Notice message={message} />
        <Button type="submit" className="w-full !py-3" busy={busy}>Sign in</Button>
        <p className="text-center text-xs text-slate-500">Ask your researcher for your username and password.</p>
      </form>
    </Card>
  );
}

/** A submitted interview, read-only, so the field worker can look back at what was recorded. */
function SubmittedView({ survey, onBack }: { survey: FieldSurvey; onBack: () => void }) {
  const q = survey.questionnaire;
  const words: Record<string, string> = { yes: "Yes", no: "No", dont_know: "Don't know", na: "Not applicable", ...(q.ui || {}) };
  const label = (question: FieldQuestion, value: string | undefined) => {
    if (value === undefined || value === "") return "–";
    if (words[value]) return words[value];
    if (question.options?.length && /^\d+$/.test(value)) return question.options[Number(value) - 1] ?? value;
    return value;
  };
  return (
    <Card title={`${survey.respondent_code} · submitted`} actions={<Button kind="plain" onClick={onBack}>Back</Button>}>
      <p className="mb-3 text-sm text-slate-600">{q.title} v{q.number} · {new Date(survey.submitted_at ?? survey.updated_at).toLocaleString()}
        {survey.location && <> · location recorded (± {Math.round(survey.location.accuracy ?? 0)} m)</>}</p>
      <ol className="space-y-3">
        {q.questions.map((question, i) => (
          <li key={question.id} className="border-t border-slate-100 pt-2 text-sm">
            <p lang={q.language || "en"}>{i + 1}. {question.text}</p>
            <p className="font-semibold">{label(question, survey.answers[question.id])}</p>
          </li>
        ))}
      </ol>
      {survey.observation && <p className="mt-3 text-sm text-slate-600">Note: {survey.observation}</p>}
    </Card>
  );
}

/** Older mode (field login switched off): the person using this device picks their name. */
function PickWorker({ onPick }: { onPick: (worker: Json) => void }) {
  const workers = useData("/admin/field-workers");
  if (!workers.data) return <Loading error={workers.error} />;
  const active = workers.data.filter((w: Json) => w.active);
  return (
    <Card title="Who is collecting today?">
      {active.length === 0 ? (
        <p className="text-sm text-slate-600">No field workers yet. In the Admin portal, open <b>Fieldwork &amp; links</b>, add a field worker and assign a published questionnaire.</p>
      ) : (
        <div className="grid gap-2">
          {active.map((w: Json) => (
            <button key={w.id} type="button" onClick={() => onPick(w)}
              className="flex items-center justify-between rounded-lg border border-slate-300 bg-white p-3 text-left hover:border-blue-600 hover:bg-blue-50">
              <span><span className="block font-medium">{w.full_name || w.username}</span>
                <span className="text-xs text-slate-500">{w.username} · {w.assignments.length} questionnaire(s) assigned</span></span>
              <span aria-hidden className="text-blue-700">→</span>
            </button>
          ))}
        </div>
      )}
    </Card>
  );
}

function Home({ user, onRegister, open }:
  { user: Json; onRegister: (q: FieldQuestionnaire) => void; open: (id: number) => void }) {
  const assignments = useData<FieldQuestionnaire[]>("/field/assignments");
  const history = useData<FieldSurveySummary[]>("/field/surveys");
  if (!assignments.data || !history.data) return <Loading error={assignments.error || history.error} />;

  const list = (rows: FieldSurveySummary[], empty: ReactNode) =>
    rows.length === 0 ? <Empty>{empty}</Empty> : rows.map((s) => (
      <div key={s.id} className="flex items-center justify-between gap-2 border-t border-slate-100 py-2">
        <div className="min-w-0 text-sm">
          <p className="font-mono font-semibold">{s.respondent_code} <Badge value={s.status} label={s.status === "draft" ? "in progress" : s.status} /></p>
          <p className="truncate text-slate-600">{s.title} v{s.number} · {s.answered}/{s.total} answered</p>
          <p className="text-xs text-slate-500">{new Date(s.submitted_at || s.updated_at).toLocaleString()}</p>
        </div>
        {s.status === "draft" ? <Button onClick={() => open(s.id)}>Continue</Button> : <Button kind="plain" onClick={() => open(s.id)}>View</Button>}
      </div>
    ));
  const today = history.data.filter((s) => s.status === "submitted" && new Date(s.submitted_at ?? "").toDateString() === new Date().toDateString()).length;

  return (
    <>
      <div>
        <h1 className="text-xl font-semibold">Hello, {user.full_name || user.username}</h1>
        <p className="text-sm text-slate-600">{today} submitted today · {history.data.filter((s) => s.status === "draft").length} in progress</p>
      </div>
      <Card title="Start a new survey">
        {assignments.data.length === 0 && <Empty>Nothing assigned yet. Ask your administrator to assign a published questionnaire.</Empty>}
        {assignments.data.map((q) => (
          <div key={q.version_id} className="flex items-center justify-between gap-2 border-t border-slate-100 py-3 first:border-0">
            <div className="text-sm">
              <p lang={q.language || "en"} className="font-medium">{q.title} v{q.number}</p>
              <p className="text-slate-600">{q.language_label} · {q.group_label} · {q.questions.length} questions</p>
            </div>
            <Button onClick={() => onRegister(q)}>New survey</Button>
          </div>
        ))}
      </Card>
      <Card title="Incomplete surveys">{list(history.data.filter((s) => s.status === "draft"), "None.")}</Card>
      <Card title="Submission history">{list(history.data.filter((s) => s.status === "submitted"), "Nothing submitted yet.")}</Card>
    </>
  );
}

type View =
  | { name: "home"; at?: number }
  | { name: "register"; questionnaire: FieldQuestionnaire }
  | { name: "survey" | "submitted"; survey: FieldSurvey };

export default function FieldPortal({ user: loggedIn, loginRequired, fieldLogin, topBar }:
  { user?: User; loginRequired: boolean; fieldLogin?: boolean; topBar: (right?: ReactNode) => ReactNode }) {
  const [view, setView] = useState<View>({ name: "home" });
  const [worker, setWorker] = useState<Json>(() => (fieldLogin && getFieldToken() ? JSON.parse(localStorage.getItem("fieldUser") || "null") : null));
  const [checking, setChecking] = useState(!loginRequired && !fieldLogin && Boolean(getFieldWorker()));
  const { message, run } = useAction();
  const user = loginRequired ? loggedIn : worker;
  useEffect(() => setFieldExpiredHandler(() => { setWorker(null); setView({ name: "home" }); }), []);

  // Older mode (no field login): restore the worker last chosen on this device, if still active.
  useEffect(() => {
    if (loginRequired || fieldLogin || !getFieldWorker()) return;
    api<Json[]>("/admin/field-workers")
      .then((list) => {
        const w = list.find((x) => String(x.id) === getFieldWorker() && x.active);
        if (w) setWorker(w);
        else setFieldWorker("");
      })
      .catch(() => {})
      .finally(() => setChecking(false));
  }, [loginRequired]);

  const home = () => { setView({ name: "home", at: Date.now() }); scrollTo(0, 0); };
  const open = (id: number) => run("open", async () => {
    const survey = await api<FieldSurvey>(`/field/surveys/${id}`);
    setView({ name: survey.status === "submitted" ? "submitted" : "survey", survey });
    scrollTo(0, 0);
  });
  const pick = (w: Json) => { setFieldWorker(w.id); setWorker(w); home(); };
  const switchWorker = async () => {
    if (fieldLogin) { await fieldLogout(); localStorage.removeItem("fieldUser"); }
    setFieldWorker(""); setWorker(null); setView({ name: "home" });
  };

  const right = !loginRequired && worker && (
    <button type="button" onClick={switchWorker} className="rounded-lg border border-white/30 px-3 py-1.5 text-sm whitespace-nowrap hover:bg-white/10">
      {worker.full_name || worker.username} · {fieldLogin ? "sign out" : "switch"}
    </button>
  );

  return (
    <div className="min-h-screen">
      {topBar(right)}
      <main className="mx-auto max-w-xl space-y-4 p-4">
        <Notice message={message} />
        {checking ? <Loading /> : !user ? (fieldLogin ? <FieldLogin onDone={(w: User) => { setWorker(w); home(); }} /> : <PickWorker onPick={pick} />) : (
          <>
            {view.name === "register" && <Register questionnaire={view.questionnaire} onStarted={open} onCancel={home} />}
            {view.name === "survey" && <Survey key={view.survey.id} survey={view.survey} onDone={home} />}
            {view.name === "submitted" && <SubmittedView survey={view.survey} onBack={home} />}
            {view.name === "home" && <Home key={`${user.id}-${view.at || 0}`} user={user} open={open}
              onRegister={(q) => { setView({ name: "register", questionnaire: q }); scrollTo(0, 0); }} />}
          </>
        )}
      </main>
    </div>
  );
}
