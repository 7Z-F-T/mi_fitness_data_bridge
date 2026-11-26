"""Local settings API: synthetic credentials only, no keyring or network.

The fake adapter never contacts Xiaomi. Keyring functions are monkeypatched so
tests cannot read or write the developer's real OS keyring or config.json.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from mi_fitness_mcp.config import Config
from mi_fitness_mcp.web import settings_service
from mi_fitness_mcp.web.app import create_app

CONFIRM = {"X-Mi-Fitness-Confirm": "settings"}


class FakeAdapter:
    fail = False
    fail_error = "MiFitnessAuthenticationError: synthetic failure"
    instances: list[FakeAdapter] = []

    def __init__(self, user_id=None, pass_token=None, region="cn"):
        self.user_id = user_id
        self.pass_token = f"{pass_token}-rotated" if pass_token else None
        self.region = region
        self.http_timeout = 20.0
        self.request_retries = 3
        self.max_pages = 200
        self.last_error = None
        self.closed = False
        FakeAdapter.instances.append(self)

    async def connect(self) -> bool:
        if type(self).fail:
            self.last_error = type(self).fail_error
            return False
        return True

    def get_user_id(self) -> str | None:
        return self.user_id

    async def close(self) -> None:
        self.closed = True


@pytest.fixture
def state(tmp_path, monkeypatch):
    config = Config(
        mode="not_configured",
        region="cn",
        database_path=tmp_path / "mi_fitness.db",
        logs_path=tmp_path / "mi_fitness.log",
    )
    data: dict = {
        "user_id": None,
        "pass_token": None,
        "keys": {},
        "config": config.model_copy(deep=True),
    }

    def fake_save_config(value: Config) -> None:
        data["config"] = value.model_copy(deep=True)

    monkeypatch.setattr(settings_service, "load_config", lambda: config)
    monkeypatch.setattr(settings_service, "save_config", fake_save_config)
    monkeypatch.setattr(
        settings_service,
        "load_mi_fitness_token",
        lambda: (data["user_id"], data["pass_token"]),
    )

    def fake_save_token(user_id: str, pass_token: str) -> None:
        data["user_id"] = user_id
        data["pass_token"] = pass_token

    monkeypatch.setattr(settings_service, "save_mi_fitness_token", fake_save_token)
    monkeypatch.setattr(
        settings_service,
        "coach_llm_key_configured",
        lambda provider: bool(data["keys"].get(provider)),
    )
    monkeypatch.setattr(
        settings_service,
        "save_coach_llm_api_key",
        lambda provider, key: data["keys"].update({provider: key}),
    )
    monkeypatch.setattr(
        settings_service,
        "delete_coach_llm_api_key",
        lambda provider: data["keys"].pop(provider, None),
    )
    monkeypatch.setattr(settings_service, "keyring_backend_warning", lambda: None)
    monkeypatch.setattr(settings_service, "MiFitnessCloudAdapter", FakeAdapter)
    # CoachWebService.reload() must not read the developer's real config.json.
    monkeypatch.setattr(
        "mi_fitness_mcp.web.coach_service.load_config",
        lambda: data["config"],
    )
    FakeAdapter.fail = False
    FakeAdapter.fail_error = "MiFitnessAuthenticationError: synthetic failure"
    FakeAdapter.instances = []
    return data


@pytest.fixture
def client(state, tmp_path):
    app = create_app(db_path=tmp_path / "mi_fitness.db")
    with TestClient(app) as test_client:
        yield test_client


def _account_payload(**overrides):
    payload = {
        "userId": "synthetic-user",
        "passToken": "synthetic-token",
        "region": "cn",
    }
    payload.update(overrides)
    return payload


def test_account_status_does_not_return_credentials(client, state):
    response = client.get("/api/settings/account")
    assert response.status_code == 200
    body = response.json()
    assert body["configured"] is False
    assert body["userIdMasked"] is None
    assert body["region"] == "cn"
    assert "passToken" not in response.text


def test_account_login_requires_settings_confirmation(client):
    response = client.post("/api/settings/account", json=_account_payload())
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "SETTINGS_CONFIRMATION_REQUIRED"


def test_account_login_saves_rotated_token_and_never_echoes_it(client, state):
    response = client.post(
        "/api/settings/account", json=_account_payload(), headers=CONFIRM
    )
    assert response.status_code == 200
    body = response.json()
    assert body["configured"] is True
    assert body["userIdMasked"] == "******er"
    assert body["mode"] == "mi_fitness_cloud"
    assert state["user_id"] == "synthetic-user"
    assert state["pass_token"] == "synthetic-token-rotated"
    assert state["config"].mode == "mi_fitness_cloud"
    assert "synthetic-token" not in response.text
    assert "rotated" not in response.text
    assert FakeAdapter.instances[-1].closed is True


def test_account_login_missing_fields_explains_rotation_or_risk_control(client):
    FakeAdapter.fail = True
    FakeAdapter.fail_error = (
        "MiFitnessAuthenticationError: Xiaomi login response is missing "
        "required fields (passToken, userId, ssecurity)"
    )
    response = client.post(
        "/api/settings/account", json=_account_payload(), headers=CONFIRM
    )
    assert response.status_code == 401
    body = response.json()
    assert body["error"]["code"] == "ACCOUNT_LOGIN_FAILED"
    assert body["error"]["details"] == {"reason": "missing_login_fields"}
    assert "轮换" in body["error"]["message"]


def test_account_login_network_failure_is_distinct_from_bad_credentials(client):
    FakeAdapter.fail = True
    FakeAdapter.fail_error = "httpx.ConnectError: synthetic network failure"
    response = client.post(
        "/api/settings/account", json=_account_payload(), headers=CONFIRM
    )
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "ACCOUNT_CONNECT_FAILED"
    assert "synthetic network failure" not in response.text


def test_account_login_can_reuse_saved_user_id(client, state):
    state["user_id"] = "stored-user"
    state["pass_token"] = "old-token"
    response = client.post(
        "/api/settings/account",
        json={"passToken": "new-token"},
        headers=CONFIRM,
    )
    assert response.status_code == 200
    assert FakeAdapter.instances[-1].user_id == "stored-user"
    assert state["user_id"] == "stored-user"
    assert state["pass_token"] == "new-token-rotated"
    assert "new-token" not in response.text


def test_account_login_is_rate_limited(client):
    first = client.post(
        "/api/settings/account", json=_account_payload(), headers=CONFIRM
    )
    assert first.status_code == 200
    second = client.post(
        "/api/settings/account", json=_account_payload(), headers=CONFIRM
    )
    assert second.status_code == 429
    assert second.json()["error"]["code"] == "ACCOUNT_RATE_LIMITED"
    assert second.headers["Retry-After"]


def test_first_login_requires_user_id(client):
    response = client.post(
        "/api/settings/account",
        json={"passToken": "synthetic-token"},
        headers=CONFIRM,
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "ACCOUNT_USER_ID_REQUIRED"
    assert FakeAdapter.instances == []


def test_account_login_failure_is_generic(client, state):
    FakeAdapter.fail = True
    response = client.post(
        "/api/settings/account",
        json=_account_payload(passToken="expired-token"),
        headers=CONFIRM,
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "ACCOUNT_LOGIN_FAILED"
    assert state["user_id"] is None
    assert "synthetic failure" not in response.text
    assert "expired-token" not in response.text


def test_account_login_rejects_cookie_breaking_values(client):
    response = client.post(
        "/api/settings/account",
        json=_account_payload(passToken="bad token; injected=1"),
        headers=CONFIRM,
    )
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert "bad token" not in response.text
    assert "injected=1" not in response.text


def test_account_login_rejects_unsafe_region(client):
    response = client.post(
        "/api/settings/account",
        json=_account_payload(region="evil.example/"),
        headers=CONFIRM,
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert FakeAdapter.instances == []


def test_coach_status_never_returns_api_key(client, state):
    state["keys"]["anthropic"] = "synthetic-anthropic-key"
    response = client.get("/api/settings/coach")
    assert response.status_code == 200
    body = response.json()
    assert body["keyConfigured"] is True
    assert "apiKey" not in body
    assert "synthetic-anthropic-key" not in response.text


def test_coach_update_local_endpoint_saves_key(client, state):
    payload = {
        "enabled": True,
        "provider": "openai_compatible",
        "model": "synthetic-local-model",
        "baseUrl": "http://127.0.0.1:11434/v1",
        "language": "zh-CN",
        "profileWeeks": 8,
        "apiKey": "synthetic-local-key",
        "consent": False,
    }
    response = client.post("/api/settings/coach", json=payload, headers=CONFIRM)
    assert response.status_code == 200
    body = response.json()
    assert body["endpointKind"] == "local"
    assert body["consentRequired"] is False
    assert body["keyConfigured"] is True
    assert state["keys"]["openai_compatible"] == "synthetic-local-key"
    assert state["config"].coach.enabled is True
    assert state["config"].coach.llm.base_url == "http://127.0.0.1:11434/v1"
    assert state["config"].coach.llm.remote_consent_at is None
    assert "synthetic-local-key" not in response.text


def test_coach_update_remote_endpoint_requires_consent(client, state):
    state["keys"]["openai_compatible"] = "synthetic-remote-key"
    payload = {
        "enabled": True,
        "provider": "openai_compatible",
        "model": "synthetic-remote-model",
        "baseUrl": "https://api.example.com/v1",
        "language": "zh-CN",
        "profileWeeks": 8,
    }
    rejected = client.post("/api/settings/coach", json=payload, headers=CONFIRM)
    assert rejected.status_code == 409
    assert rejected.json()["error"]["code"] == "LLM_CONSENT_REQUIRED"

    accepted = client.post(
        "/api/settings/coach", json={**payload, "consent": True}, headers=CONFIRM
    )
    assert accepted.status_code == 200
    body = accepted.json()
    assert body["endpointKind"] == "remote"
    assert body["consentSatisfied"] is True
    assert body["remoteConsentHost"] == "api.example.com"
    assert state["config"].coach.llm.remote_consent_at is not None


def test_remote_consent_rejection_does_not_store_a_new_key(client, state):
    payload = {
        "enabled": True,
        "provider": "openai_compatible",
        "model": "synthetic-remote-model",
        "baseUrl": "https://api.example.com/v1",
        "language": "zh-CN",
        "profileWeeks": 8,
        "apiKey": "synthetic-new-key",
        "consent": False,
    }
    response = client.post("/api/settings/coach", json=payload, headers=CONFIRM)
    assert response.status_code == 409
    assert "openai_compatible" not in state["keys"]
    assert "synthetic-new-key" not in response.text


def test_coach_update_requires_key_when_enabling(client, state):
    payload = {
        "enabled": True,
        "provider": "anthropic",
        "model": "claude-opus-5-5",
        "language": "zh-CN",
        "profileWeeks": 8,
        "consent": True,
    }
    response = client.post("/api/settings/coach", json=payload, headers=CONFIRM)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "COACH_SETTINGS_INVALID"
    assert state["config"].coach.enabled is False


def test_coach_update_can_clear_saved_key(client, state):
    state["keys"]["anthropic"] = "synthetic-anthropic-key"
    payload = {
        "enabled": False,
        "provider": "anthropic",
        "model": "claude-opus-5-5",
        "language": "zh-CN",
        "profileWeeks": 8,
        "clearApiKey": True,
    }
    response = client.post("/api/settings/coach", json=payload, headers=CONFIRM)
    assert response.status_code == 200
    assert "anthropic" not in state["keys"]
    assert response.json()["keyConfigured"] is False


def test_coach_update_requires_settings_confirmation(client):
    response = client.post(
        "/api/settings/coach",
        json={"provider": "anthropic", "model": "claude-opus-5-5"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "SETTINGS_CONFIRMATION_REQUIRED"


def test_run_web_refuses_non_loopback_host(monkeypatch):
    from mi_fitness_mcp.web import cli

    def _must_not_create_app(**_kwargs):  # pragma: no cover - guard must fire first
        raise AssertionError("create_app should not run for a public host")

    monkeypatch.setattr(cli, "create_app", _must_not_create_app, raising=False)
    with pytest.raises(SystemExit) as exc_info:
        cli.run_web(host="0.0.0.0")
    assert "回环地址" in str(exc_info.value)
