"""Interview locations: GeoJSON for maps, distance search and an area summary.

On PostgreSQL with PostGIS the distance search runs in the database on a geography column with a spatial index
(surveys.geom, made from latitude/longitude by the database itself). On SQLite, or PostgreSQL without PostGIS, the
same results are computed in Python with the haversine formula, so every feature works on a laptop too.
"""
from __future__ import annotations

import math
from datetime import date

from sqlalchemy import text
from sqlalchemy.orm import Session as DB

from ..models import Survey

EARTH_RADIUS_KM = 6371.0088

GEOM_SQL = (
    "ALTER TABLE surveys ADD COLUMN geom geography(Point, 4326) GENERATED ALWAYS AS ("
    "CASE WHEN latitude IS NULL OR longitude IS NULL THEN NULL "
    "ELSE ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)::geography END) STORED"
)


def ensure_postgis(conn) -> bool:
    """Switch on PostGIS (if the server has it) and add the surveys.geom column and its index. Safe to repeat.
    Returns True when spatial queries can use PostGIS."""
    if conn.dialect.name != "postgresql":
        return False
    try:
        with conn.begin_nested():  # a refusal (no PostGIS on the server, no permission) must not end the transaction
            conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS postgis")
    except Exception:
        pass
    if not conn.exec_driver_sql("SELECT 1 FROM pg_extension WHERE extname = 'postgis'").scalar():
        return False
    has_geom = conn.exec_driver_sql(
        "SELECT 1 FROM information_schema.columns WHERE table_name = 'surveys' AND column_name = 'geom'").scalar()
    if not has_geom:
        conn.exec_driver_sql(GEOM_SQL)
    conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_surveys_geom ON surveys USING GIST (geom)")
    return True


def spatial_backend(db: DB) -> str:
    """'postgis' when the database does the spatial work, else 'python'."""
    bind = db.get_bind()
    if bind.dialect.name != "postgresql":
        return "python"
    ok = db.execute(text(
        "SELECT 1 FROM information_schema.columns WHERE table_name = 'surveys' AND column_name = 'geom'")).scalar()
    return "postgis" if ok else "python"


def check_location(latitude: float | None, longitude: float | None, accuracy: float | None = None) -> None:
    """Both coordinates or neither, inside the valid range. Raises ValueError with a plain message."""
    if (latitude is None) != (longitude is None):
        raise ValueError("Send both latitude and longitude, or neither")
    if latitude is None:
        return
    if not (math.isfinite(latitude) and math.isfinite(longitude)):
        raise ValueError("Location must be a number")
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError("Latitude must be between -90 and 90, longitude between -180 and 180")
    if latitude == 0 and longitude == 0:
        raise ValueError("Location 0, 0 is not a real reading (the GPS had no fix)")
    if accuracy is not None and (not math.isfinite(accuracy) or accuracy < 0):
        raise ValueError("Location accuracy must be zero or more metres")


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def collector(s: Survey) -> str:
    return s.collected_by


def surveys(db: DB, version_id: int | list[int] | None = None, group: str | None = None, setting: str | None = None,
            collected: str | None = None, date_from: str | None = None, date_to: str | None = None,
            located: bool = True) -> list[Survey]:
    """Submitted surveys matching the Analysis page's filters (located=True: only those with a location)."""
    query = db.query(Survey).filter(Survey.status == "submitted")
    if located:
        query = query.filter(Survey.latitude.is_not(None), Survey.longitude.is_not(None))
    if isinstance(version_id, (list, tuple)):
        query = query.filter(Survey.version_id.in_(version_id))
    elif version_id:
        query = query.filter(Survey.version_id == version_id)
    rows = []
    start = date.fromisoformat(date_from) if date_from else None
    end = date.fromisoformat(date_to) if date_to else None
    for s in query.order_by(Survey.id):
        if group and s.respondent.category != group:
            continue
        if setting and s.respondent.setting != setting:
            continue
        who = collector(s)
        if collected == "link" and who != "Public link":
            continue
        if collected == "field" and who == "Public link":
            continue
        if collected and collected not in ("link", "field") and who != collected:
            continue
        day = s.submitted_at.date() if s.submitted_at else None
        if (start and (not day or day < start)) or (end and (not day or day > end)):
            continue
        rows.append(s)
    return rows


def feature(s: Survey, distance_km: float | None = None) -> dict:
    props = {"survey_id": s.id, "respondent_code": s.respondent.code, "respondent_group": s.respondent.category,
             "setting": s.respondent.setting, "questionnaire": s.version.title, "version": s.version.number,
             "language": s.version.language or "en", "collected_by": collector(s),
             "collection_mode": s.collection_mode, "accuracy_m": s.location_accuracy,
             "submitted_at": s.submitted_at.isoformat(timespec="seconds") + "Z" if s.submitted_at else None}
    if distance_km is not None:
        props["distance_km"] = round(distance_km, 3)
    # GeoJSON order is longitude, latitude.
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [s.longitude, s.latitude]},
            "properties": props}


def geojson(rows: list[Survey]) -> dict:
    return {"type": "FeatureCollection", "features": [feature(s) for s in rows]}


def nearby(db: DB, latitude: float, longitude: float, radius_km: float, candidates: list[Survey]) -> list[dict]:
    """Located surveys within radius_km of a point, nearest first, among the given (already filtered) surveys."""
    check_location(latitude, longitude)
    allowed = {s.id: s for s in candidates}
    if not allowed:
        return []
    if spatial_backend(db) == "postgis":
        rows = db.execute(text(
            "SELECT id, ST_Distance(geom, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography) / 1000.0 AS km "
            "FROM surveys WHERE geom IS NOT NULL "
            "AND ST_DWithin(geom, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography, :metres) "
            "ORDER BY km, id"), {"lat": latitude, "lon": longitude, "metres": radius_km * 1000}).all()
        found = [(allowed[r.id], float(r.km)) for r in rows if r.id in allowed]
    else:
        found = sorted(((s, haversine_km(latitude, longitude, s.latitude, s.longitude)) for s in allowed.values()),
                       key=lambda pair: (pair[1], pair[0].id))
        found = [(s, km) for s, km in found if km <= radius_km]
    return [feature(s, km) for s, km in found]


def summary(db: DB, located: list[Survey], all_submitted: int) -> dict:
    """How many interviews have a location, where they are, and how far apart (for the map page)."""
    out = {"backend": spatial_backend(db), "submitted": all_submitted, "located": len(located),
           "not_located": max(0, all_submitted - len(located)), "bbox": None, "centre": None, "by_setting": {},
           "median_accuracy_m": None, "max_distance_from_centre_km": None}
    if not located:
        return out
    lats = [s.latitude for s in located]
    lons = [s.longitude for s in located]
    out["bbox"] = [min(lons), min(lats), max(lons), max(lats)]  # GeoJSON order: west, south, east, north
    centre = (sum(lats) / len(lats), sum(lons) / len(lons))
    out["centre"] = {"latitude": round(centre[0], 6), "longitude": round(centre[1], 6)}
    out["max_distance_from_centre_km"] = round(max(haversine_km(*centre, s.latitude, s.longitude) for s in located), 3)
    for s in located:
        out["by_setting"][s.respondent.setting] = out["by_setting"].get(s.respondent.setting, 0) + 1
    accuracies = sorted(s.location_accuracy for s in located if s.location_accuracy is not None)
    if accuracies:
        mid = len(accuracies) // 2
        out["median_accuracy_m"] = round(accuracies[mid] if len(accuracies) % 2
                                         else (accuracies[mid - 1] + accuracies[mid]) / 2, 1)
    return out


def locations_rows(rows: list[Survey]) -> list[dict]:
    """One row per located interview, for the Excel/CSV export."""
    return [{"survey_id": s.id, "respondent_code": s.respondent.code, "setting": s.respondent.setting,
             "latitude": s.latitude, "longitude": s.longitude, "accuracy_m": s.location_accuracy,
             "collected_by": collector(s),
             "submitted_at_utc": s.submitted_at.isoformat(timespec="seconds") if s.submitted_at else ""}
            for s in rows]
