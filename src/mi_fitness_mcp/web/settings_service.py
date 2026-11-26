"""Local account and coach settings for the Web API.

This service is the deliberate exception to the read-only API: when the user
submits the settings form, it validates credentials against Xiaomi (or only
validates non-secret coach settings), writes secrets to the OS keyring and
persists non-secret settings in ``config.json``. Secrets are never returned to
the browser, logged, or written to ``config.json``.
"""

from __future__ import annotations

import asyncio
import importlib.util
import logging
import time
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime

from mi_fitness_mcp.adapters.mi_fitness_cloud import MiFitnessCloudAdapter
from mi_fitness_mcp.auth import (
    coach_llm_key_configured,
    delete_coach_llm_api_key,
    keyring_backend_warning,
    load_mi_fitness_token,
    mask_account_id,
    save_coach_llm_api_key,
    save_mi_fitness_token,
)
from mi_fitness_mcp.coach.llm.factory import (
    consent_fingerprint,
    endpoint_host,
    endpoint_kind,
)
from mi_fitness_mcp.config import CoachLLMConfig, Config, load_config, save_config
from mi_fitness_mcp.web import exceptions
from mi_fitness_mcp.web.settings_schemas import (
    AccountSettingsRequest,
    AccountSettingsStatus,
    CoachSettings,
    CoachSettingsRequest,
)

logger = logging.getLogger(__name__)

LOGIN_TIMEOUT_SECONDS = 60.0
LOGIN_MIN_INTERVAL_SECONDS = 3.0
LOGIN_RATE_WINDOW_SECONDS = 600.0
LOGIN_MAX_ATTEMPTS = 5


def _anthropic_available() -> bool:
    return importlib.util.find_spec("anthropic") is not None


def _consent_satisfied(llm: CoachLLMConfig) -> bool:
    """Mirror the provider egress gate without importing provider classes."""
    if endpoint_kind(llm) == "local":
        return True
    host = endpoint_host(llm)
    if not (
        llm.remote_consent_at
        and llm.remote_consent_provider == llm.provider
        and llm.remote_consent_host == host
    ):
        return False
    expected = consent_fingerprint(llm.provider, host, llm.model)
    return not llm.remote_consent_fingerprint or llm.remote_consent_fingerprint == expected


class SettingsService:
    """Read and update local account/AI settings.

    ``on_account_changed`` / ``on_coach_changed`` let the app drop cached
    read-only services after a successful write.
    """

    def __init__(
        self,
        *,
        on_account_changed: Callable[[], None] | None = None,
        on_coach_changed: Callable[[], None] | None = None,
    ) -> None:
        self._on_account_changed = on_account_changed
        self._on_coach_changed = on_coach_changed
        self._login_attempts: deque[float] = deque()

    def account_status(self, config: Config | None = None) -> AccountSettingsStatus:
        current = config or load_config()
        user_id, pass_token = load_mi_fitness_token()
        return AccountSettingsStatus(
            configured=bool(user_id and pass_token),
            user_id_masked=mask_account_id(user_id),
            region=current.region,
            mode=current.mode,
            keyring_warning=keyring_backend_warning(),
        )

    async def login(self, request: AccountSettingsRequest) -> AccountSettingsStatus:
        """Validate submitted credentials, then save the rotated token.

        The adapter rotates ``passToken`` on every successful login. We persist
        the rotated value rather than the submitted one; a stale token would
        fail the next sync.
        """
        self._check_login_rate_limit()
        config = load_config()
        stored_user_id, _ = load_mi_fitness_token()
        user_id = request.user_id or stored_user_id
        if not user_id:
            raise exceptions.AccountUserIdRequiredError()
        region = request.region or config.region or "cn"
        adapter = MiFitnessCloudAdapter(
            user_id=user_id,
            pass_token=request.pass_token,
            region=region,
        )
        adapter.http_timeout = config.http_timeout_seconds
        adapter.request_retries = config.request_retries
        adapter.max_pages = config.max_pages
        timeout = min(config.sync_type_timeout_seconds, LOGIN_TIMEOUT_SECONDS)

        try:
            try:
                connected = await asyncio.wait_for(adapter.connect(), timeout=timeout)
            except TimeoutError:
                raise exceptions.AccountLoginTimeoutError() from None
            except Exception as exc:
                # Never surface provider text: it may include URLs or response bodies.
                logger.warning(
                    "Web account login raised %s", type(exc).__name__
                )
                raise exceptions.CredentialsInvalidError() from None
            if not connected:
                # Log only the exception class (e.g. MiFitnessAuthenticationError
                # vs httpx.ConnectError); never the provider's raw message.
                kind = (adapter.last_error or "unknown").split(":", 1)[0].strip()
                logger.warning("Web account login failed (%s)", kind or "unknown")
                if kind.startswith(
                    (
                        "httpx.Connect",
                        "httpx.Read",
                        "httpx.RemoteProtocol",
                        "httpx.Proxy",
                        "httpx.Timeout",
                    )
                ) or kind in {"TimeoutError", "ConnectionError"}:
                    raise exceptions.AccountConnectFailedError()
                if "missing required fields" in (adapter.last_error or ""):
                    # Xiaomi returned a location but did not mint a session:
                    # typically an expired/rotated token, risk control, or an
                    # upstream login-flow change. Explain it without upstream text.
                    raise exceptions.CredentialsInvalidError(
                        "小米未接受这组凭证：登录响应没有签发 passToken/userId/ssecurity。"
                        "常见原因是 passToken 已被其他登录轮换，或小米触发了风控。"
                        "请重新登录小米页面后立即复制最新 Cookie，并在复制前后避免运行其他同步或登录。",
                        details={"reason": "missing_login_fields"},
                    )
                raise exceptions.CredentialsInvalidError()

            user_id = adapter.get_user_id() or user_id
            pass_token = adapter.pass_token or request.pass_token
            try:
                save_mi_fitness_token(user_id, pass_token)
            except Exception as exc:
                logger.error(
                    "Failed to save Mi Fitness credentials from web settings: %s",
                    type(exc).__name__,
                )
                raise exceptions.KeyringUnavailableError() from exc

            config.mode = "mi_fitness_cloud"
            config.region = adapter.region or region
            try:
                save_config(config)
            except Exception as exc:
                logger.error(
                    "Failed to save config after web account login: %s",
                    type(exc).__name__,
                )
                raise exceptions.SettingsStorageError() from exc
        finally:
            close = getattr(adapter, "close", None)
            if close is not None:
                try:
                    await close()
                except Exception:
                    logger.debug("Failed to close login adapter", exc_info=True)

        self._notify(self._on_account_changed)
        status = self.account_status(config=config)
        status.message = "登录成功，凭证已保存到系统钥匙串。"
        return status

    def coach_status(self, config: Config | None = None) -> CoachSettings:
        current = config or load_config()
        llm = current.coach.llm
        kind = endpoint_kind(llm)
        return CoachSettings(
            enabled=current.coach.enabled,
            provider=llm.provider,
            model=llm.model,
            base_url=llm.base_url,
            language=current.coach.language,
            profile_weeks=current.coach.profile_weeks,
            default_plan_weeks=current.coach.default_plan_weeks,
            allow_deterministic_fallback=current.coach.allow_deterministic_fallback,
            key_configured=coach_llm_key_configured(llm.provider),
            endpoint_kind=kind,
            consent_required=kind == "remote",
            consent_satisfied=_consent_satisfied(llm),
            remote_consent_at=llm.remote_consent_at,
            remote_consent_host=llm.remote_consent_host,
            anthropic_extra_available=_anthropic_available(),
            keyring_warning=keyring_backend_warning(),
        )

    def update_coach(self, request: CoachSettingsRequest) -> CoachSettings:
        config = load_config()
        llm_data = config.coach.llm.model_dump()
        llm_data.update(
            {
                "provider": request.provider,
                "model": request.model,
                "base_url": (
                    None if request.provider == "anthropic" else request.base_url
                ),
            }
        )
        try:
            llm = CoachLLMConfig.model_validate(llm_data)
        except ValueError as exc:
            raise exceptions.CoachSettingsValidationError(str(exc)) from exc

        kind = endpoint_kind(llm)
        if llm.provider == "openai_compatible" and not llm.base_url:
            raise exceptions.CoachSettingsValidationError(
                "openai_compatible 需要填写 Base URL。"
            )
        existing_key = coach_llm_key_configured(llm.provider)
        key_will_exist = bool(request.api_key) or (
            existing_key and not request.clear_api_key
        )
        if (
            request.enabled
            and not key_will_exist
            and (llm.provider == "anthropic" or kind == "remote")
        ):
            raise exceptions.CoachSettingsValidationError(
                "启用 AI 前需要先填写 API Key。"
            )

        # Decide consent before touching the keyring, so a rejected request
        # has no side effects.
        if kind == "local":
            llm.remote_consent_at = None
            llm.remote_consent_provider = None
            llm.remote_consent_host = None
            llm.remote_consent_fingerprint = None
        elif request.consent:
            host = endpoint_host(llm)
            llm.remote_consent_at = datetime.now(UTC).isoformat()
            llm.remote_consent_provider = llm.provider
            llm.remote_consent_host = host
            llm.remote_consent_fingerprint = consent_fingerprint(
                llm.provider, host, llm.model
            )
        elif request.enabled and not _consent_satisfied(llm):
            raise exceptions.CoachConsentRequiredError()

        if request.clear_api_key and not request.api_key:
            try:
                delete_coach_llm_api_key(llm.provider)
            except Exception as exc:
                logger.error(
                    "Failed to delete coach LLM key from web settings: %s",
                    type(exc).__name__,
                )
                raise exceptions.KeyringUnavailableError() from exc

        if request.api_key:
            try:
                save_coach_llm_api_key(llm.provider, request.api_key)
            except Exception as exc:
                logger.error(
                    "Failed to save coach LLM key from web settings: %s",
                    type(exc).__name__,
                )
                raise exceptions.KeyringUnavailableError() from exc

        config.coach.enabled = request.enabled
        config.coach.language = request.language
        config.coach.profile_weeks = request.profile_weeks
        config.coach.default_plan_weeks = request.default_plan_weeks
        config.coach.allow_deterministic_fallback = request.allow_deterministic_fallback
        config.coach.llm = llm
        try:
            save_config(config)
        except Exception as exc:
            logger.error(
                "Failed to save coach settings to config: %s", type(exc).__name__
            )
            raise exceptions.SettingsStorageError() from exc

        self._notify(self._on_coach_changed)
        result = self.coach_status(config=config)
        result.message = "AI 配置已保存。"
        return result

    def _check_login_rate_limit(self) -> None:
        """At most 5 attempts per 10 minutes and one every 3 seconds.

        This is intentionally local to the web process: it limits accidental or
        scripted credential hammering against Xiaomi from the settings page.
        """
        now = time.monotonic()
        while (
            self._login_attempts
            and now - self._login_attempts[0] >= LOGIN_RATE_WINDOW_SECONDS
        ):
            self._login_attempts.popleft()
        if self._login_attempts:
            elapsed = now - self._login_attempts[-1]
            if elapsed < LOGIN_MIN_INTERVAL_SECONDS:
                raise exceptions.AccountRateLimitedError(
                    int(LOGIN_MIN_INTERVAL_SECONDS - elapsed) + 1
                )
        if len(self._login_attempts) >= LOGIN_MAX_ATTEMPTS:
            raise exceptions.AccountRateLimitedError(
                int(LOGIN_RATE_WINDOW_SECONDS - (now - self._login_attempts[0])) + 1
            )
        self._login_attempts.append(now)

    @staticmethod
    def _notify(callback: Callable[[], None] | None) -> None:
        if callback is None:
            return
        try:
            callback()
        except Exception:
            logger.warning("Settings change callback failed", exc_info=True)
