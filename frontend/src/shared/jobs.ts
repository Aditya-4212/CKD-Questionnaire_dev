/**
 * Uploads and questionnaire generations started on the Documents page, kept OUTSIDE that page.
 *
 * Opening another page used to throw away their progress (the work went on in the server, but the screen forgot it).
 * Here they live for the whole visit: they keep running when you switch pages, the bar at the bottom of every page
 * shows them, and the Documents page shows them again when you come back. After a full reload, the server still
 * reports a generation in progress (each document's "generating"), so nothing looks finished when it is not.
 */
import { useSyncExternalStore } from "react";
import { post, uploadWithProgress } from "./api";
import type { Json } from "../types";

// Scanned PDF pages are read with OCR while uploading, unless switched off (remembered on this browser).
let ocr = (() => { try { return localStorage.getItem("ckd_ocr") !== "0"; } catch { return true; } })();
export const getOcr = (): boolean => ocr;
export function setOcr(on: boolean): void {
  ocr = on;
  try { localStorage.setItem("ckd_ocr", on ? "1" : "0"); } catch { /* storage blocked: kept for this visit */ }
}

export type UploadState = "waiting" | "sending" | "reading" | "done" | "failed";

export interface Upload {
  key: string;
  name: string;
  size: number;
  state: UploadState;
  progress: number;
  note: string;
}

export interface Generation {
  docId: number;
  title: string;
  language: string;
  state: "running" | "done" | "failed";
  startedAt: number;
}

interface JobsState {
  uploads: Upload[];
  generations: Record<number, Generation>;
  /** The latest generation result, shown as a banner on Documents until dismissed. */
  result: Json | null;
  /** The latest upload batch report (text), shown on Documents. */
  uploadReport: string;
  /** Goes up whenever something finished, so pages showing server data reload it. */
  changes: number;
}

let state: JobsState = { uploads: [], generations: {}, result: null, uploadReport: "", changes: 0 };
const listeners = new Set<() => void>();
const files = new Map<string, File>();
const cancels = new Map<string, () => void>();
const cancelled = new Set<string>();

function set(change: Partial<JobsState> | ((s: JobsState) => Partial<JobsState>)) {
  state = { ...state, ...(typeof change === "function" ? change(state) : change) };
  listeners.forEach((l) => l());
}
const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };

export const useJobs = (): JobsState => useSyncExternalStore(subscribe, () => state);
export const jobsSnapshot = (): JobsState => state;

const updateUpload = (key: string, change: Partial<Upload>) =>
  set((s) => ({ uploads: s.uploads.map((u) => (u.key === key ? { ...u, ...change } : u)) }));

let uploading = false;

/** Queue PDFs for upload. One at a time, so each file has its own progress bar. Returns false if none are PDFs. */
export function startUploads(chosen: Iterable<File> | ArrayLike<File>): boolean {
  const pdfs = Array.from(chosen).filter((f) => f.name.toLowerCase().endsWith(".pdf") || f.type === "application/pdf");
  if (!pdfs.length) return false;
  const stamp = Date.now();
  const items: Upload[] = pdfs.map((f, i) => {
    const key = `${stamp}-${i}`;
    files.set(key, f);
    return { key, name: f.name, size: f.size, state: "waiting", progress: 0, note: "" };
  });
  set((s) => ({ uploads: [...s.uploads.filter((u) => !["done", "failed"].includes(u.state)), ...items], uploadReport: "" }));
  if (!uploading) void drain();
  return true;
}

async function drain() {
  uploading = true;
  const results: Json[] = [];
  try {
    for (;;) {
      const next = state.uploads.find((u) => u.state === "waiting");
      if (!next) break;
      const file = files.get(next.key);
      if (cancelled.has(next.key) || !file) {
        updateUpload(next.key, { state: "failed", note: "Cancelled" });
        continue;
      }
      updateUpload(next.key, { state: "sending" });
      const job = uploadWithProgress<Json[]>(ocr ? "/admin/documents" : "/admin/documents?ocr=false", "files", file,
        (p) => updateUpload(next.key, p >= 1 ? { state: "reading", progress: 1 } : { progress: p }));
      cancels.set(next.key, job.cancel);
      try {
        const [r] = await job.promise;
        results.push(r);
        updateUpload(next.key, { state: r.outcome === "failed" ? "failed" : "done",
          note: r.outcome === "added" ? "Added" : r.outcome === "duplicate" ? "Already in the app" : r.note });
      } catch (e) {
        results.push({ filename: next.name, outcome: "failed", note: (e as Error).message });
        updateUpload(next.key, { state: "failed", note: (e as Error).message });
      }
      cancels.delete(next.key);
      files.delete(next.key);
      set((s) => ({ changes: s.changes + 1 }));
    }
  } finally {
    uploading = false;
  }
  if (results.length) set({ uploadReport: uploadReport(results) });
}

export function uploadReport(results: Json[]): string {
  const count = (o: string) => results.filter((r) => r.outcome === o).length;
  const failed = results.filter((r) => r.outcome === "failed").map((r) => `${r.filename}: ${r.note}`);
  return `${count("added")} added, ${count("duplicate")} already present, ${failed.length} failed. ${failed.join("; ")}`.trim();
}

export function cancelUpload(key: string) {
  const c = cancels.get(key);
  if (c) c();
  else cancelled.add(key);
  updateUpload(key, { state: "failed", note: "Cancelled" });
}

export const clearUploads = () => set((s) => ({ uploads: s.uploads.filter((u) => !["done", "failed"].includes(u.state)) }));

/** Generate a questionnaire from a document. Keeps running (and is reported) whichever page is open. */
export async function generateFrom(doc: { id: number; title: string }, language: string, fresh = false): Promise<void> {
  if (state.generations[doc.id]?.state === "running") return;
  set((s) => ({ result: null, generations: { ...s.generations, [doc.id]: { docId: doc.id, title: doc.title, language, state: "running", startedAt: Date.now() } } }));
  let result: Json;
  try {
    result = { ...(await post(`/admin/documents/${doc.id}/generate-patient-questionnaire`, { language, fresh })), document: doc.title, document_id: doc.id };
  } catch (e) {
    result = { failed: true, message: (e as Error).message, document: doc.title, document_id: doc.id };
  }
  set((s) => ({
    result,
    changes: s.changes + 1,
    generations: { ...s.generations, [doc.id]: { ...s.generations[doc.id], state: result.failed ? "failed" : "done" } },
  }));
}

export const dismissResult = () => set({ result: null });

/** Uploads not finished and generations running: what the bar at the bottom of the page shows. */
export const activeJobs = (s: JobsState) => ({
  uploads: s.uploads.filter((u) => ["waiting", "sending", "reading"].includes(u.state)),
  generations: Object.values(s.generations).filter((g) => g.state === "running"),
});

/** Uploads still being sent (they stop if the page is closed or reloaded). */
export const uploadsInFlight = (): number => activeJobs(state).uploads.length;

/** Someone signs out or another person signs in: stop uploads and forget everything shown. */
export function resetJobs(): void {
  cancels.forEach((cancel) => cancel());
  for (const u of state.uploads) cancelled.add(u.key);
  cancels.clear();
  files.clear();
  state = { uploads: [], generations: {}, result: null, uploadReport: "", changes: 0 };
  listeners.forEach((l) => l());
}

// Closing or reloading the page would stop an upload half-way: ask first.
if (typeof window !== "undefined")
  window.addEventListener("beforeunload", (e) => { if (uploadsInFlight()) e.preventDefault(); });
