import type { PageProps } from "../types";
import History from "./History";
import Processing from "./Processing";

/** One page for the AI's work: "Processing steps" (every upload and generation, step by step) and
 *  "Generation history" (every suggested question, kept or not). "#history" opens the second tab. */
export default function Activity(props: PageProps) {
  const history = props.params?.tab === "history";
  const tab = (href: string, label: string, active: boolean) => (
    <a href={href} role="tab" aria-selected={active}
      className={`rounded-md px-3 py-1.5 text-sm font-medium ${active ? "bg-white text-blue-800 shadow-sm" : "text-slate-600 hover:text-slate-900"}`}>{label}</a>
  );
  return (
    <>
      <div role="tablist" className="inline-flex flex-wrap gap-1 rounded-lg bg-slate-100 p-1">
        {tab("#processing", "Processing steps", !history)}
        {tab("#history", "Generation history", history)}
      </div>
      {history ? <History {...props} /> : <Processing {...props} />}
    </>
  );
}
