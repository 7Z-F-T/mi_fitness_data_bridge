"""Experimental Xiaomi QR login with strict request budgets.

The browser never talks to Xiaomi for this flow. It starts one local session,
shows the QR image returned by Xiaomi, and polls the local status endpoint while
the backend long-polls Xiaomi. Only one session exists at a time; QR creation is
limited to 5 sessions per 10 minutes with a 5-second minimum interval, and a
session makes at most 8 long-poll requests within 120 seconds.

QR/login URLs, tokens, user IDs, and cookies are never logged or returned. The
only outbound-looking value is the QR image (a data URL), which necessarily
encodes Xiaomi's login URL so the user can scan it.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import logging
import time
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from mi_fitness_mcp.auth import save_mi_fitness_token
from mi_fitness_mcp.config import load_config, save_config
from mi_fitness_mcp.web import exceptions
from mi_fitness_mcp.web.settings_schemas import (
    QrLoginStartResponse,
    QrLoginStatusResponse,
    QrLoginStatusValue,
)

logger = logging.getLogger(__name__)

QR_LOGIN_ENDPOINT = "https://account.xiaomi.com/longPolling/loginUrl"
QR_SID = "miothealth"
QR_QS = "?sid=miothealth&_json=true"
QR_CALLBACK = "https://sts-hlth.io.mi.com/healthapp/sts"
QR_LOCALE = "zh_CN"
QR_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

QR_OVERALL_TIMEOUT_SECONDS = 120.0
QR_REQUEST_TIMEOUT_SECONDS = 35.0
QR_MAX_LONG_POLLS = 8
QR_MIN_POLL_INTERVAL_SECONDS = 2.0
QR_MAX_IMAGE_BYTES = 1_000_000

QR_MIN_CREATE_INTERVAL_SECONDS = 5.0
QR_RATE_WINDOW_SECONDS = 600.0
QR_MAX_SESSIONS_PER_WINDOW = 5

_QR_PREFIX = "&&&START&&&"


@dataclass
class _QrSession:
    session_id: str
    status: QrLoginStatusValue = "pending"
    created_at: float = field(default_factory=time.monotonic)
    expires_at: datetime = field(
        default_factory=lambda: datetime.now(UTC)
        + timedelta(seconds=QR_OVERALL_TIMEOUT_SECONDS)
    )
    qr_image: str | None = None
    message: str | None = None
    error_code: str | None = None
    client: httpx.AsyncClient | None = None
    lp_url: str | None = None
    location: str | None = None
    task: asyncio.Task[None] | None = None
    last_poll_at: float = 0.0
    attempts: int = 0

    @property
    def pending(self) -> bool:
        return self.status == "pending"


def _read_qr_payload(text: str) -> dict[str, Any]:
    value = text.strip()
    if value.startswith(_QR_PREFIX):
        value = value[len(_QR_PREFIX) :]
    try:
        payload = json.loads(value)
    except ValueError:
        raise ValueError("invalid QR login JSON") from None
    if not isinstance(payload, dict):
        raise ValueError("invalid QR login payload")
    return payload


def _safe_code(value: Any) -> str | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        text = str(value)
    elif isinstance(value, str):
        text = value.strip()
    else:
        return None
    if not text or len(text) > 20 or not text.isprintable():
        return None
    return text


def _safe_xiaomi_url(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value or any(char.isspace() or ord(char) < 32 for char in value):
        return None
    if value.startswith("/"):
        value = f"https://account.xiaomi.com{value}"
    try:
        parsed = urlparse(value)
    except ValueError:
        return None
    if (
        parsed.scheme != "https"
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port not in (None, 443)
    ):
        return None
    host = (parsed.hostname or "").lower()
    if not (
        host == "xiaomi.com"
        or host.endswith(".xiaomi.com")
        or host == "mi.com"
        or host.endswith(".mi.com")
    ):
        return None
    return value


def _has_credentials(payload: dict[str, Any]) -> bool:
    return all(
        payload.get(key) for key in ("userId", "passToken", "ssecurity", "location")
    )


def _valid_credentials(payload: dict[str, Any]) -> bool:
    user_id = payload.get("userId")
    pass_token = payload.get("passToken")
    ssecurity = payload.get("ssecurity")
    if type(user_id) not in (str, int):
        return False
    if not isinstance(pass_token, str) or not isinstance(ssecurity, str):
        return False
    values = (str(user_id), pass_token)
    if any(
        not value
        or len(value) > 4096
        or any(char.isspace() or ord(char) < 32 or char == ";" for char in value)
        for value in values
    ):
        return False
    try:
        base64.b64decode(ssecurity, validate=True)
    except (ValueError, TypeError, binascii.Error):
        return False
    return bool(ssecurity)


def _has_service_token(headers: httpx.Headers) -> bool:
    return any(
        part.startswith("serviceToken=") and part != "serviceToken="
        for value in headers.get_list("set-cookie")
        for part in [value.split(";", 1)[0].strip()]
    )


class QrLoginService:
    """Manage the single active QR login session."""

    def __init__(
        self,
        *,
        on_account_changed: Callable[[], None] | None = None,
    ) -> None:
        self._on_account_changed = on_account_changed
        self._session: _QrSession | None = None
        self._lock = asyncio.Lock()
        self._create_times: deque[float] = deque()
        self._last_create_at: float | None = None

    async def start(self) -> QrLoginStartResponse:
        async with self._lock:
            now = time.monotonic()
            self._prune_rate_window(now)
            if self._session is not None and self._session.pending:
                raise exceptions.QrLoginInProgressError()
            if (
                self._last_create_at is not None
                and now - self._last_create_at < QR_MIN_CREATE_INTERVAL_SECONDS
            ):
                raise exceptions.QrRateLimitedError(
                    int(QR_MIN_CREATE_INTERVAL_SECONDS - (now - self._last_create_at))
                    + 1
                )
            if len(self._create_times) >= QR_MAX_SESSIONS_PER_WINDOW:
                raise exceptions.QrRateLimitedError(
                    int(
                        QR_RATE_WINDOW_SECONDS
                        - (now - self._create_times[0])
                    )
                    + 1
                )
            self._create_times.append(now)
            self._last_create_at = now
            await self._discard(self._session)
            session = _QrSession(session_id=uuid.uuid4().hex)
            self._session = session

        try:
            await self._initialize(session)
        except exceptions.ApiError:
            await self._finish(
                session,
                "error",
                "QR_LOGIN_START_FAILED",
                "无法启动扫码登录，请稍后重试或用整段 Cookie 手动登录。",
            )
            await self._close_client(session)
            raise
        except Exception as exc:  # noqa: BLE001 - boundary: never leak upstream text
            logger.warning("QR login start failed (%s)", type(exc).__name__)
            await self._finish(
                session,
                "error",
                "QR_LOGIN_START_FAILED",
                "无法启动扫码登录，请稍后重试或用整段 Cookie 手动登录。",
            )
            await self._close_client(session)
            raise exceptions.QrLoginStartError() from None

        session.task = asyncio.create_task(self._poll(session))
        return QrLoginStartResponse(
            session_id=session.session_id,
            qr_image=session.qr_image or "",
            expires_at=session.expires_at,
        )

    async def status(self, session_id: str) -> QrLoginStatusResponse:
        session = self._require_session(session_id)
        if session.pending and datetime.now(UTC) >= session.expires_at:
            await self._finish(
                session,
                "expired",
                None,
                "二维码已过期，请重新发起扫码登录。",
            )
            task = session.task
            if task is not None and not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            await self._close_client(session)
        return self._to_response(session)

    async def cancel(self, session_id: str) -> QrLoginStatusResponse:
        session = self._require_session(session_id)
        if session.pending:
            await self._finish(
                session,
                "cancelled",
                None,
                "已取消扫码登录。",
            )
            task = session.task
            if task is not None and not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            await self._close_client(session)
        return self._to_response(session)

    async def shutdown(self) -> None:
        session = self._session
        if session is not None:
            task = session.task
            if task is not None and not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            await self._close_client(session)
        self._session = None

    async def _initialize(self, session: _QrSession) -> None:
        client = httpx.AsyncClient(
            timeout=httpx.Timeout(QR_REQUEST_TIMEOUT_SECONDS, connect=10.0),
            follow_redirects=False,
            trust_env=False,
        )
        session.client = client
        params = {
            "_qrsize": "480",
            "qs": QR_QS,
            "callback": QR_CALLBACK,
            "_hasLogo": "false",
            "sid": QR_SID,
            "serviceParam": "",
            "_locale": QR_LOCALE,
            "_dc": str(int(time.time() * 1000)),
        }
        response = await client.get(
            QR_LOGIN_ENDPOINT,
            params=params,
            headers={"User-Agent": QR_USER_AGENT},
        )
        if response.status_code != 200:
            raise ValueError("QR login start status")
        payload = _read_qr_payload(response.text)
        qr_url = _safe_xiaomi_url(payload.get("qr"))
        lp_url = _safe_xiaomi_url(payload.get("lp"))
        if not qr_url or not lp_url:
            raise ValueError("QR login returned unsafe URLs")
        timeout = payload.get("timeout")
        try:
            timeout_seconds = float(timeout)
        except (TypeError, ValueError):
            timeout_seconds = QR_OVERALL_TIMEOUT_SECONDS
        timeout_seconds = max(
            20.0, min(timeout_seconds, QR_OVERALL_TIMEOUT_SECONDS)
        )

        image = await client.get(
            qr_url,
            headers={"User-Agent": QR_USER_AGENT},
        )
        if image.status_code != 200:
            raise ValueError("QR image status")
        mime = (image.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
        if not mime.startswith("image/") or not image.content:
            raise ValueError("QR image content type")
        if len(image.content) > QR_MAX_IMAGE_BYTES:
            raise ValueError("QR image too large")
        session.qr_image = (
            f"data:{mime};base64,{base64.b64encode(image.content).decode('ascii')}"
        )
        session.lp_url = lp_url
        session.expires_at = datetime.now(UTC) + timedelta(seconds=timeout_seconds)

    async def _poll(self, session: _QrSession) -> None:
        try:
            while session.pending:
                if datetime.now(UTC) >= session.expires_at:
                    await self._finish(
                        session,
                        "expired",
                        None,
                        "二维码已过期，请重新发起扫码登录。",
                    )
                    return
                if session.attempts >= QR_MAX_LONG_POLLS:
                    await self._finish(
                        session,
                        "error",
                        "QR_LOGIN_LIMIT",
                        "扫码登录请求次数已达上限，请稍后重试或用整段 Cookie 手动登录。",
                    )
                    return

                if session.last_poll_at:
                    wait = QR_MIN_POLL_INTERVAL_SECONDS - (
                        time.monotonic() - session.last_poll_at
                    )
                    if wait > 0:
                        await asyncio.sleep(wait)
                    if not session.pending:
                        return

                client = session.client
                lp_url = session.lp_url
                if client is None or lp_url is None:
                    return
                session.attempts += 1
                session.last_poll_at = time.monotonic()
                try:
                    response = await client.get(
                        lp_url,
                        headers={"User-Agent": QR_USER_AGENT},
                    )
                except asyncio.CancelledError:
                    raise
                except httpx.TimeoutException:
                    # The long-poll simply has not seen a scan yet.
                    continue
                except httpx.HTTPError as exc:
                    logger.warning(
                        "QR login long-poll failed (%s)", type(exc).__name__
                    )
                    continue

                if response.status_code != 200:
                    logger.warning(
                        "QR login long-poll HTTP %s", response.status_code
                    )
                    if response.status_code >= 500:
                        continue
                    await self._finish(
                        session,
                        "error",
                        "QR_LOGIN_REJECTED",
                        "小米拒绝了扫码登录（可能触发风控），请用整段 Cookie 手动登录。",
                    )
                    return

                if not response.text.strip():
                    # Some long-poll deployments return an empty 200 while
                    # waiting; treat it as "not scanned yet".
                    continue
                try:
                    payload = _read_qr_payload(response.text)
                except ValueError:
                    await self._finish(
                        session,
                        "error",
                        "QR_LOGIN_REJECTED",
                        "小米返回了无法识别的扫码响应，请用整段 Cookie 手动登录。",
                    )
                    return

                if _has_credentials(payload):
                    await self._complete(session, payload)
                    return

                code = _safe_code(payload.get("code"))
                if code not in (None, "0"):
                    logger.warning("QR login long-poll rejected (code=%s)", code)
                    await self._finish(
                        session,
                        "error",
                        "QR_LOGIN_REJECTED",
                        "小米拒绝了扫码登录（可能触发风控），请用整段 Cookie 手动登录。",
                    )
                    return
                # Scanned but not confirmed yet; keep the low-frequency loop.
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - boundary: never leak upstream text
            logger.warning("QR login poll crashed (%s)", type(exc).__name__)
            await self._finish(
                session,
                "error",
                "QR_LOGIN_ERROR",
                "扫码登录过程中发生错误，请重试或用整段 Cookie 手动登录。",
            )
        finally:
            await self._close_client(session)

    async def _complete(
        self, session: _QrSession, payload: dict[str, Any]
    ) -> None:
        if not _valid_credentials(payload):
            await self._finish(
                session,
                "error",
                "QR_LOGIN_INVALID",
                "扫码返回的登录信息不完整，请用整段 Cookie 手动登录。",
            )
            return
        location = _safe_xiaomi_url(payload.get("location"))
        if not location or session.client is None:
            await self._finish(
                session,
                "error",
                "QR_LOGIN_INVALID",
                "扫码返回的跳转地址无效，请用整段 Cookie 手动登录。",
            )
            return

        session.location = location
        try:
            exchanged = await self._exchange_service_token(session, location)
        except asyncio.CancelledError:
            raise
        except httpx.HTTPError as exc:
            logger.warning("QR login token exchange failed (%s)", type(exc).__name__)
            await self._finish(
                session,
                "error",
                "QR_LOGIN_REJECTED",
                "扫码已完成，但换取登录会话失败；请用整段 Cookie 手动登录。",
            )
            return
        if not exchanged:
            logger.warning("QR login token exchange was rejected")
            await self._finish(
                session,
                "error",
                "QR_LOGIN_REJECTED",
                "扫码已完成，但小米未签发登录会话；请用整段 Cookie 手动登录。",
            )
            return

        try:
            save_mi_fitness_token(str(payload["userId"]), str(payload["passToken"]))
        except Exception as exc:  # noqa: BLE001 - keyring boundary
            logger.error(
                "Failed to save QR login credentials: %s", type(exc).__name__
            )
            await self._finish(
                session,
                "error",
                "KEYRING_UNAVAILABLE",
                "扫码成功，但无法写入系统钥匙串；请检查钥匙串后端后重试。",
            )
            return

        config = load_config()
        config.mode = "mi_fitness_cloud"
        config.region = config.region or "cn"
        try:
            save_config(config)
        except Exception as exc:  # noqa: BLE001 - config boundary
            logger.error(
                "Failed to save config after QR login: %s", type(exc).__name__
            )
            await self._finish(
                session,
                "error",
                "SETTINGS_STORAGE_ERROR",
                "凭证已保存到钥匙串，但无法保存本地配置；请检查配置目录权限。",
            )
            return

        session.status = "success"
        session.message = "扫码登录成功，凭证已保存到系统钥匙串。"
        session.error_code = None
        session.qr_image = None
        session.lp_url = None
        session.location = None
        self._notify(self._on_account_changed)

    async def _exchange_service_token(
        self, session: _QrSession, location: str
    ) -> bool:
        """Follow at most three Xiaomi-owned redirects and look for serviceToken.

        The client has redirects disabled globally so the QR image/long-poll
        URLs cannot be redirected to an arbitrary host. This helper follows the
        login location explicitly after re-validating each hop.
        """
        client = session.client
        if client is None:
            return False
        current = location
        for _ in range(3):
            response = await client.get(
                current,
                headers={
                    "User-Agent": QR_USER_AGENT,
                    "Content-Type": "application/x-www-form-urlencoded",
                },
            )
            if _has_service_token(response.headers):
                return True
            if 300 <= response.status_code < 400:
                location_header = response.headers.get("location")
                if not location_header:
                    return False
                next_url = _safe_xiaomi_url(urljoin(current, location_header))
                if not next_url:
                    return False
                current = next_url
                continue
            return response.status_code == 200 and _has_service_token(
                response.headers
            )
        return False

    async def _finish(
        self,
        session: _QrSession,
        status: QrLoginStatusValue,
        error_code: str | None,
        message: str | None,
    ) -> None:
        if not session.pending:
            return
        session.status = status
        session.error_code = error_code
        session.message = message
        session.qr_image = None
        session.lp_url = None
        session.location = None

    async def _close_client(self, session: _QrSession) -> None:
        client = session.client
        session.client = None
        if client is not None:
            try:
                await client.aclose()
            except Exception:  # noqa: BLE001 - close boundary
                logger.debug("Failed to close QR login client", exc_info=True)

    async def _discard(self, session: _QrSession | None) -> None:
        if session is None:
            return
        task = session.task
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        await self._close_client(session)

    def _require_session(self, session_id: str) -> _QrSession:
        if self._session is None or self._session.session_id != session_id:
            raise exceptions.QrSessionNotFoundError()
        return self._session

    def _to_response(self, session: _QrSession) -> QrLoginStatusResponse:
        return QrLoginStatusResponse(
            session_id=session.session_id,
            status=session.status,
            expires_at=session.expires_at,
            message=session.message,
            error_code=session.error_code,
        )

    def _prune_rate_window(self, now: float) -> None:
        while (
            self._create_times
            and now - self._create_times[0] >= QR_RATE_WINDOW_SECONDS
        ):
            self._create_times.popleft()

    @staticmethod
    def _notify(callback: Callable[[], None] | None) -> None:
        if callback is None:
            return
        try:
            callback()
        except Exception:
            logger.warning("QR login account callback failed", exc_info=True)
