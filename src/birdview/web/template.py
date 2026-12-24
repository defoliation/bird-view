"""Distribute separate sources and generate an offline single-page journal."""

from pathlib import Path

ROOT = Path(__file__).parent
ASSETS = (ROOT / "templates/gallery.html", ROOT / "static/gallery.css", ROOT / "static/gallery.js")


def render_template():
    html, style, script = (p.read_text(encoding="utf8") for p in ASSETS)
    return html.replace("/*STYLE*/", style).replace("/*SCRIPT*/", script)
