import type { Json } from "../types";

let token = localStorage.getItem("token") || "";
let onExpired: () => void = () => {};

export const setToken = (t: string | null | undefined): void => {
  // A different person signs in, or someone signs out: a field worker's login left on this device from the
  // researcher's Field portal must not carry over (their interviews would be credited to the wrong person).
  if ((t || "") !== token) endFieldSession();
  token = t || "";
  if (t) localStorage.setItem("token", t);
  else localStorage.removeItem("token");
};

/** End a field worker's sign-in kept on this device (server session too), and forget who it was. */
function endFieldSession(): void {
  const old = localStorage.getItem("fieldToken");
  if (old) fetch("/api/auth/logout", { method: "POST", headers: { Authorization: `Bearer ${old}` } }).catch(() => {});
  fieldToken = "";
  fieldWorker = "";
  for (const key of ["fieldToken", "fieldUser", "fieldWorker"]) localStorage.removeItem(key);
}
export const hasToken = (): boolean => Boolean(token);
export const setExpiredHandler = (fn: () => void): void => { onExpired = fn; };

// Field workers sign in with their own password, even while the administrator screens need no login. Their
// token is kept apart and sent only to /field/ requests, so it never changes what the administrator can do.
let fieldToken = localStorage.getItem("fieldToken") || "";
let onFieldExpired: () => void = () => {};
export const getFieldToken = (): string => fieldToken;
export const setFieldToken = (t: string | null | undefined): void => {
  fieldToken = t || "";
  if (t) localStorage.setItem("fieldToken", t);
  else localStorage.removeItem("fieldToken");
};
export const setFieldExpiredHandler = (fn: () => void): void => { onFieldExpired = fn; };
/** Where the Survey screen keeps answers typed but not yet saved (see field/Survey.tsx). */
export const surveyBackupKey = (surveyId: number): string => `surveyBackup:${surveyId}`;

/** Remove every unsaved-answers backup from this device (explicit log out or hand-over, not an expired login). */
export function clearSurveyBackups(): void {
  for (const key of Object.keys(localStorage)) if (key.startsWith("surveyBackup:")) localStorage.removeItem(key);
}

export async function fieldLogout(): Promise<void> {
  clearSurveyBackups();
  if (fieldToken) await fetch("/api/auth/logout", { method: "POST", headers: { Authorization: `Bearer ${fieldToken}` } }).catch(() => {});
  setFieldToken("");
}

// Older mode (field login switched off): the Field portal tells the server which field worker is using it.
let fieldWorker = localStorage.getItem("fieldWorker") || "";
export const getFieldWorker = (): string => fieldWorker;
export const setFieldWorker = (id: number | string | null | undefined): void => {
  fieldWorker = id ? String(id) : "";
  if (fieldWorker) localStorage.setItem("fieldWorker", fieldWorker);
  else localStorage.removeItem("fieldWorker");
};

type Method = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
interface SendOptions {
  method?: Method;
  body?: Json;
}

interface ValidationIssue {
  loc: (string | number)[];
  msg: string;
}

const errorText = (detail: unknown, fallback: string, withField = true): string => {
  if (Array.isArray(detail))
    return (detail as ValidationIssue[]).map((d) => (withField ? `${d.loc.at(-1)}: ${d.msg}` : d.msg)).join("; ");
  return typeof detail === "string" && detail ? detail : fallback;
};

async function send(path: string, { method = "GET", body }: SendOptions = {}): Promise<Response> {
  const isForm = body instanceof FormData;
  const isField = path.startsWith("/field/");
  const bearer = isField && fieldToken ? fieldToken : token;
  const headers: Record<string, string> = bearer ? { Authorization: `Bearer ${bearer}` } : {};
  if (fieldWorker && isField) headers["X-Field-Worker"] = fieldWorker;
  if (body && !isForm) headers["Content-Type"] = "application/json";
  let res: Response;
  try {
    res = await fetch(`/api${path}`, { method, headers, body: isForm ? body : body && JSON.stringify(body) });
  } catch {
    throw new Error("Cannot reach the server. Check your connection; nothing was saved.");
  }
  if (res.status === 401 && isField && fieldToken) {
    setFieldToken("");
    onFieldExpired();
  } else if (res.status === 401 && token && path !== "/auth/login") {
    setToken("");
    onExpired();
  }
  if (!res.ok) {
    const data: { detail?: unknown } = await res.json().catch(() => ({}));
    throw new Error(errorText(data.detail, `Request failed (${res.status})`));
  }
  return res;
}

export const api = async <T = Json>(path: string, options?: SendOptions): Promise<T> => (await send(path, options)).json();
export const post = <T = Json>(path: string, body?: Json): Promise<T> => api<T>(path, { method: "POST", body });
export const put = <T = Json>(path: string, body?: Json): Promise<T> => api<T>(path, { method: "PUT", body });
export const patch = <T = Json>(path: string, body?: Json): Promise<T> => api<T>(path, { method: "PATCH", body });
export const del = <T = Json>(path: string): Promise<T> => api<T>(path, { method: "DELETE" });

export async function download(path: string, filename: string): Promise<void> {
  const url = URL.createObjectURL(await (await send(path)).blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Open a server-made HTML page (a printable report) in a new tab. The request carries the login token. */
export async function openHtml(path: string): Promise<void> {
  const tab = window.open("", "_blank");
  try {
    const blob = await (await send(path)).blob();
    const url = URL.createObjectURL(new Blob([blob], { type: "text/html" }));
    if (tab) tab.location.href = url;
    else window.location.href = url;
    setTimeout(() => URL.revokeObjectURL(url), 10 * 60 * 1000);
  } catch (e) {
    tab?.close();
    throw e;
  }
}

/** Open a stored PDF in a new tab at a given page (the request carries the login token). */
export async function openPdf(documentId: number, page: number): Promise<void> {
  const tab = window.open("", "_blank");
  try {
    const blob = await (await send(`/admin/documents/${documentId}/file`)).blob();
    const url = URL.createObjectURL(new Blob([blob], { type: "application/pdf" }));
    if (tab) tab.location.href = `${url}#page=${page}`;
    else window.location.href = `${url}#page=${page}`;
    setTimeout(() => URL.revokeObjectURL(url), 10 * 60 * 1000);
  } catch (e) {
    tab?.close();
    throw e;
  }
}

/**
 * Upload one file with progress. onProgress(fraction 0..1) while sending; resolves with the JSON reply.
 * Returns { promise, cancel }. Large files (up to 1 GB) can take minutes, so the caller shows a bar.
 */
export function uploadWithProgress<T = Json>(path: string, field: string, file: File,
  onProgress: (fraction: number) => void): { promise: Promise<T>; cancel: () => void } {
  const xhr = new XMLHttpRequest();
  const promise = new Promise<T>((resolve, reject) => {
    xhr.open("POST", `/api${path}`);
    if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress(e.loaded / e.total); };
    xhr.upload.onload = () => onProgress(1);
    xhr.onload = () => {
      let data: { detail?: unknown } = {};
      try { data = JSON.parse(xhr.responseText); } catch { /* not JSON */ }
      if (xhr.status >= 200 && xhr.status < 300) return resolve(data as T);
      if (xhr.status === 401 && token) { setToken(""); onExpired(); }
      reject(new Error(errorText(data.detail,
        xhr.status === 413 ? "The file is too large for the server." : `Upload failed (${xhr.status})`, false)));
    };
    xhr.onerror = () => reject(new Error("Cannot reach the server. Check your connection; nothing was saved."));
    xhr.onabort = () => reject(new Error("Upload cancelled."));
    const form = new FormData();
    form.append(field, file);
    xhr.send(form);
  });
  return { promise, cancel: () => xhr.abort() };
}

type Position = { latitude: number; longitude: number; accuracy: number };

/** One reading from the browser; rejects with the browser's GeolocationPositionError. */
const readPosition = (options: PositionOptions) => new Promise<Position>((resolve, reject) =>
  navigator.geolocation.getCurrentPosition(
    (p) => resolve({ latitude: p.coords.latitude, longitude: p.coords.longitude, accuracy: Math.round(p.coords.accuracy * 10) / 10 }),
    reject, options));

/** Read the phone's GPS once. Resolves with degrees and accuracy in metres; rejects with a plain message. */
export async function currentPosition(timeoutMs = 20000): Promise<Position> {
  if (!("geolocation" in navigator)) throw new Error("This device or browser cannot share its location. Continue without it.");
  // Browsers share the location only with secure pages: https:// addresses, or localhost on the same device.
  // A phone opening http://192.168.x.x (python run.py --lan) is refused without even asking.
  if (!window.isSecureContext)
    throw new Error(`Location cannot be read on this address (${location.host}): phones share their location only with secure https:// addresses. `
      + "Open the app at its https:// address (for example the online address), or continue without location.");
  try {
    return await readPosition({ enableHighAccuracy: true, timeout: timeoutMs, maximumAge: 0 });
  } catch (first) {
    const e = first as GeolocationPositionError;
    if (e.code === e.PERMISSION_DENIED)
      throw new Error("Location is blocked for this site. Tap the lock or ⓘ icon next to the address → Permissions → Location → Allow, "
        + "and check that the phone's Location is switched on. Then press the button again, or continue without it.");
    // No precise GPS fix in time (indoors, weak signal) or no GPS chip (laptops): take a quicker, rougher reading.
    try {
      return await readPosition({ enableHighAccuracy: false, timeout: 15000, maximumAge: 5 * 60 * 1000 });
    } catch {
      throw new Error(e.code === e.TIMEOUT ? "No GPS fix yet. Check that the phone's Location is on, move to an open place and try again, or continue without it."
        : "The location could not be read. Check that the phone's Location is on and try again, or continue without it.");
    }
  }
}

/**
 * Give this device to a field worker: sign the researcher out here (so the field worker cannot open the researcher
 * screens), then open the sign-in screen with their username filled in. The researcher's other devices stay signed in.
 * To take the device back, the field worker signs out and the researcher signs in again.
 */
export async function handOverDevice(username = ""): Promise<void> {
  clearSurveyBackups();
  if (token) await fetch("/api/auth/logout", { method: "POST", headers: { Authorization: `Bearer ${token}` } }).catch(() => {});
  await fieldLogout();
  setToken("");
  setFieldWorker("");
  localStorage.removeItem("fieldUser");
  if (username) localStorage.setItem("handOver", username);
  else localStorage.removeItem("handOver");
  location.hash = "field";
  location.reload();
}
