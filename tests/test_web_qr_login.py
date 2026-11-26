"""Synthetic QR-login tests: respx only, no real Xiaomi or keyring."""

from __future__ import annotations

import base64
import json
import time
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from mi_fitness_mcp.config import Config
from mi_fitness_mcp.web import qr_login_service
from mi_fitness_mcp.web.app import create_app

CONFIRM = {"X-Mi-Fitness-Confirm": "settings"}
CREATE_URL = "https://account.xiaomi.com/longPolling/loginUrl"
QR_IMAGE_URL = "https://account.xiaomi.com/synthetic-qr.png"
LP_URL = "https://account.xiaomi.com/longPolling/loginUrl?lp=synthetic"
LOCATION_URL = "https://sts-hlth.io.mi.com/healthapp/sts?ticket=synthetic"
PREFIX = "&&&START&&&"
QR_BYTES = b"\x89PNG\r\n\x1a\nsynthetic-qr"


def _create_payload(**overrides):
    payload = {
        "qr": QR_IMAGE_URL,
        "loginUrl": "https://account.xiaomi.com/fe/service/login?sid=miothealth",
        "lp": LP_URL,
        "timeout": 120,
    }
    payload.update(overrides)
    return PREFIX + json.dumps(payload)


def _success_payload():
    return PREFIX + json.dumps(
        {
            "userId": "synthetic-qr-user",
            "passToken": "synthetic-qr-token",
            "ssecurity": base64.b64encode(b"synthetic-ssecurity").decode(),
            "cUserId": "synthetic-cuser",
            "location": LOCATION_URL,
        }
    )


@pytest.fixture
def qr_state(tmp_path, monkeypatch):
    config = Config(
        mode="not_configured",
        region="cn",
        database_path=tmp_path / "mi_fitness.db",
        logs_path=tmp_path / "mi_fitness.log",
    )
    state: dict = {
        "user_id": None,
        "pass_token": None,
        "config": config.model_copy(deep=True),
        "save_token_fails": False,
        "saved_configs": 0,
    }

    def fake_save_token(user_id: str, pass_token: str) -> None:
        if state["save_token_fails"]:
            raise RuntimeError("synthetic keyring failure")
        state["user_id"] = user_id
        state["pass_token"] = pass_token

    def fake_save_config(value: Config) -> None:
        state["saved_configs"] += 1
        state["config"] = value.model_copy(deep=True)

    monkeypatch.setattr(qr_login_service, "load_config", lambda: state["config"])
    monkeypatch.setattr(qr_login_service, "save_config", fake_save_config)
    monkeypatch.setattr(qr_login_service, "save_mi_fitness_token", fake_save_token)
    monkeypatch.setattr(
        "mi_fitness_mcp.web.coach_service.load_config",
        lambda: state["config"],
    )
    return state


@pytest.fixture
def qr_client(qr_state, tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "account.xiaomi.com"
        assert request.url.path == "/longPolling/loginUrl"
        return httpx.Response(200, text=_create_payload())

    with respx.mock(assert_all_called=False) as mock:
        mock.get(
            url__regex=r"https://account\.xiaomi\.com/longPolling/loginUrl\?(?!lp=).*"
        ).mock(side_effect=handler)
        mock.get(QR_IMAGE_URL).mock(
            return_value=httpx.Response(
                200, content=QR_BYTES, headers={"content-type": "image/png"}
            )
        )
        mock.get(LP_URL).mock(
            return_value=httpx.Response(200, text=_success_payload())
        )
        mock.get(LOCATION_URL).mock(
            return_value=httpx.Response(
                200, headers={"set-cookie": "serviceToken=synthetic; Path=/"}
            )
        )
        app = create_app(db_path=tmp_path / "mi_fitness.db")
        with TestClient(app) as test_client:
            yield test_client, mock, qr_state


def _wait_status(client: TestClient, session_id: str, expected: str):
    deadline = time.monotonic() + 4.0
    last = None
    while time.monotonic() < deadline:
        response = client.get(f"/api/settings/account/qr/{session_id}")
        assert response.status_code == 200
        last = response.json()
        if last["status"] == expected:
            return last
        time.sleep(0.05)
    raise AssertionError(f"status did not become {expected}: {last}")


def test_qr_start_requires_confirmation(qr_client):
    client, _mock, _state = qr_client
    response = client.post("/api/settings/account/qr")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "SETTINGS_CONFIRMATION_REQUIRED"


def test_qr_start_returns_data_url_without_login_urls(qr_client):
    client, mock, _state = qr_client
    response = client.post("/api/settings/account/qr", headers=CONFIRM)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "pending"
    assert body["qrImage"].startswith("data:image/png;base64,")
    assert body["pollIntervalSeconds"] == 2
    assert LP_URL not in response.text
    assert "loginUrl" not in body
    assert "passToken" not in response.text
    assert mock.routes[0].call_count == 1
    # Backend immediately starts the first long poll.
    _wait_status(client, body["sessionId"], "success")


def test_qr_success_saves_rotated_credentials_and_never_echoes_them(qr_client):
    client, mock, state = qr_client
    start = client.post("/api/settings/account/qr", headers=CONFIRM).json()
    status = _wait_status(client, start["sessionId"], "success")
    assert status["message"]
    assert "synthetic-qr-token" not in json.dumps(status)
    assert state["user_id"] == "synthetic-qr-user"
    assert state["pass_token"] == "synthetic-qr-token"
    assert state["config"].mode == "mi_fitness_cloud"
    assert state["saved_configs"] == 1
    assert mock.routes[2].call_count == 1
    assert mock.routes[3].call_count == 1


def test_qr_cancel_stops_background_requests(qr_client):
    client, mock, _state = qr_client
    # Make the long poll stay pending so we can cancel it.
    mock.routes[2].mock(return_value=httpx.Response(200, text=PREFIX + '{"code":0}'))
    start = client.post("/api/settings/account/qr", headers=CONFIRM).json()
    time.sleep(0.05)
    cancel = client.post(
        f"/api/settings/account/qr/{start['sessionId']}/cancel", headers=CONFIRM
    )
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "cancelled"
    count = mock.routes[2].call_count
    time.sleep(0.3)
    assert mock.routes[2].call_count == count


def test_qr_in_progress_and_rate_limit(qr_client):
    client, mock, _state = qr_client
    mock.routes[2].mock(return_value=httpx.Response(200, text=PREFIX + '{"code":0}'))
    start = client.post("/api/settings/account/qr", headers=CONFIRM).json()
    second = client.post("/api/settings/account/qr", headers=CONFIRM)
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "QR_LOGIN_IN_PROGRESS"

    client.post(
        f"/api/settings/account/qr/{start['sessionId']}/cancel", headers=CONFIRM
    )
    third = client.post("/api/settings/account/qr", headers=CONFIRM)
    assert third.status_code == 429
    assert third.json()["error"]["code"] == "QR_RATE_LIMITED"
    assert third.headers["Retry-After"]


def test_qr_expiry_is_reported(qr_client):
    client, mock, _state = qr_client
    mock.routes[2].mock(return_value=httpx.Response(200, text=PREFIX + '{"code":0}'))
    start = client.post("/api/settings/account/qr", headers=CONFIRM).json()
    service = client.app.state.qr_login
    service._session.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    status = client.get(f"/api/settings/account/qr/{start['sessionId']}").json()
    assert status["status"] == "expired"
    assert "过期" in (status["message"] or "")


def test_qr_unknown_session_is_404(qr_client):
    client, _mock, _state = qr_client
    response = client.get("/api/settings/account/qr/does-not-exist")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "QR_SESSION_NOT_FOUND"


def test_qr_rejects_unsafe_urls_without_fetching_image(qr_client):
    client, mock, _state = qr_client
    mock.routes[0].mock(
        return_value=httpx.Response(
            200, text=_create_payload(lp="https://evil.example/lp")
        )
    )
    response = client.post("/api/settings/account/qr", headers=CONFIRM)
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "QR_LOGIN_START_FAILED"
    assert mock.routes[1].call_count == 0


def test_qr_keyring_failure_reports_error(qr_client):
    client, _mock, state = qr_client
    state["save_token_fails"] = True
    start = client.post("/api/settings/account/qr", headers=CONFIRM).json()
    status = _wait_status(client, start["sessionId"], "error")
    assert status["errorCode"] == "KEYRING_UNAVAILABLE"
    assert state["user_id"] is None
    assert state["saved_configs"] == 0
