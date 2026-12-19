import { useEffect, useState } from "react";
import type { Json, PageProps } from "../types";
import { api, download, openHtml } from "../shared/api";
import { Button, Card, Empty, Field, Loading, Notice, PageHeader, PercentBar, Stat, useAction, useData } from "../shared/ui";

const TABS = [["overview", "Overview"], ["questions", "Questions"], ["compare", "Compare groups"], ["relate", "Relationships"], ["tables", "Tables & export"]];
const FACTORS = [["setting", "Area type"], ["respondent_group", "Respondent group"], ["language", "Language"],
  ["collection", "Link or field worker"], ["field_worker", "Field worker"]];
const AREA: Record<string, Json> = { rural: "Rural", urban: "Urban", tribal: "Tribal", not_recorded: "Not recorded" };
const TABLES: [key: string, title: string, keys: string[]][] = [
  ["variable_summary", "Yes/No answers by variable", ["domain", "variable"]],
  ["domain_summary", "By domain", ["domain"]],
  ["variable_by_group", "By respondent group", ["variable", "respondent_group"]],
  ["variable_by_setting", "By area type", ["variable", "setting"]],
  ["variable_by_language", "By language", ["variable", "language"]],
  ["question_summary", "By question", ["question_code", "question", "respondent_group"]],
];
const NUMBERS = [["yes", "Yes"], ["no", "No"], ["dont_know", "Don't know"], ["not_applicable", "N/A"],
  ["answered_yes_no", "n"], ["yes_percent", "Yes %"], ["favourable_percent", "Favourable %"],
  ["favourable_ci_low", "95% CI low"], ["favourable_ci_high", "95% CI high"]];

const fmtP = (p: Json) => (p == null ? "–" : p < 0.001 ? "<0.001" : p.toFixed(3));
const levelName = (factor: Json, level: Json, meta: Json) => (factor === "setting" ? AREA[level] || level : factor === "respondent_group" ? meta.groups[level] || level
  : factor === "language" ? meta.languages[level]?.name || level : level);
const ci = (low: Json, high: Json) => (low == null ? "" : `${Math.round(low)}–${Math.round(high)}%`);

function Table({ rows, columns, meta }: { rows: Json; columns: Json; meta: Json }) {
  if (!rows.length) return <Empty>No data.</Empty>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead><tr className="border-b">{columns.map(([k, label]: Json) => <th key={k} className="p-2 whitespace-nowrap">{label}</th>)}</tr></thead>
        <tbody>
          {rows.map((row: Json, i: Json) => (
            <tr key={i} className="border-b border-slate-100 align-top">
              {columns.map(([k]: Json) => <td key={k} className="p-2">{k === "respondent_group" ? meta.groups[row[k]] || row[k] : k === "setting" ? AREA[row[k]] || row[k] : row[k] ?? "–"}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Significance({ row }: { row: Json }) {
  if (row.p == null) return <span className="text-xs text-slate-400">not tested</span>;
  return row.significant
    ? <span className="rounded-full bg-blue-100 px-2 py-0.5 text-xs font-semibold text-blue-900">different</span>
    : <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-600">no clear difference</span>;
}

function Overview({ data, meta }: { data: Json; meta: Json }) {
  const usable = data.variable_summary.filter((r: Json) => r.favourable_percent != null).sort((a: Json, b: Json) => a.favourable_percent - b.favourable_percent);
  return (
    <>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat value={data.surveys} label="Submitted surveys" />
        <Stat value={data.first_day ? (data.first_day === data.last_day ? data.first_day : `${data.first_day} → ${data.last_day}`) : "–"} label="Collected" />
        <Stat value={Object.keys(data.by_setting).length} label="Area types" />
        <Stat value={data.variable_summary.length} label="Variables with Yes/No answers" />
      </div>
      <Card title="Who answered">
        <div className="grid gap-4 sm:grid-cols-3 text-sm">
          {[["Area type", data.by_setting, (k: Json) => AREA[k] || k], ["Respondent group", data.by_group, (k: Json) => meta.groups[k] || k],
            ["Collected by", data.by_collection, (k: Json) => k]].map(([title, counts, name]) => (
            <div key={title}>
              <p className="mb-1 font-medium text-slate-500">{title}</p>
              <ul className="space-y-1">{Object.entries<Json>(counts).map(([k, v]) => <li key={k} className="flex justify-between gap-2"><span>{name(k)}</span><b>{v}</b></li>)}</ul>
            </div>
          ))}
        </div>
      </Card>
      <Card title="Favourable answers by variable">
        <p className="mb-3 text-xs text-slate-600">Share of Yes/No answers that are favourable, lowest first, with the 95% confidence range. Don't know and N/A are left out.</p>
        {!usable.length ? <Empty>No Yes/No answers yet.</Empty> : (
          <ul className="space-y-2">
            {usable.map((r: Json) => (
              <li key={`${r.domain}-${r.variable}`} className="grid items-center gap-1 sm:grid-cols-[minmax(0,2fr)_3fr]">
                <span className="min-w-0 text-sm"><b className="break-all">{r.variable}</b>
                  <span className="block text-xs text-slate-500">{r.domain} · n = {r.answered_yes_no} · 95% CI {ci(r.favourable_ci_low, r.favourable_ci_high)}</span></span>
                <PercentBar value={r.favourable_percent} title={`${r.favourable_percent}% (95% CI ${ci(r.favourable_ci_low, r.favourable_ci_high)}), n = ${r.answered_yes_no}`} />
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}

function Questions({ data, meta }: { data: Json; meta: Json }) {
  const choices = new Map();
  (data.choice_summary || []).forEach((r: Json) => {
    const key = `${r.question_code}|${r.respondent_group}`;
    if (!choices.has(key)) choices.set(key, { ...r, answers: [] });
    choices.get(key).answers.push(r);
  });
  return (
    <>
      <Card title="Yes / No questions">
        <Table meta={meta} rows={data.question_summary} columns={[["question_code", "Code"], ["question", "Question"], ["yes", "Yes"], ["no", "No"],
          ["dont_know", "Don't know"], ["answered_yes_no", "n"], ["yes_percent", "Yes %"], ["favourable_ci_low", "CI low"], ["favourable_ci_high", "CI high"]]} />
        <p className="mt-2 text-xs text-slate-500">CI = 95% confidence range of the favourable percentage (Wilson method).</p>
      </Card>
      <Card title="Multiple-choice and rating questions">
        {!choices.size ? <Empty>None yet.</Empty> : (
          <div className="grid gap-4 lg:grid-cols-2">
            {[...choices.values()].map((q) => (
              <div key={`${q.question_code}${q.respondent_group}`} className="rounded-lg border border-slate-200 p-3">
                <p className="text-sm font-medium">{q.question}</p>
                <p className="mb-2 text-xs text-slate-500">{q.question_code}{q.dont_know ? ` · ${q.dont_know} don't know` : ""}</p>
                <ul className="space-y-1.5">
                  {q.answers.map((a: Json) => (
                    <li key={a.answer} className="grid items-center gap-2 text-sm sm:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
                      <span className="min-w-0">{a.answer} <span className="text-xs text-slate-500">({a.count})</span></span>
                      <PercentBar value={a.percent_of_answered} />
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        )}
      </Card>
      <Card title="Number and rating questions">
        <Table meta={meta} rows={data.numeric_summary} columns={[["question_code", "Code"], ["question", "Question"], ["n", "n"], ["mean", "Mean"], ["median", "Median"], ["min", "Min"], ["max", "Max"]]} />
      </Card>
    </>
  );
}

function Compare({ query, meta }: { query: Json; meta: Json }) {
  const [factor, setFactor] = useState("setting");
  const [result, setResult] = useState<Json>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    setResult(null);
    api(`/admin/analysis/compare?factor=${factor}&${query}`).then(setResult).catch((e) => setError(e.message));
  }, [factor, query]);
  const name = (l: Json) => levelName(factor, l, meta);
  return (
    <>
      <Card>
        <div className="flex flex-wrap items-end gap-3">
          <Field label="Compare by"><select className="!w-64" value={factor} onChange={(e) => setFactor(e.target.value)}>{FACTORS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
          {result && result.levels.length > 1 && <p className="pb-2 text-sm text-slate-600">{result.levels.length} groups · <b>{result.significant}</b> of {result.tested} tested questions differ clearly between groups (q &lt; 0.05)</p>}
        </div>
        <details className="mt-3 text-xs text-slate-600">
          <summary className="cursor-pointer">How the tests work</summary>
          <ul className="mt-2 list-disc space-y-1 pl-5">
            <li>Yes/No and multiple-choice answers: chi-square test; Fisher's exact test for a 2×2 table with small numbers. Effect size: Cramér's V (small 0.1, medium 0.3, large 0.5).</li>
            <li>Numbers and ratings: Mann–Whitney U (2 groups) or Kruskal–Wallis (3 or more groups), compared by median.</li>
            <li>q is the p-value adjusted for testing many questions at once (Benjamini–Hochberg). “Different” means q &lt; 0.05.</li>
            <li>Don't know and Not applicable are left out. Results describe the people surveyed, not the whole population.</li>
          </ul>
        </details>
      </Card>
      {!result ? <Loading error={error} /> : result.levels.length < 2 ? <Empty>Only one group with these filters: nothing to compare.</Empty> : (
        <>
          <Card title="Yes / No questions: % answering Yes">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead><tr className="border-b"><th className="p-2">Question</th>{result.levels.map((l: Json) => <th key={l} className="p-2 whitespace-nowrap">{name(l)}</th>)}<th className="p-2">Test</th><th className="p-2">p</th><th className="p-2">q</th><th className="p-2">Effect</th><th className="p-2" /></tr></thead>
                <tbody>
                  {result.yes_no.map((r: Json) => (
                    <tr key={r.question_code} className="border-b border-slate-100 align-top">
                      <td className="p-2"><span className="text-xs text-slate-500">{r.question_code}</span> {r.question}{r.warning && <span className="block text-xs text-amber-700">{r.warning}</span>}</td>
                      {result.levels.map((l: Json) => {
                        const g = r.groups.find((x: Json) => x.level === l);
                        return <td key={l} className="p-2 whitespace-nowrap">{g ? <><b>{g.yes_percent}%</b> <span className="text-xs text-slate-500">n={g.n}</span><span className="block text-xs text-slate-500">{ci(g.ci_low, g.ci_high)}</span></> : "–"}</td>;
                      })}
                      <td className="p-2 text-xs">{r.test || "–"}</td><td className="p-2">{fmtP(r.p)}</td><td className="p-2">{fmtP(r.q)}</td>
                      <td className="p-2 text-xs">{r.cramers_v != null ? `${r.cramers_v} (${r.effect})` : "–"}</td><td className="p-2"><Significance row={r} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
          {result.choice.length > 0 && (
            <Card title="Multiple-choice questions">
              {result.choice.map((r: Json) => (
                <div key={r.question_code} className="mb-4 last:mb-0">
                  <p className="text-sm font-medium">{r.question} <Significance row={r} /></p>
                  <p className="text-xs text-slate-500">{r.test} · p {fmtP(r.p)} · q {fmtP(r.q)}{r.cramers_v != null && ` · V ${r.cramers_v} (${r.effect})`}{r.warning && ` · ${r.warning}`}</p>
                  <div className="mt-1 overflow-x-auto">
                    <table className="text-sm"><thead><tr><th className="p-1.5 text-left" />{r.options.map((o: Json) => <th key={o} className="p-1.5 text-left font-medium">{o}</th>)}</tr></thead>
                      <tbody>{r.groups.map((g: Json) => <tr key={g.level} className="border-t border-slate-100"><td className="p-1.5 font-medium">{name(g.level)}</td>{g.counts.map((c: Json, i: Json) => <td key={i} className="p-1.5">{c} <span className="text-xs text-slate-500">({Math.round((100 * c) / g.n)}%)</span></td>)}</tr>)}</tbody></table>
                  </div>
                </div>
              ))}
            </Card>
          )}
          {result.numeric.length > 0 && (
            <Card title="Number and rating questions: median (mean)">
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead><tr className="border-b"><th className="p-2">Question</th>{result.levels.map((l: Json) => <th key={l} className="p-2">{name(l)}</th>)}<th className="p-2">Test</th><th className="p-2">p</th><th className="p-2">q</th><th className="p-2" /></tr></thead>
                  <tbody>
                    {result.numeric.map((r: Json) => (
                      <tr key={r.question_code} className="border-b border-slate-100">
                        <td className="p-2">{r.question}</td>
                        {result.levels.map((l: Json) => { const g = r.groups.find((x: Json) => x.level === l); return <td key={l} className="p-2 whitespace-nowrap">{g ? <><b>{g.median}</b> <span className="text-xs text-slate-500">({g.mean}) n={g.n}</span></> : "–"}</td>; })}
                        <td className="p-2 text-xs">{r.test || "–"}</td><td className="p-2">{fmtP(r.p)}</td><td className="p-2">{fmtP(r.q)}</td><td className="p-2"><Significance row={r} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          )}
        </>
      )}
    </>
  );
}

function Relate({ data, query }: { data: Json; query: Json }) {
  const qs = data.questions;
  const [a, setA] = useState(qs[0]?.question_code || "");
  const [b, setB] = useState(qs[1]?.question_code || "");
  const [unknown, setUnknown] = useState(false);
  const [result, setResult] = useState<Json>(null);
  const { message, busy, run } = useAction();
  const go = () => run("x", async () => setResult(await api(`/admin/analysis/crosstab?a=${a}&b=${b}&include_unknown=${unknown}&${query}`)));
  useEffect(() => { if (a && b && a !== b) go(); }, [query]);
  if (qs.length < 2) return <Empty>At least two Yes/No, choice or rating questions are needed.</Empty>;
  return (
    <>
      <Card>
        <p className="mb-3 text-sm text-slate-600">Do people who answer one question a certain way answer another differently? For example: are people who know about the test more likely to have had it?</p>
        <div className="grid gap-3 md:grid-cols-2">
          <Field label="First question (rows)"><select value={a} onChange={(e) => setA(e.target.value)}>{qs.map((q: Json) => <option key={q.question_code} value={q.question_code}>{q.question_code} · {q.question}</option>)}</select></Field>
          <Field label="Second question (columns)"><select value={b} onChange={(e) => setB(e.target.value)}>{qs.map((q: Json) => <option key={q.question_code} value={q.question_code}>{q.question_code} · {q.question}</option>)}</select></Field>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-4">
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={unknown} onChange={(e) => setUnknown(e.target.checked)} /> Include Don't know / N/A</label>
          <Button busy={busy === "x"} disabled={a === b} onClick={go}>Compare</Button>
          {a === b && <span className="text-sm text-amber-700">Choose two different questions.</span>}
        </div>
        <Notice message={message} />
      </Card>
      {result && (
        <Card title={`${result.n} people answered both`}>
          {result.n === 0 ? <Empty>No one answered both with these filters.</Empty> : (
            <>
              {result.summary && <p className={`mb-3 rounded-lg p-3 text-sm ${result.significant ? "bg-blue-50 text-blue-900" : "bg-slate-50 text-slate-700"}`}>{result.summary}</p>}
              {result.warning && <p className="mb-3 text-sm text-amber-700">{result.warning}</p>}
              <div className="overflow-x-auto">
                <table className="text-sm">
                  <thead><tr><th className="p-2 text-left text-xs font-normal text-slate-500">{result.a_text} ↓ / {result.b_text} →</th>{result.columns.map((c: Json) => <th key={c} className="p-2 text-left">{c}</th>)}<th className="p-2 text-left text-slate-500">Total</th></tr></thead>
                  <tbody>
                    {result.rows.map((r: Json, i: Json) => (
                      <tr key={r} className="border-t border-slate-100">
                        <td className="p-2 font-medium">{r}</td>
                        {result.counts[i].map((c: Json, j: Json) => <td key={j} className="p-2">{c} <span className="text-xs text-slate-500">({result.row_percent[i][j]}%)</span></td>)}
                        <td className="p-2 text-slate-500">{result.counts[i].reduce((x: Json, y: Json) => x + y, 0)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="mt-2 text-xs text-slate-500">Percentages are across each row. {result.test && `${result.test}${result.statistic != null ? ` = ${result.statistic}, df ${result.df}` : ""}, p ${fmtP(result.p)}.`}</p>
            </>
          )}
        </Card>
      )}
    </>
  );
}

export default function Analysis({ meta }: PageProps) {
  const [tab, setTab] = useState("overview");
  const [f, setF] = useState({ version_id: "", group: "", setting: "", collected: "", date_from: "", date_to: "" });
  const query = new URLSearchParams(Object.entries<Json>(f).filter(([, v]) => v)).toString();
  const { data, error } = useData(`/admin/analytics?${query}`);
  const { message, busy, run } = useAction();
  const [choices, setChoices] = useState<Json>(null);
  if (data && !choices) setChoices({ versions: data.versions, ...data.choices });
  const set = (k: Json) => (e: Json) => setF({ ...f, [k]: e.target.value });
  const filtered = Object.values(f).some(Boolean);

  return (
    <>
      <PageHeader title="Analysis & export" actions={<>
        <Button busy={busy === "x"} onClick={() => run("x", () => download(`/admin/export/excel?${query}`, "survey_data.xlsx"))}>Export Excel</Button>
        <Button kind="plain" busy={busy === "c"} onClick={() => run("c", () => download(`/admin/export/csv?${query}`, "survey_csv.zip"))}>CSV (zip)</Button>
        <Button kind="plain" busy={busy === "r"} onClick={() => run("r", () => openHtml(`/admin/reports/summary.html?${query}`))}>Printable report</Button>
        <Button kind="plain" busy={busy === "g"} onClick={() => run("g", () => download(`/admin/export/geojson?${query}`, "interview_locations.geojson"))}>Locations (GeoJSON)</Button>
      </>}>
        Results from submitted surveys, with confidence ranges and statistical tests. Exports use the same filters.
      </PageHeader>
      <Card>
        <div className="grid gap-2 sm:grid-cols-3 xl:grid-cols-6">
          <Field label="Questionnaire"><select value={f.version_id} onChange={set("version_id")}><option value="">All versions</option>{choices?.versions.map((v: Json) => <option key={v.id} value={v.id}>{v.label}</option>)}</select></Field>
          <Field label="Respondent group"><select value={f.group} onChange={set("group")}><option value="">All</option>{Object.entries<Json>(meta.groups).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
          <Field label="Area type"><select value={f.setting} onChange={set("setting")}><option value="">All</option>{Object.entries<Json>(AREA).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
          <Field label="Collected by"><select value={f.collected} onChange={set("collected")}><option value="">All</option><option value="link">Participant link</option><option value="field">Field workers</option>
            {choices?.collectors.filter((c: Json) => c !== "Public link").map((c: Json) => <option key={c} value={c}>{c}</option>)}</select></Field>
          <Field label="From"><input type="date" value={f.date_from} onChange={set("date_from")} /></Field>
          <Field label="To"><input type="date" value={f.date_to} onChange={set("date_to")} /></Field>
        </div>
        {filtered && <button type="button" className="mt-2 text-sm text-blue-700 hover:underline" onClick={() => setF({ version_id: "", group: "", setting: "", collected: "", date_from: "", date_to: "" })}>Clear filters</button>}
      </Card>
      <div role="tablist" className="flex flex-wrap gap-1 border-b border-slate-200">
        {TABS.map(([k, label]) => (
          <button key={k} role="tab" type="button" aria-selected={tab === k} onClick={() => setTab(k)}
            className={`-mb-px border-b-2 px-3 py-2 text-sm ${tab === k ? "border-blue-700 font-semibold text-blue-800" : "border-transparent text-slate-600 hover:text-slate-900"}`}>{label}</button>
        ))}
      </div>
      <Notice message={message} />
      {!data ? <Loading error={error} /> : data.surveys === 0 ? <Empty>No submitted surveys with these filters.</Empty> : (
        <>
          {tab === "overview" && <Overview data={data} meta={meta} />}
          {tab === "questions" && <Questions data={data} meta={meta} />}
          {tab === "compare" && <Compare query={query} meta={meta} />}
          {tab === "relate" && <Relate key={query} data={data} query={query} />}
          {tab === "tables" && (
            <>
              <p className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm">These figures describe the people surveyed only; they are not population prevalence estimates. For the System Dynamics model use <code>variable_summary → favourable_percent</code>.</p>
              {TABLES.map(([key, title, keys]) => (
                <details key={key} className="rounded-xl border border-slate-200 bg-white p-4" open={key === "variable_summary"}>
                  <summary className="cursor-pointer font-semibold">{title} <span className="text-sm font-normal text-slate-500">({data[key].length} rows)</span></summary>
                  <div className="mt-3"><Table meta={meta} rows={data[key]} columns={[...keys.map((k: Json) => [k, k.replaceAll("_", " ")]), ...NUMBERS]} /></div>
                </details>
              ))}
            </>
          )}
        </>
      )}
    </>
  );
}
