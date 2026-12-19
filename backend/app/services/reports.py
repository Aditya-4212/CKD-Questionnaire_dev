"""Printable HTML documents made from Jinja2 templates (app/templates). Autoescaping is on, so text typed by users
or written by Gemini is always shown as text, never run as HTML."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"
env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(["html"]),
                  undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)


def pct(value) -> str:
    return "–" if value is None or value != value else f"{float(value):.1f}"  # value != value: NaN


env.globals["pct"] = pct


def render(template: str, **context) -> str:
    context.setdefault("generated_at", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"))
    context.setdefault("lang", "en")
    return env.get_template(template).render(**context)
