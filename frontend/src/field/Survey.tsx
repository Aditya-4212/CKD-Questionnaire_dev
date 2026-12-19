import { useEffect, useState } from "react";
import { put, surveyBackupKey } from "../shared/api";
import { Button, Card, optionLabel, Field, Notice, useAction } from "../shared/ui";
import type { FieldQuestion, FieldSurvey, GeoLocation } from "../types";
import { LocationPicker } from "./FieldPortal";

interface Backup {
  answers: Record<number, string>;
  observation: string;
  location?: GeoLocation | null;
  at: number;
}

/** Answers typed but not yet saved, kept on this phone (removed once saved, and on log out or hand-over). */
function readBackup(survey: FieldSurvey): Backup | null {
  try {
    // Deleted after every successful save, so a backup that exists is always newer than the server's copy.
    // (No clock comparison: phone clocks in the field are often wrong.)
    const b: Backup | null = JSON.parse(localStorage.getItem(surveyBackupKey(survey.id)) || "null");
    return b && b.answers && typeof b.answers === "object" ? b : null;
  } catch {
    return null;
  }
}

export default function Survey({ survey, onDone }: { survey: FieldSurvey; onDone: () => void }) {
  const { questionnaire } = survey;
  // If the login ended before the last answers were saved, they come back from this phone.
  const [backup] = useState(() => readBackup(survey));
  const [answers, setAnswers] = useState<Record<number, string>>(backup ? { ...survey.answers, ...backup.answers } : survey.answers);
  const [observation, setObservation] = useState(backup ? backup.observation : survey.observation);
  const [location, setLocation] = useState<GeoLocation | null>(backup && backup.location !== undefined ? backup.location : survey.location);
  const [locationChanged, setLocationChanged] = useState(Boolean(backup && backup.location !== undefined));
  const [dirty, setDirty] = useState(Boolean(backup));
  const { message, busy, run } = useAction();
  // Answer buttons are read to the respondent, so they use the questionnaire's language; the field worker's
  // own controls (Save, Submit) stay in English.
  const w: Record<string, string> = { yes: "Yes", no: "No", dont_know: "Don't know", na: "Not applicable", ...(questionnaire.ui || {}) };
  const lang = questionnaire.language || "en";

  useEffect(() => {
    if (!dirty) return;
    try {
      const b: Backup = { answers, observation, at: Date.now(), ...(locationChanged ? { location } : {}) };
      localStorage.setItem(surveyBackupKey(survey.id), JSON.stringify(b));
    } catch { /* storage full or blocked: the warning below still applies */ }
  }, [dirty, answers, observation, location, locationChanged]);

  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    addEventListener("beforeunload", warn);
    return () => removeEventListener("beforeunload", warn);
  }, [dirty]);

  const answer = (id: number, value: string) => {
    setAnswers((a) => {
      const next = { ...a, [id]: value };
      if (value === "") delete next[id];
      return next;
    });
    setDirty(true);
  };
  const save = (submit: boolean) =>
    run(submit ? "submit" : "save", async () => {
      // location is sent only when the field worker changed it here ({} with nothing in it removes it)
      const loc = locationChanged ? { location: location ?? {} } : {};
      await put(`/field/surveys/${survey.id}`, { answers, observation, submit, ...loc });
      localStorage.removeItem(surveyBackupKey(survey.id));
      setDirty(false);
      setLocationChanged(false);
      if (submit) {
        alert(`Survey ${survey.respondent_code} submitted.`);
        onDone();
      }
    }, submit ? "" : "Saved. You can continue later.");

  const Option = ({ q, value, label }: { q: FieldQuestion; value: string; label: string }) => (
    <button type="button" aria-pressed={answers[q.id] === value} onClick={() => answer(q.id, value)}
      className={`min-h-12 flex-1 rounded-lg border px-2 font-medium ${answers[q.id] === value ? "border-blue-700 bg-blue-700 text-white" : "border-slate-300 bg-white"}`}>
      {label}
    </button>
  );

  const total = questionnaire.questions.length;
  return (
    <>
      {backup && (
        <Notice message={{ text: `Recovered ${Object.keys(backup.answers).length} answer(s) typed on this phone before the last save. Check them, then Save or Submit.` }} />
      )}
      <div className="sticky top-0 z-10 -mx-4 bg-slate-50 px-4 py-2 text-sm">
        <span className="font-mono font-semibold">{survey.respondent_code}</span> · {Object.keys(answers).length}/{total} answered
        {lang !== "en" && <> · {questionnaire.language_label}</>}
      </div>
      {questionnaire.questions.map((q, i) => (
        <Card key={q.id}>
          <p lang={lang} className="mb-3 font-medium">{i + 1}. {q.text}</p>
          {q.response_type === "number" && (
            <input type="number" inputMode="decimal" min="0" step="any" className="mb-2" aria-label={q.text}
              value={["dont_know", "na"].includes(answers[q.id]) ? "" : answers[q.id] ?? ""}
              onChange={(e) => answer(q.id, e.target.value)} />
          )}
          <div className={`flex gap-2 ${q.response_type === "single_choice" ? "flex-col" : "flex-wrap"}`}>
            {q.response_type === "yes_no" && <><Option q={q} value="yes" label={w.yes} /><Option q={q} value="no" label={w.no} /></>}
            {["single_choice", "scale"].includes(q.response_type) && (q.options || []).map((_: string, i: number) => (
              <Option key={i} q={q} value={String(i + 1)} label={optionLabel(q, i)} />
            ))}
            {q.allow_dont_know && <Option q={q} value="dont_know" label={w.dont_know} />}
            {q.allow_na && <Option q={q} value="na" label={w.na} />}
          </div>
        </Card>
      ))}
      <Card>
        <LocationPicker value={location} onChange={(loc) => { setLocation(loc); setLocationChanged(true); setDirty(true); }} />
      </Card>
      <Card>
        <Field label="Field observation (optional). Do not write names, phone numbers or addresses.">
          <textarea rows={3} maxLength={2000} value={observation} onChange={(e) => { setObservation(e.target.value); setDirty(true); }} />
        </Field>
      </Card>
      <Notice message={message} />
      <div className="grid grid-cols-2 gap-2">
        <Button kind="plain" className="!py-3" busy={busy === "save"} onClick={() => save(false)}>Save for later</Button>
        <Button className="!py-3" busy={busy === "submit"} onClick={() => confirm("Submit? Answers cannot be changed afterwards.") && save(true)}>Submit survey</Button>
      </div>
      <Button kind="plain" className="w-full" onClick={() => (!dirty || confirm("Leave without saving your latest changes?")) && onDone()}>
        Back to home
      </Button>
    </>
  );
}
