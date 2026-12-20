import { useEffect, useState } from "react";
import { Button, Modal } from "./ui";

/* "Install app": puts the app on the phone's home screen. Android/Chrome gives an install prompt we can open;
   iPhone/iPad Safari has none, so we show the two taps. Hidden once installed (opened from the home screen). */

type PromptEvent = Event & { prompt: () => Promise<void>; userChoice: Promise<{ outcome: string }> };
let deferred: PromptEvent | null = null;
const listeners = new Set<() => void>();
if (typeof window !== "undefined") {
  window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); deferred = e as PromptEvent; listeners.forEach((f) => f()); });
  window.addEventListener("appinstalled", () => { deferred = null; listeners.forEach((f) => f()); });
}

const installed = () => window.matchMedia?.("(display-mode: standalone)").matches || (navigator as { standalone?: boolean }).standalone === true;
const isIos = () => /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);

export function InstallApp({ light = false }: { light?: boolean }) {
  const [, redraw] = useState(0);
  const [help, setHelp] = useState(false);
  useEffect(() => { const f = () => redraw((n) => n + 1); listeners.add(f); return () => { listeners.delete(f); }; }, []);
  if (installed() || (!deferred && !isIos())) return null;
  const install = async () => {
    if (!deferred) return setHelp(true);
    await deferred.prompt();
    await deferred.userChoice;
    deferred = null;
    redraw((n) => n + 1);
  };
  return (
    <>
      <button type="button" onClick={install}
        className={`rounded-lg border px-3 py-1.5 text-sm whitespace-nowrap ${light ? "border-blue-300 text-blue-800 hover:bg-blue-50" : "border-white/30 hover:bg-white/10"}`}>
        Install app</button>
      {help && (
        <Modal title="Install on this iPhone or iPad" onClose={() => setHelp(false)}>
          <ol className="list-decimal space-y-2 p-5 pl-10 text-sm text-slate-800">
            <li>In Safari, tap the <b>Share</b> button (the square with an arrow pointing up).</li>
            <li>Scroll down and tap <b>Add to Home Screen</b>, then <b>Add</b>.</li>
            <li>Open <b>Questionnaires</b> from the home screen. It opens full screen, like an app.</li>
          </ol>
          <div className="px-5 pb-5"><Button onClick={() => setHelp(false)}>OK</Button></div>
        </Modal>
      )}
    </>
  );
}
