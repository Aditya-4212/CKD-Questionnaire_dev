import { useEffect, useState } from "react";
import { InstallApp } from "./shared/InstallApp";
import type { FormEvent, ReactNode } from "react";
import type { AuthStatus, User } from "./types";
import { api, clearSurveyBackups, handOverDevice, hasToken, post, setExpiredHandler, setToken } from "./shared/api";
import { Button, Card, Field, Loading, Menu, Modal, Notice, useAction } from "./shared/ui";
import { PasswordInput } from "./shared/password";
import { resetJobs, uploadsInFlight } from "./shared/jobs";
import AdminPortal from "./admin/AdminPortal";
import FieldPortal from "./field/FieldPortal";
import PublicSurvey from "./field/PublicSurvey";

// "#field" opens the field worker app; every other address opens the main app (Dashboard first).
const view = () => (location.hash.replace(/^#/, "").split(/[/?]/)[0] === "field" ? "field" : "main");

function AuthForm({ setup, onDone }: { setup?: boolean; onDone: (user: User) => void }) {
  // "Hand this device to …": the researcher signed out here and named the field worker who signs in next.
  const handedTo = localStorage.getItem("handOver") || "";
  const [form, setForm] = useState({ username: handedTo, password: "", full_name: "" });
  const { message, busy, run } = useAction();
  const set = (key: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    run("auth", async () => {
      if (setup) await post("/auth/setup", form);
      const { token, user } = await post<{ token: string; user: User }>("/auth/login", form);
      setToken(token);
      resetJobs();  // nothing from the previous person on this device
      localStorage.removeItem("handOver");
      onDone(user);
    });
  };

  return (
    <main className="mx-auto mt-12 max-w-sm px-4">
      <h1 className="mb-1 text-center text-2xl font-bold text-blue-800">Research Questionnaires</h1>
      <p className="mb-4 text-center text-sm text-slate-600">
        {setup ? "First run: create the administrator account" : "Researchers and field workers sign in here"}
      </p>
      {handedTo && !setup && (
        <p className="mb-3 rounded-lg border border-blue-200 bg-blue-50 p-3 text-sm text-blue-950">
          This device has been handed to <b>{handedTo}</b>. Sign in with your password to collect interviews.
          When you finish, choose <b>Log out</b> to give it back.
        </p>
      )}
      <Card>
        <form onSubmit={submit} className="space-y-3">
          <Field label="Username">
            <input value={form.username} onChange={set("username")} autoCapitalize="none" autoComplete="username" required />
          </Field>
          {setup && (
            <Field label="Full name">
              <input value={form.full_name} onChange={set("full_name")} />
            </Field>
          )}
          <Field label={setup ? "Password (at least 8 characters)" : "Password"}>
            <input type="password" value={form.password} onChange={set("password")}
              autoComplete={setup ? "new-password" : "current-password"} required />
          </Field>
          <Notice message={message} />
          <Button type="submit" className="w-full" busy={busy}>{setup ? "Create account" : "Log in"}</Button>
        </form>
      </Card>
      <div className="mt-4 flex justify-center"><InstallApp light /></div>
    </main>
  );
}

/** Top bar shared by both portals. No page navigation here: the Admin portal's pages are in its left sidebar.
 *  In the Field portal (which has no sidebar) it carries one button back to the Admin portal. */
/** Top bar of the main app and the field worker app. */
export function TopBar({ right, loginRequired, title = "Research Questionnaires", home = true }:
  { right?: ReactNode; loginRequired?: boolean; title?: string; home?: boolean }) {
  // The logo opens the Dashboard only where the admin screens can be opened; in the Field portal it is plain.
  const Brand = home ? "a" : "span";
  return (
    <header className="sticky top-0 z-30 bg-blue-900 text-white shadow">
      <div className="flex items-center gap-3 px-4 py-2.5">
        <Brand {...(home ? { href: "#dashboard" } : {})} className="flex items-center gap-2 font-semibold whitespace-nowrap">
          <img src="/logo.png" alt="Sri Sathya Sai Institute of Higher Learning logo" className="size-9 rounded-full bg-white p-0.5" />
          <span className="hidden sm:inline">{title}</span>
        </Brand>
        <span className="flex-1" />
        {!loginRequired && (
          <span className="hidden rounded-full bg-amber-300/90 px-2.5 py-0.5 text-xs font-medium text-amber-950 md:inline"
            title="Anyone who can open this address can use the researcher screens. Do not share it on a network while login is removed.">
            Researcher login off
          </span>
        )}
        <InstallApp />
        {right}
      </div>
    </header>
  );
}

/** Change your own password (signs your other devices out). */
function PasswordDialog({ onClose }: { onClose: () => void }) {
  const [form, setForm] = useState({ current: "", next: "", again: "" });
  const { message, busy, run } = useAction();
  const [done, setDone] = useState(false);
  const save = (e: FormEvent) => {
    e.preventDefault();
    run("pw", async () => {
      if (form.next !== form.again) throw new Error("The two new passwords are different.");
      await post("/auth/password", { current_password: form.current, new_password: form.next });
      setDone(true);
    });
  };
  return (
    <Modal title="Change your password" onClose={onClose}>
      {done ? (
        <div className="space-y-3">
          <Notice message={{ text: "Password changed. Your other signed-in devices have been signed out." }} />
          <Button onClick={onClose}>Close</Button>
        </div>
      ) : (
        <form onSubmit={save} className="space-y-3">
          <Field label="Current password"><input type="password" value={form.current} onChange={(e) => setForm({ ...form, current: e.target.value })} autoComplete="current-password" required /></Field>
          <PasswordInput label="New password (8+ characters)" value={form.next} onChange={(next) => setForm({ ...form, next, again: form.again })} />
          <Field label="New password again"><input type="password" value={form.again} onChange={(e) => setForm({ ...form, again: e.target.value })} autoComplete="new-password" required minLength={8} /></Field>
          <Notice message={message} />
          <Button type="submit" busy={busy === "pw"}>Change password</Button>
        </form>
      )}
    </Modal>
  );
}

// Shown in the Field portal only while an administrator is signed in on this device (never to field workers).
const backToApp = (
  <a href="#dashboard" className="rounded-lg border border-white/30 px-3 py-1.5 text-sm whitespace-nowrap hover:bg-white/10">← Admin</a>
);

/** Each setState replaces the whole state (fields left out become undefined), as in earlier versions. */
interface AppState {
  loading?: boolean;
  user?: User | null;
  setup?: boolean;
  error?: string;
  loginRequired?: boolean;
  fieldLogin?: boolean;
}

export default function App() {
  const publicMatch = window.location.pathname.match(/^\/survey\/([^/]+)\/?$/);
  const [state, setState] = useState<AppState>({ loading: true, user: null, setup: false, error: "", loginRequired: true });
  const [mode, setMode] = useState(view);
  const [passwordOpen, setPasswordOpen] = useState(false);
  useEffect(() => {
    const change = () => setMode(view());
    addEventListener("hashchange", change);
    return () => removeEventListener("hashchange", change);
  }, []);

  const start = async () => {
    try {
      const status = await api<AuthStatus>("/auth/status");
      if (!status.login_required) return setState({ loginRequired: false, fieldLogin: status.field_login_required });
      if (hasToken()) {
        try {
          return setState({ user: await api<User>("/auth/me"), loginRequired: true });
        } catch {
          setToken("");
        }
      }
      setState({ user: null, setup: status.needs_setup, loginRequired: true });
    } catch (e) {
      setState({ loading: true, error: e instanceof Error ? e.message : String(e) });
    }
  };

  useEffect(() => {
    setExpiredHandler(() => setState((s) => ({ ...s, user: null })));
    if (!publicMatch) start();
  }, []);

  if (publicMatch) return <PublicSurvey token={decodeURIComponent(publicMatch[1])} />;
  if (state.loading) return <main className="p-6"><Loading error={state.error} /></main>;

  // Researcher login switched off: the study screens open straight away; field workers still sign in.
  if (!state.loginRequired) {
    const openField = () => { location.hash = "field"; };
    if (mode === "field")
      return <FieldPortal loginRequired={false} fieldLogin={state.fieldLogin} topBar={(right?: ReactNode) => <TopBar title="Field worker app" home={false} right={<>{right}</>} />} />;
    return <AdminPortal loginRequired={false} onOpenField={openField} topBar={(right?: ReactNode) => <TopBar right={right} />} />;
  }

  if (!state.user) return <AuthForm setup={state.setup} onDone={(user: User) => setState({ user, loginRequired: true })} />;

  const uploadWarning = () => (uploadsInFlight() ? `\n\n${uploadsInFlight()} upload(s) still running will stop.` : "");
  const logout = async () => {
    if (uploadsInFlight() && !confirm(`Log out?${uploadWarning()}`)) return;
    await post("/auth/logout").catch(() => {});
    clearSurveyBackups();
    resetJobs();
    setToken("");
    location.hash = "";
    setState({ user: null, loginRequired: true });
  };
  const user = state.user;
  const isAdmin = user.role === "admin";
  const handOver = () => confirm("Hand this device to a field worker?\n\nYou will be signed out of the researcher screens on this device, so they cannot be opened. "
    + "The field worker then signs in with their own password. To take the device back, they log out and you sign in again." + uploadWarning()) && handOverDevice();
  const logoutButton = (
    <span className="text-slate-900">
      <Menu label={user.full_name || user.username} items={[
        { label: "Change my password", onClick: () => setPasswordOpen(true) },
        { label: "Hand this device to a field worker", onClick: handOver, hidden: !isAdmin },
        { label: `Log out ${user.username}`, onClick: logout },
      ]} />
    </span>
  );
  const dialog = passwordOpen && <PasswordDialog onClose={() => setPasswordOpen(false)} />;
  if (!isAdmin)
    return <>{dialog}<FieldPortal loginRequired user={user} topBar={() => <TopBar loginRequired title="Field worker app" home={false} right={logoutButton} />} /></>;
  if (mode === "field")
    // The researcher stays signed in; a field worker signs in to the Field portal on its own (their interviews are theirs).
    return <>{dialog}<FieldPortal loginRequired={false} fieldLogin topBar={(right?: ReactNode) => <TopBar loginRequired title="Field worker app" right={<>{backToApp}{right}{logoutButton}</>} />} /></>;
  return <>{dialog}<AdminPortal loginRequired onOpenField={() => { location.hash = "field"; }}
    topBar={(right?: ReactNode) => <TopBar loginRequired right={<>{right}{logoutButton}</>} />} /></>;
}
