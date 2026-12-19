import { useEffect, useMemo, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import type { Json, PageProps } from "../types";
import { api, download } from "../shared/api";
import { Button, Card, Empty, Field, Loading, Notice, PageHeader, Stat, useAction, useData } from "../shared/ui";

const AREA: Record<string, string> = { rural: "Rural", urban: "Urban", tribal: "Tribal", not_recorded: "Not recorded" };
// One hue per area type, readable on the map tiles and for common colour-vision differences.
const COLOUR: Record<string, string> = { rural: "#15803d", urban: "#1d4ed8", tribal: "#b45309", not_recorded: "#64748b" };

/** Text from the server is shown as text in map popups, never run as HTML. */
const esc = (value: unknown): string =>
  String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);

interface Feature {
  geometry: { coordinates: [number, number] };
  properties: Json;
}

/** Where interviews took place (GPS recorded by field workers or ODK Collect), with a distance search. */
export default function MapPage({ meta }: PageProps) {
  const questionnaires = useData("/admin/questionnaires");
  const [filters, setFilters] = useState({ version_id: "", setting: "", group: "" });
  const [features, setFeatures] = useState<Feature[] | null>(null);
  const [summary, setSummary] = useState<Json>(null);
  const [centre, setCentre] = useState<{ latitude: number; longitude: number } | null>(null);
  const [radius, setRadius] = useState(5);
  const [nearby, setNearby] = useState<Json>(null);
  const [error, setError] = useState("");
  const { message, busy, run } = useAction();
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const layer = useRef<L.LayerGroup | null>(null);
  const search = useRef<L.LayerGroup | null>(null);
  const [ready, setReady] = useState(false);

  const query = useMemo(() => new URLSearchParams(Object.entries(filters).filter(([, v]) => v)).toString(), [filters]);

  useEffect(() => {
    setNearby(null);
    Promise.all([api(`/admin/map/geojson?${query}`), api(`/admin/map/summary?${query}`)])
      .then(([fc, s]) => { setFeatures(fc.features); setSummary(s); setError(""); })
      .catch((e: Error) => setError(e.message));
  }, [query]);

  // The map is made once; markers are redrawn when the data changes.
  useEffect(() => {
    if (!box.current || map.current) return;
    const m = L.map(box.current, { center: [16.3, 80.45], zoom: 6, scrollWheelZoom: false });
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(m);
    layer.current = L.layerGroup().addTo(m);
    search.current = L.layerGroup().addTo(m);
    m.on("click", (e: L.LeafletMouseEvent) => setCentre({ latitude: e.latlng.lat, longitude: e.latlng.lng }));
    map.current = m;
    setReady(true);
    return () => { m.remove(); map.current = null; setReady(false); };
  }, [Boolean(questionnaires.data)]);

  useEffect(() => {
    if (!map.current || !layer.current || !features) return;
    layer.current.clearLayers();
    const points: L.LatLngExpression[] = [];
    for (const f of features) {
      const [lon, lat] = f.geometry.coordinates;
      const p = f.properties;
      points.push([lat, lon]);
      L.circleMarker([lat, lon], { radius: 7, color: "#fff", weight: 1.5, fillColor: COLOUR[p.setting] || COLOUR.not_recorded, fillOpacity: 0.9 })
        .bindPopup(`<b>${esc(p.respondent_code)}</b><br>${esc(AREA[p.setting] || p.setting)} · ${esc(meta.groups[p.respondent_group] || p.respondent_group)}`
          + `<br>${esc(p.questionnaire)} (v${esc(p.version)})<br>${esc(p.collected_by)}${p.accuracy_m != null ? ` · ± ${Math.round(p.accuracy_m)} m` : ""}`
          + `<br>${p.submitted_at ? esc(new Date(p.submitted_at).toLocaleString()) : ""}`)
        .on("click", () => setCentre({ latitude: lat, longitude: lon }))  // "interviews near this one"
        .addTo(layer.current);
    }
    if (points.length) map.current.fitBounds(L.latLngBounds(points), { padding: [30, 30], maxZoom: 14 });
  }, [features, meta.groups, ready]);

  useEffect(() => {
    if (!search.current) return;
    search.current.clearLayers();
    if (centre) {
      L.circle([centre.latitude, centre.longitude], { radius: radius * 1000, color: "#7c3aed", weight: 1.5, fillOpacity: 0.06 }).addTo(search.current);
      L.circleMarker([centre.latitude, centre.longitude], { radius: 4, color: "#7c3aed", fillOpacity: 1 }).addTo(search.current);
    }
  }, [centre, radius, ready]);

  const findNearby = () => run("near", async () => {
    if (!centre) throw new Error("Click the map to choose a point first.");
    const extra = query ? `&${query}` : "";
    setNearby(await api(`/admin/map/nearby?latitude=${centre.latitude}&longitude=${centre.longitude}&radius_km=${radius}${extra}`));
  });

  if (!questionnaires.data) return <Loading error={questionnaires.error} />;
  const versions = questionnaires.data.flatMap((q: Json) => q.versions.map((v: Json) => ({ id: v.id, label: `${v.title} (v${v.number})` })));
  const set = (k: keyof typeof filters) => (e: { target: { value: string } }) => setFilters({ ...filters, [k]: e.target.value });

  return (
    <>
      <PageHeader title="Interview map" actions={
        <Button kind="plain" busy={busy === "geo"} onClick={() => run("geo", () => download(`/admin/export/geojson?${query}`, "interview_locations.geojson"))}>Download GeoJSON</Button>
      }>
        Where submitted interviews took place, when the field worker recorded a location (in the app or in ODK Collect).
        Click the map to find interviews near a point. A location can identify a household: share this map only within the study team.
      </PageHeader>
      <Card>
        <div className="grid gap-2 sm:grid-cols-3">
          <Field label="Questionnaire"><select value={filters.version_id} onChange={set("version_id")}><option value="">All</option>{versions.map((v: Json) => <option key={v.id} value={v.id}>{v.label}</option>)}</select></Field>
          <Field label="Area type"><select value={filters.setting} onChange={set("setting")}><option value="">All</option>{Object.entries(AREA).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
          <Field label="Respondent group"><select value={filters.group} onChange={set("group")}><option value="">All</option>{Object.entries<Json>(meta.groups).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
        </div>
      </Card>
      {error && <Notice message={{ text: error, error: true }} />}
      {summary && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Stat value={summary.located} label="interviews with a location" />
          <Stat value={summary.not_located} label="submitted without a location" tone={summary.not_located ? "amber" : "blue"} />
          <Stat value={summary.max_distance_from_centre_km != null ? `${summary.max_distance_from_centre_km} km` : "–"} label="farthest from the centre" />
          <Stat value={summary.median_accuracy_m != null ? `± ${summary.median_accuracy_m} m` : "–"} label="median GPS accuracy" />
        </div>
      )}
      <Card>
        <div ref={box} className="h-[460px] w-full overflow-hidden rounded-lg border border-slate-200" role="application" aria-label="Map of interview locations" />
        <div className="mt-2 flex flex-wrap gap-3 text-xs text-slate-600">
          {Object.entries(AREA).map(([k, v]) => <span key={k} className="flex items-center gap-1"><span className="inline-block size-3 rounded-full" style={{ background: COLOUR[k] }} />{v}</span>)}
          <span className="ml-auto">{summary?.backend === "postgis" ? "Distances computed by PostGIS" : "Distances computed by the app (PostGIS not in use)"}</span>
        </div>
        {features?.length === 0 && <Empty>No interview with a location matches these filters yet.</Empty>}
      </Card>
      <Card title="Interviews near a point">
        <div className="flex flex-wrap items-end gap-2">
          <p className="min-w-48 flex-1 text-sm">{centre ? <>Point: <span className="font-mono">{centre.latitude.toFixed(5)}, {centre.longitude.toFixed(5)}</span></> : "Click the map, or an interview, to choose a point."}</p>
          <Field label="Radius (km)"><input type="number" min={0.1} max={500} step={0.5} value={radius} onChange={(e) => setRadius(Number(e.target.value) || 1)} className="!w-28" /></Field>
          <Button busy={busy === "near"} disabled={!centre} onClick={findNearby}>Find interviews</Button>
        </div>
        <Notice message={message} />
        {nearby && (
          nearby.features.length === 0 ? <Empty>No interview within {nearby.radius_km} km.</Empty> : (
            <div className="mt-3 overflow-x-auto">
              <table className="w-full text-sm">
                <thead><tr className="border-b text-left"><th className="p-2">Respondent</th><th className="p-2">Area</th><th className="p-2">Collected by</th><th className="p-2 text-right">Distance</th></tr></thead>
                <tbody>
                  {nearby.features.map((f: Json) => (
                    <tr key={f.properties.survey_id} className="border-b border-slate-100">
                      <td className="p-2 font-mono">{f.properties.respondent_code}</td>
                      <td className="p-2">{AREA[f.properties.setting] || f.properties.setting}</td>
                      <td className="p-2">{f.properties.collected_by}</td>
                      <td className="p-2 text-right tabular-nums">{f.properties.distance_km.toFixed(2)} km</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        )}
      </Card>
    </>
  );
}
