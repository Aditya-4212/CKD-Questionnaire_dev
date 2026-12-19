import { useRef, useState } from "react";
import type { PageProps } from "../types";
import { post } from "../shared/api";
import { handOff } from "../shared/handoff";
import { Button, Card, Loading, Notice, PageHeader, useAction, useData } from "../shared/ui";

const FLOW = ["Upload documents", "Generate questions", "Review", "Publish", "Collect & analyse"];

export default function Dashboard({ onOpenField }: Pick<PageProps, "onOpenField">) {
  const { data, error } = useData("/admin/dashboard");
  const { message, busy, run } = useAction();
  const [models, setModels] = useState<string[]>([]);
  const input = useRef<HTMLInputElement>(null);
  if (!data) return <Loading error={error} />;

  const upload = (files: File[]) => {
    if (!files.length) return;
    handOff(files); // the Documents page uploads them and shows each step
    location.hash = "documents";
  };
  const test = () =>
    run("test", async () => {
      const result = await post("/admin/gemini/test");
      setModels(result.available);
      return result;
    }, (r) => `Connected. Model ${r.model} replied: ${r.reply}`);

  return (
    <>
      <PageHeader title="Dashboard" />
      <Card>
        <h2 className="text-xl font-semibold">Research Questionnaires</h2>
        <p className="mt-1 max-w-3xl text-slate-700">
          Turn guidelines and research papers into clear questionnaires for patients and health workers, then collect
          answers through a participant link or trained field workers, and analyse the results.
        </p>
        <ol className="mt-4 flex flex-wrap gap-2 text-sm">
          {FLOW.map((step, i) => (
            <li key={step} className="flex items-center gap-2 rounded-full bg-slate-100 px-3 py-1 text-slate-700">
              <span className="flex size-5 items-center justify-center rounded-full bg-white text-xs font-semibold">{i + 1}</span>{step}
            </li>
          ))}
        </ol>
        <div className="mt-5 flex flex-wrap gap-2">
          <input ref={input} type="file" accept="application/pdf" multiple hidden onChange={(e) => { upload(Array.from(e.target.files || [])); e.target.value = ""; }} />
          <Button className="!px-4 !py-2.5" onClick={() => input.current?.click()}>Upload documents</Button>
          {onOpenField && <Button kind="plain" className="!px-4 !py-2.5" onClick={onOpenField}>Open field survey</Button>}
        </div>
        <p className="mt-2 text-xs text-slate-500">PDF guidelines or papers. After uploading you are taken to Documents, where each file is read step by step.</p>
      </Card>
      <Card title="Gemini API key" actions={<Button onClick={test} busy={busy} disabled={!data.gemini_key_present}>Test API key</Button>}>
        <p className="text-sm">
          {data.gemini_key_present
            ? <>Key found · model <code>{data.gemini_model}</code></>
            : <>No key yet. Add <code>GEMINI_API_KEY</code> to <code>backend/.env</code>, then reload this page.</>}
        </p>
        <Notice message={message} />
        {models.length > 0 && <p className="mt-2 text-xs text-slate-500">Models your key can use: {models.join(", ")}</p>}
      </Card>
    </>
  );
}
