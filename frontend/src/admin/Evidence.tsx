import { useState } from "react";
import type { Json, PageProps } from "../types";
import { api, del } from "../shared/api";
import { Badge, Button, Card, Empty, EvidenceBox, Field, Loading, Notice, PageCheck, PageHeader, Stat, useAction, useData } from "../shared/ui";

/** Every evidence passage from every document, with filters, so page checks can be done in one place. */
export default function Evidence({ meta, onChange = () => {} }: PageProps) {
  const evidence = useData("/admin/evidence");
  const documents = useData("/admin/documents");
  const { message, run } = useAction();
  const [filter, setFilter] = useState({ doc: "", domain: "", check: "unchecked", text: "" });
  const [pageText, setPageText] = useState<Json>(null);
  if (!evidence.data || !documents.data) return <Loading error={evidence.error || documents.error} />;

  const reload = async () => { await evidence.reload(); onChange(); };
  const set = (key: Json) => (e: Json) => setFilter({ ...filter, [key]: e.target.value });
  const text = filter.text.trim().toLowerCase();
  const all = evidence.data;
  const shown = all.filter((e: Json) =>
    (!filter.doc || String(e.document_id) === filter.doc)
    && (!filter.domain || e.domain === filter.domain)
    && (filter.check === "" || (filter.check === "checked") === e.page_confirmed)
    && (!text || `${e.quote} ${e.summary}`.toLowerCase().includes(text)));
  const checked = all.filter((e: Json) => e.page_confirmed).length;

  return (
    <>
      <PageHeader step="Step 1 · Sources" title="Evidence">
        Exact passages quoted from your documents. Check each one against the PDF and enter the page number printed on it.
        A questionnaire cannot be published while any question cites an unchecked page.
      </PageHeader>
      <div className="grid grid-cols-3 gap-3 sm:max-w-lg">
        <Stat value={all.length} label="Passages" />
        <Stat value={checked} label="Pages checked" />
        <Stat value={all.length - checked} label="Still to check" tone={all.length - checked ? "amber" : "blue"} />
      </div>
      <Card>
        <div className="grid gap-2 sm:grid-cols-4">
          <Field label="Document">
            <select value={filter.doc} onChange={set("doc")}>
              <option value="">All documents</option>
              {documents.data.map((d: Json) => <option key={d.id} value={d.id}>{d.title}</option>)}
            </select>
          </Field>
          <Field label="Domain">
            <select value={filter.domain} onChange={set("domain")}>
              <option value="">All domains</option>
              {meta.domains.map((d: Json) => <option key={d.id}>{d.name}</option>)}
            </select>
          </Field>
          <Field label="Page check">
            <select value={filter.check} onChange={set("check")}>
              <option value="unchecked">Not checked yet</option>
              <option value="checked">Checked</option>
              <option value="">All</option>
            </select>
          </Field>
          <Field label="Search quotes">
            <input value={filter.text} onChange={set("text")} placeholder="e.g. albumin" />
          </Field>
        </div>
      </Card>
      <Notice message={message} />
      {shown.length === 0 && (
        <Empty>{all.length === 0
          ? <>No evidence yet. On <a className="text-blue-700 underline" href="#documents">Documents</a>, generate a patient questionnaire or use Extract evidence.</>
          : "Nothing matches these filters."}</Empty>
      )}
      <p className="text-sm text-slate-600">{shown.length} of {all.length} passages</p>
      <div className="space-y-3">
        {shown.map((e: Json) => (
          <Card key={e.id}>
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <span className="text-sm"><Badge value="info" label={e.domain} /> {e.summary}</span>
              <span className="flex gap-2">
                <Button kind="plain" className="!py-1 text-xs"
                  onClick={() => run("page", async () => setPageText({ ...(await api(`/admin/documents/${e.document_id}/pages/${e.page}`)), id: e.id }))}>
                  Show page {e.page} text
                </Button>
                <Button kind="danger" className="!py-1 text-xs"
                  onClick={() => confirm("Remove this passage? Passages cited by a question cannot be removed.")
                    && run("del", async () => { await del(`/admin/evidence/${e.id}`); await reload(); }, "Passage removed.")}>
                  Remove
                </Button>
              </span>
            </div>
            <EvidenceBox evidence={e} />
            <PageCheck key={`${e.id}-${e.page_confirmed}`} evidence={e} onSaved={reload} />
            {pageText?.id === e.id && (
              <div className="mt-2">
                <Button kind="plain" className="!py-1 text-xs" onClick={() => setPageText(null)}>Close page text</Button>
                <pre className="mt-1 max-h-80 overflow-auto rounded bg-slate-100 p-2 text-xs whitespace-pre-wrap">{pageText.text}</pre>
              </div>
            )}
          </Card>
        ))}
      </div>
    </>
  );
}
