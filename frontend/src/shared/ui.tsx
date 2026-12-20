import { useCallback, useEffect, useRef, useState } from "react";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { api, openPdf, patch } from "./api";
import type { Json, Message } from "../types";

const styles = {
  primary: "bg-blue-700 text-white hover:bg-blue-800",
  plain: "border border-slate-300 bg-white hover:bg-slate-100",
  danger: "border border-red-300 bg-white text-red-700 hover:bg-red-50",
} as const;

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  kind?: keyof typeof styles;
  busy?: boolean | string;
};

export function Button({ kind = "primary", className = "", busy, disabled, children, ...props }: ButtonProps) {
  return (
    <button
      type="button"
      disabled={Boolean(busy) || disabled}
      className={`rounded-lg px-3 py-2 text-sm font-medium disabled:opacity-50 ${styles[kind]} ${className}`}
      {...props}
    >
      {busy ? "Please wait…" : children}
    </button>
  );
}

export const Card = ({ title, actions, children, className = "" }:
  { title?: ReactNode; actions?: ReactNode; children?: ReactNode; className?: string }) => (
  <section className={`rounded-xl border border-slate-200 bg-white p-4 shadow-xs ${className}`}>
    {(title || actions) && (
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold">{title}</h2>
        <div className="flex flex-wrap gap-2">{actions}</div>
      </div>
    )}
    {children}
  </section>
);

export const Field = ({ label, children, className = "" }: { label: ReactNode; children?: ReactNode; className?: string }) => (
  <label className={`block text-sm ${className}`}>
    <span className="mb-1 block font-medium text-slate-700">{label}</span>
    {children}
  </label>
);

const badgeColours: Record<string, string> = {
  approved: "bg-green-100 text-green-800", submitted: "bg-green-100 text-green-800",
  analysed: "bg-green-100 text-green-800", rejected: "bg-red-100 text-red-800",
  error: "bg-red-100 text-red-800", needs_ocr: "bg-amber-100 text-amber-900",
  draft: "bg-amber-100 text-amber-900", suggested: "bg-amber-100 text-amber-900",
  analysing: "bg-blue-100 text-blue-800", superseded: "bg-red-100 text-red-800",
};

export const Badge = ({ value, label }: { value: string; label?: ReactNode }) => (
  <span className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium ${badgeColours[value] || "bg-slate-100 text-slate-700"}`}>
    {label || value.replaceAll("_", " ")}
  </span>
);

export const Notice = ({ message }: { message: Message | null | undefined }) =>
  message?.text && message.toast ? (
    // Result of an action: a pop-up under the top bar, on the right, that closes by itself.
    <div role="status" aria-live="polite"
      className={`fixed inset-x-3 top-16 z-[60] mx-auto flex max-w-md items-start gap-3 rounded-lg border p-3 text-sm shadow-lg sm:left-auto sm:right-4 sm:mx-0 ${message.error ? "border-red-300 bg-red-50 text-red-800" : "border-green-300 bg-green-50 text-green-800"}`}>
      <span className="min-w-0 flex-1">{message.text}</span>
      <button type="button" aria-label="Close message" className="-m-1 rounded px-1.5 text-base leading-none opacity-70 hover:opacity-100" onClick={message.dismiss}>✕</button>
    </div>
  ) : message?.text ? (
    <div
      role="status"
      className={`rounded-lg border p-3 text-sm ${message.error ? "border-red-300 bg-red-50 text-red-800" : "border-green-300 bg-green-50 text-green-800"}`}
    >
      {message.text}
    </div>
  ) : null;

export const Empty = ({ children }: { children?: ReactNode }) => <p className="py-4 text-center text-sm text-slate-500">{children}</p>;

/** Runs an action, showing its success text or error and tracking "busy". */
export function useAction() {
  const [message, setShown] = useState<Message | null>(null);
  const [busy, setBusy] = useState("");
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  // Messages pop up and close by themselves: 5 seconds for success, 12 for errors (or press ✕).
  const setMessage = useCallback((m: Message | null) => {
    window.clearTimeout(timer.current);
    if (!m) return setShown(null);
    const dismiss = () => { window.clearTimeout(timer.current); setShown(null); };
    setShown({ ...m, toast: true, dismiss });
    timer.current = window.setTimeout(() => setShown(null), m.error ? 12000 : 5000);
  }, []);
  const run = async <T,>(key: string, fn: () => Promise<T> | T,
    success?: string | null | ((result: T) => string | undefined | null | false)): Promise<T | true | false> => {
    setBusy(key);
    setMessage(null);
    try {
      const result = await fn();
      const text = typeof success === "function" ? success(result) : success;
      if (text) setMessage({ text });
      return result ?? true;
    } catch (e) {
      setMessage({ text: errorMessage(e), error: true });
      return false;
    } finally {
      setBusy("");
    }
  };
  return { message, busy, run, setMessage };
}

/** The text of a thrown error (an Error's message, or the value itself). */
export const errorMessage = (e: unknown): string => (e instanceof Error ? e.message : String(e));

export function useData<T = Json>(path: string) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const reload = useCallback(async () => {
    try {
      setData(await api<T>(path));
      setError("");
    } catch (e) {
      setError(errorMessage(e));
    }
  }, [path]);
  useEffect(() => {
    setData(null);
    reload();
  }, [reload]);
  return { data, error, reload };
}

export const Loading = ({ error }: { error?: string }) =>
  error ? <Notice message={{ text: error, error: true }} /> : <Empty>Loading…</Empty>;

/** "PDF page 12 (printed p. 6)": the file position is exact, the printed number is detected or entered. */
export const pageLabel = (e: { page: number; printed_page?: string }) =>
  `PDF page ${e.page}` + (e.printed_page ? ` (printed p. ${e.printed_page})` : " (printed page not detected)");

export const EvidenceBox = ({ evidence }: { evidence: Json }) =>
  evidence ? (
    <blockquote className="border-l-4 border-blue-600 bg-slate-50 p-2 text-sm">
      “{evidence.quote}”
      <footer className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
        <span>{evidence.document}{evidence.document_year ? ` (${evidence.document_year})` : ""}, {pageLabel(evidence)}</span>
        {evidence.page_confirmed
          ? <Badge value="approved" label="page checked" />
          : <Badge value="draft" label="page not checked" />}
        {evidence.document_status === "superseded" && <Badge value="rejected" label="superseded edition" />}
      </footer>
    </blockquote>
  ) : (
    <p className="text-xs text-amber-700">Researcher-written: no document evidence attached.</p>
  );

/** Reviewer confirms the quote and the printed page number against the PDF. Required before publishing. */
export function PageCheck({ evidence, onSaved }: { evidence: Json; onSaved?: () => unknown }) {
  const [printed, setPrinted] = useState(evidence.printed_page || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const save = async (confirmed: boolean) => {
    setBusy(true);
    setError("");
    try {
      await patch(`/admin/evidence/${evidence.id}`, { printed_page: printed, page_confirmed: confirmed });
      await onSaved?.();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="mt-1 flex flex-wrap items-center gap-2 text-xs">
      <Button kind="plain" className="!py-1" onClick={() => openPdf(evidence.document_id, evidence.page).catch((e) => setError(errorMessage(e)))}>
        Open PDF page {evidence.page}
      </Button>
      <span className="text-slate-600">Is the quote there? Page number printed on it:</span>
      <input className="!w-20 !py-1" value={printed} onChange={(e) => setPrinted(e.target.value)} placeholder="e.g. 6" aria-label="Printed page number" />
      {evidence.page_confirmed ? (
        <>
          <Button kind="plain" className="!py-1" busy={busy} onClick={() => save(true)}>Update</Button>
          <Button kind="plain" className="!py-1" busy={busy} onClick={() => save(false)}>Undo check</Button>
        </>
      ) : (
        <Button className="!py-1" busy={busy} onClick={() => save(true)}>Check page</Button>
      )}
      {error && <span className="text-red-700">{error}</span>}
    </div>
  );
}

/** Answer options as stored for a published question: multiple-choice options or rating-scale points. */
export const optionLabel = (q: { response_type: string; options: string[] }, i: number): string => (q.response_type === "scale" ? `${i + 1} · ${q.options[i]}` : q.options[i]);

/** Page title with a one-line explanation and optional actions on the right. */
export const PageHeader = ({ title, step, children, actions }:
  { title: ReactNode; step?: ReactNode; children?: ReactNode; actions?: ReactNode }) => (
  <div className="flex flex-wrap items-end justify-between gap-3">
    <div className="min-w-0">
      {step && <p className="text-xs font-semibold tracking-wide text-blue-700 uppercase">{step}</p>}
      <h1 className="text-2xl font-bold text-slate-900">{title}</h1>
      {children && <p className="mt-1 max-w-3xl text-sm text-slate-600">{children}</p>}
    </div>
    {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
  </div>
);

/** A dialog over the page. Closes on Escape or the backdrop. */
export function Modal({ title, onClose, children, wide }:
  { title: string; onClose: () => void; children?: ReactNode; wide?: boolean }) {
  useEffect(() => {
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    addEventListener("keydown", key);
    document.body.style.overflow = "hidden";
    return () => { removeEventListener("keydown", key); document.body.style.overflow = ""; };
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-900/40 p-4 sm:p-8" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div role="dialog" aria-modal="true" aria-label={title} className={`w-full ${wide ? "max-w-3xl" : "max-w-xl"} rounded-2xl bg-white shadow-xl`}>
        <div className="flex items-center justify-between gap-2 border-b border-slate-200 px-5 py-3">
          <h2 className="font-semibold">{title}</h2>
          <button type="button" onClick={onClose} className="rounded-lg px-2 py-1 text-xl leading-none text-slate-500 hover:bg-slate-100" aria-label="Close">×</button>
        </div>
        <div className="p-5">{children}</div>
      </div>
    </div>
  );
}

/** Small number tile. */
export const Stat = ({ value, label, href, tone = "blue" }:
  { value: ReactNode; label: ReactNode; href?: string; tone?: "blue" | "amber" }) => {
  const body = (
    <>
      <div className={`text-2xl font-bold ${tone === "amber" ? "text-amber-700" : "text-blue-800"}`}>{value ?? "–"}</div>
      <div className="text-xs text-slate-600">{label}</div>
    </>
  );
  const cls = "block rounded-xl border border-slate-200 bg-white p-3";
  return href ? <a href={href} className={`${cls} hover:border-blue-600`}>{body}</a> : <div className={cls}>{body}</div>;
};

/** Horizontal percentage bar, single hue; the value is printed beside it in text colour. */
export const PercentBar = ({ value, title }: { value: number | null | undefined; title?: string }) => (
  <div className="flex items-center gap-2" title={title}>
    <div className="h-3 flex-1 overflow-hidden rounded-full bg-slate-100">
      <div className="h-full rounded-full bg-blue-600" style={{ width: `${Math.max(0, Math.min(100, value ?? 0))}%` }} />
    </div>
    <span className="w-12 shrink-0 text-right text-sm tabular-nums text-slate-800">{value == null ? "–" : `${Math.round(value)}%`}</span>
  </div>
);

/** Copy text to the clipboard, falling back to a prompt where the clipboard is blocked (plain HTTP). */
export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    prompt("Copy this:", text);
    return false;
  }
}

/** How a respondent sees one question (used for previews). */
export const AnswerPreview = ({ q, words = {} }: { q: Json; words?: Record<string, string> }) => {
  const w = { yes: "Yes", no: "No", dont_know: "Don't know", na: "Not applicable", ...words };
  const chip = "rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm";
  return (
    <div className={`flex gap-2 ${q.response_type === "single_choice" ? "flex-col" : "flex-wrap"}`}>
      {q.response_type === "number" && <div className="w-40 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-400">number</div>}
      {q.response_type === "yes_no" && <><span className={chip}>{w.yes}</span><span className={chip}>{w.no}</span></>}
      {["single_choice", "scale"].includes(q.response_type) && (q.options || []).map((_: string, i: number) => <span key={i} className={chip}>{optionLabel(q, i)}</span>)}
      {q.allow_dont_know && <span className={`${chip} border-dashed text-slate-500`}>{w.dont_know}</span>}
      {q.allow_na && <span className={`${chip} border-dashed text-slate-500`}>{w.na}</span>}
    </div>
  );
};

/** Small label for a question or questionnaire language, e.g. "Telugu (తెలుగు)". English is not labelled unless asked. */
export const LanguageTag = ({ code, label, always }: { code?: string; label?: ReactNode; always?: boolean }) =>
  code && (code !== "en" || always) ? (
    <span lang={code} className="rounded bg-violet-100 px-1.5 py-0.5 text-xs font-semibold text-violet-900">{label || code}</span>
  ) : null;

/** A file name that keeps letters of any language (a Telugu title stays Telugu). */
export const safeFileName = (title: string | null | undefined, fallback = "form"): string =>
  (title || "").replace(/[^\p{L}\p{M}\p{N} _-]+/gu, "_").trim().replace(/ +/g, "_") || fallback;

/** A "More ⋯" button that opens a short list of actions. items: [{ label, onClick, danger, disabled, hidden }] */
export interface MenuItem {
  label: string;
  onClick: () => void;
  danger?: boolean;
  disabled?: boolean;
  hidden?: boolean;
}

export function Menu({ label = "More", items, align = "right" }:
  { label?: ReactNode; items: (MenuItem | null | false | undefined)[]; align?: "left" | "right" }) {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return;
    const close = () => setOpen(false);
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") close(); };
    setTimeout(() => addEventListener("click", close), 0);
    addEventListener("keydown", key);
    return () => { removeEventListener("click", close); removeEventListener("keydown", key); };
  }, [open]);
  const shown = items.filter((i): i is MenuItem => Boolean(i) && !(i as MenuItem).hidden);
  return (
    <span className="relative inline-block">
      <button type="button" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}
        className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium hover:bg-slate-100">{label} <span aria-hidden>▾</span></button>
      {open && (
        <span role="menu" className={`absolute z-30 mt-1 w-60 overflow-hidden rounded-xl border border-slate-200 bg-white py-1 shadow-lg ${align === "right" ? "right-0" : "left-0"}`}>
          {shown.map((i) => (
            <button key={i.label} type="button" role="menuitem" disabled={i.disabled} onClick={() => { setOpen(false); i.onClick(); }}
              className={`block w-full px-3 py-2 text-left text-sm disabled:opacity-40 ${i.danger ? "text-red-700 hover:bg-red-50" : "text-slate-800 hover:bg-slate-100"}`}>{i.label}</button>
          ))}
        </span>
      )}
    </span>
  );
}
