import { useState } from "react";
import type { Json } from "../types";
import { getOcr, setOcr } from "./jobs";

/** Tick box beside the upload buttons: read scanned PDF pages with OCR (on unless switched off on this browser). */
export function OcrOption({ meta }: { meta: Json }) {
  const [on, setOn] = useState(getOcr());
  const available = Boolean(meta?.ocr?.available);
  return (
    <label className="flex items-center gap-2 text-sm text-slate-600"
      title={available ? "Pages with no selectable text (scans, photos of pages) are read with OCR while uploading." : ""}>
      <input type="checkbox" checked={on && available} disabled={!available}
        onChange={(e) => { setOn(e.target.checked); setOcr(e.target.checked); }} />
      <span>Read scanned pages (OCR){available ? "" : ": not installed on this computer"}</span>
    </label>
  );
}
