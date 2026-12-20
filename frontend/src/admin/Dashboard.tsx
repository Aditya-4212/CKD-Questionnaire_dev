import { useState } from "react";
import type { Json } from "../types";
import { post } from "../shared/api";
import { Button, Card, Loading, Notice, PageHeader, useAction, useData } from "../shared/ui";

/* Survey operations at a glance: what needs doing, headline numbers, collection over time, where responses come
   from, field worker activity and recent activity. Uploading documents is on the Documents page. */

const SERIES = "#257de0"; // one series per chart: a single hue (categorical slot 1), so no legend is needed
const DAY = 24 * 60 * 60 * 1000;

const localDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
const dayLabel = (d: Date) => d.toLocaleDateString(undefined, { day: "numeric", month: "short" });
const fmt = (n: number) => n.toLocaleString();
function ago(iso: string | null) {
  if (!iso) return "never";
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  if (s < 7 * 86400) return `${Math.floor(s / 86400)} d ago`;
  return new Date(iso).toLocaleDateString();
}

/** One headline number with a short line of context under it. */
function Stat({ label, value, note, href }: { label: string; value: string; note?: string; href?: string }) {
  const body = (
    <>
      <div className="text-sm text-slate-600">{label}</div>
      <div className="mt-1 text-3xl font-semibold tracking-tight text-slate-900">{value}</div>
      {note && <div className="mt-1 text-xs text-slate-500">{note}</div>}
    </>
  );
  const cls = "block rounded-xl border border-slate-200 bg-white p-4 shadow-sm";
  return href ? <a href={href} className={`${cls} hover:border-blue-300`}>{body}</a> : <div className={cls}>{body}</div>;
}

/** Submitted responses per local day, last 30 days: columns with a hover tooltip, and a table view. */
function PerDay({ times }: { times: string[] }) {
  const [hover, setHover] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  const today = localDay(new Date());
  const days = Array.from({ length: 30 }, (_, i) => new Date(today.getTime() - (29 - i) * DAY));
  const counts = days.map(() => 0);
  for (const t of times) {
    const i = Math.round((localDay(new Date(t)).getTime() - days[0].getTime()) / DAY);
    if (i >= 0 && i < 30) counts[i] += 1;
  }
  const total = counts.reduce((a, b) => a + b, 0);
  const max = Math.max(...counts, 1);
  const step = max <= 5 ? 1 : max <= 10 ? 2 : max <= 25 ? 5 : max <= 50 ? 10 : Math.ceil(max / 5 / 10) * 10;
  const top = Math.ceil(max / step) * step;
  const ticks = Array.from({ length: top / step + 1 }, (_, i) => i * step);
  const W = 720, H = 200, L = 32, B = 24, plotW = W - L - 8, plotH = H - B - 8;
  const band = plotW / 30, bar = Math.min(18, band - 4);
  const y = (v: number) => 8 + plotH - (v / top) * plotH;
  return (
    <Card title="Responses per day" actions={<Button kind="plain" className="!py-1 text-xs" onClick={() => setTable(!table)}>{table ? "Show chart" : "Show table"}</Button>}>
      <p className="-mt-1 mb-2 text-sm text-slate-600">Submitted in the last 30 days: <b className="text-slate-900">{fmt(total)}</b></p>
      {table ? (
        <div className="max-h-64 overflow-y-auto">
          <table className="w-full text-sm">
            <thead><tr className="text-left text-slate-500"><th className="py-1">Day</th><th className="py-1 text-right">Responses</th></tr></thead>
            <tbody>{[...days].reverse().map((d, i) => <tr key={i} className="border-t border-slate-100"><td className="py-1">{dayLabel(d)}</td><td className="py-1 text-right tabular-nums">{counts[29 - i]}</td></tr>)}</tbody>
          </table>
        </div>
      ) : (
        <div className="relative">
          <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label={`Responses per day for the last 30 days, ${total} in total`}
            onMouseLeave={() => setHover(null)}>
            {ticks.map((t) => (
              <g key={t}>
                <line x1={L} x2={W - 8} y1={y(t)} y2={y(t)} stroke="#e5e7eb" strokeWidth="1" />
                <text x={L - 6} y={y(t) + 4} textAnchor="end" fontSize="11" fill="#6b7280">{t}</text>
              </g>
            ))}
            {counts.map((c, i) => {
              const x = L + i * band + (band - bar) / 2, h = y(0) - y(c), r = Math.min(4, h / 2);
              return (
                <g key={i} onMouseEnter={() => setHover(i)}>
                  <rect x={L + i * band} y={8} width={band} height={plotH} fill="transparent" />
                  {c > 0 && <path d={`M${x},${y(0)} V${y(c) + r} Q${x},${y(c)} ${x + r},${y(c)} H${x + bar - r} Q${x + bar},${y(c)} ${x + bar},${y(c) + r} V${y(0)} Z`}
                    fill={SERIES} opacity={hover === null || hover === i ? 1 : 0.55} />}
                </g>
              );
            })}
            {[0, 7, 14, 21, 29].map((i) => (
              <text key={i} x={L + i * band + band / 2} y={H - 6} textAnchor="middle" fontSize="11" fill="#6b7280">{dayLabel(days[i])}</text>
            ))}
          </svg>
          {hover !== null && (
            <div className="pointer-events-none absolute top-0 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs shadow-md"
              style={{ left: `${((L + hover * band + band / 2) / W) * 100}%`,
                transform: hover > 24 ? "translateX(-100%)" : hover < 4 ? "none" : "translateX(-50%)" }}>
              <div className="text-slate-500">{dayLabel(days[hover])}</div>
              <div className="font-semibold text-slate-900">{counts[hover]} {counts[hover] === 1 ? "response" : "responses"}</div>
            </div>
          )}
          {total === 0 && <p className="absolute inset-0 flex items-center justify-center text-sm text-slate-500">No responses in the last 30 days yet.</p>}
        </div>
      )}
    </Card>
  );
}

/** Horizontal bars of one breakdown (single series), value at the bar tip, share in the tooltip. */
function Breakdown({ title, rows, href }: { title: string; rows: [string, number][]; href: string }) {
  const total = rows.reduce((a, [, n]) => a + n, 0);
  const max = Math.max(...rows.map(([, n]) => n), 1);
  return (
    <Card title={title} actions={<a href={href} className="text-xs text-blue-700 hover:underline">Details</a>}>
      {rows.length === 0 ? <p className="text-sm text-slate-500">No responses yet.</p> : (
        <ul className="space-y-2.5">
          {rows.map(([name, n]) => (
            <li key={name} className="text-sm" title={`${name}: ${n} (${Math.round((n / total) * 100)}%)`}>
              <div className="mb-1 flex justify-between gap-2"><span className="truncate text-slate-700">{name}</span>
                <span className="tabular-nums text-slate-500">{Math.round((n / total) * 100)}%</span></div>
              <div className="flex items-center gap-2">
                <div className="h-3 rounded-r" style={{ width: `${Math.max((n / max) * 85, 1.5)}%`, background: SERIES }} />
                <span className="text-xs font-medium tabular-nums text-slate-900">{fmt(n)}</span>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export default function Dashboard() {
  const counts = useData("/admin/dashboard");
  const overview = useData("/admin/dashboard/overview");
  const { message, busy, run } = useAction();
  const [models, setModels] = useState<string[]>([]);
  if (!counts.data || !overview.data) return <Loading error={counts.error || overview.error} />;
  const d: Json = counts.data, o: Json = overview.data;

  const startToday = localDay(new Date()).getTime();
  const today = o.recent_submissions.filter((t: string) => new Date(t).getTime() >= startToday).length;
  const consentTotal = o.consent_given + o.consent_declined;
  const todo: [number, string, string][] = ([
    [d.documents_working, "documents being read or generating", "#documents"],
    [d.evidence_unchecked, "source pages to check", "#evidence"],
    [d.variables_pending, "variables to approve", "#variables"],
    [d.questions_blocked, "questions to review", "#questions"],
    [d.questionnaires_ready, "questionnaires with changes to publish", "#questionnaires"],
    [d.surveys_draft, "interviews in progress", "#responses"],
  ] as [number, string, string][]).filter(([n]) => n > 0);
  const test = () => run("test", async () => {
    const result = await post("/admin/gemini/test");
    setModels(result.available);
    return result;
  }, (r) => `Connected. Model ${r.model} replied: ${r.reply}`);

  return (
    <>
      <PageHeader title="Dashboard" actions={<Button kind="plain" onClick={() => { counts.reload(); overview.reload(); }}>Refresh</Button>}>
        Survey collection at a glance. Upload documents on the <a href="#documents" className="text-blue-700 hover:underline">Documents</a> page.
      </PageHeader>

      <Card title="To do">
        {todo.length === 0 ? <p className="text-sm text-slate-600">✓ Nothing waiting. Everything is reviewed and published.</p> : (
          <ul className="flex flex-wrap gap-2">
            {todo.map(([n, label, href]) => (
              <li key={href}><a href={href} className="flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-1.5 text-sm text-amber-900 hover:border-amber-400">
                <b className="tabular-nums">{fmt(n)}</b> {label} →</a></li>
            ))}
          </ul>
        )}
      </Card>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Stat label="Responses submitted" value={fmt(o.submitted)} note={`${fmt(o.submitted_last_7_days)} in the last 7 days`} href="#responses" />
        <Stat label="Submitted today" value={fmt(today)} note="since midnight" href="#responses" />
        <Stat label="Interviews in progress" value={fmt(o.in_progress)} note="saved, not yet submitted" href="#responses" />
        <Stat label="Consent rate" value={consentTotal ? `${Math.round((o.consent_given / consentTotal) * 100)}%` : "–"}
          note={consentTotal ? `${fmt(o.consent_declined)} declined of ${fmt(consentTotal)}` : "no consents recorded yet"} />
        <Stat label="Field workers active" value={`${fmt(o.field_workers_active_7_days)} / ${fmt(o.field_workers)}`} note="submitted in the last 7 days" href="#fieldwork" />
        <Stat label="Live questionnaires" value={fmt(o.questionnaires_live)} note={`${fmt(o.public_links)} active participant ${o.public_links === 1 ? "link" : "links"}`} href="#questionnaires" />
      </div>

      <div className="grid gap-4 xl:grid-cols-3">
        <div className="xl:col-span-2"><PerDay times={o.recent_submissions} /></div>
        <Card title="Recent activity">
          {o.activity.length === 0 ? <p className="text-sm text-slate-500">Nothing yet.</p> : (
            <ul className="space-y-2.5">
              {o.activity.map((e: Json, i: number) => (
                <li key={i} className="flex gap-2.5 text-sm">
                  <span className={`mt-1.5 size-2 shrink-0 rounded-full ${e.kind === "response" ? "bg-blue-600" : e.kind === "published" ? "bg-emerald-600" : "bg-slate-400"}`} aria-hidden />
                  <span className="min-w-0 flex-1"><span className="block text-slate-900">{e.text}</span>
                    <span className="block truncate text-xs text-slate-500">{e.detail} · {ago(e.at)}</span></span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Breakdown title="Responses by channel" rows={o.by_channel} href="#responses" />
        <Breakdown title="Responses by area type" rows={o.by_area} href="#analysis" />
        <Breakdown title="Responses by questionnaire" rows={o.by_questionnaire} href="#analysis" />
      </div>

      <Card title="Field workers" actions={<a href="#fieldwork" className="text-xs text-blue-700 hover:underline">Manage</a>}>
        {o.workers.length === 0 ? <p className="text-sm text-slate-500">No field workers yet. Add them on Fieldwork &amp; links.</p> : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[560px] text-sm">
              <thead><tr className="text-left text-slate-500">
                <th className="py-1.5 font-medium">Field worker</th><th className="py-1.5 text-right font-medium">Last 7 days</th>
                <th className="py-1.5 text-right font-medium">Submitted</th><th className="py-1.5 text-right font-medium">In progress</th>
                <th className="py-1.5 text-right font-medium">Declined</th><th className="py-1.5 pl-4 font-medium">Last submission</th>
              </tr></thead>
              <tbody>
                {o.workers.map((w: Json) => (
                  <tr key={w.username} className="border-t border-slate-100">
                    <td className="py-1.5">{w.name} {!w.active && <span className="ml-1 rounded-full bg-slate-100 px-2 text-xs text-slate-600">switched off</span>}</td>
                    <td className="py-1.5 text-right font-semibold tabular-nums">{w.last_7_days}</td>
                    <td className="py-1.5 text-right tabular-nums">{w.submitted}</td>
                    <td className="py-1.5 text-right tabular-nums">{w.in_progress}</td>
                    <td className="py-1.5 text-right tabular-nums">{w.declined}</td>
                    <td className="py-1.5 pl-4 text-slate-600">{ago(w.last_submission)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card title="Gemini API key" actions={<Button kind="plain" onClick={test} busy={busy} disabled={!d.gemini_key_present}>Test API key</Button>}>
        <p className="text-sm">
          {d.gemini_key_present
            ? <>Key found · model <code>{d.gemini_model}</code></>
            : <>No key yet. Add <code>GEMINI_API_KEY</code> to <code>backend/.env</code>, then reload this page.</>}
        </p>
        <Notice message={message} />
        {models.length > 0 && <p className="mt-2 text-xs text-slate-500">Models your key can use: {models.join(", ")}</p>}
      </Card>
    </>
  );
}

