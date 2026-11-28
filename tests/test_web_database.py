"""Synthetic tests for database onboarding, initialization, and switching."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from mi_fitness_mcp.config import Config
from mi_fitness_mcp.web import settings_service
from mi_fitness_mcp.web.app import create_app

CONFIRM = {"X-Mi-Fitness-Confirm": "database"}


@pytest.fixture
def config(tmp_path):
    return Config(
        mode="not_configured",
        region="cn",
        database_path=tmp_path / "default.db",
        logs_path=tmp_path / "mi_fitness.log",
    )


@pytest.fixture
def isolated(monkeypatch, config, tmp_path):
    """Prevent tests from reading the real config or OS keyring."""
    saved: dict[str, Config] = {}

    def fake_save(value: Config) -> None:
        saved["config"] = value.model_copy(deep=True)
        config.database_path = value.database_path

    monkeypatch.setattr(settings_service, "load_config", lambda: config)
    monkeypatch.setattr(
        settings_service, "load_mi_fitness_token", lambda: (None, None)
    )
    monkeypatch.setattr(settings_service, "keyring_backend_warning", lambda: None)
    monkeypatch.setattr(
        "mi_fitness_mcp.web.coach_service.load_config", lambda: config
    )
    monkeypatch.setattr(
        "mi_fitness_mcp.web.database_service.load_config", lambda: config
    )
    monkeypatch.setattr(
        "mi_fitness_mcp.web.database_service.save_config", fake_save
    )
    return {"config": config, "saved": saved, "tmp": tmp_path}


def _client_explicit(tmp_path) -> TestClient:
    return TestClient(create_app(db_path=tmp_path / "mi_fitness.db"))


def _client_switchable(monkeypatch, isolated) -> TestClient:
    config_path = isolated["tmp"] / "nonexistent-config.json"
    monkeypatch.setattr("mi_fitness_mcp.web.app.get_config_path", lambda: config_path)
    monkeypatch.setattr(
        "mi_fitness_mcp.web.app.load_config", lambda: isolated["config"]
    )
    return TestClient(create_app())


def test_status_missing_database_offers_initialization(tmp_path, isolated):
    with _client_explicit(tmp_path) as client:
        response = client.get("/api/system/status")

    assert response.status_code == 200
    body = response.json()
    assert body["database"]["state"] == "missing"
    assert body["database"]["exists"] is False
    assert body["database"]["canInitialize"] is True
    assert body["database"]["canSwitch"] is False
    assert body["database"]["source"] == "cli"
    assert body["account"]["configured"] is False


def test_initialize_requires_database_confirmation(tmp_path, isolated):
    with _client_explicit(tmp_path) as client:
        response = client.post("/api/database/initialize")

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "DATABASE_CONFIRMATION_REQUIRED"


def test_initialize_creates_schema_idempotently(tmp_path, isolated):
    database = tmp_path / "mi_fitness.db"
    with _client_explicit(tmp_path) as client:
        first = client.post("/api/database/initialize", headers=CONFIRM)
        second = client.post("/api/database/initialize", headers=CONFIRM)

    assert first.status_code == 200
    assert first.json()["state"] == "ready"
    assert first.json()["hasData"] is False
    assert first.json()["canInitialize"] is False
    assert second.status_code == 200
    assert database.is_file()

    with sqlite3.connect(database) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
    assert {"daily_activity", "sync_state"} <= tables

    # Initializing an existing cache must not remove user rows.
    with sqlite3.connect(database) as connection:
        connection.execute(
            """
            INSERT INTO daily_activity
              (id, provider, source_type, user_id, date, steps, distance_m, active_kcal)
            VALUES ('synthetic-1', 'xiaomi', 'cloud', 'synthetic-user',
                    '2026-11-12', 8000, 6000, 400)
            """
        )
    with _client_explicit(tmp_path) as client:
        third = client.post("/api/database/initialize", headers=CONFIRM)
    assert third.status_code == 200
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM daily_activity").fetchone()[0] == 1


def test_invalid_database_file_cannot_be_initialized(tmp_path, isolated):
    bad = tmp_path / "bad.db"
    bad.write_text("not a sqlite database", encoding="utf-8")
    with TestClient(create_app(db_path=bad)) as client:
        status = client.get("/api/system/status")
        response = client.post("/api/database/initialize", headers=CONFIRM)

    assert status.status_code == 200
    assert status.json()["database"]["state"] == "invalid"
    assert status.json()["database"]["detail"] == "not_sqlite"
    assert status.json()["database"]["canInitialize"] is False
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DATABASE_INVALID"
    assert bad.read_text(encoding="utf-8") == "not a sqlite database"


def test_switch_is_locked_when_path_came_from_cli(tmp_path, isolated):
    with _client_explicit(tmp_path) as client:
        response = client.post(
            "/api/database/switch",
            headers=CONFIRM,
            json={"path": str(tmp_path / "other.db")},
        )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DATABASE_PATH_LOCKED"
    assert not (tmp_path / "other.db").exists()


def test_switch_creates_and_persists_new_database(monkeypatch, isolated):
    new_path = isolated["tmp"] / "new.db"
    with _client_switchable(monkeypatch, isolated) as client:
        before = client.get("/api/system/status")
        response = client.post(
            "/api/database/switch",
            headers=CONFIRM,
            json={"path": str(new_path)},
        )
        after = client.get("/api/system/status")
        health = client.get("/api/health")

    assert before.json()["database"]["canSwitch"] is True
    assert response.status_code == 200
    assert response.json()["state"] == "ready"
    assert response.json()["source"] == "config"
    assert new_path.is_file()
    assert isolated["saved"]["config"].database_path == new_path
    assert after.json()["database"]["path"] == str(new_path.resolve())
    assert health.status_code == 200

    with sqlite3.connect(new_path) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
    assert {"daily_activity", "sync_state"} <= tables


def test_switch_rejects_relative_and_foreign_paths(monkeypatch, isolated):
    with _client_switchable(monkeypatch, isolated) as client:
        relative = client.post(
            "/api/database/switch",
            headers=CONFIRM,
            json={"path": "relative.db"},
        )
        foreign = isolated["tmp"] / "foreign.db"
        with sqlite3.connect(foreign) as connection:
            connection.execute("CREATE TABLE unrelated (id INTEGER)")
        foreign_response = client.post(
            "/api/database/switch",
            headers=CONFIRM,
            json={"path": str(foreign)},
        )

    assert relative.status_code == 422
    assert relative.json()["error"]["code"] == "DATABASE_PATH_INVALID"
    assert foreign_response.status_code == 409
    assert foreign_response.json()["error"]["code"] == "DATABASE_INVALID"


def test_switch_rejected_while_sync_is_active(monkeypatch, isolated):
    class ActiveTask:
        def done(self) -> bool:
            return False

    with _client_switchable(monkeypatch, isolated) as client:
        original = client.app.state.sync._task
        client.app.state.sync._task = ActiveTask()
        try:
            response = client.post(
                "/api/database/switch",
                headers=CONFIRM,
                json={"path": str(isolated["tmp"] / "other.db")},
            )
        finally:
            client.app.state.sync._task = original

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "SYNC_IN_PROGRESS"


def test_database_cli_set_respects_if_missing(tmp_path, monkeypatch):
    from mi_fitness_mcp import cli_database

    config = Config(database_path=tmp_path / "old.db")
    config_file = tmp_path / "config.json"
    saved: list[Path] = []

    monkeypatch.setattr(cli_database, "get_config_path", lambda: config_file)
    monkeypatch.setattr(cli_database, "load_config", lambda: config)
    monkeypatch.setattr(
        cli_database,
        "save_config",
        lambda value: saved.append(value.database_path),
    )

    args = SimpleNamespace(
        database_command="set",
        path=str(tmp_path / "new.db"),
        if_missing=True,
        initialize=False,
    )
    assert cli_database.run_database(args) == 0
    assert saved == [tmp_path / "new.db"]

    config_file.write_text("{}", encoding="utf-8")
    args.path = str(tmp_path / "ignored.db")
    assert cli_database.run_database(args) == 0
    assert saved == [tmp_path / "new.db"]


def test_database_cli_rejects_relative_path(tmp_path, monkeypatch):
    from mi_fitness_mcp import cli_database

    monkeypatch.setattr(
        cli_database, "get_config_path", lambda: tmp_path / "config.json"
    )
    args = SimpleNamespace(
        database_command="set",
        path="relative.db",
        if_missing=False,
        initialize=False,
    )
    assert cli_database.run_database(args) == 1
