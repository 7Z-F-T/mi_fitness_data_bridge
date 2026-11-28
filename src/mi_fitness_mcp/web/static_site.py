"""Serve the built Vue frontend from the local FastAPI app.

The dashboard is a separate Vite build (``frontend/dist``). When that build is
available, the loopback API serves it at ``/`` and falls back to ``index.html``
for SPA routes. The API keeps ownership of ``/api``, ``/docs`` and
``/openapi.json``.

The served ``index.html`` receives a small runtime configuration script so the
frontend can call the same-origin ``/api`` without a build-time
``VITE_API_BASE_URL``. Static builds (for example the synthetic GitHub Pages
demo) never receive this script and keep their demo data.

All reads use explicit UTF-8 and stay inside the resolved dist directory.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse

ENV_FRONTEND_DIST = "MI_FITNESS_WEB_DIST"
RUNTIME_API_BASE = "/api"

# These prefixes belong to the API/docs, not the SPA. Unknown paths below them
# return the normal JSON 404 envelope instead of index.html.
_RESERVED_PREFIXES = frozenset({"api", "docs", "openapi.json", "redoc"})


def _candidate_paths(explicit: Path | None) -> list[Path]:
    candidates: list[Path] = []
    if explicit is not None:
        candidates.append(Path(explicit))

    env_value = os.environ.get(ENV_FRONTEND_DIST)
    if env_value:
        candidates.append(Path(env_value))

    meipass = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and meipass:
        # PyInstaller onedir puts data under _internal/ and points _MEIPASS at
        # it; onefile extracts to a temporary _MEIPASS directory.
        candidates.append(Path(meipass) / "frontend" / "dist")
    if getattr(sys, "frozen", False):
        # Also accept a hand-assembled layout with frontend/dist next to the
        # executable.
        candidates.append(Path(sys.executable).resolve().parent / "frontend" / "dist")

    # Repository checkout: src/mi_fitness_mcp/web/static_site.py -> repo root.
    candidates.append(Path(__file__).resolve().parents[3] / "frontend" / "dist")
    return candidates


def resolve_frontend_dist(explicit: Path | str | None = None) -> Path | None:
    """Return the first usable frontend build directory, if any."""
    for candidate in _candidate_paths(Path(explicit) if explicit is not None else None):
        if (candidate / "index.html").is_file():
            return candidate.resolve()
    return None


def _runtime_script() -> str:
    payload = json.dumps({"apiBase": RUNTIME_API_BASE}, separators=(",", ":"))
    return f"<script>window.__MI_FITNESS_RUNTIME__={payload};</script>"


def render_index(dist: Path) -> str:
    """Read index.html and inject the same-origin API runtime configuration."""
    index = (dist / "index.html").read_text(encoding="utf-8")
    script = _runtime_script()
    if "<head>" in index:
        # Keep the marker ahead of the deferred module bundle.
        return index.replace("<head>", f"<head>\n    {script}", 1)
    return f"{script}\n{index}"


def _safe_file(root: Path, relative: str) -> Path | None:
    if not relative:
        return None
    target = (root / relative).resolve()
    if target == root or not target.is_relative_to(root):
        return None
    return target if target.is_file() else None


def install_frontend(app: FastAPI, dist: Path) -> None:
    """Register the static file / SPA fallback route on ``app``."""
    root = dist.resolve()

    @app.get("/{full_path:path}", include_in_schema=False)
    def frontend(full_path: str):
        first = full_path.split("/", 1)[0]
        if first in _RESERVED_PREFIXES:
            raise HTTPException(status_code=404)
        if full_path:
            candidate = _safe_file(root, full_path)
            if candidate is not None:
                return FileResponse(candidate)
            # Missing hashed assets should be a real 404, not index.html.
            if full_path.startswith("assets/") or Path(full_path).suffix:
                raise HTTPException(status_code=404)
        return HTMLResponse(render_index(root))
