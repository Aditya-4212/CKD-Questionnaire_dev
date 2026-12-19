import { useEffect, useState } from "react";
import { Button, copyText } from "./ui";
import { api } from "./api";

// Short, common words: easy to read aloud and type on a phone. Two words + 4 digits ≈ 28 bits; with 5 tries
// allowed per 5 minutes that is plenty for a field worker account. Avoids look-alike letters and numbers.
const WORDS = ["mango", "river", "lotus", "tiger", "maple", "ocean", "cloud", "pearl", "sunny", "green", "amber", "coral",
  "eagle", "honey", "lemon", "olive", "pepper", "plum", "rose", "stone", "tulip", "water", "zebra", "bamboo", "cedar",
  "daisy", "ember", "fern", "grape", "hill", "iris", "jade", "kite", "lake", "moon", "nest", "orchid", "palm", "quiet",
  "rain", "silver", "spring", "star", "teal", "violet", "wheat", "willow", "yellow", "brook", "candle", "dawn", "field",
  "garden", "harbor", "island", "jasmine", "meadow", "nectar", "pine", "rocket", "saffron", "sky", "summer", "thunder"];

const pick = (n: number) => {
  const a = new Uint32Array(1);
  crypto.getRandomValues(a);
  return a[0] % n;
};

/** A new readable password such as "mango-river-4827". */
export function generatePassword(): string {
  const first = WORDS[pick(WORDS.length)];
  let second = WORDS[pick(WORDS.length)];
  while (second === first) second = WORDS[pick(WORDS.length)];
  return `${first}-${second}-${String(1000 + pick(9000))}`;
}

/** Password box with Generate and Show. Shown in clear after Generate, so it can be read out or copied. */
export function PasswordInput({ value, onChange, label = "Password (8+ characters)", required = true }:
  { value: string; onChange: (v: string) => void; label?: string; required?: boolean }) {
  const [visible, setVisible] = useState(false);
  return (
    <label className="block text-sm">
      <span className="mb-1 block font-medium text-slate-700">{label}</span>
      <span className="flex gap-1.5">
        <input type={visible ? "text" : "password"} value={value} onChange={(e) => onChange(e.target.value)} required={required}
          minLength={8} maxLength={128} autoComplete="new-password" autoCapitalize="none" spellCheck={false} aria-label={label} />
        <Button kind="plain" className="!px-2.5 whitespace-nowrap" onClick={() => { onChange(generatePassword()); setVisible(true); }}>Generate</Button>
        <Button kind="plain" className="!px-2.5" aria-label={visible ? "Hide password" : "Show password"} onClick={() => setVisible(!visible)}>{visible ? "Hide" : "Show"}</Button>
      </span>
    </label>
  );
}

/** The sign-in details to give a field worker, shown once after adding them or resetting their password. */
export function Credentials({ username, password, onClose }: { username: string; password: string; onClose: () => void }) {
  // The address phones use: the server knows it when started with "python run.py --lan" (or CKD_FIELD_URL is set);
  // otherwise this page's own address, unless that is this computer only (127.0.0.1 / localhost).
  const here = `${location.origin}/#field`;
  const onlyHere = ["127.0.0.1", "localhost", "[::1]"].includes(location.hostname);
  const [serverUrl, setServerUrl] = useState("");
  useEffect(() => { api<{ field_url?: string }>("/auth/status").then((s) => setServerUrl(s.field_url || "")).catch(() => {}); }, []);
  const address = serverUrl || here;
  const text = `Field survey app: ${address}\nUsername: ${username}\nPassword: ${password}`;
  const [copied, setCopied] = useState(false);
  return (
    <div role="status" className="mt-3 rounded-xl border border-emerald-300 bg-emerald-50 p-3 text-sm">
      <p className="mb-2 font-semibold text-emerald-950">Give these sign-in details to the field worker</p>
      <dl className="grid grid-cols-[max-content_1fr] gap-x-3 gap-y-1">
        <dt className="text-slate-600">App</dt><dd className="font-mono break-all">{address}</dd>
        <dt className="text-slate-600">Username</dt><dd className="font-mono font-semibold">{username}</dd>
        <dt className="text-slate-600">Password</dt><dd className="font-mono font-semibold">{password}</dd>
      </dl>
      {onlyHere && !serverUrl && (
        <p className="mt-2 text-xs text-amber-800">This address works only on this computer. For phones, start the app with <span className="font-mono">python run.py --lan</span> and give them the "Open on a phone" address it prints.</p>
      )}
      <p className="mt-2 text-xs text-slate-600">The password is shown only now. If it is lost, use Reset password.</p>
      <div className="mt-2 flex gap-2">
        <Button kind="plain" className="!py-1" onClick={async () => { await copyText(text); setCopied(true); }}>{copied ? "Copied" : "Copy details"}</Button>
        <Button kind="plain" className="!py-1" onClick={onClose}>Done</Button>
      </div>
    </div>
  );
}
