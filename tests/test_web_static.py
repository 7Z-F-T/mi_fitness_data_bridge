"""Synthetic tests for serving the built frontend from the local API."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from mi_fitness_mcp.web import static_site
from mi_fitness_mcp.web.app import create_app


def _write_dist(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(
        "<!doctype html><html><head><title>synthetic</title></head>"
        '<body><div id="app"></div><script src="/assets/app.js"></script></body></html>',
        encoding="utf-8",
    )
    (dist / "assets" / "app.js").write_text(
        "console.log('synthetic')\n", encoding="utf-8"
    )
    (dist / "favicon.svg").write_text(
        "<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8"
    )
    return dist


@pytest.fixture
def client(tmp_path):
    dist = _write_dist(tmp_path)
    app = create_app(db_path=tmp_path / "missing.db", frontend_dist=dist)
    return TestClient(app), dist


def test_root_serves_index_with_runtime_api_base(client):
    test_client, _ = client
    response = test_client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert 'window.__MI_FITNESS_RUNTIME__={"apiBase":"/api"}' in response.text
    assert '<div id="app"></div>' in response.text
    assert response.text.index("__MI_FITNESS_RUNTIME__") < response.text.index(
        '<script src="/assets/app.js"'
    )


def test_spa_routes_fall_back_to_index(client):
    test_client, _ = client
    for path in ("/settings", "/summary", "/goals"):
        response = test_client.get(path)
        assert response.status_code == 200
        assert "window.__MI_FITNESS_RUNTIME__" in response.text


def test_static_assets_are_served(client):
    test_client, _ = client
    js = test_client.get("/assets/app.js")
    assert js.status_code == 200
    assert "javascript" in js.headers["content-type"]
    assert "synthetic" in js.text

    svg = test_client.get("/favicon.svg")
    assert svg.status_code == 200
    assert "image/svg+xml" in svg.headers["content-type"]


def test_api_routes_are_not_swallowed(client):
    test_client, _ = client
    metadata = test_client.get("/api")
    assert metadata.status_code == 200
    assert metadata.json()["api"] == "/api"

    missing = test_client.get("/api/does-not-exist")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "ROUTE_NOT_FOUND"

    docs = test_client.get("/docs")
    assert docs.status_code == 200
    assert "swagger" in docs.text.lower()


def test_missing_asset_is_404_not_index(client):
    test_client, _ = client
    response = test_client.get("/assets/missing.js")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "ROUTE_NOT_FOUND"


def test_path_traversal_cannot_escape_dist(client, tmp_path):
    test_client, _ = client
    secret = tmp_path / "secret.txt"
    secret.write_text("do not serve", encoding="utf-8")

    response = test_client.get("/%2e%2e/secret.txt")

    assert response.status_code == 404
    assert "do not serve" not in response.text


def test_safe_file_rejects_outside_paths(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (tmp_path / "secret.txt").write_text("x", encoding="utf-8")

    assert static_site._safe_file(dist, "../secret.txt") is None
    assert static_site._safe_file(dist, "missing.txt") is None


def test_resolve_frontend_dist_prefers_explicit_build(tmp_path):
    dist = _write_dist(tmp_path)
    assert static_site.resolve_frontend_dist(dist) == dist.resolve()


def test_resolve_frontend_dist_uses_env_override(monkeypatch, tmp_path):
    dist = _write_dist(tmp_path)
    monkeypatch.setenv(static_site.ENV_FRONTEND_DIST, str(dist))
    assert static_site.resolve_frontend_dist() == dist.resolve()


def test_render_index_without_head_prepends_runtime(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text(
        "<html><body></body></html>", encoding="utf-8"
    )
    rendered = static_site.render_index(dist)
    assert rendered.startswith("<script>window.__MI_FITNESS_RUNTIME__")


def test_root_returns_json_without_frontend(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "mi_fitness_mcp.web.app.resolve_frontend_dist",
        lambda explicit=None: None,
    )
    app = create_app(db_path=tmp_path / "missing.db")
    response = TestClient(app).get("/")
    assert response.status_code == 200
    assert response.json()["name"] == "Mi Fitness Data API"
